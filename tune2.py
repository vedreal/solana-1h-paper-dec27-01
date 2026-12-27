import research as R, random, statistics, itertools, sys
rng=random.Random(7); paths=[]
for drift,demean,count in R.SCEN:
    for _ in range(count): paths.append(R.synth(rng,drift=drift,demean=demean))
bhs=[R.simulate(p,R.BASE,bh=True)[0] for p in paths]
def ev(p):
    pn=[R.simulate(path,p) for path in paths]
    vals=sorted(x[0] for x in pn); q=lambda f: vals[int(f*len(vals))]
    return (statistics.mean(vals),q(.5),q(.1),q(.9),sum(v>b for v,b in zip([x[0] for x in pn],bhs))/len(paths),statistics.mean(x[1] for x in pn))
def show(name,p):
    r=ev(p); print(f"{name}: mean {r[0]*100:+.2f} med {r[1]*100:+.2f} q10 {r[2]*100:+.2f} q90 {r[3]*100:+.2f} beat {r[4]:.2f} trades {r[5]:.1f}",flush=True)
    return r
V=dict(R.BASE, top_k=5, rebal=6, slow=24, gate_lo=0.15, gate_hi=0.7, band=0.08, probe=0.0, exit_min=-0.25)
show("V2",V)
for key,vals in {"band":[0,0.05,0.08,0.12,0.18],"probe":[0,0.35,0.7,1.0],"exit_min":[-9,-0.5,-0.25,0.0],
 "rebal":[4,6,8,12],"top_k":[4,5,6,7],"min_hist":[4,6,9,12],"gate_lo":[0.0,0.15,0.3],"gate_hi":[0.4,0.7,1.0],
 "w_fast":[0.0,0.3,0.5,0.8],"fast":[3,6,12],"max_exposure":[0.85,1.0],"score_min":[0.0,0.15,0.3]}.items():
    for v in vals:
        p=dict(V); p[key]=v; show(f"{key}={v}",p)
