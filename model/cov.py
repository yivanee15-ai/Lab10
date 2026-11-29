"""Functional coverage model of the Lab10 spec (mirrors the covergroups written in CHECKER.sv)."""
import qme_model as Q
from qme_model import *

TGT = dict(act=200, typ=200, mode=200, cross=20, warn=20, trans=200, attr=3, mres=20, plr=1, dq=20)
DQ_ZERO, DQ_MID, DQ_NINETY, DQ_GT90, DQ_CROSSYEAR = range(5)


class Cov:
    def __init__(self):
        self.act = [0] * 4
        self.typ = [0] * 4
        self.mode = [0] * 3
        self.cross = [[[0] * 3 for _ in range(4)] for _ in range(7)]
        self.warn = [0] * 8
        self.trans = [[0] * 4 for _ in range(4)]
        self.attr = [[0] * 32 for _ in range(3)]
        self.mres = [[[0] * 3 for _ in range(4)] for _ in range(4)]
        self.plr = [[0] * 16 for _ in range(4)]
        self.dq = [0] * 5
        self.prev = None

    # ---- samples ---------------------------------------------------------
    def s_action(self, a):
        self.act[a] += 1
        if self.prev is not None: self.trans[self.prev][a] += 1
        self.prev = a

    def s_option(self, slot, ty, mo):
        if ty is not None: self.typ[ty] += 1
        if mo < 3: self.mode[mo] += 1
        if slot < 7 and mo < 3: self.cross[slot][ty][mo] += 1

    def s_out(self, act, r, h=None, a=None, t=None, m=None, d=None):
        """sample at out_valid. r = Result; for matches h,a ; builds t ; queries h,a,m,d"""
        self.warn[r.warn] += 1
        if not r.complete: 
            if act == QUERY and r.warn == DATE_WARN: self.dq[DQ_GT90] += 1
            return
        if act == TRAIN:
            for i in range(3): self.attr[i][((r.info >> (112 - 16 * i)) & 0xFFFF) >> 11] += 1
        elif act == MATCH:
            self.mres[h][a][(r.info >> 126) & 3] += 1
        elif act == BUILD:
            for p in unpack_ctx(r.info): self.plr[t][p] += 1
        elif act == QUERY:
            dl = (r.info >> 103) & 127
            if dl == 0: self.dq[DQ_ZERO] += 1
            elif dl < 90: self.dq[DQ_MID] += 1
            elif dl == 90: self.dq[DQ_NINETY] += 1
            if ((r.info >> 115) & 15) > m: self.dq[DQ_CROSSYEAR] += 1

    # ---- reporting -------------------------------------------------------
    def deficits(self):
        out = {}
        def chk(name, arr, tgt):
            bad = [(i, v) for i, v in enumerate(arr) if v < tgt]
            if bad: out[name] = bad
        chk('act', self.act, TGT['act']); chk('typ', self.typ, TGT['typ']); chk('mode', self.mode, TGT['mode'])
        chk('cross', [self.cross[s][t][m] for s in range(7) for t in range(4) for m in range(3)], TGT['cross'])
        chk('warn', [self.warn[i] for i in (0, 1, 2, 3, 4, 5, 7)], TGT['warn'])
        chk('trans', [self.trans[x][y] for x in range(4) for y in range(4)], TGT['trans'])
        for i, n in enumerate(('atk', 'def', 'spd')): chk(n, self.attr[i], TGT['attr'])
        chk('mres', [self.mres[h][a][r] for h in range(4) for a in range(4) if h != a for r in range(3)], TGT['mres'])
        chk('plr', [self.plr[t][p] for t in range(4) for p in range(16)], TGT['plr'])
        chk('dq', self.dq, TGT['dq'])
        return out

    def total_bins(self):
        return 4 + 4 + 3 + 84 + 7 + 16 + 96 + 36 + 64 + 5

    def missing_bins(self):
        n = 0
        for v in self.deficits().values(): n += len(v)
        return n
