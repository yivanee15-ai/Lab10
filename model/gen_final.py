#!/usr/bin/env python3
"""usage: gen_final.py <version> seed wd wpot [outdir]
version v1: plan as found.   v2: v1 + state-neutral queries replaced by Team_Warn queries (no AXI traffic)."""
import sys, os, json
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import plan3, qme_model as Q, cov as C
from gen_pattern_sv import dram_dat, encode, emit

def _unused(P, d, npre):
    """Queries never change the DRAM: every query that does not add to an under-filled bin becomes a Team_Warn query."""
    dq = [0] * 5; kept = 0; new = []
    for i, (act, kt, warn, comp) in enumerate(P.log):
        k = dict(kt)
        if act == plan3.QUERY and i >= npre and k['h'] != k['a']:
            # original outcome decides which bin it would feed
            if comp:
                # recompute class from the log entry is not stored; use warn/complete and the record at that time via replay below
                pass
        new.append((act, kt, warn, comp))
    return new

def replay_words(d0, log):
    """independent replay of a command log with qme_model; returns (cov, final dram, outcomes)"""
    d = dict(d0); cv = C.Cov(); outs = []
    for act, kt, w, c in log:
        k = dict(kt)
        cv.s_action(act)
        if act == 0: r = Q.execute(d, 0, t=k['t']); cv.s_out(0, r, t=k['t'])
        elif act == 1:
            r = Q.execute(d, 1, t=k['t'], slot=k['slot'], ttype=k['ty'], mode=k['mo']); cv.s_option(k['slot'], k['ty'], k['mo']); cv.s_out(1, r)
        elif act == 2: r = Q.execute(d, 2, h=k['h'], a=k['a'], m=k['m'], d=k['d']); cv.s_out(2, r, h=k['h'], a=k['a'])
        else: r = Q.execute(d, 3, h=k['h'], a=k['a'], m=k['m'], d=k['d']); cv.s_out(3, r, h=k['h'], a=k['a'], m=k['m'])
        outs.append((r.warn, r.complete))
    return cv, d, outs

def v2_log(P, d0, npre):
    """replace spare queries (those that do not raise an unfinished bin) by Team_Warn queries"""
    d = dict(d0); log = []; cv = C.Cov()
    for i, (act, kt, w, c) in enumerate(P.log):
        k = dict(kt)
        if act == plan3.QUERY and i >= npre:
            r = Q.execute(dict(d), 3, h=k['h'], a=k['a'], m=k['m'], d=k['d'])      # queries never write: peek only
            need = False
            if k['h'] == k['a']: need = cv.warn[2] < 20
            elif r.complete:
                dl = (r.info >> 103) & 127; cl = 0 if dl == 0 else (2 if dl == 90 else 1)
                need = cv.dq[cl] < 20 or (((r.info >> 115) & 15) > k['m'] and cv.dq[4] < 20)
            else: need = cv.dq[3] < 20
            if not need: k = dict(h=0, a=0, m=1, d=1)
        # feed the replay model (also keeps coverage counters)
        cv.s_action(act)
        if act == 0: r = Q.execute(d, 0, t=k['t']); cv.s_out(0, r, t=k['t'])
        elif act == 1:
            r = Q.execute(d, 1, t=k['t'], slot=k['slot'], ttype=k['ty'], mode=k['mo']); cv.s_option(k['slot'], k['ty'], k['mo']); cv.s_out(1, r)
        elif act == 2: r = Q.execute(d, 2, h=k['h'], a=k['a'], m=k['m'], d=k['d']); cv.s_out(2, r, h=k['h'], a=k['a'])
        else: r = Q.execute(d, 3, h=k['h'], a=k['a'], m=k['m'], d=k['d']); cv.s_out(3, r, h=k['h'], a=k['a'], m=k['m'])
        log.append((act, tuple(sorted(k.items())), r.warn, r.complete))
    return log

def main():
    ver = sys.argv[1]; seed, wd, wpot = [int(x) for x in sys.argv[2:5]]
    outdir = sys.argv[5] if len(sys.argv) > 5 else os.path.join(ROOT, 'Exercise', '00_TESTBED')
    cost = dict(cm=100, ct=40, cb=60) if ver == 'v3' else {}
    d, P = plan3.run_plan(seed, wd, wpot, **cost)
    log = P.log
    if ver in ('v2', 'v3'): log = v2_log(P, d, P.npre)
    # ---- independent verification with qme_model + cov (a different implementation of the golden model)
    d0 = d
    cv, dfin, outs = replay_words(d0, log)
    miss = cv.deficits()
    print("version", ver, "commands", len(log), "prefix", P.npre, "| independent coverage check: missing bins =", cv.missing_bins(), miss if miss else "")
    assert cv.missing_bins() == 0, "coverage incomplete"
    words = [encode(a, dict(k)) for a, k, w, c in log]
    mdir = os.path.join(ROOT, 'sim_env', 'pat_mut')
    tmpl = os.path.join(HERE, 'PATTERN.tmpl.sv')
    emit(d, words, outdir, tmpl)
    emit(d, words, mdir, tmpl, keep_mut=True)
    from collections import Counter
    print("actions:", dict(Counter(a for a, _, _, _ in log)), "warn:", dict(sorted(Counter(w for _, _, w, _ in log).items())), "alive mutants:", sorted(P.muts))
    json.dump(dict(version=ver, cfg=[seed, wd, wpot], words=words), open(os.path.join(HERE, 'table_%s.json' % ver), 'w'))
if __name__ == '__main__':
    main()
