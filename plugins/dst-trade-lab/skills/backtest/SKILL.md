---
name: backtest
description: >-
  Backtests DST Agent's trend signal on real price history with trading costs
  and no look-ahead, against buy-and-hold of the stock and of the benchmark
  (QQQ). Reports CAGR, Sharpe, max drawdown, time in market and a verdict on
  whether the signal adds value. Use when the user asks "does the signal
  work", "backtest X", "would this have made money", "is the agent any good on
  NVDA", or wants to tune the Buy threshold.
argument-hint: "TICKER [TICKER ...] [--years 5 --threshold 0.25]"
---

# backtest

Run from the dst-agent repository root.

```bash
python -m src.backtest NVDA
python -m src.backtest $(python -c "import json;print(' '.join(json.load(open('data/stocks.json'))))")
python -m src.backtest AMD --years 8 --threshold 0.5 --cost-bps 15 --json
```

It rebuilds the same trend score as `src/market_data.score_momentum` for every
past day, holds the stock while score >= threshold, enters at the next day's
close, and charges `--cost-bps` on every switch.

## How to report

- Lead with the verdict line, then the table (CAGR, Sharpe, max drawdown).
- Name the trade-off honestly: a signal that cuts drawdowns but lags the
  benchmark is a risk filter, not a money-maker.
- Trying many thresholds and picking the best is curve-fitting. If the user
  tunes, test the chosen value on a different period (`--years`) before trusting it.
- This covers only the trend part (50% of the live score). Insider and news
  inputs have no clean history to replay; use `python -m src.scorecard` for
  how the full live signal has done since it started logging.
