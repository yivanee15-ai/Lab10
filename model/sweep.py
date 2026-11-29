import sys, json; sys.path.insert(0,'/home/user/Lab10/model')
from plan import *
import qme_model, multiprocessing as mp

def run(args):
    seed, params, lo, hi = args
    rng = random.Random(seed)
    d = {}
    for t in range(4):
        for p in range(16):
            d[prof_addr(t,p)] = pack_prof(rng.randrange(lo,hi), rng.randrange(lo,hi), rng.randrange(lo,hi), rng.randrange(0,65536))
    for t in range(4): d[ctx_addr(t)] = 0
    for t in range(4):
        r = build_team(d, t)
        if not r.complete: return (seed, 999, {})
        d[ctx_addr(t)] = r.info
    for h in range(4):
        for a in range(4):
            if h != a:
                m = rng.randrange(1,13); dd = rng.randrange(1, MDAYS[m-1]+1)
                d[pair_addr(h,a)] = pack_pair(rng.randrange(3), m, dd, rng.randrange(31)*10, rng.randrange(31)*10)
    P = Planner(d, seed, params)
    for a in action_sequence(): P.step(a)
    df = P.cov.deficits()
    return (seed, P.cov.missing_bins(), {k: len(v) for k, v in df.items()})

if __name__ == '__main__':
    params = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    lo, hi = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (8192, 60000)
    seeds = range(int(sys.argv[4]) if len(sys.argv) > 4 else 1, (int(sys.argv[5]) if len(sys.argv) > 5 else 5) + 1)
    with mp.Pool(4) as pool:
        for r in pool.imap_unordered(run, [(s, params, lo, hi) for s in seeds]): print(r, flush=True)
