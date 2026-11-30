"""replay a table through the golden model and every mutant in lock-step; list the mutants that survive"""
import sys, json
sys.path.insert(0, '/home/user/Lab10/model')
import plan3
from plan3 import *
def decode(w):
    act = w >> 14
    if act == 0: return act, dict(t=w & 3)
    if act == 1: return act, dict(t=(w >> 7) & 3, slot=(w >> 4) & 7, ty=(w >> 2) & 3, mo=w & 3)
    doy = w & 511; m = 1
    while m < 12 and doy > CUMD[m]: m += 1
    return act, dict(h=(w >> 11) & 3, a=(w >> 9) & 3, m=m, d=doy - CUMD[m - 1])
def main(path):
    t = json.load(open(path)); seed, wd, wpot = t['cfg']
    d, st = initial_state(seed)
    muts = {}
    for n in MUTANTS:
        ms = St(n); ms.clone_from(st); muts[n] = ms
    alive = dict(muts)
    for w in t['words']:
        act, k = decode(w)
        g = st.run(act, k, commit=False)
        for n in list(alive):
            if alive[n].run(act, k, commit=True) != g: del alive[n]
        st.run(act, k, commit=True)
    # final DRAM comparison for the survivors
    img = st.image()
    for n in list(alive):
        if alive[n].image() != img: del alive[n]
    print("alive:", sorted(alive))
if __name__ == '__main__': main(sys.argv[1])
