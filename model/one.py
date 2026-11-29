import sys, json; sys.path.insert(0,'/home/user/Lab10/model')
from sweep import *
seed=int(sys.argv[1]); params=json.loads(sys.argv[2]); lo=int(sys.argv[3]); hi=int(sys.argv[4])
rng=random.Random(seed)
import sweep
# rebuild same dram as sweep.run
d={}
for t in range(4):
    for p in range(16): d[prof_addr(t,p)]=pack_prof(rng.randrange(lo,hi),rng.randrange(lo,hi),rng.randrange(lo,hi),rng.randrange(0,65536))
for t in range(4): d[ctx_addr(t)]=0
for t in range(4): d[ctx_addr(t)]=build_team(d,t).info
for h in range(4):
    for a in range(4):
        if h!=a:
            m=rng.randrange(1,13); dd=rng.randrange(1,MDAYS[m-1]+1); d[pair_addr(h,a)]=pack_pair(rng.randrange(3),m,dd,rng.randrange(31)*10,rng.randrange(31)*10)
P=Planner(d,seed,params)
for a in action_sequence(): P.step(a)
pairs=[(h,a) for h in range(4) for a in range(4) if h!=a]
for k,v in P.cov.deficits().items():
    if k=='mres': print('mres', [(pairs[i//3], i%3, n) for i,n in v])
    else: print(k,v)
print('match results', [P.cov.mres[h][a] for h,a in pairs])
