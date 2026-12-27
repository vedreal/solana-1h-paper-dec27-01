#!/usr/bin/env python3
"""Local protocol replay of main.py on the kit dev bars (grade-local needs
docker/python3.13, absent here). Fills at next bar open, 15bp/side all-in
(10bp fee + 5bp slippage; impact <0.2bp at our size vs $1.5M+ depths).
Usage: replay.py <kit_dir> [bars]"""
import gzip, json, os, subprocess, sys

KIT = sys.argv[1]
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 10**9
man = json.load(open(os.path.join(KIT, "dataset/manifest.json")))
meta = {s["symbol"]: s for s in man["symbols"]}
syms = [s["symbol"] for s in man["symbols"]]
bars = {}
for s in syms:
    bars[s] = [json.loads(l) for l in gzip.open(os.path.join(KIT, "dataset/bars", s + ".ndjson.gz"), "rt")]
n = min(LIMIT, len(bars[syms[0]]))
COST = 0.0015

def price(sym, raw):
    return int(raw) / 10 ** meta[sym]["price_scale"]

hello = {"type": "hello", "protocol": "agent-fun/bars-replay/v1", "seed": "1",
         "symbols": [{"symbol": s, "mint": meta[s]["mint"], "price_scale": meta[s]["price_scale"],
                      "qty_scale": meta[s]["qty_scale"]} for s in syms],
         "capital": {"quote": "USDC", "quote_scale": 6, "quote_units": "10000000000"},
         "bar_interval": "1h", "first_close_ms": bars[syms[0]][0]["t"],
         "caps": {"max_open_positions": 10, "max_orders_per_bar": 16, "max_weight_bps": 2500,
                  "shorts": False, "leverage": False},
         "fees": {"fee_bps": 10, "slippage_bps": 5, "min_notional_quote_units": "1000000"},
         "latency_bars": 1}

proc = subprocess.Popen([sys.executable, "-P", "-s", "main.py"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def send(obj):
    proc.stdin.write(json.dumps(obj) + "\n"); proc.stdin.flush()

send(hello)
cash, pos, trades, pending = 10_000_000_000, {}, 0, []  # pos sym -> [qty_raw, cost_units]
peak, maxdd = cash, 0.0
for t in range(n):
    # fill pending orders at this bar's open
    for o in pending:
        sym = o["symbol"]; px = price(sym, bars[sym][t]["o"])
        if o["side"] == "buy":
            spend = int(o["notional_quote_units"])
            if spend > cash:
                continue
            qty = int(spend * (1 - COST) / 1e6 / px * 10 ** meta[sym]["qty_scale"])
            cash -= spend; trades += 1
            q, c = pos.get(sym, [0, 0]); pos[sym] = [q + qty, c + spend]
        else:
            q, c = pos.get(sym, [0, 0]); qty = min(int(o["qty"]), q)
            if qty <= 0:
                continue
            proceeds = int(qty / 10 ** meta[sym]["qty_scale"] * px * (1 - COST) * 1e6)
            cash += proceeds; trades += 1
            pos[sym] = [q - qty, int(c * (q - qty) / q) if q else 0]
            if pos[sym][0] == 0:
                del pos[sym]
    equity = cash + sum(int(q / 10 ** meta[s]["qty_scale"] * price(s, bars[s][t]["c"]) * 1e6)
                        for s, (q, c) in pos.items())
    peak = max(peak, equity); maxdd = max(maxdd, 1 - equity / peak)
    batch = {"type": "batch", "seq": t, "t": bars[syms[0]][t]["t"],
             "bars": [{"symbol": s, "t": bars[s][t]["t"], "o": bars[s][t]["o"], "h": bars[s][t]["h"],
                       "l": bars[s][t]["l"], "c": bars[s][t]["c"], "v": None,
                       "o_depth": bars[s][t]["o_depth"], "c_depth": bars[s][t]["c_depth"]} for s in syms],
             "fills": [],
             "account": {"cash_quote_units": str(cash),
                         "positions": [{"symbol": s, "qty": str(q), "cost_quote_units": str(c)}
                                       for s, (q, c) in pos.items()],
                         "equity_quote_units": str(equity)}}
    send(batch)
    reply = json.loads(proc.stdout.readline())
    assert reply["seq"] == t, reply
    pending = reply["orders"] if t < n - 1 else []
# flatten at last close
final = cash + sum(int(q / 10 ** meta[s]["qty_scale"] * price(s, bars[s][n - 1]["c"]) * (1 - COST) * 1e6)
                   for s, (q, c) in pos.items())
send({"type": "done", "seq": n, "account": {"cash_quote_units": str(final), "positions": [],
                                            "equity_quote_units": str(final)}})
proc.stdin.close(); proc.wait(timeout=10)
print(f"bars={n} final=${final/1e6:,.2f} pnl={(final/1e10-1)*100:+.2f}% trades={trades} maxdd={maxdd*100:.2f}% rc={proc.returncode}")
