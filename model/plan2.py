"""Integer-only, flat-array coverage-directed planner.  Mirrors PATTERN.sv line by line."""
import sys
sys.path.insert(0, '/home/user/Lab10/model')

M16 = 0xFFFF
MD = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
CUMD = [0]
for _x in MD: CUMD.append(CUMD[-1] + _x)
BUILD, TRAIN, MATCH, QUERY = 0, 1, 2, 3
W_NONE, W_DATE, W_TEAM, W_ROSTER, W_OPT, W_EXP, W_SAT = 0, 1, 2, 3, 4, 5, 7
EXPN = [2048, 8192, 16384]
DB = [0, 0, 1, 0, 2, 0, 3, 1, 1, 2, 1, 3, 2, 2, 3, 3]

def lfsr(x): return ((x << 1) & 0xFF) | (((x >> 7) ^ (x >> 5) ^ (x >> 4) ^ (x >> 3)) & 1)
LFN = [lfsr(i) for i in range(256)]

class Rng:
    def __init__(s, seed): s.x = (seed * 2654435761 + 12345) & 0xFFFFFFFF or 1
    def next(s):
        x = s.x; x ^= (x << 13) & 0xFFFFFFFF; x ^= x >> 17; x ^= (x << 5) & 0xFFFFFFFF
        s.x = x; return x

