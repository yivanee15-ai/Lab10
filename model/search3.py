import os, sys, json, time; sys.path.insert(0,'/home/user/Lab10/model')
import plan3, multiprocessing as mp
def run(a):
    seed, wd, wpot, cm, ct, cb = a
    t0 = time.time()
    r = plan3.run_plan(seed, wd, wpot, lattice=False, engineer=int(os.environ.get('ENGINEER', '0')), topup=bool(int(os.environ.get('TOPUP', '0'))), cm=cm, ct=ct, cb=cb)
    if r is None: return (a, 'noinit')
    d, P = r
    return (a, P.cov.missing(), {k: len(v) for k, v in P.cov.deficits().items()}, sorted(P.muts), P.npre, getattr(P, 'ntop', 0), len(P.log), int(time.time() - t0))
if __name__ == '__main__':
    s0, s1 = int(sys.argv[1]), int(sys.argv[2])
    cm, ct, cb = [int(x) for x in sys.argv[3:6]] if len(sys.argv) > 5 else (0, 0, 0)
    cfgs = [(seed, wd, wpot, cm, ct, cb) for seed in range(s0, s1) for wd, wpot in ((3, 3), (2, 3))]
    with mp.Pool(int(os.environ.get('NPROC', '4'))) as p:
        for r in p.imap_unordered(run, cfgs):
            if len(r) < 3 or r[1] <= 0: print(r, flush=True)
