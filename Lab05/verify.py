"""Lab05 compressed-model format, saving, loading and scoring.

Students save their result with `save_compressed`; the TA scores it with the same file:
  python verify.py --ckpt <folder written by save_compressed, or its model_<stu_id>_index.json> --model 1.7B
or, from Python:  result = verify.verify(index_path, model="1.7B");  print(verify.format_result(result))

Functions you will use:
  target_linears(model)               the 7 Linear layers per decoder block that are compressed
  Entry(...)                          what you store for one layer (quantized codes, scales, pruning mask, ...)
  reconstruct(entry)                  the fp16 weight an Entry stands for
  entry_size_bits(entry)              its storage cost in bits
  save_compressed(entries, out_dir, model_name, stu_id)   write the files that you upload
  verify(index_path, model)           score a saved file: perplexity, size ratio, threshold
Only the target Linear layers (q/k/v/o/gate/up/down in every decoder layer) are compressed.
Embedding, lm_head and norm layers always come from the original model.
"""

import contextlib
import dataclasses
import glob
import hashlib
import json
import math
import os
import re
import argparse
import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, NamedTuple, Optional, TypedDict, Union, cast

import numpy as np
import torch
import torch.nn.functional as F
from huggingface_hub import snapshot_download
from safetensors import safe_open
from safetensors.torch import save_file

if TYPE_CHECKING:
    from transformers import PreTrainedModel


class FormatError(ValueError):
    """Raised when a compressed file (or an Entry) breaks the format rules."""


#---------------------------------------------------------------------------
# Bit packing
#---------------------------------------------------------------------------
def pack_bits(x, bits):
    """Pack a 1-D tensor of integers in [0, 2**bits) into uint8 bytes (little-endian bit order).

    E.g., x=[1, 2, 3], bits=2 -> [0b10011100] = [57]"""
    # Small dtypes on purpose
    shifts = torch.arange(bits, dtype=torch.int16, device=x.device)
    bit_list = ((x.to(torch.int16).reshape(-1, 1) >> shifts) & 1).to(torch.uint8).reshape(-1)  # [n * bits] of 0/1
    pad = (-bit_list.numel()) % 8  # fill the last byte with zeros
    bit_list = torch.cat([bit_list, bit_list.new_zeros(pad)])
    weights = (1 << torch.arange(8, device=x.device)).to(torch.uint8)  # 1, 2, 4, ..., 128
    return (bit_list.reshape(-1, 8) * weights).sum(1, dtype=torch.uint8)


def unpack_bits(buf, bits, n):
    """Inverse of pack_bits: return the first n integers as an int16 tensor."""
    shifts = torch.arange(8, dtype=torch.uint8, device=buf.device)
    bit_list = ((buf.reshape(-1, 1) >> shifts) & 1).reshape(-1)[: n * bits]  # uint8 of 0/1
    weights = (1 << torch.arange(bits, device=buf.device)).to(torch.int16)
    return (bit_list.reshape(n, bits).to(torch.int16) * weights).sum(1, dtype=torch.int16)


#---------------------------------------------------------------------------
# Entry: everything we store for ONE target Linear layer
#---------------------------------------------------------------------------
@dataclass
class Entry:
    """Everything that is stored for ONE target Linear layer (the layers returned by `target_linears`).

    `quantize_model` / `compress_model` return {layer name: Entry}; `save_compressed` writes them to disk and `verify`
    scores the rebuilt model. `reconstruct(entry)` gives the fp16 weight an Entry stands for.

    Always required:
      name:  layer name, e.g. "layers.3.mlp.down_proj" (the keys of `target_linears(model)`).
      shape: (out_features, in_features) of the ORIGINAL weight, i.e. `tuple(layer.weight.shape)`.

    How the values are stored (`main`):
      "fp16" (default): `weight` is the fp16 weight itself.
      "uniform": W = scale * (q - zero), the usual integer quantization.
          bits        1..8, the width of the integer codes `q`.
          q           integer codes [out, in] (int8 is fine). Symmetric (`zero=None`): signed, in
                      [-2^(bits-1), 2^(bits-1)-1]. Asymmetric (`zero` given): unsigned, in [0, 2^bits - 1].
          scale       float16 [out, n_groups]; per-tensor (group_size=-1): [1, 1].
          zero        float16, the same shape as `scale`, or None for symmetric quantization.
          group_size  -1: one scale for the whole matrix; 0: one per row (per-channel);
                      g > 0: one per g neighbouring input channels (g must divide in_features).
          col_scale   optional float16 [in]: W is divided by it per input channel (AWQ-style).
      "codebook": W = codebook[q]; `q` are indices in [0, 2^bits - 1], `codebook` is float16 [n_books, 2^bits].
      "none": all zeros (a dropped layer); nothing else is stored.

    Pruning (optional):
      elem_mask   bool [out, in]; False = pruned (reconstructed as exactly 0). Then `q` (or `weight`) holds ONLY the
                  kept values, in row-major order, i.e. `q[elem_mask]`: pruned values are not stored, which is what saves space.
      row_keep / col_keep   bool [out] / [in]; False removes a whole row / column (structured pruning).
      mask_kind, nm         "unstructured" (default) or "nm" with nm=(N, M): N kept values in every M neighbours.

    Optional low-rank term: lowrank_a [out, r] and lowrank_b [r, in] (float16) are added to the result: W += a @ b.

    Rules checked by `save_compressed`: scale / zero / col_scale / codebook / weight / lowrank_* must be float16, masks
    must be bool, and no code may exceed its `bits`. Violations raise `FormatError`.

    Example (4-bit symmetric, one scale per 128 input channels, 50% unstructured pruning):
      Entry(name=name, shape=tuple(w.shape), main="uniform", bits=4, group_size=128,
            q=q[mask], scale=scale, elem_mask=mask)
    """
    name: str            # layer name under model.model, e.g. "layers.3.mlp.down_proj"
    shape: tuple         # (out_feat, in_feat) of the ORIGINAL weight
    main: str = "fp16"   # how the weight values are stored: "fp16" | "uniform" | "codebook" | "none"
    bits: int = 16       # bits per stored value (1..8 for uniform / codebook)
    group_size: int = 0  # 0: one scale per row, -1: one scale per tensor, >0: per group along the input dim

    # main == "fp16": the weight itself
    weight: Optional[torch.Tensor] = None  # fp16 [out, in]

    # main == "uniform": W = scale * (q - zero)
    q:         Optional[torch.Tensor] = None  # integer codes; signed [-2^(b-1), 2^(b-1)-1] when zero is None, else unsigned [0, 2^b-1]
    scale:     Optional[torch.Tensor] = None  # fp16 [rows, n_groups]
    zero:      Optional[torch.Tensor] = None  # fp16, same shape as scale; None means symmetric quantization
    col_scale: Optional[torch.Tensor] = None  # optional fp16 [in]: the weight is divided by it per input channel (AWQ-style)

    # main == "codebook": W = codebook[index]
    codebook: Optional[torch.Tensor] = None

    # pruning masks
    row_keep:  Optional[torch.Tensor] = None  # bool [out]: False rows are removed (all zeros)
    col_keep:  Optional[torch.Tensor] = None  # bool [in]: False columns are removed (all zeros)
    elem_mask: Optional[torch.Tensor] = None  # bool over the kept (row/col-reduced) matrix: False values are zeros
    mask_kind: str = "unstructured"           # "unstructured" or "nm"
    nm:        Optional[tuple] = None         # (N, M) for mask_kind == "nm": N kept values in every M

    # optional low-rank term: W += lowrank_a @ lowrank_b
    lowrank_a: Optional[torch.Tensor] = None  # fp16 [out, r]
    lowrank_b: Optional[torch.Tensor] = None  # fp16 [r, in]


