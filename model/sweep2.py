import sys; sys.path.insert(0,'/home/user/Lab10/model')
import plan2, multiprocessing as mp
def run(a):
    seed, wd, wpot, lo, hi, gw, wdr = a
    d, st = plan2.initial_state(seed, lo, hi); P = plan2.Planner(st, seed, wd, wpot, gw, wdr)
    for x in plan2.action_sequence(): P.step(x)
    m0 = P.cov.missing(); n = P.run_topup(3000)
    return seed, m0, n, P.cov.missing(), {k: len(v) for k, v in P.cov.deficits().items()}
if __name__ == '__main__':
    wd, wpot, lo, hi, s0, s1 = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
    gw = tuple(int(x) for x in sys.argv[7].split(',')) if len(sys.argv) > 7 else (1,)
    wdr = int(sys.argv[8]) if len(sys.argv) > 8 else 6
    with mp.Pool(4) as p:
        res = sorted(p.map(run, [(s, wd, wpot, lo, hi, gw, wdr) for s in range(s0, s1 + 1)]))
    print("main-phase zero:", sum(1 for r in res if r[1] == 0), " after topup zero:", sum(1 for r in res if r[3] == 0), "of", len(res), " mean topup cmds", sum(r[2] for r in res) / len(res), " max", max(r[2] for r in res))
    for r in res:
        if r[3]: print("  unresolved", r)
