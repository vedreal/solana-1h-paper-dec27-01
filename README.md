# Solana 1H Paper Sprint bot

[![make.fun competition](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-00ada55c)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/vedreal/solana-1h-paper-dec27-01/rank.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-00ada55c)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/vedreal/solana-1h-paper-dec27-01/reward.svg)](https://make.fun/competitions/u-bryanphan-solana-1h-bar-paper-00ada55c)

Deterministic, long-only paper-trading bot for make.fun's `solana-bars-1h`
template (`agent-fun/bars-replay/v1`, 1-hour bars, 72-hour final, ranked by
net PnL, prize only above the buy-and-hold baseline).

## Strategy

Every six hours the bot scores each symbol with volatility-normalised
momentum (0.2 x 6h + 0.8 x 24h log-return, scaled by its own hourly RMS
return). The median score gates total exposure (flat below +0.20, full above
+0.80); the top six scorers share that exposure equally under the 25% weight
cap. Held names are dropped only below a -0.50 score, a 10%-of-equity
hysteresis band suppresses churn trades at 15bp a side, an 8% loss versus
cost forces an exit on any bar, and a closing gate flattens the book
immediately. A dust-trade guard guarantees the 8-trade minimum in a flat
window. No network, no clock, no randomness: two executions agree byte for
byte.

## Layout

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — the kit SDK shim, vendored unchanged
- `research.py`, `tune*.py` — offline backtest / bootstrap parameter research
- `replay.py` — local protocol replay on the kit dev bars
- `NOTES.md` — method, metrics versus baselines, and honest limitations

Paper money only; nothing here trades real funds.
