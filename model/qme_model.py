"""Golden model of the Lab09 Quidditch Match Engine (QME), straight from the spec."""
import random

NO_WARN, DATE_WARN, TEAM_WARN, ROSTER_WARN, OPTION_WARN, EXP_WARN, SAT_WARN = 0, 1, 2, 3, 4, 5, 7
BUILD, TRAIN, MATCH, QUERY = 0, 1, 2, 3
MDAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
CUM = [sum(MDAYS[:i]) for i in range(12)]
M16 = 0xFFFF


def doy(m, d):
    return CUM[m - 1] + d


def prof_addr(t, p): return 0x10000 + (t * 16 + p) * 16
def ctx_addr(t): return 0x10500 + t * 16
def pair_idx(h, a): return h * 3 + (a if a < h else a - 1)
def pair_addr(h, a): return 0x10800 + pair_idx(h, a) * 16


def pack_prof(a, d, s, e): return (a << 112) | (d << 96) | (s << 80) | (e << 64)
def unpack_prof(v): return [(v >> 112) & M16, (v >> 96) & M16, (v >> 80) & M16, (v >> 64) & M16]
def pack_ctx(ids):  # ids = slot0..6
    v = 0
    for i, p in enumerate(ids): v |= p << (124 - 4 * i)
    return v
def unpack_ctx(v): return [(v >> (124 - 4 * i)) & 0xF for i in range(7)]
def pack_pair(res, m, d, sh, sa): return (res << 126) | (m << 122) | (d << 117) | (sh << 108) | (sa << 99)
def unpack_pair(v): return ((v >> 126) & 3, (v >> 122) & 15, (v >> 117) & 31, (v >> 108) & 511, (v >> 99) & 511)


def lfsr(x): return ((x << 1) & 0xFF) | (((x >> 7) ^ (x >> 5) ^ (x >> 4) ^ (x >> 3)) & 1)


class Result:
    def __init__(self, warn=NO_WARN, complete=1, info=0, reads=(), writes=()):
        self.warn, self.complete, self.info = warn, complete, info
        self.reads, self.writes = list(reads), list(writes)   # [(addr)], [(addr, data)]


def build_team(dram, t):
    prof = [unpack_prof(dram[prof_addr(t, p)]) for p in range(16)]
    reads = [prof_addr(t, p) for p in range(16)]
    QD = [p for p in range(16) if prof[p][1] >= 4096]
    QS = [p for p in range(16) if prof[p][2] >= 4096]
    QA = [p for p in range(16) if prof[p][0] >= 4096]
    best = None
    for k in QD:
        for s in QS:
            if k == s: continue
            tot = prof[k][1] + prof[s][2]
            if best is None or tot > best[0]: best = (tot, k, s)   # k,s iterate ascending -> first max wins
    if best is None: return Result(ROSTER_WARN, 0, 0, reads)
    _, K, S = best
    chosen = {K, S}
    B = sorted([p for p in QD if p not in chosen], key=lambda p: (-prof[p][1], p))[:2]
    if len(B) < 2: return Result(ROSTER_WARN, 0, 0, reads)
    chosen |= set(B)
    C = sorted([p for p in QA if p not in chosen], key=lambda p: (-prof[p][0], p))[:3]
    if len(C) < 3: return Result(ROSTER_WARN, 0, 0, reads)
    ctx = pack_ctx([K] + C + B + [S])
    return Result(NO_WARN, 1, ctx, reads, [(ctx_addr(t), ctx)])


def sat_add(v, d):
    r = v + d
    return (M16, True) if r > M16 else (r, False)


