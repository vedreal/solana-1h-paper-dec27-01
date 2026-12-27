import research as R, random, statistics
rng=random.Random(7); paths=[]
for drift,demean,count in R.SCEN:
    for _ in range(count): paths.append(R.synth(rng,drift=drift,demean=demean))
bhs=[R.simulate(p,R.BASE,bh=True)[0] for p in paths]
def show(name,p):
    pn=[R.simulate(path,p) for path in paths]; vals=sorted(x[0] for x in pn); q=lambda f: vals[int(f*len(vals))]
    print(f"{name}: mean {statistics.mean(vals)*100:+.2f} med {q(.5)*100:+.2f} q10 {q(.1)*100:+.2f} q90 {q(.9)*100:+.2f} beat {sum(x[0]>b for x,b in zip(pn,bhs))/len(paths):.2f} trades {statistics.mean(x[1] for x in pn):.1f} dd90 {sorted(x[2] for x in pn)[int(.9*len(pn))]*100:.1f}",flush=True)
V=dict(R.BASE, top_k=6, rebal=8, slow=24, fast=6, w_fast=0.3, w_slow=0.7, gate_lo=0.1, gate_hi=0.85, band=0.12, probe=0.0, exit_min=-0.5, score_min=0.15, stop=0.08)
show("V3",V)
for k,vs in {"rebal":[6,8,10],"band":[0.08,0.12,0.16],"w_fast":[0.0,0.3,0.5],"gate_hi":[0.7,0.85,1.0],"top_k":[5,6,7]}.items():
 for v in vs:
  p=dict(V);p[k]=v;show(f"{k}={v}",p)
# dev windows V3
dev=[[float(R.CLOSES[s][i]) for i in range(R.N)] for s in R.SYMS]
for start in range(0,R.N-72,16):
 sub=[dev[j][start:start+73] for j in range(7)]
 a=R.simulate(sub,V); b=R.simulate(sub,V,bh=True)
 print(f"dev72@{start} V3 {a[0]*100:+.2f}% tr{a[1]} dd{a[2]*100:.1f} | BH {b[0]*100:+.2f}%")
a=R.simulate(dev,V);b=R.simulate(dev,V,bh=True)
print(f"devFull V3 {a[0]*100:+.2f}% tr{a[1]} dd{a[2]*100:.1f} | BH {b[0]*100:+.2f}%")
# cost sensitivity: double costs
R.COST=0.003; show("V3 2xcost",V); R.COST=0.0015
