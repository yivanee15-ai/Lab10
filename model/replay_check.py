import sys; sys.path.insert(0,'/home/user/Lab10/model')
import plan2, qme_model as Q
seed=int(sys.argv[1]) if len(sys.argv)>1 else 4
d,st=plan2.initial_state(seed); P=plan2.Planner(st,seed)
for a in plan2.action_sequence(): P.step(a)
bad=0
for i,(act,k,warn,comp) in enumerate(P.log):
    k=dict(k)
    if act==0: r=Q.execute(d,0,t=k['t'])
    elif act==1: r=Q.execute(d,1,t=k['t'],slot=k['slot'],ttype=k['ty'],mode=k['mo'])
    else: r=Q.execute(d,act,h=k['h'],a=k['a'],m=k['m'],d=k['d'])
    if (r.warn,r.complete)!=(warn,comp): bad+=1; print("mismatch",i,act,k,(r.warn,r.complete),(warn,comp)); 
    if bad>5: break
# compare final state
for t in range(4):
    for p in range(16):
        a,dd,s,e=Q.unpack_prof(d[Q.prof_addr(t,p)]); i=t*16+p
        assert (a,dd,s,e)==(st.A[i],st.D[i],st.S[i],st.E[i]),(t,p)
    assert Q.unpack_ctx(d[Q.ctx_addr(t)])==st.ctx[t]
for h in range(4):
    for a in range(4):
        if h!=a: assert Q.unpack_pair(d[Q.pair_addr(h,a)])==st.rec[st.pidx(h,a)],(h,a)
print("replay vs qme_model: %d commands, mismatches=%d, final DRAM identical"%(len(P.log),bad))
