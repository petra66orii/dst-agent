---
name: pre-trade-check
description: >-
  Full go / no-go check on one trade idea before any money moves: today's DST
  signal, the signal's backtest record on that stock, the trade simulation,
  recent news and filings, and sizing against the budget. Ends with one clear
  call: SKIP, WATCH, or PAPER-TRADE. Use when the user says "check NVDA before
  I buy", "pre-trade check", "is X a good trade right now", or "go through
  everything on X".
argument-hint: "TICKER [capital]"
---

# pre-trade-check

Run from the dst-agent repository root. Steps, in order:

1. **Signal today**:
   `python -c "from src.dst_agent import analyze_tickers; import json; print(json.dumps(analyze_tickers(['TICKER']), indent=2, default=str))"`
2. **Track record**: `python -m src.backtest TICKER`
3. **Simulation**: `python -m src.trade_sim TICKER --capital CAPITAL`
   (ask the user for stop, target and horizon if they have them).
4. **News and filings**: use the `trader-news` skill if installed, otherwise
   the radar: `python -m src.radar`. Look for an earnings date inside the
   holding window.
5. **Budget and risk**: if `trader-budget` / `trader-risk` are set up, run them
   on the simulated position size.

## The call

- **SKIP** if the simulation's expected return is ≤ 0, or ≤ holding the
  benchmark, or the backtest verdict says the signal did not add value.
- **WATCH** if the signal is Hold, or earnings fall inside the window.
- **PAPER-TRADE** only when signal is Buy, the backtest adds value, and the
  simulation beats the benchmark. Real money only after paper results beat
  QQQ over 100+ signals (the README's rule).

Give the call first, then the 3-5 numbers that drove it. Never place an order
from this skill; ordering goes through `trader-risk` then `trader-broker`,
with the user's explicit yes each time.
