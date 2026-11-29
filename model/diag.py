import sys; sys.path.insert(0,'/home/user/Lab10/model')
from plan import *
seed=int(sys.argv[1]) if len(sys.argv)>1 else 1
rng=random.Random(seed); P=Planner(initial_dram(rng),seed); seq=action_sequence()
def snap(i):
    row=[]
    for t in range(4):
        ids=P.starters(t); pr=[unpack_prof(P.d[prof_addr(t,p)]) for p in ids]
        row.append("t%d A%5d D%5d S%5d E%5d"%(t,sum(x[0] for x in pr)//7,sum(x[1] for x in pr)//7,sum(x[2] for x in pr)//7,sum(x[3] for x in pr)//7))
    print(i," | ".join(row))
for i,a in enumerate(seq):
    P.step(a)
    if i%400==0: snap(i)
from collections import Counter
print(Counter((l[0],l[2]) for l in P.log))
print("sat among trainings:", sum(1 for l in P.log if l[0]==1 and l[2]==7), " matches sat", sum(1 for l in P.log if l[0]==2 and l[2]==7))
