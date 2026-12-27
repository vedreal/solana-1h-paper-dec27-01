import research as R, random, statistics
rng=random.Random(7); paths=[]
for drift,demean,count in R.SCEN:
    for _ in range(count): paths.append(R.synth(rng,drift=drift,demean=demean))
bhs=[R.simulate(p,R.BASE,bh=True)[0] for p in paths]
def show(name,p):
    pn=[R.simulate(path,p) for path in paths]; vals=sorted(x[0] for x in pn); q=lambda f: vals[int(f*len(vals))]
    print(f"{name}: mean {statistics.mean(vals)*100:+.2f} med {q(.5)*100:+.2f} q10 {q(.1)*100:+.2f} q90 {q(.9)*100:+.2f} beat {sum(x[0]>b for x,b in zip(pn,bhs))/len(paths):.2f} trades {statistics.mean(x[1] for x in pn):.1f}",flush=True)
V=dict(R.BASE, top_k=6, rebal=6, slow=24, fast=6, w_fast=0.2, w_slow=0.8, gate_lo=0.1, gate_hi=0.8, band=0.10, probe=0.0, exit_min=-0.5, score_min=0.15, stop=0.08)
show("BOT",V)
for k,vs in {"gate_lo":[0.0,0.1,0.25,0.4],"gate_hi":[0.5,0.8,1.1],"rebal":[4,6,8,12],"band":[0.05,0.10,0.16],
 "w_fast":[0.0,0.2,0.5],"slow":[12,24,36],"top_k":[4,6,7],"score_min":[0.0,0.15,0.35],"probe":[0,0.5],"stop":[0.04,0.08,1.0]}.items():
 for v in vs:
  p=dict(V);p[k]=v;show(f"{k}={v}",p)
dev=[[float(R.CLOSES[s][i]) for i in range(R.N)] for s in R.SYMS]
for start in range(0,R.N-72,16):
 sub=[dev[j][start:start+73] for j in range(7)]; a=R.simulate(sub,V); b=R.simulate(sub,V,bh=True)
 print(f"dev72@{start} {a[0]*100:+.2f}% tr{a[1]} dd{a[2]*100:.1f} | BH {b[0]*100:+.2f}%")
a=R.simulate(dev,V);b=R.simulate(dev,V,bh=True); print(f"devFull {a[0]*100:+.2f}% tr{a[1]} | BH {b[0]*100:+.2f}%")
