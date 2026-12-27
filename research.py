#!/usr/bin/env python3
"""Offline research: joint block-bootstrap of dev hourly returns -> many synthetic
72h finals. Strategy family = vol-normalised cross-sectional momentum with a
market-trend exposure gate, hysteresis rebalancing, 15bp/side costs, 1-bar latency.
Fresh code written for this entry; reads only the kit dev bars passed on argv."""
import gzip, json, math, os, random, statistics, sys, itertools

KIT = sys.argv[1]
SYMS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
COST = 0.0015  # 10bp fee + 5bp slippage, per side (impact negligible at our size)

def load():
    opens, closes = {}, {}
    for s in SYMS:
        rows = [json.loads(l) for l in gzip.open(os.path.join(KIT, "dataset/bars", s + ".ndjson.gz"), "rt")]
        opens[s] = [int(r["o"]) for r in rows]
        closes[s] = [int(r["c"]) for r in rows]
    return opens, closes

OPENS, CLOSES = load()
N = len(CLOSES["SOL"])
# joint hourly log-return vectors (close-to-close), the bootstrap atoms
RETS = [[math.log(CLOSES[s][i] / CLOSES[s][i - 1]) for s in SYMS] for i in range(1, N)]
MEAN = [statistics.mean(r[j] for r in RETS) for j in range(len(SYMS))]

def synth(rng, hours=72, block=6, drift=0.0, demean=True):
    """Price paths (per symbol list, len hours+1) from joint block bootstrap."""
    path = [[100.0] for _ in SYMS]
    t = 0
    while t < hours:
        start = rng.randrange(0, len(RETS) - block)
        for k in range(block):
            if t >= hours:
                break
            r = RETS[start + k]
            for j in range(len(SYMS)):
                step = r[j] - (MEAN[j] if demean else 0.0) + drift
                path[j].append(path[j][-1] * math.exp(step))
            t += 1
    return path

def simulate(path, p, bh=False):
    """path[j][t] closes; decide at t, fill at t+1 price (open~=prev close in dev,
    gap sd 12-18bp vs hourly sd 55-109bp). Returns (pnl_frac, trades, maxdd)."""
    hours = len(path[0]) - 1
    cash, pos, trades = 1.0, [0.0] * len(SYMS), 0  # pos = units, cash/equity in start-capital units
    peak, maxdd = 1.0, 0.0
    entry_px = [0.0] * len(SYMS)
    def equity(t):
        return cash + sum(pos[j] * path[j][t] for j in range(len(SYMS)))
    for t in range(hours):
        eq = equity(t)
        peak = max(peak, eq); maxdd = max(maxdd, 1 - eq / peak)
        if bh:
            target = [1.0 / len(SYMS)] * len(SYMS) if t == 0 else None
        else:
            target = targets(path, t, p, pos, entry_px)
        if target is None:
            continue
        # sells first, then buys, at t+1 price with costs; hysteresis band in target()
        for j in range(len(SYMS)):
            cur_w = pos[j] * path[j][t] / eq if eq > 0 else 0.0
            if target[j] < cur_w - 1e-9 and (cur_w - target[j] >= p.get("band",0) or target[j]==0):
                sell_w = cur_w - target[j]
                units = sell_w * eq / path[j][t]
                units = min(units, pos[j])
                if units * path[j][t] < 0.0002:  # min notional $1 on $10k, with margin
                    continue
                cash += units * path[j][t] * (1 - COST)
                pos[j] -= units; trades += 1
        for j in range(len(SYMS)):
            cur_w = pos[j] * path[j][t] / eq if eq > 0 else 0.0
            if target[j] > cur_w + 1e-9 and (target[j]-cur_w >= p.get("band",0) or cur_w==0):
                spend = min((target[j] - cur_w) * eq, cash * 0.999)
                if spend < 0.0002:
                    continue
                units = spend * (1 - COST) / path[j][t]
                if pos[j] == 0:
                    entry_px[j] = path[j][t]
                pos[j] += units; cash -= spend; trades += 1
    eq = equity(hours)
    # flatten cost on remaining positions
    eq -= COST * sum(pos[j] * path[j][hours] for j in range(len(SYMS)))
    return eq - 1.0, trades, maxdd

