"""Coverage-directed command planner (prototype of what PATTERN.sv will do in SystemVerilog)."""
import sys, random
sys.path.insert(0, '/home/user/Lab10/model')
from qme_model import *
from cov import *

LFN = [lfsr(x) for x in range(256)]
DATES = []   # index 1..365 -> (month, day)
for _m in range(12):
    for _d in range(1, MDAYS[_m] + 1): DATES.append((_m + 1, _d))
DOYS = list(range(1, 366))

# de Bruijn cycle over {B,T,M,Q}: every ordered pair exactly once cyclically
DB = [0, 0, 1, 0, 2, 0, 3, 1, 1, 2, 1, 3, 2, 2, 3, 3]


def action_sequence(reps=200, ntrain=1680, nopt=20):
    seq = []
    for _ in range(reps): seq += DB
    seq.append(DB[0])
    # pad T runs: insert extra T after existing T's
    tpos = [i for i, a in enumerate(seq) if a == 1]
    extra = ntrain + nopt - len(tpos)
    out = []; k = 0
    cnt = 0
    for i, a in enumerate(seq):
        out.append(a)
        if a == 1 and extra > 0:
            rep = 1 if extra >= len(tpos) - cnt else 0
            # distribute evenly: after every T add floor/ceil
            add = extra // (len(tpos) - cnt) + (1 if extra % (len(tpos) - cnt) else 0)
            out += [1] * add; extra -= add
            cnt += 1
        elif a == 1:
            cnt += 1
    return out


DEFAULT = dict(wpot=0.0, wd=0.0, wdraw=1.0, drain_on=0, drain_len=40, drain_bonus=6.0, attr_w=10.0, sat_w=8.0)


