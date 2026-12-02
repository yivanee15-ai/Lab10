"""Coverage-directed + mutation-guided command planner (offline).  The result is a command table for PATTERN.sv."""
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
DATES = []
for _m in range(12):
    for _d in range(1, MD[_m] + 1): DATES.append((_m + 1, _d))

def lfsr(x, tap=3): return ((x << 1) & 0xFF) | (((x >> 7) ^ (x >> 5) ^ (x >> 4) ^ (x >> tap)) & 1)
LFN = [lfsr(i) for i in range(256)]
LFN_T2 = [lfsr(i, 2) for i in range(256)]

MUTANTS = [
 'mb_qd_gt', 'mb_qs_gt', 'mb_qa_gt', 'mb_tie_big', 'mb_k_tie_big', 'mb_conflict_tie', 'mb_s_tie_big', 'mb_chaser_noexcl', 'mb_one_beater', 'mb_two_chasers', 'mb_ks_same',
 'mt_exp_easy_m1', 'mt_exp_norm_m1', 'mt_exp_hard_m1', 'mt_exp_easy_p1', 'mt_exp_norm_p1', 'mt_exp_hard_p1',
 'mt_a_plus1', 'mt_a_ceil', 'mt_b_tie_rev', 'mt_b_delta', 'mt_c_thr', 'mt_c_16384', 'mt_d_shift3', 'mt_d_cap5046', 'mt_d_cap5048',
 'mt_hard_s3', 'mt_easy_s3', 'mt_easy_ceil', 'mt_hard_ceil', 'mt_sat_ge',
 'mm_tap2', 'mm_catchh_gt', 'mm_catcha_gt', 'mm_interf3', 'mm_avg4', 'mm_goal11', 'mm_both_try', 'mm_draw1000', 'mm_draw_exp',
 'mm_sat_noexp', 'mm_loser2047', 'mm_score140', 'mm_tie_home', 'mm_nocatchwin', 'mm_pairswap', 'mm_sat_winner_only', 'mm_def_all',
 'mq_gt91', 'mq_ge90', 'mq_wrap364', 'mq_doy_mon', 'mq_nowrap',
 'mq_doy_leap', 'mq_doy_dec', 'mm_seedswap', 'mm_away_interf', 'mm_sat_eq', 'mm_sat_exp_draw', 'mb_beater_noexcl', 'mb_chasers_first',
 'mt_cap_after_mode', 'mm_goal_owndef',
]