def targets(path, t, p, pos, entry_px):
    """Desired weights at close t, or None to hold. p = parameter dict."""
    if t < p["min_hist"]:
        return [p.get("probe",0.0)/len(SYMS)] * len(SYMS) if t == 0 else None
    scores, moms = [], []
    for j in range(len(SYMS)):
        c = path[j]
        def mom(k):
            return math.log(c[t] / c[t - k]) if t >= k else math.log(c[t] / c[0])
        rets = [math.log(c[i] / c[i - 1]) for i in range(max(1, t - 23), t + 1)]
        vol = math.sqrt(sum(r * r for r in rets) / len(rets)) if rets else 0.01
        m = p["w_fast"] * mom(p["fast"]) + p["w_slow"] * mom(p["slow"])
        moms.append(m)
        scores.append(m / (vol * math.sqrt(p["slow"]) + 1e-9))
    mkt = statistics.median(scores)
    # exposure gate: smooth ramp on market score
    if mkt <= p["gate_lo"]:
        exposure = 0.0
    elif mkt >= p["gate_hi"]:
        exposure = 1.0
    else:
        exposure = (mkt - p["gate_lo"]) / (p["gate_hi"] - p["gate_lo"])
    exposure *= p["max_exposure"]
    ranked = sorted(range(len(SYMS)), key=lambda j: -scores[j])
    target = [0.0] * len(SYMS)
    chosen = [j for j in ranked[: p["top_k"]] if scores[j] > p["score_min"]]
    for j in ranked:
        if j not in chosen and pos[j] > 0 and scores[j] > p.get("exit_min", -9) and len(chosen) < 7:
            chosen.append(j)
    if chosen and exposure > 0:
        w = min(0.25, exposure / len(chosen))
        for j in chosen:
            target[j] = w
    # trailing stop: any held symbol down stop% from entry is forced out this bar
    stopped = False
    for j in range(len(SYMS)):
        if pos[j] > 0 and entry_px[j] > 0 and path[j][t] < entry_px[j] * (1 - p["stop"]):
            target[j] = 0.0; stopped = True
    if t % p["rebal"] != 0 and not stopped and exposure > 0:
        return None  # hold between rebalances unless gate says exit
    return target

BASE = dict(min_hist=6, fast=3, slow=12, w_fast=0.5, w_slow=0.5,
            gate_lo=-0.15, gate_hi=0.35, max_exposure=1.0, top_k=4,
            score_min=0.0, stop=0.06, rebal=3)

def evaluate(p, scenarios, seed=7):
    rng = random.Random(seed)
    paths = []
    for drift, demean, count in scenarios:
        for _ in range(count):
            paths.append(synth(rng, drift=drift, demean=demean))
    pnls, beats, trades_l, dds = [], 0, [], []
    for path in paths:
        pnl, tr, dd = simulate(path, p)
        bh, _, _ = simulate(path, p, bh=True)
        pnls.append(pnl); trades_l.append(tr); dds.append(dd)
        beats += pnl > bh
    pnls_sorted = sorted(pnls)
    q = lambda f: pnls_sorted[min(len(pnls) - 1, int(f * len(pnls)))]
    return dict(mean=statistics.mean(pnls), median=q(0.5), q10=q(0.1), q90=q(0.9),
                beat=beats / len(pnls), trades=statistics.mean(trades_l),
                dd90=sorted(dds)[int(0.9 * len(dds))])

SCEN = [(0.0, True, 250), (0.0005, True, 125), (-0.0005, True, 125), (0.0, False, 100)]

if __name__ == "__main__":
    # dev-window walk-forward: rolling 72h windows, strategy vs buy-and-hold
    dev_path = [[float(CLOSES[s][i]) for i in range(N)] for s in SYMS]
    for start in range(0, N - 72, 16):
        sub = [dev_path[j][start:start + 73] for j in range(len(SYMS))]
        pnl, tr, dd = simulate(sub, BASE)
        bh, _, bhdd = simulate(sub, BASE, bh=True)
        print(f"dev72h@{start:3d} strat {pnl*100:+6.2f}% trades {tr:2d} dd {dd*100:.1f}% | B&H {bh*100:+6.2f}% dd {bhdd*100:.1f}%")
    full = simulate(dev_path, BASE); bhf = simulate(dev_path, BASE, bh=True)
    print(f"dev full {N} bars strat {full[0]*100:+.2f}% trades {full[1]} dd {full[2]*100:.1f}% | B&H {bhf[0]*100:+.2f}%")
    print("BASE bootstrap:", {k: round(v, 4) for k, v in evaluate(BASE, SCEN).items()})
    # coarse grid, one factor at a time around BASE (robustness, not peak-hunting)
    grid = {
        "top_k": [2, 3, 4, 5, 7], "rebal": [1, 2, 3, 6, 12],
        "fast": [2, 3, 6], "slow": [6, 12, 24], "min_hist": [3, 6, 12],
        "gate_lo": [-0.4, -0.15, 0.0, 0.15], "gate_hi": [0.1, 0.35, 0.7],
        "stop": [0.03, 0.06, 0.12, 1.0], "max_exposure": [0.6, 0.85, 1.0],
        "score_min": [-0.2, 0.0, 0.25],
    }
    for key, vals in grid.items():
        for v in vals:
            p = dict(BASE); p[key] = v
            r = evaluate(p, SCEN)
            print(f"{key}={v}: mean {r['mean']*100:+.2f}% med {r['median']*100:+.2f}% "
                  f"q10 {r['q10']*100:+.2f}% q90 {r['q90']*100:+.2f}% beatBH {r['beat']:.2f} "
                  f"trades {r['trades']:.1f} dd90 {r['dd90']*100:.1f}%")
