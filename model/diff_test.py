"""Differential test: this model vs the independently written Lab09 model."""
import sys, random, importlib.util
sys.path.insert(0, '/home/user/Lab10/model')
import qme_model as A
spec = importlib.util.spec_from_file_location('lab09_model', '/home/user/yivanee15-ai/lab09/model/qme_model.py')
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)

rng = random.Random(7)
EDGE = [0, 1, 4095, 4096, 2047, 2048, 16383, 16384, 65535, 65534, 63487, 63488, 1023, 1024, 8191, 8192]
def val():
    r = rng.random()
    if r < 0.4: return rng.choice(EDGE)
    if r < 0.5: return rng.choice([30000, 30001, 30002])      # ties
    return rng.randrange(65536)

def rand_dram():
    d = {}
    for t in range(4):
        for p in range(16): d[A.prof_addr(t, p)] = A.pack_prof(val(), val(), val(), val())
        ids = rng.sample(range(16), 7); d[A.ctx_addr(t)] = A.pack_ctx(ids)
    for h in range(4):
        for a in range(4):
            if h != a:
                m = rng.randrange(1, 13); dd = rng.randrange(1, A.MDAYS[m - 1] + 1)
                d[A.pair_addr(h, a)] = A.pack_pair(rng.randrange(3), m, dd, rng.randrange(31) * 10, rng.randrange(31) * 10)
    return d

n = 0
for it in range(30000):
    d = rand_dram(); d2 = dict(d); a = rng.randrange(4)
    m = rng.randrange(1, 13); dd = rng.randrange(1, A.MDAYS[m - 1] + 1)
    h, aw = rng.randrange(4), rng.randrange(4); t = rng.randrange(4)
    sl, ty, mo = rng.randrange(8), rng.randrange(4), rng.randrange(4)
    if a == 0: ra = A.execute(d, 0, t=t); rb = B.build_team(d2, t)
    elif a == 1: ra = A.execute(d, 1, t=t, slot=sl, ttype=ty, mode=mo); rb = B.training(d2, t, sl, ty, mo)
    elif a == 2: ra = A.execute(d, 2, h=h, a=aw, m=m, d=dd); rb = B.match(d2, m, dd, h, aw)
    else: ra = A.execute(d, 3, h=h, a=aw, m=m, d=dd); rb = B.query(d2, m, dd, h, aw)
    assert (ra.warn, ra.complete, ra.info) == (rb.warn, rb.complete, rb.info), (it, a, ra.warn, rb.warn)
    assert d == d2, (it, a, 'dram mismatch')
    n += 1
print("differential OK:", n, "random commands, outputs and DRAM identical")
