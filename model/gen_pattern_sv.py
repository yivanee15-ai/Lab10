#!/usr/bin/env python3
"""usage: gen_pattern_sv.py seed wd wpot lo hi  -> Exercise/00_TESTBED/{PATTERN.sv,dram.dat}"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan2, qme_model as Q

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def dram_dat(d):
    lines = []
    for base in range(0x10000, 0x108C0, 16):
        v = d.get(base, 0)
        b = [(v >> (8 * i)) & 0xFF for i in range(16)]
        for w in range(4):
            lines.append("@%X" % (base + 4 * w)); lines.append(" ".join("%02X" % x for x in b[4 * w:4 * w + 4]))
    return "\n".join(lines) + "\n"

def encode(act, k):
    if act == 0: return (0 << 14) | k['t']
    if act == 1: return (1 << 14) | (k['t'] << 7) | (k['slot'] << 4) | (k['ty'] << 2) | k['mo']
    doy = plan2.doy(k['m'], k['d'])
    return (act << 14) | (k['h'] << 11) | (k['a'] << 9) | doy

def build(seed, wd, wpot, lo, hi, outdir=None, tmpl=None):
    d, st = plan2.initial_state(seed, lo, hi)
    P = plan2.Planner(st, seed, wd, wpot)
    for a in plan2.action_sequence(): P.step(a)
    assert P.cov.missing() == 0, "coverage not complete: %s" % P.cov.deficits()
    words = [encode(a, dict(k)) for a, k, w, c in P.log]
    return d, P, words

def strip_mut(src):
    import re
    return re.sub(r'//MUT_BEGIN.*?//MUT_END\n', '', src, flags=re.S)

def emit(d, words, outdir, tmpl, keep_mut=False, name='PATTERN.sv'):
    tab = "\n".join("    cmd_tab[%d] = 16'h%04X;" % (i, w) for i, w in enumerate(words))
    src = open(tmpl).read().replace("@@NCMD@@", str(len(words))).replace("@@TABLE@@", tab)
    if not keep_mut: src = strip_mut(src)
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, name), "w").write(src)
    os.makedirs(os.path.join(outdir, "DRAM"), exist_ok=True)
    open(os.path.join(outdir, "DRAM", "dram.dat"), "w").write(dram_dat(d))

if __name__ == '__main__':
    seed, wd, wpot, lo, hi = [int(x) for x in sys.argv[1:6]]
    d, P, words = build(seed, wd, wpot, lo, hi)
    emit(d, words, os.path.join(ROOT, "Exercise", "00_TESTBED"), os.path.join(ROOT, "model", "PATTERN.tmpl.sv"))
    mdir = os.path.join(ROOT, 'sim_env', 'pat_mut')
    emit(d, words, mdir, os.path.join(ROOT, 'model', 'PATTERN.tmpl.sv'), keep_mut=True)
    json.dump(dict(words=words, cfg=[seed, wd, wpot, lo, hi]), open(os.path.join(ROOT, "model", "table.json"), "w"))
    from collections import Counter
    print("commands:", len(words), Counter(w >> 14 for w in words), "warn:", sorted(Counter(w for a, k, w, c in P.log).items()))