class St:
    def __init__(s, mut=None):
        s.mut = mut
        s.A = [0] * 64; s.D = [0] * 64; s.S = [0] * 64; s.E = [0] * 64
        s.ctx = [[0] * 7 for _ in range(4)]
        s.rec = [(0, 1, 1, 0, 0)] * 12

    @staticmethod
    def pidx(h, a): return h * 3 + (a if a < h else a - 1)
    def pix(s, h, a):
        if s.mut == 'mm_pairswap': return s.pidx(a, h) if h != a else 0
        return s.pidx(h, a)
    def clone_from(s, o):
        s.A = list(o.A); s.D = list(o.D); s.S = list(o.S); s.E = list(o.E); s.ctx = [list(c) for c in o.ctx]; s.rec = list(o.rec)
    def doy(s, m, d):
        v = CUMD[m - 1] + d
        if s.mut == 'mq_doy_mon' and m > 3: v -= 1
        if s.mut == 'mq_doy_leap' and m > 2: v += 1
        if s.mut == 'mq_doy_dec' and m == 12: v -= 1
        return v

    def load(s, dram):
        import qme_model as Q
        for t in range(4):
            for p in range(16):
                a, d, sp, e = Q.unpack_prof(dram[Q.prof_addr(t, p)]); i = t * 16 + p
                s.A[i], s.D[i], s.S[i], s.E[i] = a, d, sp, e
            s.ctx[t] = Q.unpack_ctx(dram[Q.ctx_addr(t)])
        for h in range(4):
            for a in range(4):
                if h != a: s.rec[s.pidx(h, a)] = Q.unpack_pair(dram[Q.pair_addr(h, a)])

    # ------------------------------------------------------------------ build
    def build(s, t):
        m = s.mut; b = t * 16
        thr_d = 4097 if m == 'mb_qd_gt' else 4096
        thr_s = 4097 if m == 'mb_qs_gt' else 4096
        thr_a = 4097 if m == 'mb_qa_gt' else 4096
        QD = [p for p in range(16) if s.D[b + p] >= thr_d]
        QS = [p for p in range(16) if s.S[b + p] >= thr_s]
        QA = [p for p in range(16) if s.A[b + p] >= thr_a]
        best = -1; K = S_ = 0
        for k in QD:
            for sd in QS:
                if k == sd and m != 'mb_ks_same': continue
                tot = s.D[b + k] + s.S[b + sd]
                better = tot > best
                if m == 'mb_k_tie_big' and tot == best: better = True
                if m == 'mb_s_tie_big' and tot == best and k == K and sd > S_: better = True
                if better: best = tot; K = k; S_ = sd
        if best < 0: return None
        if m == 'mb_conflict_tie' and QD and QS:
            ks = max(QD, key=lambda p: (s.D[b + p], -p)); ss = max(QS, key=lambda p: (s.S[b + p], -p))
            if ks == ss:
                k2 = [p for p in QD if p != ks]; s2 = [p for p in QS if p != ss]
                o1 = (ks, max(s2, key=lambda p: (s.S[b + p], -p))) if s2 else None
                o2 = (max(k2, key=lambda p: (s.D[b + p], -p)), ss) if k2 else None
                if o1 and o2:
                    t1 = s.D[b + o1[0]] + s.S[b + o1[1]]; t2 = s.D[b + o2[0]] + s.S[b + o2[1]]
                    if t1 == t2: K, S_ = (o1 if o1[0] > o2[0] else o2)
        ch = {K, S_}
        if m == 'mb_chasers_first':
            CC0 = []
            for _ in range(3):
                bp = -1; bv = -1
                for p in QA:
                    if p in ch: continue
                    if s.A[b + p] > bv: bv = s.A[b + p]; bp = p
                if bp < 0: return None
                CC0.append(bp); ch.add(bp)
            BB0 = []
            for _ in range(2):
                bp = -1; bv = -1
                for p in QD:
                    if p in ch: continue
                    if s.D[b + p] > bv: bv = s.D[b + p]; bp = p
                if bp < 0: return None
                BB0.append(bp); ch.add(bp)
            return [K] + CC0 + BB0 + [S_]
        BB = []
        tie_big = (m == 'mb_tie_big')
        for _ in range(2):
            bp = -1; bv = -1
            for p in QD:
                if p in ch and m != 'mb_beater_noexcl': continue
                if p in BB: continue
                if s.D[b + p] > bv or (tie_big and s.D[b + p] == bv): bv = s.D[b + p]; bp = p
            if bp < 0:
                if m == 'mb_one_beater': bp = 0
                else: return None
            BB.append(bp); ch.add(bp)
        CC = []
        need_c = 2 if m == 'mb_two_chasers' else 3
        for i in range(3):
            bp = -1; bv = -1
            for p in QA:
                if p in ch and m != 'mb_chaser_noexcl': continue
                if p in CC: continue
                if s.A[b + p] > bv or (tie_big and s.A[b + p] == bv): bv = s.A[b + p]; bp = p
            if bp < 0:
                if i >= need_c - 0 and m == 'mb_two_chasers' and i == 2: bp = 0
                else: return None
            CC.append(bp)
            if m != 'mb_chaser_noexcl': ch.add(bp)
        return [K] + CC + BB + [S_]

    # ------------------------------------------------------------------ training: (warn, comp, pid, nA, nD, nS)
    def train(s, t, slot, ty, mo):
        m = s.mut
        if slot == 7 or mo == 3: return (W_OPT, 0, 0, 0, 0, 0)
        pid = t * 16 + s.ctx[t][slot]
        A, D, Sp, E = s.A[pid], s.D[pid], s.S[pid], s.E[pid]
        need = EXPN[mo]
        if m == 'mt_exp_easy_m1' and mo == 0: need = 2047
        if m == 'mt_exp_norm_m1' and mo == 1: need = 8191
        if m == 'mt_exp_hard_m1' and mo == 2: need = 16383
        if m == 'mt_exp_easy_p1' and mo == 0: need = 2049
        if m == 'mt_exp_norm_p1' and mo == 1: need = 8193
        if m == 'mt_exp_hard_p1' and mo == 2: need = 16385
        if E < need: return (W_EXP, 0, pid, 0, 0, 0)
        v = [A, D, Sp]
        if ty == 0:
            sm = A + D + Sp
            dl = [(sm + 7) // 8 if m == 'mt_a_ceil' else sm // 8 + (1 if m == 'mt_a_plus1' else 0)] * 3
        elif ty == 1:
            key = (lambda i: (v[i], -i)) if m == 'mt_b_tie_rev' else (lambda i: (v[i], i))
            o = sorted(range(3), key=key); dl = [0, 0, 0]
            dl[o[0]] = (v[o[2]] - v[o[0]]) if m == 'mt_b_delta' else (v[o[1]] - v[o[0]]); dl[o[1]] = v[o[2]] - v[o[1]]
        elif ty == 2:
            thr = 16382 if m == 'mt_c_thr' else 16383
            top = 16384 if m == 'mt_c_16384' else 16383
            dl = [top - x if x < thr else 0 for x in v]
        else:
            sh = 3 if m == 'mt_d_shift3' else 4
            cap = 5046 if m == 'mt_d_cap5046' else (5048 if m == 'mt_d_cap5048' else 5047)
            dl = [min(3000 + ((65535 - x) >> sh), cap) if m != 'mt_cap_after_mode' else 3000 + ((65535 - x) >> sh) for x in v]
        if mo == 0:
            if m == 'mt_easy_s3': dl = [x - x // 8 for x in dl]
            elif m == 'mt_easy_ceil': dl = [x - (x + 3) // 4 for x in dl]
            else: dl = [x - x // 4 for x in dl]
        elif mo == 2:
            if m == 'mt_hard_s3': dl = [x + x // 8 for x in dl]
            elif m == 'mt_hard_ceil': dl = [x + (x + 3) // 4 for x in dl]
            else: dl = [x + x // 4 for x in dl]
        if m == 'mt_cap_after_mode' and ty == 3: dl = [min(x, 5047) for x in dl]
        sat = 0; n = []
        for x, d_ in zip(v, dl):
            r = x + d_
            if r > M16 or (m == 'mt_sat_ge' and r == M16): sat = 1
            if r > M16: r = M16
            n.append(r)
        return (W_SAT if sat else W_NONE, 1, pid, n[0], n[1], n[2])

    # ------------------------------------------------------------------ match
    def pair_stats(s, h, a):
        m = s.mut
        ih = [h * 16 + p for p in s.ctx[h]]; ia = [a * 16 + p for p in s.ctx[a]]
        div = 4 if m == 'mm_avg4' else 3
        hA = (s.A[ih[1]] + s.A[ih[2]] + s.A[ih[3]]) // div; hD = (s.D[ih[0]] + s.D[ih[4]] + s.D[ih[5]]) // 3
        aA = (s.A[ia[1]] + s.A[ia[2]] + s.A[ia[3]]) // div; aD = (s.D[ia[0]] + s.D[ia[4]] + s.D[ia[5]]) // 3
        if m == 'mm_def_all':
            hD = sum(s.D[i] for i in ih) // 7; aD = sum(s.D[i] for i in ia) // 7
        interf = max(s.S[ia[4]], s.S[ia[5]]) >> (3 if m == 'mm_interf3' else 2)
        ash = 11 if m == 'mm_goal11' else 12
        gh = max(0, (hA >> ash) - (aD >> 14)); ga = max(0, (aA >> ash) - ((aD if m == 'mm_goal_owndef' else hD) >> 14))
        return (s.S[ih[6]] >> 1, s.S[ia[6]] >> 1, interf, gh, ga, max(s.S[ih[4]], s.S[ih[5]]) >> 2)

    def match_core(s, st, seed):
        """returns res, catchH, catchA"""
        m = s.mut
        hs, as_, interf, gh, ga, ihome = st
        lf = LFN_T2 if m == 'mm_tap2' else LFN
        r1 = lf[seed]
        tH = hs + (r1 << 8) - interf
        ch = tH > 65536 if m == 'mm_catchh_gt' else tH >= 65536
        ca = False
        if not ch or m == 'mm_both_try':
            r2 = lf[r1]
            tA = as_ + (r2 << 8) - (ihome if m == 'mm_away_interf' else 0)
            ca = tA > 65536 if m == 'mm_catcha_gt' else tA >= 65536
        if m == 'mm_nocatchwin': res = 0 if gh > ga else (1 if gh < ga else 2)
        elif ch: res = 0
        elif ca: res = 1
        elif m == 'mm_tie_home': res = 0 if gh >= ga else 1
        else: res = 0 if gh > ga else (1 if gh < ga else 2)
        return res, ch, ca

    def seed_of(s, h, a, mo, d):
        sd = (s.doy(mo, d) & 0xFF) ^ ((a ^ (h << 2)) if s.mut == 'mm_seedswap' else (h ^ (a << 2)))
        return sd if (sd or s.mut == 'mm_seed0') else 1

    def match_new(s, h, a, res):
        m = s.mut
        out = []; sat = 0
        for tt, sgn in ((h, 1 if res == 0 else -1 if res == 1 else 0), (a, -1 if res == 0 else 1 if res == 1 else 0)):
            for p in s.ctx[tt]:
                i = tt * 16 + p; v = [s.A[i], s.D[i], s.S[i], s.E[i]]
                if res == 2:
                    dd = 1000 if m == 'mm_draw1000' else 1024
                    dv = [-dd, -dd, -dd, -1024 if m == 'mm_draw_exp' else 0]
                else:
                    mag = 2048
                    dv = [mag * sgn] * 4
                    if m == 'mm_loser2047' and sgn < 0: dv = [-2047] * 4
                n = []
                for idx, (x, d_) in enumerate(zip(v, dv)):
                    r = x + d_
                    flag = 0
                    if r > M16: r = M16; flag = 1
                    elif r < 0: r = 0; flag = 1
                    elif m == 'mm_sat_eq' and r in (0, M16): flag = 1
                    elif m == 'mm_sat_exp_draw' and res == 2 and idx == 3 and r in (0, M16): flag = 1
                    if m == 'mm_sat_noexp' and idx == 3: flag = 0
                    if m == 'mm_sat_winner_only' and sgn < 0: flag = 0
                    sat |= flag
                    n.append(r)
                out.append((i, *n))
        return out, sat

    def match_eval(s, h, a, mo, d):
        """full evaluation without commit: (warn, comp, info, new_values, rec_tuple)"""
        if h == a: return (W_TEAM, 0, 0, None, None)
        sts = s.pair_stats(h, a); seed = s.seed_of(h, a, mo, d)
        res, ch, ca = s.match_core(sts, seed)
        nv, sat = s.match_new(h, a, res)
        gh, ga = sts[3], sts[4]
        sh = gh * 10 + (150 if ch else 0); sa = ga * 10 + ((140 if s.mut == 'mm_score140' else 150) if ca else 0)
        if s.mut == 'mm_score140' and ch: sh = gh * 10 + 150
        info = (res << 126) | (mo << 122) | (d << 117) | (sh << 108) | (sa << 99)
        return (W_SAT if sat else W_NONE, 1, info, nv, (res, mo, d, sh, sa))

    def query_eval(s, h, a, mo, d):
        if h == a: return (W_TEAM, 0, 0)
        res, mm, md, sh, sa = s.rec[s.pix(h, a)]
        delta = s.doy(mo, d) - s.doy(mm, md)
        if s.mut == 'mq_nowrap':
            if delta < 0: return (W_DATE, 0, 0)
        else:
            delta %= 365 if s.mut != 'mq_wrap364' else 364
            if s.mut == 'mq_wrap364' and (s.doy(mo, d) - s.doy(mm, md)) < 0: delta = (s.doy(mo, d) - s.doy(mm, md)) + 364
        lim = 91 if s.mut == 'mq_gt91' else 90
        if (delta >= 90 if s.mut == 'mq_ge90' else delta > lim): return (W_DATE, 0, 0)
        info = (mo << 124) | (d << 119) | (mm << 115) | (md << 110) | (delta << 103) | (res << 101) | (sh << 92) | (sa << 83)
        return (W_NONE, 1, info)

    # ------------------------------------------------------------------ generic execute (peek or commit)
    def run(s, act, k, commit=True):
        """returns (warn, comp, info)"""
        if act == BUILD:
            ids = s.build(k['t'])
            if ids is None: return (W_ROSTER, 0, 0)
            ctxv = 0
            for i, p in enumerate(ids): ctxv |= p << (124 - 4 * i)
            if commit: s.ctx[k['t']] = ids
            return (W_NONE, 1, ctxv)
        if act == TRAIN:
            warn, comp, pid, nA, nD, nS = s.train(k['t'], k['slot'], k['ty'], k['mo'])
            if not comp: return (warn, 0, 0)
            info = (nA << 112) | (nD << 96) | (nS << 80) | (s.E[pid] << 64)
            if commit: s.A[pid], s.D[pid], s.S[pid] = nA, nD, nS
            return (warn, 1, info)
        if act == MATCH:
            warn, comp, info, nv, rec = s.match_eval(k['h'], k['a'], k['m'], k['d'])
            if comp and commit:
                for i, A_, D_, S_, E_ in nv: s.A[i], s.D[i], s.S[i], s.E[i] = A_, D_, S_, E_
                s.rec[s.pix(k['h'], k['a'])] = rec
            return (warn, comp, info)
        return s.query_eval(k['h'], k['a'], k['m'], k['d']) if True else None

    def image(s):
        return (tuple(s.A), tuple(s.D), tuple(s.S), tuple(s.E), tuple(map(tuple, s.ctx)), tuple(s.rec))

# ====================================================================== coverage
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

# ====================================================================== planner
class Planner:
    def __init__(s, st, seed, wd=3, wpot=3, kill_w=400, use_mut=True, muts=None, cm=0, ct=0, cb=0):
        s.cm = cm; s.ct = ct; s.cb = cb
        from random import Random
        s.st = st; s.cov = Cov(); s.rng_state = (seed * 2654435761 + 12345) & 0xFFFFFFFF or 1
        s.log = []; s.opt_left = 20; s.free_train = False; s.wd = wd; s.wpot = wpot; s.kill_w = kill_w
        s.muts = {}; s.killed = {}
        if use_mut:
            for name in (muts or MUTANTS):
                ms = St(name); ms.clone_from(st); s.muts[name] = ms

    def rnd(s, n):
        x = s.rng_state; x ^= (x << 13) & 0xFFFFFFFF; x ^= x >> 17; x ^= (x << 5) & 0xFFFFFFFF
        s.rng_state = x; return x % n

    # --- how many alive mutants would a candidate command distinguish from the golden model?
    def kills(s, act, k):
        if not s.muts or s.kill_w == 0: return 0
        g = s.st.run(act, k, commit=False); n = 0
        for name, ms in s.muts.items():
            if ms.run(act, k, commit=False) != g: n += 1
        return n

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
                if gh == ga: tot += rem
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
            else: sc += s.cb
            sc += s.kill_w * s.kills(BUILD, dict(t=t)) + s.rnd(20)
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
        cands = []
        for t in range(4):
            for slot in range(7):
                for ty in range(4):
                    for mo in range(3):
                        if c.cross[(slot * 4 + ty) * 3 + mo] >= 20 and not s.free_train: continue
                        warn, comp, pid, nA, nD, nS = st.train(t, slot, ty, mo)
                        sc = 0
                        if comp:
                            for i, v in enumerate((nA, nD, nS)):
                                cnt = c.attr[i][v >> 11]
                                if cnt < 3: sc += 200 * (3 - cnt)
                            inc = (nA - st.A[pid]) + (nD - st.D[pid]) + (nS - st.S[pid])
                            sc -= s.wd * 20 * inc // 1000
                        if warn in (W_EXP, W_SAT) and c.warn[warn] < 20: sc += 160
                        if warn == W_EXP: sc += s.ct
                        if s.wpot and comp:
                            aA = list(sA); aD = list(sD)
                            if slot in (1, 2, 3): aA[t] += nA - st.A[pid]
                            if slot in (0, 4, 5): aD[t] += nD - st.D[pid]
                            sc += s.wpot * (s.pot(aA, aD, {t}) - basep[t])
                        sc += s.rnd(20)
                        cands.append((sc, dict(t=t, slot=slot, ty=ty, mo=mo)))
        if not cands and not s.free_train:
            s.free_train = True
            try: return s.pick_train()
            finally: s.free_train = False
        cands.sort(key=lambda x: -x[0])
        best = None
        pool = cands if (len(s.muts) > 0 and s.kill_w) else cands[:1]
        for sc, k in pool:
            sc2 = sc + s.kill_w * s.kills(TRAIN, k)
            if best is None or sc2 > best[0]: best = (sc2, k)
        return best[1]

    # ---- match
    def pick_match(s):
        c = s.cov; st = s.st
        opts = {}
        for h in range(4):
            for a in range(4):
                if h == a: continue
                sts = st.pair_stats(h, a)
                for di in range(365):
                    s0 = ((di + 1) & 0xFF) ^ h ^ (a << 2)
                    res, _, _ = st.match_core(sts, 1 if s0 == 0 else s0)
                    opts.setdefault((h, a, res), []).append(di)
        sA, sD = s.aggr()
        scored = []
        for key in sorted(opts):
            h, a, res = key
            rem = 20 - c.mres[Cov.mres_idx(h, a, res)]
            sc = 0
            if rem > 0: sc += 80 + 6 * rem
            if s.wpot:
                nv, _ = st.match_new(h, a, res)
                nA = list(sA); nD = list(sD)
                vals = {i: (A_, D_) for (i, A_, D_, S_, E_) in nv}
                for tt in (h, a):
                    cc = st.ctx[tt]; b = tt * 16
                    nA[tt] = sum(vals[b + cc[k]][0] for k in (1, 2, 3)); nD[tt] = sum(vals[b + cc[k]][1] for k in (0, 4, 5))
                sc += s.wpot * (s.pot(nA, nD, {h, a}) - s.pot(sA, sD, {h, a}))
            sc += s.rnd(20)
            scored.append((sc, h, a, opts[key]))
        scored.sort(key=lambda x: -x[0])
        s.nmatch = getattr(s, 'nmatch', 0) + 1
        top = 14 if (s.nmatch % 6 == 0) else 4
        best = None
        extra = []
        if s.muts and 'mm_seed0' in s.muts:                       # dates where the LFSR seed would be 0
            for h in range(4):
                for a in range(4):
                    if h == a: continue
                    zd = [di for di in range(365) if (((di + 1) & 0xFF) ^ h ^ (a << 2)) == 0]
                    if zd: extra.append((0, h, a, zd))
        for sc, h, a, dl in scored[:top] + extra:
            # pick the date that distinguishes most mutants (random among equals)
            bk = -1; bd = []
            for di in dl:
                mo, dd = DATES[di]
                kk = s.kills(MATCH, dict(h=h, a=a, m=mo, d=dd)) if s.muts else 0
                if kk > bk: bk = kk; bd = [di]
                elif kk == bk: bd.append(di)
            sc2 = sc + s.kill_w * bk
            if best is None or sc2 > best[0]: best = (sc2, h, a, bd)
        _, h, a, bd = best
        if s.cm and best[0] < s.cm and not any(c.mres[Cov.mres_idx(hh, aa, r)] < 20 for (hh, aa, r) in opts):
            t = s.rnd(4); return dict(h=t, a=t, m=1, d=1)
        mo, dd = DATES[bd[s.rnd(len(bd))]]
        return dict(h=h, a=a, m=mo, d=dd)

    # ---- query
    def pick_query(s):
        c = s.cov; st = s.st
        if c.warn[W_TEAM] < 20 and s.rnd(10) == 0:
            t = s.rnd(4); return dict(h=t, a=t, m=1, d=1)
        cands = []
        for h in range(4):
            for a in range(4):
                if h == a: continue
                res, mm, md, sh, sa = st.rec[st.pidx(h, a)]
                for di in range(365):
                    mo, dd = DATES[di]
                    delta = ((di + 1) - (CUMD[mm - 1] + md)) % 365
                    sc = 0
                    if delta > 90:
                        if c.dq[3] < 20: sc += 100
                    else:
                        cl = 0 if delta == 0 else (2 if delta == 90 else 1)
                        if c.dq[cl] < 20: sc += 100
                        if mm > mo and c.dq[4] < 20: sc += 120
                    sc += s.rnd(20)
                    cands.append((sc, dict(h=h, a=a, m=mo, d=dd)))
        cands.sort(key=lambda x: -x[0])
        best = None
        for sc, k in cands[:30]:
            sc2 = sc + s.kill_w * s.kills(QUERY, k)
            if best is None or sc2 > best[0]: best = (sc2, k)
        return best[1]

    # ---- prefix phase: pick the single command (any action) that distinguishes the most alive mutants
    def pick_free(s):
        """order matters: boundary tests that depend on the initial Exp/attribute values (Training, Build) are done before
        Matches (which move every starter by +-2048) and Queries."""
        st = s.st
        def best_of(cands):
            best = None
            for act, k in cands:
                n = s.kills(act, k)
                if n > 0 and (best is None or n > best[0]): best = (n, act, k)
            return best
        groups = [
            lambda: [(TRAIN, dict(t=t, slot=slot, ty=ty, mo=mo)) for t in range(4) for slot in range(7) for ty in range(4) for mo in range(3)],
            lambda: [(BUILD, dict(t=t)) for t in range(4)],
            lambda: [(QUERY, dict(h=h, a=a, m=DATES[di][0], d=DATES[di][1])) for h in range(4) for a in range(4) if h != a for di in range(0, 365, 2)],
            lambda: [(MATCH, dict(h=h, a=a, m=DATES[di][0], d=DATES[di][1])) for h in range(4) for a in range(4) if h != a for di in range(0, 365, 2)],
        ]
        for g in groups:
            b = best_of(g())
            if b is not None: return b
        return None

    def run_prefix(s, nmax):
        n = 0
        while n < nmax and s.muts:
            b = s.pick_free()
            if b is None: break
            s.exec_cmd(b[1], b[2]); n += 1
        return n

    # ---- top-up phase: after the planned sequence, close whatever bins are still open
    def pick_plr(s):
        c = s.cov; st = s.st
        miss = {t: [p for p in range(16) if c.plr[t * 16 + p] < 1] for t in range(4)}
        order = sorted((t for t in range(4) if miss[t]), key=lambda t: -len(miss[t]))
        for t in order:                                   # a build that already adds a new starter
            ids = st.build(t)
            if ids is not None and any(c.plr[t * 16 + p] < 1 for p in ids): return BUILD, dict(t=t)
        t = order[0]
        ids = st.build(t)
        if ids is None:                                   # roster impossible: raise a starter (type D, Normal) so that pools refill
            for mo in (0, 1, 2):
                for ty in (3, 2):
                    for slot in range(7):
                        if st.train(t, slot, ty, mo)[1]: return TRAIN, dict(t=t, slot=slot, ty=ty, mo=mo)
        # make team t lose a match: all starters of t drop by 2048 and benched players move up in the next build
        cands = []
        for h in range(4):
            for a in range(4):
                if h == a or t not in (h, a): continue
                sts = st.pair_stats(h, a)
                for di in range(365):
                    s0 = ((di + 1) & 0xFF) ^ h ^ (a << 2)
                    res, _, _ = st.match_core(sts, 1 if s0 == 0 else s0)
                    if (h == t and res == 1) or (a == t and res == 0): cands.append((h, a, di))
        if cands:
            h, a, di = cands[s.rnd(len(cands))]; mo, dd = DATES[di]
            return MATCH, dict(h=h, a=a, m=mo, d=dd)
        return MATCH, s.pick_match()

    def run_topup(s, maxn=900):
        n = 0; s.kill_w = 0; s.cm = 0
        while n < maxn:
            d = s.cov.deficits(); d.pop('act', None); d.pop('trans', None)
            if not d: break
            feasible = False
            if 'mres' in d:
                need = {i for i, _ in d['mres']}
                for h in range(4):
                    for a in range(4):
                        if h == a or feasible: continue
                        sts = s.st.pair_stats(h, a)
                        for di in range(365):
                            s0 = ((di + 1) & 0xFF) ^ h ^ (a << 2)
                            r, _, _ = s.st.match_core(sts, 1 if s0 == 0 else s0)
                            if Cov.mres_idx(h, a, r) in need: feasible = True; break
            if 'mres' in d and feasible: act, k = MATCH, s.pick_match()
            elif 'plr' in d: act, k = s.pick_plr()
            elif 'mres' in d: act, k = TRAIN, s.pick_train()          # no needed result reachable: move the league state
            elif 'dq' in d: act, k = QUERY, s.pick_query()
            elif d.keys() <= {'warn'} and any(i == 3 for i, _ in d['warn']) is False and False: act, k = BUILD, s.pick_build()
            else: act, k = TRAIN, s.pick_train()
            s.exec_cmd(act, k); n += 1
        return n

    # ---- execute
    def step(s, act):
        k = (s.pick_build, s.pick_train, s.pick_match, s.pick_query)[act]()
        return s.exec_cmd(act, k)

    def exec_cmd(s, act, k):
        c = s.cov; st = s.st
        c.act[act] += 1
        if c.prev >= 0: c.trans[c.prev * 4 + act] += 1
        c.prev = act
        if act == TRAIN:
            slot, ty, mo = k['slot'], k['ty'], k['mo']
            c.typ[ty] += 1
            if mo < 3: c.mode[mo] += 1
            if slot < 7 and mo < 3: c.cross[(slot * 4 + ty) * 3 + mo] += 1
        # mutants first (they execute on their own state)
        g = st.run(act, k, commit=False)
        for name in list(s.muts):
            if s.muts[name].run(act, k, commit=True) != g:
                s.killed[name] = len(s.log); del s.muts[name]
        warn, comp, info = st.run(act, k, commit=True)
        if comp:
            if act == BUILD:
                for p in st.ctx[k['t']]: c.plr[k['t'] * 16 + p] += 1
            elif act == TRAIN:
                for i in range(3): c.attr[i][((info >> (112 - 16 * i)) & 0xFFFF) >> 11] += 1
            elif act == MATCH: c.mres[Cov.mres_idx(k['h'], k['a'], (info >> 126) & 3)] += 1
            else:
                dl = (info >> 103) & 127; mm = (info >> 115) & 15
                c.dq[0 if dl == 0 else (2 if dl == 90 else 1)] += 1
                if mm > k['m']: c.dq[4] += 1
        elif act == QUERY and warn == W_DATE: c.dq[3] += 1
        c.warn[warn] += 1
        s.log.append((act, tuple(sorted(k.items())), warn, comp))
        return warn, comp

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

BOUNDARY = [16382, 16383, 16384, 65535, 65534, 63487, 63488, 2047, 2048, 1023, 1024, 4095, 4096]
EXPB = [2047, 2048, 8191, 8192, 16383, 16384, 2047, 8191, 16383]
def initial_state(seed, lo=8192, hi=60000, inject=8, engineer=False, lattice=False, tie_ks=True):
    import random, qme_model as Q
    rng = random.Random(seed); d = {}
    P = {}                                              # (t,p) -> [A,D,S,E]
    for t in range(4):
        for p in range(16):
            P[(t, p)] = [rng.randrange(lo, hi), rng.randrange(lo, hi), (rng.randrange(lo, hi) // 1024) * 1024, rng.randrange(0, 65536)]
            if lattice: P[(t, p)] = [(v // 1024) * 1024 for v in P[(t, p)]]
    def low(): return rng.randrange(500, 4095)
    def lows(): return rng.choice([1024, 2048, 3072])
    if engineer:
        # team 0 : only three players can be keeper/beater, one of them has Defense exactly 4096
        ids = rng.sample(range(16), 3); dv = [4096, rng.randrange(4500, 5500), rng.randrange(20000, 40000)]; rng.shuffle(dv)
        for p in range(16):
            if p in ids: P[(0, p)][1] = dv[ids.index(p)]; P[(0, p)][2] = lows()
            else: P[(0, p)][1] = low()
        # team 1 : only two players can be seeker; the better one (S=4097) is also the top-Defense player, the other has S exactly 4096.
        # Golden picks (K*, S2 with S=4096); a ">4096" pool test leaves only the conflicting option.
        ps = rng.sample(range(16), 2)
        for p in (range(16) if engineer != 2 else ()):
            if p == ps[0]: P[(1, p)][2] = 4097; P[(1, p)][1] = 62000
            elif p == ps[1]: P[(1, p)][2] = 4096; P[(1, p)][1] = low()
            else: P[(1, p)][2] = lows(); P[(1, p)][1] = min(P[(1, p)][1], 50000)
    if tie_ks:
        for p in range(16):
            P[(3, p)][1] = min(P[(3, p)][1], 48000 + rng.randrange(0, 1000)); P[(3, p)][2] = min(P[(3, p)][2], 48000 + (rng.randrange(0, 1000) // 1024) * 1024)
        P[(3, 0)][1] = 60000; P[(3, 0)][2] = 60000          # K* == S*
        P[(3, 1)][1] = 50000; P[(3, 2)][2] = 50000          # K2 / S2 : both options total 110000
    for (t, p), v in P.items(): d[Q.prof_addr(t, p)] = Q.pack_prof(*v)
    for t in range(4): d[Q.ctx_addr(t)] = 0
    for t in range(4):
        r = Q.build_team(d, t)
        if not r.complete: return None, None
        d[Q.ctx_addr(t)] = r.info
    # deterministic boundary values planted in the starters (they sit in the initial Team Contexts)
    def setv(t, slot, idx, val):
        p = Q.unpack_ctx(d[Q.ctx_addr(t)])[slot]; v = list(Q.unpack_prof(d[Q.prof_addr(t, p)])); v[idx] = val
        d[Q.prof_addr(t, p)] = Q.pack_prof(*v)
    def setall(t, slot, vals):
        p = Q.unpack_ctx(d[Q.ctx_addr(t)])[slot]; v = list(Q.unpack_prof(d[Q.prof_addr(t, p)])); v[:len(vals)] = vals
        d[Q.prof_addr(t, p)] = Q.pack_prof(*v)
    if inject:
        # Exp exactly at / one below the three Exp_needed values (every mode, both sides of the threshold)
        for t, (e1, e2, e3) in enumerate(((2047, 2048, 8191), (8192, 16383, 16384), (2047, 8191, 16383), (2048, 8192, 16384))):
            setv(t, 0, 3, e1); setv(t, 1, 3, e2); setv(t, 2, 3, e3)
        # ties inside Training type B: A=D, D=S, A=S, A=D=S
        for slot, tie in ((3, 'AD'), (4, 'DS'), (5, 'AS'), (6, 'ADS')):
            p = Q.unpack_ctx(d[Q.ctx_addr(3)])[slot]; a, dd, sp, e = Q.unpack_prof(d[Q.prof_addr(3, p)])
            x = rng.randrange(lo, hi) & ~1023
            if tie == 'AD': a = dd = x
            elif tie == 'DS': dd = sp = x
            elif tie == 'AS': a = sp = x
            else: a = dd = sp = x
            d[Q.prof_addr(3, p)] = Q.pack_prof(a, dd, sp, max(e, 16384))
        # Training type C: attribute exactly 16382 / 16383 / 16384 / 16381
        for slot, (idx, val) in zip((0, 1, 2), ((0, 16382), (1, 16381), (2, 16382))):
            p = Q.unpack_ctx(d[Q.ctx_addr(2)])[slot]; v = list(Q.unpack_prof(d[Q.prof_addr(2, p)])); v[idx] = val; v[3] = max(v[3], 16384)
            d[Q.prof_addr(2, p)] = Q.pack_prof(*v)
    for h in range(4):
        for a in range(4):
            if h != a:
                m = rng.randrange(1, 13); dd = rng.randrange(1, Q.MDAYS[m - 1] + 1)
                d[Q.pair_addr(h, a)] = Q.pack_pair(rng.randrange(3), m, dd, rng.randrange(31) * 10, rng.randrange(31) * 10)
    st = St(); st.load(d); return d, st

def run_plan(seed, wd=3, wpot=3, lo=8192, hi=60000, inject=8, kill_w=400, use_mut=True, prefix=60, lattice=False, engineer=False, cm=0, ct=0, cb=0, topup=False):
    d, st = initial_state(seed, lo, hi, inject, engineer, lattice)
    if st is None: return None
    P = Planner(st, seed, wd, wpot, kill_w, use_mut, None, cm, ct, cb)
    npre = P.run_prefix(prefix) if (use_mut and prefix) else 0
    P.kill_w = 0                      # main phase: pure coverage
    P.cov.prev = -1                    # the prefix is not part of the transition tour
    for a in action_sequence(): P.step(a)
    P.npre = npre
    P.ntop = P.run_topup() if topup else 0
    return d, P

if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 101
    import time; t0 = time.time()
    r = run_plan(seed)
    d, P = r
    print("seed", seed, "missing", P.cov.missing(), {k: len(v) for k, v in P.cov.deficits().items()}, "| alive mutants:", sorted(P.muts), "| %.0fs" % (time.time() - t0))