class St:
    """flat golden state"""
    def __init__(s):
        s.A = [0] * 64; s.D = [0] * 64; s.S = [0] * 64; s.E = [0] * 64
        s.ctx = [[0] * 7 for _ in range(4)]
        s.rec = [(0, 1, 1, 0, 0)] * 12     # res, month, day, scoreH, scoreA

    @staticmethod
    def pidx(h, a): return h * 3 + (a if a < h else a - 1)

    def load(s, dram):  # from qme_model-style dict
        import qme_model as Q
        for t in range(4):
            for p in range(16):
                a, d, sp, e = Q.unpack_prof(dram[Q.prof_addr(t, p)]); i = t * 16 + p
                s.A[i], s.D[i], s.S[i], s.E[i] = a, d, sp, e
            s.ctx[t] = Q.unpack_ctx(dram[Q.ctx_addr(t)])
        for h in range(4):
            for a in range(4):
                if h != a: s.rec[s.pidx(h, a)] = Q.unpack_pair(dram[Q.pair_addr(h, a)])

    # ---- build ----
    def build(s, t):
        b = t * 16
        QD = [p for p in range(16) if s.D[b + p] >= 4096]
        QS = [p for p in range(16) if s.S[b + p] >= 4096]
        QA = [p for p in range(16) if s.A[b + p] >= 4096]
        best = -1; K = S_ = 0
        for k in QD:
            for sd in QS:
                if k != sd and s.D[b + k] + s.S[b + sd] > best: best = s.D[b + k] + s.S[b + sd]; K = k; S_ = sd
        if best < 0: return None
        ch = {K, S_}
        BB = []
        for _ in range(2):
            bp = -1; bv = -1
            for p in QD:
                if p not in ch and s.D[b + p] > bv: bv = s.D[b + p]; bp = p
            if bp < 0: return None
            BB.append(bp); ch.add(bp)
        CC = []
        for _ in range(3):
            bp = -1; bv = -1
            for p in QA:
                if p not in ch and s.A[b + p] > bv: bv = s.A[b + p]; bp = p
            if bp < 0: return None
            CC.append(bp); ch.add(bp)
        return [K] + CC + BB + [S_]

    # ---- training: returns (warn, complete, pid, nA, nD, nS)
    def train(s, t, slot, ty, mo):
        if slot == 7 or mo == 3: return (W_OPT, 0, 0, 0, 0, 0)
        pid = t * 16 + s.ctx[t][slot]
        A, D, Sp, E = s.A[pid], s.D[pid], s.S[pid], s.E[pid]
        if E < EXPN[mo]: return (W_EXP, 0, pid, 0, 0, 0)
        v = [A, D, Sp]
        if ty == 0: dl = [(A + D + Sp) // 8] * 3
        elif ty == 1:
            o = sorted(range(3), key=lambda i: (v[i], i)); dl = [0, 0, 0]
            dl[o[0]] = v[o[1]] - v[o[0]]; dl[o[1]] = v[o[2]] - v[o[1]]
        elif ty == 2: dl = [16383 - x if x < 16383 else 0 for x in v]
        else: dl = [min(3000 + ((65535 - x) >> 4), 5047) for x in v]
        if mo == 0: dl = [x - x // 4 for x in dl]
        elif mo == 2: dl = [x + x // 4 for x in dl]
        sat = 0; n = []
        for x, d_ in zip(v, dl):
            r = x + d_
            if r > M16: r = M16; sat = 1
            n.append(r)
        return (W_SAT if sat else W_NONE, 1, pid, n[0], n[1], n[2])

    # ---- match pair stats
    def pair_stats(s, h, a):
        ih = [h * 16 + p for p in s.ctx[h]]; ia = [a * 16 + p for p in s.ctx[a]]
        hA = (s.A[ih[1]] + s.A[ih[2]] + s.A[ih[3]]) // 3; hD = (s.D[ih[0]] + s.D[ih[4]] + s.D[ih[5]]) // 3
        aA = (s.A[ia[1]] + s.A[ia[2]] + s.A[ia[3]]) // 3; aD = (s.D[ia[0]] + s.D[ia[4]] + s.D[ia[5]]) // 3
        interf = max(s.S[ia[4]], s.S[ia[5]]) >> 2
        gh = max(0, (hA >> 12) - (aD >> 14)); ga = max(0, (aA >> 12) - (hD >> 14))
        return (s.S[ih[6]] >> 1, s.S[ia[6]] >> 1, interf, gh, ga)

    @staticmethod
    def outcome(st, seed):
        hs, as_, interf, gh, ga = st
        r1 = LFN[seed]
        if hs + (r1 << 8) - interf >= 65536: return 0
        r2 = LFN[r1]
        if as_ + (r2 << 8) >= 65536: return 1
        return 0 if gh > ga else (1 if gh < ga else 2)

    def match_new(s, h, a, res):
        """new values of the 14 players + sat flag: list of (pid, A, D, S, E)"""
        out = []; sat = 0
        for tt, sgn in ((h, 1 if res == 0 else -1 if res == 1 else 0), (a, -1 if res == 0 else 1 if res == 1 else 0)):
            for p in s.ctx[tt]:
                i = tt * 16 + p; v = [s.A[i], s.D[i], s.S[i], s.E[i]]
                if res == 2: dv = [-1024, -1024, -1024, 0]
                else: dv = [2048 * sgn] * 4
                n = []
                for x, d_ in zip(v, dv):
                    r = x + d_
                    if r > M16: r = M16; sat = 1
                    elif r < 0: r = 0; sat = 1
                    n.append(r)
                out.append((i, *n))
        return out, sat

def doy(m, d): return CUMD[m - 1] + d
DATES = []
for _m in range(12):
    for _d in range(1, MD[_m] + 1): DATES.append((_m + 1, _d))

# ------------------------------------------------------------------ coverage
class Cov:
    def __init__(s):
        s.act = [0] * 4; s.typ = [0] * 4; s.mode = [0] * 3
        s.cross = [0] * 84; s.warn = [0] * 8; s.trans = [0] * 16; s.attr = [[0] * 32 for _ in range(3)]
        s.mres = [0] * 36; s.plr = [0] * 64; s.dq = [0] * 5; s.prev = -1
    @staticmethod
    def mres_idx(h, a, r): return (h * 3 + (a if a < h else a - 1)) * 3 + r
    def deficits(s):
        out = {}
        def chk(n, arr, t):
            bad = [(i, v) for i, v in enumerate(arr) if v < t]
            if bad: out[n] = bad
        chk('act', s.act, 200); chk('typ', s.typ, 200); chk('mode', s.mode, 200); chk('cross', s.cross, 20)
        chk('warn', [s.warn[i] for i in (0, 1, 2, 3, 4, 5, 7)], 20); chk('trans', s.trans, 200)
        for i, n in enumerate(('atk', 'def', 'spd')): chk(n, s.attr[i], 3)
        chk('mres', s.mres, 20); chk('plr', s.plr, 1); chk('dq', s.dq, 20)
        return out
    def missing(s): return sum(len(v) for v in s.deficits().values())

# ------------------------------------------------------------------ planner
P_WD, P_WPOT = 3, 3        # drift penalty, draw potential

class Planner:
    def __init__(s, st, seed, wd=3, wpot=3, gw=(1,), wdr=6):
        s.gw = gw; s.wdr = wdr
        s.st = st; s.cov = Cov(); s.rng = Rng(seed); s.log = []; s.opt_left = 20; s.wd = wd; s.wpot = wpot

    def rnd(s, n): return s.rng.next() % n

    # draw-feasibility potential over pairs involving given teams, using team aggregates
    def aggr(s):
        st = s.st; sA = [0] * 4; sD = [0] * 4
        for t in range(4):
            c = st.ctx[t]; b = t * 16
            sA[t] = st.A[b + c[1]] + st.A[b + c[2]] + st.A[b + c[3]]
            sD[t] = st.D[b + c[0]] + st.D[b + c[4]] + st.D[b + c[5]]
        return sA, sD

    def pot(s, sA, sD, teams):
        tot = 0
        for h in range(4):
            for a in range(4):
                if h == a or (h not in teams and a not in teams): continue
                rem = 20 - s.cov.mres[Cov.mres_idx(h, a, 2)]
                if rem <= 0: continue
                gh = max(0, ((sA[h] // 3) >> 12) - ((sD[a] // 3) >> 14)); ga = max(0, ((sA[a] // 3) >> 12) - ((sD[h] // 3) >> 14))
                df = abs(gh - ga)
                if df < len(s.gw): tot += rem * s.gw[df]
        return tot

    # ---- build
    def pick_build(s):
        c = s.cov; st = s.st; best = None
        sA, sD = s.aggr()
        for t in range(4):
            ids = st.build(t); sc = 0
            if ids is not None:
                sc += 200 * sum(1 for p in ids if c.plr[t * 16 + p] < 1)
                if s.wpot:
                    nA = list(sA); nD = list(sD); b = t * 16
                    nA[t] = st.A[b + ids[1]] + st.A[b + ids[2]] + st.A[b + ids[3]]
                    nD[t] = st.D[b + ids[0]] + st.D[b + ids[4]] + st.D[b + ids[5]]
                    sc += s.wpot * (s.pot(nA, nD, {t}) - s.pot(sA, sD, {t}))
            elif c.warn[W_ROSTER] < 20: sc += 120
            sc += s.rnd(20)
            if best is None or sc > best[0]: best = (sc, t)
        return dict(t=best[1])

    # ---- train
    def pick_train(s):
        c = s.cov; st = s.st
        if s.opt_left > 0 and s.rnd(50) == 0:
            s.opt_left -= 1
            if s.opt_left % 2: return dict(t=s.rnd(4), slot=7, ty=s.rnd(4), mo=s.rnd(3))
            return dict(t=s.rnd(4), slot=s.rnd(7), ty=s.rnd(4), mo=3)
        sA, sD = s.aggr()
        basep = [s.pot(sA, sD, {t}) for t in range(4)] if s.wpot else None
        best = None
        for t in range(4):
            for slot in range(7):
                for ty in range(4):
                    for mo in range(3):
                        if c.cross[(slot * 4 + ty) * 3 + mo] >= 20: continue
                        warn, comp, pid, nA, nD, nS = st.train(t, slot, ty, mo)
                        sc = 0
                        if comp:
                            for i, v in enumerate((nA, nD, nS)):
                                cnt = c.attr[i][v >> 11]
                                if cnt < 3: sc += 200 * (3 - cnt)
                            inc = (nA - st.A[pid]) + (nD - st.D[pid]) + (nS - st.S[pid])
                            sc -= s.wd * 20 * inc // 1000
                        if warn in (W_EXP, W_SAT) and c.warn[warn] < 20: sc += 160
                        if s.wpot and comp:
                            aA = list(sA); aD = list(sD)
                            if slot in (1, 2, 3): aA[t] += nA - st.A[pid]
                            if slot in (0, 4, 5): aD[t] += nD - st.D[pid]
                            sc += s.wpot * (s.pot(aA, aD, {t}) - basep[t])
                        sc += s.rnd(20)
                        if best is None or sc > best[0]: best = (sc, dict(t=t, slot=slot, ty=ty, mo=mo))
        return best[1]

    # ---- match
    def pick_match(s, force_draw=False):
        c = s.cov; st = s.st
        opts = {}
        stats = {}
        for h in range(4):
            for a in range(4):
                if h == a: continue
                sts = st.pair_stats(h, a); stats[(h, a)] = sts
                for di in range(365):
                    s0 = ((di + 1) & 0xFF) ^ h ^ (a << 2)
                    res = st.outcome(sts, 1 if s0 == 0 else s0)
                    opts.setdefault((h, a, res), []).append(di)
        best = None
        sA, sD = s.aggr()
        for key in sorted(opts):
            h, a, res = key
            rem = 20 - c.mres[Cov.mres_idx(h, a, res)]
            sc = 0
            if rem > 0: sc += 80 + (s.wdr if res == 2 else 6) * rem
            if s.wpot:
                nv, _ = st.match_new(h, a, res)
                nA = list(sA); nD = list(sD)
                for tt in (h, a):
                    cc = st.ctx[tt]; vals = {i: (A_, D_) for (i, A_, D_, S_, E_) in nv}
                    b = tt * 16
                    nA[tt] = sum(vals[b + cc[k]][0] for k in (1, 2, 3)); nD[tt] = sum(vals[b + cc[k]][1] for k in (0, 4, 5))
                sc += s.wpot * (s.pot(nA, nD, {h, a}) - s.pot(sA, sD, {h, a}))
            sc += s.rnd(20)
            if best is None or sc > best[0]: best = (sc, h, a, opts[key])
        _, h, a, dl = best
        di = dl[s.rnd(len(dl))]
        m, d = DATES[di]
        return dict(h=h, a=a, m=m, d=d)

    # ---- query
    def pick_query(s):
        c = s.cov; st = s.st
        if c.warn[W_TEAM] < 20 and s.rnd(10) == 0:
            t = s.rnd(4); return dict(h=t, a=t, m=1, d=1)
        best = None
        for h in range(4):
            for a in range(4):
                if h == a: continue
                res, mm, md, sh, sa = st.rec[st.pidx(h, a)]
                for di in range(365):
                    m, dd = DATES[di]
                    delta = ((di + 1) - doy(mm, md)) % 365
                    sc = 0
                    if delta > 90:
                        if c.dq[3] < 20: sc += 100
                    else:
                        cl = 0 if delta == 0 else (2 if delta == 90 else 1)
                        if c.dq[cl] < 20: sc += 100
                        if mm > m and c.dq[4] < 20: sc += 120
                    sc += s.rnd(20)
                    if best is None or sc > best[0]: best = (sc, dict(h=h, a=a, m=m, d=dd))
        return best[1]

    # ---- execute (commit + coverage)
    def step(s, act):
        if act == BUILD: k = s.pick_build()
        elif act == TRAIN: k = s.pick_train()
        elif act == MATCH: k = s.pick_match()
        else: k = s.pick_query()
        return s.exec_cmd(act, k)

    def exec_cmd(s, act, k):
        c = s.cov; st = s.st
        c.act[act] += 1
        if c.prev >= 0: c.trans[c.prev * 4 + act] += 1
        c.prev = act
        if act == BUILD:
            t = k['t']; ids = st.build(t)
            if ids is None: warn, comp = W_ROSTER, 0
            else:
                warn, comp = W_NONE, 1; st.ctx[t] = ids
                for p in ids: c.plr[t * 16 + p] += 1
        elif act == TRAIN:
            slot, ty, mo = k['slot'], k['ty'], k['mo']
            if ty is not None: c.typ[ty] += 1
            if mo < 3: c.mode[mo] += 1
            if slot < 7 and mo < 3: c.cross[(slot * 4 + ty) * 3 + mo] += 1
            warn, comp, pid, nA, nD, nS = st.train(k['t'], slot, ty, mo)
            if comp:
                st.A[pid], st.D[pid], st.S[pid] = nA, nD, nS
                for i, v in enumerate((nA, nD, nS)): c.attr[i][v >> 11] += 1
        elif act == MATCH:
            h, a = k['h'], k['a']
            sts = st.pair_stats(h, a); seed = (doy(k['m'], k['d']) & 0xFF) ^ h ^ (a << 2); seed = seed or 1
            res = st.outcome(sts, seed)
            nv, sat = st.match_new(h, a, res)
            for i, A_, D_, S_, E_ in nv: st.A[i], st.D[i], st.S[i], st.E[i] = A_, D_, S_, E_
            # scores
            hs, as_, interf, gh, ga = sts; r1 = LFN[seed]; ch = hs + (r1 << 8) - interf >= 65536; ca = False
            if not ch: ca = as_ + (LFN[r1] << 8) >= 65536
            sh = gh * 10 + (150 if ch else 0); sa = ga * 10 + (150 if ca else 0)
            st.rec[st.pidx(h, a)] = (res, k['m'], k['d'], sh, sa)
            warn, comp = (W_SAT if sat else W_NONE), 1
            c.mres[Cov.mres_idx(h, a, res)] += 1
        else:
            h, a, m, d = k['h'], k['a'], k['m'], k['d']
            if h == a: warn, comp = W_TEAM, 0
            else:
                res, mm, md, sh, sa = st.rec[st.pidx(h, a)]; delta = (doy(m, d) - doy(mm, md)) % 365
                if delta > 90: warn, comp = W_DATE, 0; c.dq[3] += 1
                else:
                    warn, comp = W_NONE, 1
                    c.dq[0 if delta == 0 else (2 if delta == 90 else 1)] += 1
                    if mm > m: c.dq[4] += 1
        c.warn[warn] += 1
        s.log.append((act, tuple(sorted(k.items())), warn, comp))
        return warn, comp

    # ------------------------------------------------------------ top-up phase
    def deficit_cats(s):
        d = s.cov.deficits(); return {k for k in d if k not in ('act', 'trans')}

    def total_pot_free(s, sA, sD, gw=(4, 2, 1)):
        tot = 0
        for h in range(4):
            for a in range(4):
                if h == a: continue
                rem = 20 - s.cov.mres[Cov.mres_idx(h, a, 2)]
                if rem <= 0: continue
                gh = max(0, ((sA[h] // 3) >> 12) - ((sD[a] // 3) >> 14)); ga = max(0, ((sA[a] // 3) >> 12) - ((sD[h] // 3) >> 14))
                df = abs(gh - ga)
                if df < len(gw): tot += rem * gw[df]
        return tot

    def topup_step(s):
        """one extra command chosen from the remaining deficits; returns True if a command was issued"""
        c = s.cov; st = s.st
        cats = s.deficit_cats()
        if not cats: return False
        mres_def = 'mres' in cats
        # 1) a needed match that is feasible right now
        if mres_def:
            sts = {}; feasible = False
            for h in range(4):
                for a in range(4):
                    if h == a: continue
                    ps = st.pair_stats(h, a)
                    for di in range(365):
                        s0 = ((di + 1) & 0xFF) ^ h ^ (a << 2)
                        r = st.outcome(ps, 1 if s0 == 0 else s0)
                        if c.mres[Cov.mres_idx(h, a, r)] < 20: feasible = True; break
                    if feasible: break
                if feasible: break
            if feasible:
                s.exec_cmd(MATCH, s.pick_match()); return True
            # 2) shape: best single training (free params) or build by draw potential
            sA, sD = s.aggr(); base = s.total_pot_free(sA, sD); best = None
            for t in range(4):
                for slot in range(7):
                    for ty in range(4):
                        for mo in range(3):
                            warn, comp, pid, nA, nD, nS = st.train(t, slot, ty, mo)
                            if not comp: continue
                            aA = list(sA); aD = list(sD)
                            if slot in (1, 2, 3): aA[t] += nA - st.A[pid]
                            if slot in (0, 4, 5): aD[t] += nD - st.D[pid]
                            sc = s.total_pot_free(aA, aD) * 16 + s.rnd(16)
                            if best is None or sc > best[0]: best = (sc, dict(t=t, slot=slot, ty=ty, mo=mo))
            if best and best[0] // 16 > base:
                s.exec_cmd(TRAIN, best[1]); return True
            s.exec_cmd(MATCH, s.pick_match()); return True      # nothing helps: keep playing, state will move
        if cats & {'plr', 'warn'}:
            ids_gain = None
            for t in range(4):
                ids = st.build(t)
                if ids is not None and any(c.plr[t * 16 + p] < 1 for p in ids): ids_gain = t; break
            if ids_gain is not None:
                s.exec_cmd(BUILD, dict(t=ids_gain)); return True
        if cats & {'cross', 'atk', 'def', 'spd', 'warn'}:
            best = None
            for t in range(4):
                for slot in range(7):
                    for ty in range(4):
                        for mo in range(3):
                            warn, comp, pid, nA, nD, nS = st.train(t, slot, ty, mo); sc = 0
                            if c.cross[(slot * 4 + ty) * 3 + mo] < 20: sc += 300
                            if comp:
                                for i, v in enumerate((nA, nD, nS)):
                                    if c.attr[i][v >> 11] < 3: sc += 200
                            if warn in (W_EXP, W_SAT) and c.warn[warn] < 20: sc += 160
                            sc += s.rnd(20)
                            if best is None or sc > best[0]: best = (sc, dict(t=t, slot=slot, ty=ty, mo=mo))
            if best[0] >= 160: s.exec_cmd(TRAIN, best[1]); return True
        if 'dq' in cats or 'warn' in cats:
            s.exec_cmd(QUERY, s.pick_query()); return True
        if 'plr' in cats or 'warn' in cats:
            s.exec_cmd(MATCH, s.pick_match()); return True
        s.exec_cmd(MATCH, s.pick_match()); return True

    def run_topup(s, maxc=3000):
        n = 0
        while n < maxc and s.topup_step(): n += 1
        return n


def action_sequence(reps=200, ntrain=1680, nopt=20):
    seq = []
    for _ in range(reps): seq += DB
    seq.append(DB[0])
    extra = ntrain + nopt - seq.count(1); left = seq.count(1); out = []
    for a in seq:
        out.append(a)
        if a == 1:
            add = -(-extra // left); out += [1] * add; extra -= add; left -= 1
    return out

def initial_state(seed, lo=8192, hi=60000):
    import random, qme_model as Q
    rng = random.Random(seed); d = {}
    for t in range(4):
        for p in range(16):
            d[Q.prof_addr(t, p)] = Q.pack_prof(rng.randrange(lo, hi), rng.randrange(lo, hi), rng.randrange(lo, hi), rng.randrange(0, 65536))
    for t in range(4): d[Q.ctx_addr(t)] = 0
    for t in range(4): d[Q.ctx_addr(t)] = Q.build_team(d, t).info
    for h in range(4):
        for a in range(4):
            if h != a:
                m = rng.randrange(1, 13); dd = rng.randrange(1, Q.MDAYS[m - 1] + 1)
                d[Q.pair_addr(h, a)] = Q.pack_pair(rng.randrange(3), m, dd, rng.randrange(31) * 10, rng.randrange(31) * 10)
    st = St(); st.load(d); return d, st

if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    d, st = initial_state(seed)
    P = Planner(st, seed)
    for a in action_sequence(): P.step(a)
    print("seed", seed, "missing", P.cov.missing(), {k: len(v) for k, v in P.cov.deficits().items()})
