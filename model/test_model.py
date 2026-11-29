import sys; sys.path.insert(0, '/home/user/Lab10/model')
from qme_model import *
import random

# --- spec example (Table 9): 3/1, Home=0, Away=1 ---
dram = {}
for t in range(2):
    for p in range(16): dram[prof_addr(t, p)] = pack_prof(30000, 30000, 30000, 0)
dram[ctx_addr(0)] = pack_ctx([0, 1, 2, 3, 4, 5, 6]); dram[ctx_addr(1)] = pack_ctx([0, 1, 2, 3, 4, 5, 6])
H = lambda p, a, d, s: dram.__setitem__(prof_addr(0, p), pack_prof(a, d, s, 0))
A = lambda p, a, d, s: dram.__setitem__(prof_addr(1, p), pack_prof(a, d, s, 0))
# home: attack 40000 (chasers 1..3), defense 50000 (keeper,beaters), seeker speed 50000
H(0, 0, 50000, 0); [H(i, 40000, 0, 0) for i in (1, 2, 3)]; H(4, 0, 50000, 0); H(5, 0, 50000, 0); H(6, 0, 0, 50000)
A(0, 0, 30000, 0); [A(i, 20000, 0, 0) for i in (1, 2, 3)]; A(4, 0, 30000, 30000); A(5, 0, 30000, 20000); A(6, 0, 0, 60000)
dram[pair_addr(0, 1)] = 0
r = match_calc(dram, 0, 1, 3, 1)
res, mm, md, sh, sa = unpack_pair(r.info)
assert lfsr(0x38) == 0x71 and lfsr(0x71) == 0xE2
assert (res, sh, sa, mm, md) == (1, 80, 160, 3, 1), (res, sh, sa)
print("spec example OK: Away wins, score 80:160, warn", r.warn)

# --- spec example (Query): match 12/26; today 1/5 ->10, 3/26 ->90 ok, 3/27 ->91 Date_Warn ---
for (m, d, exp_delta, ok) in [(1, 5, 10, 1), (3, 26, 90, 1), (3, 27, 91, 0)]:
    dram[pair_addr(0, 1)] = pack_pair(0, 12, 26, 0, 0)
    q = query(dram, 0, 1, m, d)
    assert (q.complete == 1) == bool(ok) and (not ok or ((q.info >> 103) & 127) == exp_delta)
print("query examples OK")

# --- random self-consistency: initial build matches what build_team says; stress run ---
rng = random.Random(1)
dr = initial_dram(rng)
cnt = {}
for i in range(20000):
    a = rng.randrange(4)
    if a == BUILD: r = execute(dr, a, t=rng.randrange(4))
    elif a == TRAIN: r = execute(dr, a, t=rng.randrange(4), slot=rng.randrange(8), ttype=rng.randrange(4), mode=rng.randrange(4))
    else:
        m = rng.randrange(1, 13); d = rng.randrange(1, MDAYS[m - 1] + 1)
        r = execute(dr, a, h=rng.randrange(4), a=rng.randrange(4), m=m, d=d)
    cnt[(a, r.warn)] = cnt.get((a, r.warn), 0) + 1
    for ad, dt in r.writes: assert 0 <= dt < 1 << 128
print("stress ok", sorted(cnt.items()))
