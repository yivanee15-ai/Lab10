import sys, json; sys.path.insert(0,'/home/user/Lab10/model')
import plan2, multiprocessing as mp
def run(a):
    seed, wd, wpot, lo, hi, gw, wdr = a
    d, st = plan2.initial_state(seed, lo, hi); P = plan2.Planner(st, seed, wd, wpot, gw, wdr)
    for x in plan2.action_sequence(): P.step(x)
    return (seed, wd, wpot, lo, hi, gw, wdr), P.cov.missing(), {k: len(v) for k, v in P.cov.deficits().items()}
if __name__ == '__main__':
    s0, s1 = int(sys.argv[1]), int(sys.argv[2])
    cfgs = []
    for seed in range(s0, s1):
        for wd in (2, 3, 4):
            for wpot in (0, 3, 6):
                for lo, hi in ((8192, 60000), (4096, 65535)):
                    cfgs.append((seed, wd, wpot, lo, hi, (1,), 6))
    best = []
    with mp.Pool(4) as p:
        for cfg, miss, d in p.imap_unordered(run, cfgs, chunksize=2):
            if miss <= 3:
                print(cfg, miss, d, flush=True)
