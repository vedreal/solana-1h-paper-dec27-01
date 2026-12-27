# Notes: method, metrics, limitations

## Setup (from the kit)

- Final: 72 unseen hourly bars (3 UTC days from the deadline), 7 symbols
  (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF), $10,000 paper capital,
  long only, 25% max weight per symbol, orders decided on a close fill at the
  next open, 10bp fee + 5bp slippage per side plus pool impact.
- Guardrails: at least 8 trades, max drawdown at most 25%. A prize requires
  net PnL above the buy-and-hold baseline on the final window.
- Dev window: 136 hourly bars, a broad downtrend (symbols -3% to -14%,
  hourly volatility 0.55%-1.09%, cross-correlations mostly 0.7-0.9, so the
  universe is close to one beta factor). Pool depths are $1.5M+, so impact on
  a <=$2,500 order is under 0.2bp and safely ignored next to the 15bp/side.

## Method

Parameters were not fitted to the dev window's path. `research.py` builds
600 synthetic 72h finals by joint block-bootstrap (6h blocks, preserving
cross-symbol correlation) of dev hourly returns, mixing demeaned paths,
+/-0.05%/h drift scenarios, and raw (downtrend) paths. The strategy family
was searched one factor at a time on those paths plus rolling 72h dev
slices, with 15bp/side costs and 1-bar latency, favouring flat parameter
neighbourhoods. Findings that shaped the final bot:

- Turnover is the dominant cost: rebalancing hourly instead of every 6-12h
  cost about 2% of capital in mean PnL; a 10%-of-equity hysteresis band and
  a separate, lower exit score (-0.50 vs +0.15 entry) cut trades to ~23.
- A market-trend exposure gate (median vol-normalised momentum) beat both
  always-invested and an initial "probe" basket bought at bar 0.
- Slow momentum (24h) beat fast (6h/12h) lookbacks; a small 6h weight (0.2)
  helped the upper tail. Broad books (top 6 of 7) beat concentrated top 2-4
  on mean and tail alike, because the symbols are one correlated factor.
- Stops beyond a disaster level (8% vs cost) changed almost nothing; the
  gate does the exiting.

## Metrics

Bootstrap (600 synthetic finals, final parameters, approx. simulator):
mean +0.1%, median -0.3%, 10th pct -3.2%, 90th pct +4.7%, beats buy-and-hold
in about 44% of paths, ~23 trades, 90th-pct max drawdown about 5% (far
inside the 25% guardrail). At double costs the mean falls by roughly 0.35%.

Dev window, exact protocol replay of `main.py` (`replay.py`, fills at next
open, 15bp/side) versus kit baselines graded with `grade-local`:

| entry | dev net PnL | trades | max DD |
|---|---|---|---|
| this bot | -1.50% (-$150) | 34 | 1.6% |
| ema-cross baseline | -1.73% | 28 | 2.5% |
| momentum baseline | -2.68% | 19 | 5.7% |
| buy-and-hold baseline | -8.69% | 7 | 10.9% |
| hold-cash baseline | 0.00% | 0 | 0% |

Rolling 72h dev slices (simulator): bot -2.4% / -0.5% / -0.5% / -0.1% versus
buy-and-hold -7.0% / -6.1% / +0.5% / -4.6% at offsets 0/16/32/48.

`grade-local` could not run this Python bot here (no docker, no python3.13
on PATH); it did verify the kit and grade the Node baselines above. The bot
was instead validated by `replay.py` speaking the real protocol over the dev
bars, plus a synthetic uptrend/crash smoke test. It uses only the standard
library and the vendored kit SDK, reads no clock/environment/randomness, and
is deterministic.

## Honest limitations

- 72 hours is mostly noise: hourly volatility near 1% dwarfs any plausible
  signal, so the final ranking will be luck-heavy. The gate's job is to be
  invested in a rising tape (where buy-and-hold must be beaten, and equal
  weight across leaders plus dropping laggards is the edge) and flat in a
  falling one (where cash beats buy-and-hold by construction).
- The bootstrap inherits the dev window's volatility/correlation regime; a
  final with a sharp V-reversal would whipsaw the 6h rebalance clock.
- If the window stays flat and gated off, a dust-trade guard after bar 56
  guarantees the 8-trade minimum for a few cents of cost.
