import sys, json; sys.path.insert(0,'/home/user/Lab10/model')
from plan import *
seed=int(sys.argv[1]); params=json.loads(sys.argv[2]); lo,hi=int(sys.argv[3]),int(sys.argv[4])
rng=random.Random(seed); d={}
for t in range(4):
    for p in range(16): d[prof_addr(t,p)]=pack_prof(rng.randrange(lo,hi),rng.randrange(lo,hi),rng.randrange(lo,hi),rng.randrange(0,65536))
for t in range(4): d[ctx_addr(t)]=0
for t in range(4): d[ctx_addr(t)]=build_team(d,t).info
for h in range(4):
    for a in range(4):
        if h!=a:
            m=rng.randrange(1,13); dd=rng.randrange(1,MDAYS[m-1]+1); d[pair_addr(h,a)]=pack_pair(rng.randrange(3),m,dd,0,0)
P=Planner(d,seed,params)
opp=[]; 
orig=P.pick_match
def pm():
    c=P.cov; n=0; goaleq=0
    for h in range(4):
        for a in range(4):
            if h==a: continue
            st=P.pair_stats(h,a)
            if st['gh']==st['ga'] and c.mres[h][a][2]<20: goaleq+=1
    opp.append(goaleq)
    return orig()
P.pick_match=pm
for a in action_sequence(): P.step(a)
import statistics
print("avg #pairs with goals equal & draw-need:", statistics.mean(opp), " zero-opportunity matches:", sum(1 for x in opp if x==0), "of", len(opp))
print("draw hits:", sum(P.cov.mres[h][a][2] for h in range(4) for a in range(4) if h!=a))