def train(dram, t, slot, ttype, mode):
    if slot == 7 or mode == 3: return Result(OPTION_WARN, 0, 0)
    ids = unpack_ctx(dram[ctx_addr(t)])
    pid = ids[slot]
    reads = [ctx_addr(t), prof_addr(t, pid)]
    A, D, S, E = unpack_prof(dram[prof_addr(t, pid)])
    if E < (2048, 8192, 16384)[mode]: return Result(EXP_WARN, 0, 0, reads)
    v = [A, D, S]
    if ttype == 0: dl = [(A + D + S) // 8] * 3
    elif ttype == 1:
        order = sorted(range(3), key=lambda i: (v[i], i))
        q = [v[i] for i in order]
        dl = [0, 0, 0]
        dl[order[0]] = q[1] - q[0]; dl[order[1]] = q[2] - q[1]; dl[order[2]] = 0
    elif ttype == 2: dl = [16383 - x if x < 16383 else 0 for x in v]
    else: dl = [min(3000 + ((65535 - x) >> 4), 5047) for x in v]
    if mode == 0: dl = [x - x // 4 for x in dl]
    elif mode == 2: dl = [x + x // 4 for x in dl]
    sat = False; nv = []
    for x, d in zip(v, dl):
        r, s = sat_add(x, d); nv.append(r); sat |= s
    data = pack_prof(nv[0], nv[1], nv[2], E)
    w = prof_addr(t, pid)
    return Result(SAT_WARN if sat else NO_WARN, 1, data, reads, [(w, data)])


def match_calc(dram, h, a, m, d):
    """Returns (Result). Does not modify dram."""
    if h == a: return Result(TEAM_WARN, 0, 0)
    hid = unpack_ctx(dram[ctx_addr(h)]); aid = unpack_ctx(dram[ctx_addr(a)])
    reads = [ctx_addr(h), ctx_addr(a)] + [prof_addr(h, p) for p in hid] + [prof_addr(a, p) for p in aid]
    hp = [unpack_prof(dram[prof_addr(h, p)]) for p in hid]
    ap = [unpack_prof(dram[prof_addr(a, p)]) for p in aid]
    # slots: 0 keeper,1-3 chaser,4-5 beater,6 seeker ; attr: 0 A,1 D,2 S,3 E
    def tv(P): return (P[1][0] + P[2][0] + P[3][0]) // 3, (P[0][1] + P[4][1] + P[5][1]) // 3
    hA, hD = tv(hp); aA, aD = tv(ap)
    interf = max(ap[4][2], ap[5][2]) >> 2
    gh = max(0, (hA >> 12) - (aD >> 14)); ga = max(0, (aA >> 12) - (hD >> 14))
    s0 = (doy(m, d) & 0xFF) ^ h ^ (a << 2)
    seed = 1 if s0 == 0 else s0
    r1 = lfsr(seed)
    ch = ((hp[6][2] >> 1) + (r1 << 8) - interf) >= 65536
    ca = False
    if not ch:
        r2 = lfsr(r1)
        ca = ((ap[6][2] >> 1) + (r2 << 8)) >= 65536
    sh, sa = gh * 10 + (150 if ch else 0), ga * 10 + (150 if ca else 0)
    if ch: res = 0
    elif ca: res = 1
    else: res = 0 if gh > ga else (1 if gh < ga else 2)
    sat = False
    def upd(P, dv):
        nonlocal sat
        o = []
        for i in range(4):
            x = P[i] + dv[i]
            if x > M16: x, sat = M16, True
            elif x < 0: x, sat = 0, True
            o.append(x)
        return o
    if res == 0: nh = [upd(P, [2048] * 4) for P in hp]; na = [upd(P, [-2048] * 4) for P in ap]
    elif res == 1: nh = [upd(P, [-2048] * 4) for P in hp]; na = [upd(P, [2048] * 4) for P in ap]
    else: nh = [upd(P, [-1024, -1024, -1024, 0]) for P in hp]; na = [upd(P, [-1024, -1024, -1024, 0]) for P in ap]
    writes = [(prof_addr(h, p), pack_prof(*q)) for p, q in zip(hid, nh)] + \
             [(prof_addr(a, p), pack_prof(*q)) for p, q in zip(aid, na)]
    rec = pack_pair(res, m, d, sh, sa)
    writes.append((pair_addr(h, a), rec))
    return Result(SAT_WARN if sat else NO_WARN, 1, rec, reads, writes)


def query(dram, h, a, m, d):
    if h == a: return Result(TEAM_WARN, 0, 0)
    rec = dram[pair_addr(h, a)]
    res, mm, md, sh, sa = unpack_pair(rec)
    reads = [pair_addr(h, a)]
    delta = (doy(m, d) - doy(mm, md)) % 365
    if delta > 90: return Result(DATE_WARN, 0, 0, reads)
    info = (m << 124) | (d << 119) | (mm << 115) | (md << 110) | (delta << 103) | (res << 101) | (sh << 92) | (sa << 83)
    return Result(NO_WARN, 1, info, reads)


def execute(dram, act, **k):
    if act == BUILD: r = build_team(dram, k['t'])
    elif act == TRAIN: r = train(dram, k['t'], k['slot'], k['ttype'], k['mode'])
    elif act == MATCH: r = match_calc(dram, k['h'], k['a'], k['m'], k['d'])
    else: r = query(dram, k['h'], k['a'], k['m'], k['d'])
    if r.complete:
        for ad, dt in r.writes: dram[ad] = dt
    return r


def initial_dram(rng):
    dram = {}
    for t in range(4):
        for p in range(16):
            dram[prof_addr(t, p)] = pack_prof(rng.randrange(8192, 60000), rng.randrange(8192, 60000),
                                              rng.randrange(8192, 60000), rng.randrange(0, 65536))
    for t in range(4): dram[ctx_addr(t)] = 0
    for t in range(4): dram[ctx_addr(t)] = build_team(dram, t).info
    for h in range(4):
        for a in range(4):
            if h != a:
                m = rng.randrange(1, 13); d = rng.randrange(1, MDAYS[m - 1] + 1)
                dram[pair_addr(h, a)] = pack_pair(rng.randrange(3), m, d, rng.randrange(31) * 10, rng.randrange(31) * 10)
    return dram
