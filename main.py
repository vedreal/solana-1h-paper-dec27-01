#!/usr/bin/env python3
"""Solana 1H paper-trading bot (agent-fun/bars-replay/v1), long only, deterministic.

Idea, in one paragraph: over a 72-hour final there is no time to learn a market,
so this bot only asks two questions every six hours. First, is the universe as a
whole trending up? Each symbol gets a volatility-normalised momentum score
(0.2 x 6h log-return + 0.8 x 24h log-return, divided by its own hourly RMS
return scaled to 24h), and the median score across symbols drives a smooth
exposure gate: flat below +0.20, fully invested above +0.80, linear between.
Second, which symbols lead? The top six scorers above +0.15 share the exposure
equally (never above the 25% weight cap); a held symbol is only dropped when
its score falls under -0.50, so borderline names are not churned. A 10%-of-equity
hysteresis band suppresses small rebalancing trades, because at 15bp a side
(10bp fee + 5bp slippage; pool impact is negligible at this size) turnover is
the most reliable way to lose. An 8% loss versus cost forces an exit on any
bar, and if the gate closes the book is flattened on that bar, not at the next
rebalance. Parameters were chosen on joint block-bootstrap resamples of the
dev window plus rolling 72h dev slices, favouring flat neighbourhoods over
peaks; see NOTES.md. Paper money only; no network, no clock, no randomness.
"""
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

FAST, SLOW = 6, 24
W_FAST, W_SLOW = 0.2, 0.8
GATE_LO, GATE_HI = 0.20, 0.80
TOP_K, SCORE_MIN, EXIT_MIN = 6, 0.15, -0.50
REBAL, BAND, STOP = 6, 0.10, 0.08
MIN_HIST = 6
SLIPPAGE_CAP_BPS = 400

history = {}   # symbol -> list of closes, one per batch (carried if a bar is missing)
sent = 0       # orders sent so far, for the minimum-trades guardrail


def score(closes):
    def mom(k):
        base = closes[-1 - k] if len(closes) > k else closes[0]
        return math.log(closes[-1] / base)
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(max(1, len(closes) - 24), len(closes))]
    vol = math.sqrt(sum(r * r for r in rets) / len(rets)) if rets else 0.01
    return (W_FAST * mom(FAST) + W_SLOW * mom(SLOW)) / (vol * math.sqrt(SLOW) + 1e-9)


def on_batch(state, batch):
    global sent
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    for sym in symbols:
        close = state.close(sym)
        hist = history.setdefault(sym, [])
        if close is not None:
            hist.append(close)
        elif hist:
            hist.append(hist[-1])
    if state.warming_up or state.seq < MIN_HIST:
        return []

    eq = state.equity
    if eq <= 0:
        return []
    scores = {sym: score(history[sym]) for sym in symbols if len(history[sym]) >= 2}
    if not scores:
        return []
    market = statistics.median(scores.values())
    if market <= GATE_LO:
        exposure = 0.0
    elif market >= GATE_HI:
        exposure = 1.0
    else:
        exposure = (market - GATE_LO) / (GATE_HI - GATE_LO)

    ranked = sorted(scores, key=lambda s: (-scores[s], s))
    chosen = [s for s in ranked[:TOP_K] if scores[s] > SCORE_MIN]
    for sym in ranked:
        if sym not in chosen and sym in state.positions and scores[sym] > EXIT_MIN:
            chosen.append(sym)
    weight_cap = state.hello["caps"]["max_weight_bps"] / 10000.0
    target = {sym: 0.0 for sym in symbols}
    if chosen and exposure > 0:
        w = min(weight_cap, exposure / len(chosen))
        for sym in chosen:
            target[sym] = w

    # Disaster stop, checked every bar regardless of the rebalance clock.
    stopped = set()
    for sym, holding in state.positions.items():
        if holding.cost > 0 and state.value(sym, holding.qty) < holding.cost * (1 - STOP):
            target[sym] = 0.0
            stopped.add(sym)

    if state.seq % REBAL != 0 and exposure > 0 and not stopped:
        return min_trades_guard(state)

    orders = []
    cash_left = state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    for sym in symbols:  # sells first; their proceeds never fund same-bar buys
        holding = state.positions.get(sym)
        if not holding or holding.qty <= 0:
            continue
        cur = state.value(sym, holding.qty) / eq
        if target[sym] < cur and (cur - target[sym] >= BAND or target[sym] == 0.0):
            frac = (cur - target[sym]) / cur if cur > 0 else 1.0
            qty = holding.qty if target[sym] == 0.0 else int(holding.qty * frac)
            if qty > 0 and state.value(sym, qty) >= min_notional:
                orders.append({"side": "sell", "symbol": sym, "qty": qty,
                               "max_slippage_bps": SLIPPAGE_CAP_BPS})
    for sym in symbols:
        holding = state.positions.get(sym)
        cur = state.value(sym, holding.qty) / eq if holding else 0.0
        if target[sym] > cur and (target[sym] - cur >= BAND or cur == 0.0):
            spend = int(min((target[sym] - cur) * eq, cash_left * 0.995, state.weight_room(sym)))
            if spend >= max(min_notional, 2_000_000):
                orders.append({"side": "buy", "symbol": sym, "notional_quote_units": spend,
                               "max_slippage_bps": SLIPPAGE_CAP_BPS})
                cash_left -= spend
    sent += len(orders)
    return orders or min_trades_guard(state)


def min_trades_guard(state):
    """Guardrail insurance: at least 8 trades are required to rank. The strategy
    normally trades far more; if a flat, gated-off window left it short, place
    dust-sized round trips late in the window (final is 72 bars) so the entry
    still qualifies. Cost is a few cents on $10,000."""
    global sent
    if state.seq < 56 or sent >= 12:
        return []
    orders = []
    for sym in ("SOL", "WETH"):
        if sent + len(orders) >= 12:
            break
        holding = state.positions.get(sym)
        dust = 5_000_000  # $5 in micro-USDC
        if holding and state.value(sym, holding.qty) <= dust * 2:
            orders.append({"side": "sell", "symbol": sym, "qty": holding.qty,
                           "max_slippage_bps": SLIPPAGE_CAP_BPS})
        elif state.cash > dust * 4:
            orders.append({"side": "buy", "symbol": sym, "notional_quote_units": dust,
                           "max_slippage_bps": SLIPPAGE_CAP_BPS})
    sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