class Planner:
    def __init__(self, dram, seed=1, params=None):
        self.p = dict(DEFAULT); self.p.update(params or {})
        self.nmatch = 0
        self.d = dram
        self.cov = Cov()
        self.rng = random.Random(seed)
        self.log = []          # (act, params)
        self.opt_left = 20

    # -------------------------------------------------------------- helpers
    def starters(self, t): return unpack_ctx(self.d[ctx_addr(t)])

    def pair_stats(self, h, a):
        hid, aid = self.starters(h), self.starters(a)
        hp = [unpack_prof(self.d[prof_addr(h, p)]) for p in hid]
        ap = [unpack_prof(self.d[prof_addr(a, p)]) for p in aid]
        hA = (hp[1][0] + hp[2][0] + hp[3][0]) // 3; hD = (hp[0][1] + hp[4][1] + hp[5][1]) // 3
        aA = (ap[1][0] + ap[2][0] + ap[3][0]) // 3; aD = (ap[0][1] + ap[4][1] + ap[5][1]) // 3
        interf = max(ap[4][2], ap[5][2]) >> 2
        gh = max(0, (hA >> 12) - (aD >> 14)); ga = max(0, (aA >> 12) - (hD >> 14))
        return dict(hs=hp[6][2] >> 1, as_=ap[6][2] >> 1, interf=interf, gh=gh, ga=ga, hp=hp, ap=ap)

    @staticmethod
    def outcome(st, seed):
        r1 = LFN[seed]
        if st['hs'] + (r1 << 8) - st['interf'] >= 65536: return 0, 1, 0
        r2 = LFN[r1]
        if st['as_'] + (r2 << 8) >= 65536: return 1, 0, 1
        return (0 if st['gh'] > st['ga'] else 1 if st['gh'] < st['ga'] else 2), 0, 0

    @staticmethod
    def sat_flag(st, res):
        for P, sgn in ((st['hp'], 1 if res == 0 else -1 if res == 1 else 0), (st['ap'], -1 if res == 0 else 1 if res == 1 else 0)):
            for p in P:
                if res == 2:
                    if any(p[i] < 1024 for i in range(3)): return True
                elif sgn > 0:
                    if any(x > 65535 - 2048 for x in p): return True
                else:
                    if any(x < 2048 for x in p): return True
        return False

    def pot(self, teams):
        """draw-feasibility potential restricted to pairs that involve any team in `teams`"""
        c = self.cov; tot = 0.0
        for h in range(4):
            for a in range(4):
                if h == a or (h not in teams and a not in teams): continue
                rem = 20 - c.mres[h][a][2]
                if rem <= 0: continue
                st = self.pair_stats(h, a)
                if st['gh'] == st['ga']: tot += rem / 20.0
        return tot

    def with_writes(self, writes, fn):
        old = {a: self.d[a] for a, _ in writes}
        for a, v in writes: self.d[a] = v
        try: return fn()
        finally:
            for a, v in old.items(): self.d[a] = v

    # ---------------------------------------------------------------- build
    def pick_build(self):
        best = None
        for t in range(4):
            r = build_team(self.d, t)
            sc = 0.0
            if r.complete:
                sc += 10 * sum(1 for p in unpack_ctx(r.info) if self.cov.plr[t][p] < 1)
            else:
                sc += 6 if self.cov.warn[ROSTER_WARN] < 20 else 0
            if self.p['wpot'] and r.complete:
                sc += self.p['wpot'] * (self.with_writes(r.writes, lambda: self.pot({t})) - self.pot({t}))
            sc += self.rng.random()
            if best is None or sc > best[0]: best = (sc, t)
        return dict(t=best[1])

    # ---------------------------------------------------------------- train
    def pick_train(self):
        c = self.cov
        if self.opt_left > 0 and self.rng.random() < 0.02 + 0.0:
            self.opt_left -= 1
            if self.opt_left % 2: return dict(t=self.rng.randrange(4), slot=7, ttype=self.rng.randrange(4), mode=self.rng.randrange(3))
            return dict(t=self.rng.randrange(4), slot=self.rng.randrange(7), ttype=self.rng.randrange(4), mode=3)
        best = None
        base_pot = [self.pot({t}) for t in range(4)] if self.p['wpot'] else None
        for t in range(4):
            for slot in range(7):
                for ty in range(4):
                    for mo in range(3):
                        if c.cross[slot][ty][mo] >= 20: continue
                        r = train(self.d, t, slot, ty, mo)
                        sc = 0.0
                        if r.complete:
                            for i in range(3):
                                b = ((r.info >> (112 - 16 * i)) & 0xFFFF) >> 11
                                if c.attr[i][b] < 3: sc += self.p['attr_w'] * (3 - c.attr[i][b])
                        if r.warn in (EXP_WARN, SAT_WARN) and c.warn[r.warn] < 20: sc += self.p['sat_w']
                        if self.p['wd'] and r.complete:
                            pid = self.starters(t)[slot]
                            old = unpack_prof(self.d[prof_addr(t, pid)])
                            new = unpack_prof(r.info)
                            sc -= self.p['wd'] * sum(new[i] - old[i] for i in range(3)) / 1000.0
                        if self.p['wpot'] and r.complete and r.writes:
                            sc += self.p['wpot'] * (self.with_writes(r.writes, lambda: self.pot({t})) - base_pot[t])
                        sc += self.rng.random()
                        if best is None or sc > best[0]: best = (sc, dict(t=t, slot=slot, ttype=ty, mode=mo))
        return best[1] if best else dict(t=0, slot=0, ttype=0, mode=0)

    # ---------------------------------------------------------------- match
    def pick_match(self):
        c = self.cov
        opts = {}   # (h,a,res) -> list of (m,d)
        stats = {}
        for h in range(4):
            for a in range(4):
                if h == a: continue
                st = self.pair_stats(h, a); stats[(h, a)] = st
                for di in range(365):
                    m, dd = DATES[di]
                    s0 = (DOYS[di] & 0xFF) ^ h ^ (a << 2)
                    res, _, _ = self.outcome(st, 1 if s0 == 0 else s0)
                    opts.setdefault((h, a, res), []).append((m, dd))
        best = None
        for (h, a, res), dl in opts.items():
            rem = 20 - c.mres[h][a][res]
            sc = 0.0
            if rem > 0: sc += 4 + 0.3 * rem * (self.p['wdraw'] if res == 2 else 1.0)
            if self.p['drain_on'] and rem > 0:
                dt = (self.nmatch // self.p['drain_len']) % 4
                if (h == dt and res == 1) or (a == dt and res == 0): sc += self.p['drain_bonus']
            if self.sat_flag(stats[(h, a)], res) and c.warn[SAT_WARN] < 20: sc += 3
            if self.p['wpot']:
                m, dd = dl[0]
                r = match_calc(self.d, h, a, m, dd)
                before = self.pot({h, a})
                after = self.with_writes(r.writes, lambda: self.pot({h, a}))
                sc += self.p['wpot'] * (after - before)
            sc += self.rng.random()
            if best is None or sc > best[0]: best = (sc, h, a, dl)
        _, h, a, dl = best
        m, dd = dl[self.rng.randrange(len(dl))]
        self.nmatch += 1
        return dict(h=h, a=a, m=m, d=dd)

    # ---------------------------------------------------------------- query
    def pick_query(self):
        c = self.cov
        # team warn needed?
        if c.warn[TEAM_WARN] < 20 and self.rng.random() < 0.1:
            t = self.rng.randrange(4); return dict(h=t, a=t, m=1, d=1)
        best = None
        for h in range(4):
            for a in range(4):
                if h == a: continue
                res, mm, md, sh, sa = unpack_pair(self.d[pair_addr(h, a)])
                for di in range(365):
                    m, dd = DATES[di]
                    delta = (DOYS[di] - doy(mm, md)) % 365
                    sc = 0.0
                    if delta > 90:
                        if c.dq[DQ_GT90] < 20: sc += 5
                    else:
                        cl = DQ_ZERO if delta == 0 else DQ_NINETY if delta == 90 else DQ_MID
                        if c.dq[cl] < 20: sc += 5
                        if mm > m and c.dq[DQ_CROSSYEAR] < 20: sc += 6
                    sc += self.rng.random()
                    if best is None or sc > best[0]: best = (sc, dict(h=h, a=a, m=m, d=dd))
        return best[1]

    # ---------------------------------------------------------------- run
    def step(self, act):
        c = self.cov
        c.s_action(act)
        if act == BUILD:
            k = self.pick_build(); r = execute(self.d, BUILD, **k); c.s_out(act, r, t=k['t'])
        elif act == TRAIN:
            k = self.pick_train(); c.s_option(k['slot'], k['ttype'], k['mode'])
            r = execute(self.d, TRAIN, **k); c.s_out(act, r)
        elif act == MATCH:
            k = self.pick_match(); r = execute(self.d, MATCH, **k); c.s_out(act, r, h=k['h'], a=k['a'])
        else:
            k = self.pick_query(); r = execute(self.d, QUERY, **k); c.s_out(act, r, h=k['h'], a=k['a'], m=k['m'])
        self.log.append((act, k, r.warn, r.complete))
        return r


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    rng = random.Random(seed)
    P = Planner(initial_dram(rng), seed)
    seq = action_sequence()
    print("commands:", len(seq), "T:", seq.count(1))
    for i, a in enumerate(seq):
        P.step(a)
        if i % 500 == 499: print(i + 1, "missing bins", P.cov.missing_bins())
    print("final missing", P.cov.missing_bins())
    for k, v in P.cov.deficits().items(): print(k, v[:12], '...' if len(v) > 12 else '')