def _group_len(e, in_feat):
    """Number of input channels that share one scale."""
    if e.group_size == -1:  # per-tensor
        return in_feat
    glen = in_feat if e.group_size == 0 else e.group_size
    if in_feat % glen != 0:
        raise FormatError(f"{e.name}: group_size {glen} does not divide in_feat {in_feat}")
    return glen


def nm_cost_bits(n, m):
    """Bits needed to say which n of every m positions are kept: ceil(log2(C(m, n)))."""
    return math.ceil(math.log2(math.comb(m, n)))


def _kept_shape(e):
    """Shape of the matrix that is really stored."""
    out_feat, in_feat = e.shape
    rows = out_feat if e.row_keep is None else int(e.row_keep.sum())
    cols = in_feat if e.col_keep is None else int(e.col_keep.sum())
    return rows, cols


def _check_mask(e, rows, cols):
    """Check that the element mask fits the kept matrix, and an N:M mask keeps exactly N of every M."""
    if e.elem_mask is None:
        return

    # The mask covers the kept matrix, i.e. what is left after the removed rows / columns are dropped
    if tuple(e.elem_mask.shape) != (rows, cols):
        raise FormatError(f"{e.name}: elem_mask shape {tuple(e.elem_mask.shape)} != kept shape {(rows, cols)}")

    # N:M pattern: every block of M neighbouring inputs keeps exactly N values
    if e.mask_kind == "nm":
        n, m = e.nm
        if cols % m != 0:
            raise FormatError(f"{e.name}: {n}:{m} pattern needs the kept input size {cols} to be a multiple of {m}")
        kept_per_group = e.elem_mask.reshape(rows, cols // m, m).sum(-1)  # [rows, number of blocks]
        if (kept_per_group != n).any():
            raise FormatError(f"{e.name}: mask is not a valid {n}:{m} pattern")


def _to_compact(e, stored, rows, cols):
    """Put the stored values into the kept matrix [rows, cols]."""
    # No mask: every position of the kept matrix has a stored value
    if e.elem_mask is None:
        if stored.numel() != rows * cols:
            raise FormatError(f"{e.name}: stored {stored.numel()} values, expected {rows * cols}")
        return stored.reshape(rows, cols)

    # With a mask: only the kept (True) positions have a stored value, in row-major order; the rest stay 0
    if stored.numel() != int(e.elem_mask.sum()):
        raise FormatError(f"{e.name}: stored {stored.numel()} values but the mask keeps {int(e.elem_mask.sum())}")
    flat = torch.zeros(rows * cols, dtype=stored.dtype)
    flat[e.elem_mask.reshape(-1)] = stored.reshape(-1)
    return flat.reshape(rows, cols)


def _expand_rows_cols(e, compact):
    """Scatter the kept matrix back into a full [out, in] matrix."""
    if e.row_keep is None and e.col_keep is None:
        return compact

    # Indices (in the full matrix) of the kept rows and columns; removed ones are never written, so they stay 0
    full = torch.zeros(e.shape, dtype=compact.dtype)
    row_idx =torch.arange(e.shape[0]) if e.row_keep is None else e.row_keep.nonzero().flatten()
    col_idx = torch.arange(e.shape[1]) if e.col_keep is None else e.col_keep.nonzero().flatten()
    full[row_idx[:, None], col_idx[None, :]] = compact  # rows x columns grid
    return full


#---------------------------------------------------------------------------
# One small set of functions per "main" kind
#---------------------------------------------------------------------------
def _mask_to_zero(e, compact):
    """Force masked-out positions to exactly 0."""
    if e.elem_mask is None:
        return compact
    return torch.where(e.elem_mask, compact, torch.zeros_like(compact))


def _check_range(e, lo, hi):
    if not 1 <= e.bits <= 8:
        raise FormatError(f"{e.name}: bits must be in 1..8, got {e.bits}")
    if e.q.numel() > 0 and (int(e.q.min()) < lo or int(e.q.max()) > hi):
        raise FormatError(f"{e.name}: integer codes must be in [{lo}, {hi}] for {e.bits} bits")


# fp16: the values are stored as they are
def _fp16_validate(e):
    if e.weight is None:
        raise FormatError(f"{e.name}: main='fp16' needs `weight`")


def _fp16_values(e, rows, cols):
    return _to_compact(e, e.weight.half(), rows, cols)


def _fp16_size(e):
    return 16 * e.weight.numel()


# none: nothing is stored (all zeros), e.g. a dropped layer or a purely low-rank layer
def _none_values(_, rows, cols):
    return torch.zeros(rows, cols, dtype=torch.float16)


# uniform: W = scale * (q - zero)
def _uniform_validate(e):
    if e.q is None or e.scale is None:
        raise FormatError(f"{e.name}: main='uniform' needs `q` and `scale`")
    if e.zero is None:  # symmetric: signed codes
        _check_range(e, -(2 ** (e.bits - 1)), 2 ** (e.bits - 1) - 1)
    else:  # asymmetric: unsigned codes
        _check_range(e, 0, 2 ** e.bits - 1)


def _uniform_kind_values(e, rows, cols):
    """Dequantize a uniform layer: W = scale * (q - zero) / col_scale, with the pruned positions forced to 0."""
    q = _to_compact(e, e.q, rows, cols)  # [rows, cols] integer codes
    glen = _group_len(e, cols)
    scale = e.scale.float()
    zero = torch.zeros_like(scale) if e.zero is None else e.zero.float()  # symmetric: the zero point is 0

    # One value per group -> one value per weight (per-tensor keeps its single value and broadcasts)
    if e.group_size != -1:
        scale = scale.repeat_interleave(glen, dim=1)
        zero = zero.repeat_interleave(glen, dim=1)

    # Dequantize in fp32 and round to fp16 only once, at the end
    w = (q.float() - zero) * scale
    if e.col_scale is not None:  # AWQ-style: undo the per-input-channel scaling
        w = w / e.col_scale.float()
    return _mask_to_zero(e, w.half())


def _uniform_size(e):
    bits = e.bits * e.q.numel() + 16 * e.scale.numel()
    if e.zero is not None:
        bits += 16 * e.zero.numel()
    if e.col_scale is not None:
        bits += 16 * e.col_scale.numel()
    return bits


# codebook: W = codebook[index]; group_size selects how many codebooks there are
#   -1: one for the whole tensor, 0: one per row, >0: one per group of input channels
def _codebook_validate(e):
    if e.q is None or e.codebook is None:
        raise FormatError(f"{e.name}: main='codebook' needs `q` (indices) and `codebook`")
    _check_range(e, 0, 2 ** e.bits - 1)


def _codebook_values(e, rows, cols):
    index = _to_compact(e, e.q, rows, cols).long()  # which codebook entry every weight uses

    # Which codebook every weight belongs to, and how many codebooks the file must therefore contain
    if e.group_size == -1:
        expected_books, book_id = 1, torch.zeros(rows, cols, dtype=torch.long)
    else:
        glen = _group_len(e, cols)
        n_groups = cols // glen
        expected_books = rows * n_groups
        # book number of weight (r, c) = r * n_groups + c // glen
        book_id = torch.arange(rows)[:, None] * n_groups + torch.arange(cols)[None, :] // glen

    # One codebook = 2 ** bits fp16 centers
    if tuple(e.codebook.shape) != (expected_books, 2 ** e.bits):
        raise FormatError(f"{e.name}: codebook shape {tuple(e.codebook.shape)}, expected {(expected_books, 2 ** e.bits)}")

    # Look every weight up in its own codebook
    return _mask_to_zero(e, e.codebook.half()[book_id, index])


def _codebook_size(e):
    return e.bits * e.q.numel() + 16 * e.codebook.numel()


class Kind(NamedTuple):
    validate:  Callable  # (e) -> None; raises FormatError when the stored tensors are not usable
    values:    Callable  # (e, rows, cols) -> fp16 kept matrix [rows, cols]
    size_bits: Callable  # (e) -> bits used by the stored values and their scales / codebooks


KINDS = {
    "fp16":     Kind(_fp16_validate, _fp16_values, _fp16_size),
    "none":     Kind(lambda _: None, _none_values, lambda _: 0),
    "uniform":  Kind(_uniform_validate, _uniform_kind_values, _uniform_size),
    "codebook": Kind(_codebook_validate, _codebook_values, _codebook_size),
}


def _kind(e):
    if e.main not in KINDS:
        raise FormatError(f"{e.name}: unknown main kind '{e.main}'")
    return KINDS[e.main]


def _check_scales(e, rows, cols):
    """Check that the group_size is valid; scale / zero is [rows, n_groups] and col_scale [cols] of the kept matrix."""
    if e.group_size < -1:
        raise FormatError(f"{e.name}: group_size must be -1 (per tensor), 0 (per row) or a positive number, got {e.group_size}")

    # Only uniform / codebook layers have per-group parameters
    if e.main not in ("uniform", "codebook"):
        return
    n_groups = 1 if e.group_size == -1 else cols // _group_len(e, cols)  # _group_len also checks that it divides

    # scale / zero hold one value per group
    if e.main == "uniform":
        expected = (1, 1) if e.group_size == -1 else (rows, n_groups)
        for field in ("scale", "zero"):
            t = getattr(e, field)
            if t is not None and tuple(t.shape) != expected:
                raise FormatError(f"{e.name}: `{field}` has shape {tuple(t.shape)} but group_size={e.group_size} "
                                  f"needs {expected} (one value per group)")

    # col_scale holds one value per input channel of the kept matrix
    if e.col_scale is not None and tuple(e.col_scale.shape) != (cols,):
        raise FormatError(f"{e.name}: `col_scale` has shape {tuple(e.col_scale.shape)} but needs ({cols},), one per input channel")


def validate_entry(e):
    """Check one Entry before it is saved."""
    # The main values (fp16 / uniform / codebook / none) and their scales
    _kind(e).validate(e)
    rows, cols = _kept_shape(e)
    _check_scales(e, rows, cols)

    # The masks: an N:M mask needs a valid (N, M) pair, and the element mask must fit the kept matrix
    if e.mask_kind == "nm" and (e.nm is None or len(e.nm) != 2 or not 1 <= e.nm[0] <= e.nm[1]):
        raise FormatError(f"{e.name}: mask_kind='nm' needs nm=(N, M) with 1 <= N <= M, got {e.nm}")
    _check_mask(e, rows, cols)

    # The optional low-rank term: both factors, with ranks and shapes that fit the full weight
    if (e.lowrank_a is None) != (e.lowrank_b is None):
        raise FormatError(f"{e.name}: lowrank_a and lowrank_b must be given together")
    if e.lowrank_a is not None:
        rank = e.lowrank_a.shape[1]
        if rank > min(e.shape) or tuple(e.lowrank_a.shape) != (e.shape[0], rank) or tuple(e.lowrank_b.shape) != (rank, e.shape[1]):
            raise FormatError(f"{e.name}: low-rank factors {tuple(e.lowrank_a.shape)} x {tuple(e.lowrank_b.shape)} "
                              f"do not fit {e.shape} (rank must be <= min(out, in))")


def reconstruct(e: Entry) -> torch.Tensor:
    """Rebuild the fp16 weight of one layer from the content of its Entry only.

    This is exactly the weight that `verify` puts into the model, so use it to check what an Entry really stands for,
    e.g. `layer.weight.data.copy_(reconstruct(entry))`.

    Args:
      e: the Entry of one layer.

    Returns:
      A float16 tensor of shape `e.shape` = [out, in]; pruned positions are exactly 0.

    Raises:
      FormatError: the Entry breaks the format rules (wrong shapes, wrong number of stored values, ...).
    """
    kind = _kind(e)
    rows, cols = _kept_shape(e)
    _check_mask(e, rows, cols)
    w = _expand_rows_cols(e, kind.values(e, rows, cols))  # main part, with pruned rows / columns restored as zeros
    if e.lowrank_a is not None:  # the low-rank term is added after pruning, so masks only affect the main part
        assert e.lowrank_b is not None, "lowrank_a and lowrank_b must be given together"
        w = (w.float() + e.lowrank_a.float() @ e.lowrank_b.float()).half()
    return w.clone()


def entry_size_bits(e: Entry) -> int:
    """Storage cost of one layer in bits, counted from the tensors that are actually stored.

    It adds up the integer codes (`bits` each), scales, zero points, codebooks, masks (1 bit per element for an
    unstructured mask) and low-rank factors (16 bits each). Pruned values are not stored, so they cost nothing.
    fp16 costs 16 bits per weight, so `entry_size_bits(e) / (e.shape[0] * e.shape[1])` is the bits per weight.

    Args:
      e: the Entry of one layer.

    Returns:
      The size in bits (an int).
    """
    rows, cols = _kept_shape(e)

    # The main values and their scales / codebooks (pruned values are not stored, so they are not paid for)
    bits = _kind(e).size_bits(e)

    # Structured masks: 1 bit per row / column of the ORIGINAL matrix
    if e.row_keep is not None:
        bits += e.row_keep.numel()
    if e.col_keep is not None:
        bits += e.col_keep.numel()

    # Element mask over the kept matrix: N:M patterns need fewer bits than a plain bitmask
    if e.elem_mask is not None:
        if e.mask_kind == "nm":
            assert e.nm is not None, "mask_kind='nm' needs nm=(N, M)"
            n, m = e.nm
            bits += (rows * cols // m) * nm_cost_bits(n, m)
        else:
            bits += rows * cols

    # The low-rank factors are fp16
    if e.lowrank_a is not None:
        assert e.lowrank_b is not None, "lowrank_a and lowrank_b must be given together"
        bits += 16 * (e.lowrank_a.numel() + e.lowrank_b.numel())
    return bits


#---------------------------------------------------------------------------
# Two Qwen3 models of this lab and the target Linear layers inside
#---------------------------------------------------------------------------
class ModelSpec(TypedDict):
    hf: str
    hidden: int
    inter: int
    layers: int
    heads: int
    kv_heads: int
    head_dim: int


MODELS: dict[str, ModelSpec] = {
    "0.6B": {
        "hf": "Qwen/Qwen3-0.6B",
        "hidden": 1024,
        "inter": 3072,
        "layers": 28,
        "heads": 16,
        "kv_heads": 8,
        "head_dim": 128,
    },
    "1.7B": {
        "hf": "Qwen/Qwen3-1.7B",
        "hidden": 2048,
        "inter": 6144,
        "layers": 28,
        "heads": 16,
        "kv_heads": 8,
        "head_dim": 128,
    },
}


def target_shapes(model_name):
    """{layer name: (out, in)} of every target Linear, e.g. 'layers.3.mlp.down_proj': (1024, 3072)."""
    if model_name not in MODELS:
        raise FormatError(f"unknown model '{model_name}', expected one of {list(MODELS)}")
    m = MODELS[model_name]
    q_out, kv_out = m["heads"] * m["head_dim"], m["kv_heads"] * m["head_dim"]
    per_layer = {
        "self_attn.q_proj": (q_out, m["hidden"]), "self_attn.k_proj": (kv_out, m["hidden"]),
        "self_attn.v_proj": (kv_out, m["hidden"]), "self_attn.o_proj": (m["hidden"], q_out),
        "mlp.gate_proj": (m["inter"], m["hidden"]), "mlp.up_proj": (m["inter"], m["hidden"]),
        "mlp.down_proj": (m["hidden"], m["inter"]),
    }
    return {f"layers.{i}.{name}": shape for i in range(m["layers"]) for name, shape in per_layer.items()}


LINEAR_NAMES = ["self_attn.q_proj", "self_attn.k_proj",
                "self_attn.v_proj", "self_attn.o_proj",
                "mlp.gate_proj", "mlp.up_proj", "mlp.down_proj"]


def target_linears(model: torch.nn.Module) -> dict[str, torch.nn.Linear]:
    """The Linear layers that this lab compresses: q/k/v/o/gate/up/down_proj of every decoder block.

    Args:
      model: a Qwen3 causal LM loaded with transformers (`AutoModelForCausalLM`).

    Returns:
      {layer name: nn.Linear} in model order, e.g. "layers.3.mlp.down_proj" -> that Linear. The names are the `Entry.name` values that `save_compressed` expects. The modules are the model's own, so `layer.weight.data` can be read or overwritten in place. Embedding, lm_head and the norms are not included (they are never changed).
    """
    blocks = model.get_submodule("model.layers").children()  # the decoder blocks, in order
    return {f"layers.{i}.{sub}": cast(torch.nn.Linear, block.get_submodule(sub))
            for i, block in enumerate(blocks) for sub in LINEAR_NAMES}


def fp16_size_bits(model_name):
    """Size of all left target Linear layers in fp16."""
    return 16 * sum(out * inp for out, inp in target_shapes(model_name).values())


def _check_layers(layers, model_name):
    """Check that `layers` is a list of (name, shape): every name must be a target layer, once, with its real shape."""
    shapes, seen = target_shapes(model_name), set()
    for name, shape in layers:
        if name not in shapes:
            raise FormatError(f"{name}: not a target Linear layer of {model_name}")
        if name in seen:
            raise FormatError(f"{name}: appears more than once")
        if tuple(shape) != shapes[name]:
            raise FormatError(f"{name}: shape {tuple(shape)} does not match the model's {shapes[name]}")
        seen.add(name)


#---------------------------------------------------------------------------
# Files on disk: model_<stu_id>_index.json + one or more model_<stu_id>_partXX.safetensors shards
#---------------------------------------------------------------------------
FORMAT_VERSION = 1
FP16_FIELDS = ["weight", "scale", "zero", "col_scale", "codebook", "lowrank_a", "lowrank_b"]
MASK_FIELDS = ["row_keep", "col_keep", "elem_mask"]
SLACK_BYTES = 2**20  # allowed header overhead on top of the recomputed size (plus 1%)


def _stored_fields(e):
    """{field name: tensor as stored in the file} for one entry."""
    out = {}

    # Integer codes: bit-packed (pack_bits needs unsigned values)
    if e.q is not None:
        codes = e.q.long()
        if e.main == "uniform" and e.zero is None:  # symmetric codes are shifted to be unsigned
            codes = codes + 2 ** (e.bits - 1)
        out["q"] = pack_bits(codes.reshape(-1), e.bits)

    # fp16 tensors (weight, scale, zero, ...) are stored as they are
    for f in FP16_FIELDS:
        if getattr(e, f) is not None:
            out[f] = getattr(e, f).contiguous()

    # Masks: 1 bit per element
    for f in MASK_FIELDS:
        if getattr(e, f) is not None:
            out[f] = pack_bits(getattr(e, f).reshape(-1).long(), 1)
    return out


def _to_cpu(e):
    """A copy of the Entry whose tensors are all on the CPU."""
    moved = {f.name: getattr(e, f.name).cpu() for f in dataclasses.fields(e) if isinstance(getattr(e, f.name), torch.Tensor)}
    return dataclasses.replace(e, **moved)


def _check_dtypes(e):
    for f in FP16_FIELDS:
        t = getattr(e, f)
        if t is not None and t.dtype != torch.float16:
            raise FormatError(f"{e.name}: `{f}` must be float16 but is {t.dtype} (convert it with .half())")
    for f in MASK_FIELDS:
        t = getattr(e, f)
        if t is not None and t.dtype != torch.bool:
            raise FormatError(f"{e.name}: `{f}` must be a bool tensor but is {t.dtype}")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def save_compressed(entries: Union[dict[str, Entry], Iterable[Entry]], out_dir: str, model_name: str, stu_id: str,
                    max_shard_bytes: int = 900 * 2**20, recipe: Optional[dict] = None) -> str:
    """Write the compressed layers to `out_dir` and return the path of the index file (what `verify` takes).

    The files are named `model_<stu_id>_part01.safetensors`, `model_<stu_id>_part02.safetensors`, ... and
    `model_<stu_id>_index.json`. They are read back right away and every layer is compared with what you passed in, so a
    file that was saved successfully can always be loaded by the scoring script. Upload everything in `out_dir`.

    Args:
      entries: {layer name: Entry} as returned by `quantize_model` / `compress_model`, or a list of Entry.
        Layers that are not included stay original fp16 and are counted as 16 bits per weight.
        Tensors may be on the GPU.
      out_dir: the folder to write into. Files of an earlier run (`model_*_index.json`, `model_*_part*.safetensors`)
        in it are deleted first.
      model_name: "0.6B" or "1.7B", the model the entries were made from.
      stu_id: your student ID, used in the file names. Letters and digits only.
      max_shard_bytes: a new `model_<stu_id>_partXX.safetensors` is started when this would be exceeded
        (default 900 MB, because E3 accepts at most 1 GB per file).
      recipe: optional dict that describes how you made the file (kept in the index for humans, never used for scoring).

    Returns:
      The path `<out_dir>/model_<stu_id>_index.json`.

    Raises:
      FormatError: `stu_id` is not letters and digits only, or an Entry breaks the format rules, for example a wrong
        layer name or shape, a `scale` that is not float16, or integer codes that do not fit in `bits`.
        The message names the layer and the field. When something is invalid nothing is written.
    """
    # 0. Normalize and validate everything BEFORE touching the disk, so that a bad entry writes nothing
    if not re.fullmatch(r"[A-Za-z0-9]+", stu_id):
        raise FormatError(f"stu_id {stu_id!r} must be your student ID: letters and digits only (no spaces or underscores)")
    entries = list(entries.values()) if isinstance(entries, dict) else list(entries)  # quantize_model gives a dict
    entries = [_to_cpu(e) for e in entries]  # tensors made on the GPU are fine
    _check_layers([(e.name, e.shape) for e in entries], model_name)
    for e in entries:
        validate_entry(e)
        _check_dtypes(e)

    # Start from a clean folder: files of an earlier run (even with another stu_id) must not stay next to the new ones
    prefix = f"model_{stu_id}"
    os.makedirs(out_dir, exist_ok=True)
    for old in glob.glob(os.path.join(out_dir, "model_*_part*.safetensors")) + glob.glob(os.path.join(out_dir, "model_*_index.json")):
        os.remove(old)

    # 1. Cut the list of tensors into shards: tensors are added in order, a new shard starts when the limit would be exceeded.
    shards, cur, cur_bytes = [], {}, 0  # finished shards, the shard being filled, and its size in bytes
    metas = []  # one dict per layer, goes into the index file
    for e in entries:
        fields = _stored_fields(e)
        meta: dict[str, Any] = dict(name=e.name, shape=list(e.shape), main=e.main, bits=e.bits, group_size=e.group_size,
                                    mask_kind=e.mask_kind, nm=list(e.nm) if e.nm else None, fields={})
        for f, tensor in fields.items():
            # The index keeps the ORIGINAL shape of the field (packed tensors are flat bytes); its shard is filled in below
            original = getattr(e, f)
            meta["fields"][f] = {"shape": list(original.shape), "shard": None}

            # A tensor bigger than the limit cannot be split: it gets a shard of its own
            nbytes = tensor.numel() * tensor.element_size()
            if nbytes > max_shard_bytes:
                warnings.warn(f"{e.name}.{f} ({nbytes} bytes) is bigger than max_shard_bytes; it gets a shard of its own")

            # Close the current shard if this tensor does not fit into it any more
            if cur and cur_bytes + nbytes > max_shard_bytes:
                shards.append(cur)
                cur, cur_bytes = {}, 0
            cur[f"{e.name}.{f}"] = tensor
            cur_bytes += nbytes
        metas.append(meta)
    if cur:  # the last, partly filled shard
        shards.append(cur)

    # 2. Write the shards and remember which shard holds which tensor.
    where, shard_info = {}, []
    for i, tensors in enumerate(shards, start=1):
        fname = f"{prefix}_part{i:02d}.safetensors"
        path = os.path.join(out_dir, fname)
        save_file(tensors, path)
        shard_info.append({"file": fname, "bytes": os.path.getsize(path), "sha256": _sha256(path)})
        where.update({key: fname for key in tensors})

    # Now that the shard names are known, record in the index which shard holds each field
    for meta in metas:
        for f, info in meta["fields"].items():
            info["shard"] = where[f"{meta['name']}.{f}"]

    # The index file: the manifest of the whole file (layers, fields, shards with their sizes and hashes)
    index_path = os.path.join(out_dir, f"{prefix}_index.json")
    with open(index_path, "w") as fh:
        json.dump({"format_version": FORMAT_VERSION, "model": model_name, "stu_id": stu_id, "entries": metas,
                   "shards": shard_info, "recipe": recipe}, fh)

    # 3. Read everything back with the same loader the scoring uses, and compare with what was passed in.
    for before, after in zip(entries, iter_entries(index_path)):
        if not torch.equal(reconstruct(before), reconstruct(after)):
            raise FormatError(f"{before.name}: the saved file does not reproduce the weights you passed in")
    return index_path


def _unpack_field(meta, field, tensor):
    """Undo _stored_fields for one tensor."""
    shape = tuple(meta["fields"][field]["shape"])  # the original shape recorded by save_compressed

    # Packed fields must really be bytes (anything else would be priced wrongly)
    if (field == "q" or field in MASK_FIELDS) and tensor.dtype != torch.uint8:
        raise FormatError(f"{meta['name']}: `{field}` must be stored as uint8 bytes but is {tensor.dtype}")

    # Integer codes: unpack, and shift symmetric codes back to signed (a layer without `zero` is symmetric)
    if field == "q":
        codes = unpack_bits(tensor, meta["bits"], math.prod(shape)).reshape(shape)
        if meta["main"] == "uniform" and "zero" not in meta["fields"]:
            codes = codes - 2 ** (meta["bits"] - 1)
        return codes

    # Masks: 1 bit per element
    if field in MASK_FIELDS:
        return unpack_bits(tensor, 1, math.prod(shape)).reshape(shape).bool()

    # Everything else was stored as it is
    return tensor.reshape(shape)


def _index_file(path: str) -> str:
    """The index file of a saved model: `path` itself, or the only `model_*_index.json` in the folder `path`."""
    if not os.path.isdir(path):
        return path
    found = sorted(glob.glob(os.path.join(path, "model_*_index.json")))
    if len(found) != 1:
        raise FormatError(f"{path}: expected exactly one model_<stu_id>_index.json, found {len(found)} "
                          f"(pass the path of the index file you mean)")
    return found[0]


def iter_entries(path: str) -> Iterator[Entry]:
    """Read a saved file and yield its Entry objects one by one, so a big model never sits in memory twice.

    The files are checked while they are read (all shards present, sizes and hashes, valid Entries). The check that the
    files are not bigger than their content needs runs after the last layer, so consume the whole iterator.

    Args:
      path: the folder written by `save_compressed`, or its `model_<stu_id>_index.json`.

    Yields:
      One Entry per compressed layer, equal to what was saved.

    Raises:
      FormatError: the file is missing, damaged or breaks the format rules (the message says why).
    """
    try:
        yield from _iter_entries(path)
    except FormatError:
        raise
    except Exception as err:  # a damaged or hand-edited file can fail in many low-level ways
        raise FormatError(f"{path}: the file is damaged or was not written by save_compressed ({type(err).__name__}: {err})") from err


def _iter_entries(path):
    # 1. Read the index file (`path` can be the folder or the index file itself) and check the version and the layer list
    index_path = _index_file(path)
    folder = os.path.dirname(os.path.abspath(index_path))
    try:
        with open(index_path) as fh:
            index = json.load(fh)
    except (OSError, ValueError) as err:
        raise FormatError(f"cannot read {index_path}: {err}")
    if index.get("format_version") != FORMAT_VERSION:
        raise FormatError(f"{index_path}: unsupported format_version {index.get('format_version')}")
    model_name = index["model"]
    _check_layers([(m["name"], m["shape"]) for m in index["entries"]], model_name)

    # 2. Every shard must exist, have the recorded size and hash, and contain exactly the tensors the index lists.
    # First: which tensor keys each shard is supposed to hold, according to the index
    expected_keys = {s["file"]: set() for s in index["shards"]}
    for meta in index["entries"]:
        for f, info in meta["fields"].items():
            expected_keys.setdefault(info["shard"], set()).add(f"{meta['name']}.{f}")

    # Then check the shard files themselves
    total_bytes = 0
    for s in index["shards"]:
        full = os.path.join(folder, s["file"])
        if not os.path.exists(full):
            raise FormatError(f"missing shard file {s['file']}")
        if os.path.getsize(full) != s["bytes"]:
            raise FormatError(f"{s['file']}: size {os.path.getsize(full)} differs from the recorded {s['bytes']}")
        if _sha256(full) != s["sha256"]:
            raise FormatError(f"{s['file']}: sha256 differs from the recorded value (file changed or damaged)")
        total_bytes += s["bytes"]
        with safe_open(full, "pt") as shard:
            unknown = set(shard.keys()) - expected_keys[s["file"]]
            if unknown:
                raise FormatError(f"{s['file']}: unknown tensor key(s) {sorted(unknown)[:3]}")
    # 3. Yield the layers one at a time: all shards stay open, but only one layer is unpacked in memory
    stored_bits = 0
    with contextlib.ExitStack() as stack:
        handles = {s["file"]: stack.enter_context(safe_open(os.path.join(folder, s["file"]), "pt")) for s in index["shards"]}
        for meta in index["entries"]:
            # Read and unpack the stored tensors of this layer
            fields = {}
            for f, info in meta["fields"].items():
                tensor = handles[info["shard"]].get_tensor(f"{meta['name']}.{f}")
                fields[f] = _unpack_field(meta, f, tensor)

            # Rebuild the Entry and check it exactly like save_compressed did
            e = Entry(name=meta["name"], shape=tuple(meta["shape"]), main=meta["main"], bits=meta["bits"],
                      group_size=meta["group_size"], mask_kind=meta["mask_kind"],
                      nm=tuple(meta["nm"]) if meta["nm"] else None, **fields)
            validate_entry(e)
            _check_dtypes(e)  # a hand-edited file could store scales in float32 and still be priced as 16 bits
            stored_bits += entry_size_bits(e)
            yield e

    # 4. Only after the last layer was read (the caller must consume the whole generator):
    #    the files may not be bigger than what their content needs, otherwise extra data was smuggled in
    allowed =stored_bits / 8 * 1.01 + SLACK_BYTES
    if total_bytes > allowed:
        raise FormatError(f"files take {total_bytes} bytes, larger than the {int(allowed)} bytes their content needs "
                          f"(extra data is not allowed)")


def load_entries(path: str) -> list[Entry]:
    """All Entry objects of a saved file as a list.

    Handy for looking at a small file; for a whole 1.7B model use `iter_entries`, which keeps one layer in memory
    (the unpacked integer codes of all layers together take several GB).

    Args:
      path: the folder written by `save_compressed`, or its `model_<stu_id>_index.json`.

    Raises:
      FormatError: see `iter_entries`.
    """
    return list(iter_entries(path))


#---------------------------------------------------------------------------
# Scoring
#---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
SEQ_LEN = 2048
# Pinned model revisions (commits on the Hugging Face Hub), so that everybody gets exactly the same weights
REVISIONS = {"0.6B": "c1899de289a04d12100db370d81485cdf75e47ca", "1.7B": "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"}
# Task 2 threshold: ppl_wiki and the size ratio (compressed / fp16) must both be at most these
PASS_PPL = 30.0
PASS_RATIO = 0.35
# WikiText-2 test perplexity of the untouched fp16 models (all 146 windows), so verify() need not evaluate them again
FP16_PPL = {"0.6B": 20.95, "1.7B": 16.67}


def resolve_model(name: str, models_dir: Optional[str] = None) -> str:
    """Return the folder of the original fp16 Qwen3 model, downloading it if there is no local copy.

    Args:
      name: "0.6B" or "1.7B".
      models_dir: folder that contains `Qwen3-<name>/` (default: the `models/` folder next to verify.py).

    Returns:
      The local copy `<models_dir>/Qwen3-<name>` if it exists (it needs `config.json` and a `.safetensors` file); otherwise the pinned revision is downloaded from the Hugging Face Hub (internet needed) and its cache folder is returned.

    Raises:
      FormatError: there is no local copy and the download failed.
    """
    # 1. A local copy wins (it needs config.json and at least one weight file)
    models_dir = models_dir or os.path.join(HERE, "models")
    folder = os.path.join(models_dir, f"Qwen3-{name}")
    if os.path.exists(os.path.join(folder, "config.json")) and glob.glob(os.path.join(folder, "*.safetensors")):
        return folder

    # 2. Otherwise download the pinned revision (huggingface_hub keeps it in its cache)
    repo = MODELS[name]["hf"]
    try:
        return snapshot_download(repo, revision=REVISIONS.get(name))
    except Exception as err:
        raise FormatError(f"model not found in {folder} and the download of {repo} failed: {err}")


def load_ids(path: str) -> torch.Tensor:
    """Load a token-id file of this lab (a `.npy` in `data/`) as an int64 tensor.

    Args:
      path: e.g. "data/wikitext2_test_ids.npy" (1-D, [n_tokens]) or "data/c4_calib_ids.npy" (calibration data).

    Returns:
      A LongTensor with the shape stored in the file, ready for the model and for `eval_ppl`.
    """
    return torch.from_numpy(np.load(path).astype(np.int64))


@torch.no_grad()
def eval_ppl(model: "PreTrainedModel", ids: torch.Tensor, max_windows: Optional[int] = None,
             seq_len: int = SEQ_LEN) -> float:
    """Perplexity (lower is better) of a causal LM, measured exactly like `verify` does.

    The tokens are cut into non-overlapping windows of `seq_len` (2048) tokens; each window is one forward pass, and the
    perplexity is exp(mean next-token cross entropy). A shorter tail is dropped.

    Args:
      model: a causal LM (e.g. from `AutoModelForCausalLM`); the windows are moved to the device of its parameters.
      ids: 1-D LongTensor of token ids, e.g. `load_ids("data/wikitext2_test_ids.npy")` (146 windows).
      max_windows: evaluate only the first N windows (faster, but not comparable with the full numbers);
        None evaluates all of them.
      seq_len: tokens per window.

    Returns:
      The perplexity as a float.
    """
    device = next(model.parameters()).device

    # Number of complete windows (the shorter tail is dropped); max_windows is only for quick debugging runs
    n = ids.numel() // seq_len
    if max_windows:
        n = min(n, max_windows)

    # Sum the next-token cross entropy of every window (one forward pass each)
    total_nll, total_tokens = 0.0, 0
    for i in range(n):
        x = ids[i * seq_len:(i + 1) * seq_len][None].to(device)
        logits = model(x).logits[0, :-1].float()  # position t predicts token t + 1
        total_nll += F.cross_entropy(logits, x[0, 1:], reduction="sum").item()
        total_tokens += seq_len - 1

    # Perplexity = exp(average negative log-likelihood per predicted token)
    return math.exp(total_nll / total_tokens)


def build_model(entries: Iterable[Entry], model_name: str, device: str = "cuda",
                models_dir: Optional[str] = None) -> tuple["PreTrainedModel", int]:
    """Load the original model and overwrite the target layers with the weights rebuilt from `entries`.

    This is how `verify` obtains the model it scores, e.g. `model, _ = build_model(iter_entries(index), "1.7B")`.

    Args:
      entries: the compressed layers (a list, or a generator such as `iter_entries(index)`, which keeps memory small).
      model_name: "0.6B" or "1.7B".
      device: "cuda" or "cpu" (on the CPU the model is converted to float32, because fp16 is very slow there).
      models_dir: folder that contains `Qwen3-<model_name>/`; see `resolve_model`.

    Returns:
      (model, size_bits): the model in eval mode on `device`, and the total size in bits of all target layers (layers that are not in `entries` count as fp16, 16 bits per weight).

    Raises:
      FormatError: an entry is not a target layer of this model, or breaks the format rules.
    """
    from transformers import AutoModelForCausalLM

    # 1. Load the ORIGINAL fp16 model (embedding, lm_head and norms stay as they are).
    #    On a GPU the weights are loaded straight into GPU memory, which keeps the CPU RAM peak low (12.7GB on Colab).
    where = {} if device == "cpu" else {"device_map": {"": device}}
    model = AutoModelForCausalLM.from_pretrained(resolve_model(model_name, models_dir), dtype=torch.float16, **where)

    # 2. Overwrite every layer that is in `entries` with the weight rebuilt from the stored content, and add up its size
    shapes, seen, bits = target_shapes(model_name), set(), 0
    for e in entries:
        if e.name not in shapes:
            raise FormatError(f"{e.name}: not a target Linear layer of {model_name}")
        model.model.get_submodule(e.name).weight.data.copy_(reconstruct(e))
        seen.add(e.name)
        bits += entry_size_bits(e)

    # 3. Target layers that are not in `entries` keep their original fp16 weights and cost 16 bits per weight
    bits += sum(16 * out * inp for name, (out, inp) in shapes.items() if name not in seen)

    # The model is already on `device` (loaded there above), so no .to(device) is needed
    model = model.float() if device == "cpu" else model  # fp16 matmuls are very slow on the CPU
    return model.eval(), bits


def _model_of(ckpt):
    """The model name recorded in a saved file."""
    index_path = _index_file(ckpt)
    try:
        with open(index_path) as fh:
            return json.load(fh)["model"]
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise FormatError(f"cannot read the model name from {index_path}: {type(err).__name__}: {err}")


class VerifyResult(TypedDict):
    """What `verify` returns (a plain dict); `format_result` prints it."""
    model: str                # "0.6B" or "1.7B"
    ppl_wiki: float           # WikiText-2 test perplexity of the rebuilt model: the main metric, lower is better
    ppl_c4: float             # C4 validation perplexity, for reference only
    ppl_fp16: Optional[float]  # perplexity of the original fp16 model (None for a partial evaluation without baseline)
    ratio: float              # compressed size / fp16 size of the target layers, lower is better
    bits_per_weight: float    # the same size as average bits per weight (fp16 = 16)
    size_mb: float            # compressed size in MiB
    n_entries: int            # number of compressed layers listed in the file
    windows: Optional[int]    # number of test windows evaluated; None = all of them


def verify(ckpt: str, model: str = "1.7B", device: str = "cuda", windows: Optional[int] = None,
           data_dir: Optional[str] = None, models_dir: Optional[str] = None,
           recompute_baseline: bool = True) -> VerifyResult:
    """Score a saved compressed model, exactly like the TA does: perplexity, size ratio and the Task 2 threshold.

    The model is rebuilt from the saved file only (never from what is still in memory), and the size is recomputed
    from the stored tensors. Print the result with `format_result(result)`.

    Args:
      ckpt: the folder written by `save_compressed`, or its `model_<stu_id>_index.json`.
      model: "0.6B" or "1.7B"; must be the model the file was made for. Task 2 is scored on "1.7B".
      device: "cuda" (default) or "cpu" (very slow).
      windows: evaluate only the first N windows of the test set (for quick tests; the perf and threshold lines are
        then marked "n/a"). None evaluates all 146.
      data_dir: folder with the `.npy` token files (default: the `data/` folder next to verify.py).
      models_dir: folder that contains `Qwen3-<model>/` (see `resolve_model`).
      recompute_baseline: True (default) measures the fp16 perplexity again on the same windows, which takes about one
        more evaluation; False uses the stored number (only for a full evaluation).

    Returns:
      A `VerifyResult`: ppl_wiki, ppl_c4, ppl_fp16, ratio, bits_per_weight, size_mb, n_entries, windows.

    Raises:
      FormatError: the file is damaged, breaks the format rules, was made for another model, or `windows < 1`.
    """
    # 1. Refuse unusable arguments, and a file that was made for the other model
    if windows is not None and windows < 1:
        raise FormatError(f"windows must be a positive number (or None for the whole test set), got {windows}")
    made_for = _model_of(ckpt)
    if made_for != model:
        raise FormatError(f"this file was made for Qwen3-{made_for} but you are scoring it as Qwen3-{model}")

    # 2. Test data: WikiText-2 test is the main metric, C4 validation is only a reference
    data_dir = data_dir or os.path.join(HERE, "data")
    wiki = load_ids(os.path.join(data_dir, "wikitext2_test_ids.npy"))
    c4 = load_ids(os.path.join(data_dir, "c4_val_ids.npy"))

    # 3. Rebuild the model from the file only. The entries stream through build_model one layer at a time;
    #    stream() hands each one on and remembers its name, so that n_entries is known without keeping the entries.
    names = []

    def stream():
        for e in iter_entries(ckpt):
            names.append(e.name)
            yield e

    net, size_bits = build_model(stream(), model, device, models_dir)

    # 4. Perplexity of the rebuilt model
    ppl_wiki = eval_ppl(net, wiki, windows)
    ppl_c4 = eval_ppl(net, c4, windows)
    del net

    # 5. The fp16 baseline, for comparison only (it is not used for the threshold or the ranking)
    ppl_fp16: Optional[float]
    if recompute_baseline:
        fp16_net, _ = build_model([], model, device, models_dir)
        ppl_fp16 = eval_ppl(fp16_net, wiki, windows)
        del fp16_net
    else:  # the stored number only fits a full evaluation
        ppl_fp16 = FP16_PPL[model] if windows is None else None

    # 6. Size relative to fp16: always recomputed from the stored tensors, never taken from the student's own numbers
    fp16_bits = fp16_size_bits(model)
    return VerifyResult(model=model, ppl_wiki=ppl_wiki, ppl_c4=ppl_c4, ppl_fp16=ppl_fp16,
                        ratio=size_bits / fp16_bits, bits_per_weight=size_bits / (fp16_bits / 16),
                        size_mb=size_bits / 8 / 2**20, n_entries=len(names), windows=windows)


def task2_threshold(r: VerifyResult) -> bool:
    return r["ppl_wiki"] <= PASS_PPL and r["ratio"] <= PASS_RATIO


def score_lines(r: VerifyResult) -> list[str]:
    """The ranking score and the threshold verdict; only meaningful for an evaluation of the whole test set."""
    if r.get("windows") is not None:
        partial = f"n/a (partial evaluation: only {r['windows']} windows)"
        return [f"perf               : {partial}", f"threshold          : {partial}"]
    return [f"perf               : {r['ppl_wiki'] ** 2 * r['ratio']:.1f}",
            f"threshold          : {'PASS' if task2_threshold(r) else 'FAIL'}"]


def format_result(r: VerifyResult) -> str:
    """The text block of a `verify` result (the one you screenshot for the report).

    Args:
      r: the dict returned by `verify`.

    Returns:
      A multi-line string with ppl_wiki, ppl_c4, the fp16 baseline, ratio, bits_per_weight, size_mb, n_entries, and, for a full evaluation, `perf` (= ppl_wiki^2 * ratio, the ranking score, lower is better) and the threshold PASS / FAIL.
    """
    fp16 = "n/a (partial evaluation)" if r["ppl_fp16"] is None else f"{r['ppl_fp16']:.2f}"
    return "\n".join([
        "=== Lab05 verify result ===",
        f"model              : Qwen3-{r['model']}",
        f"ppl_wiki (main)    : {r['ppl_wiki']:.3f}",
        f"ppl_c4 (reference) : {r['ppl_c4']:.3f}",
        f"ppl_fp16 baseline  : {fp16}",
        f"ratio              : {r['ratio']:.4f}",
        f"bits_per_weight    : {r['bits_per_weight']:.3f}",
        f"size_mb            : {r['size_mb']:.1f}",
        f"n_entries          : {r['n_entries']}",
        *score_lines(r),
    ])


def main():
    parser = argparse.ArgumentParser(description="Score a Lab05 compressed model.")
    parser.add_argument("--ckpt", required=True, help="folder written by save_compressed (or its model_<stu_id>_index.json)")
    parser.add_argument("--model", default="1.7B", choices=list(MODELS))
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--windows", type=int, default=None, help="only evaluate the first N windows (debugging)")
    parser.add_argument("--recompute-baseline", action=argparse.BooleanOptionalAction, default=True,
                        help="measure the fp16 perplexity again (default); --no-recompute-baseline uses the stored number")
    args = parser.parse_args()
    print(format_result(verify(args.ckpt, args.model, args.device, args.windows, recompute_baseline=args.recompute_baseline)))


if __name__ == "__main__":
    main()
