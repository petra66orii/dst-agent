---
name: trade-sim
description: >-
  Trade simulator ("time machine"). Replays a proposed stock trade over 10,000
  possible futures built from the ticker's own price history and reports win
  chance, odds of hitting the stop or target, expected return after costs, the
  1-in-20 bad case, comparison with just holding the benchmark, and a position
  size. Use when the user asks "should I buy X", "simulate this trade", "what
  are the odds", "run the time machine on X", "how much should I put in", or
  before any trader-risk / trader-broker step.
argument-hint: "TICKER [--stop 8 --target 15 --days 20 --capital 500]"
---

# trade-sim

Run from the dst-agent repository root (needs `pip install -r requirements.txt`).

```bash
python -m src.trade_sim TICKER --stop 8 --target 15 --days 20 --capital 500 --risk 2
python -m src.trade_sim TICKER --side short --stop 6 --target 10
python -m src.trade_sim TICKER --json        # machine-readable
```

Flags: `--stop`/`--target` are % from entry (0 disables), `--days` max hold,
`--cost-bps` round-trip costs (default 10), `--capital` account size,
`--risk` % of capital lost if the stop is hit, `--lookback` days of history
sampled (default 750 ≈ 3 years), `--benchmark` (default QQQ from settings).

## How to use it

1. If the user gave no stop, target or horizon, ask once, or use the defaults
   (stop 8%, target 15%, 20 days) and say so.
2. Run it, then report in plain words: win chance, expected return vs the
   benchmark, the bad case in money on the suggested position, and the verdict.
3. Respect the verdict. If the expected return is negative or no better than
   holding the benchmark, say so plainly. Don't talk the user into the trade.
4. A "suggested position" of 0 means the simulated edge is negative.

## Limits to state when relevant

- Futures are resampled from the past: a regime the past never showed will
  not appear, so the odds are estimates, not promises.
- Stops are checked on daily closes; gaps can exit well beyond the stop. The
  "bad case" line shows how far.
- It ignores news and earnings dates. Pair it with `trader-news` and check the
  earnings date before trusting a 20-day simulation that spans one.
- It never places orders. Ordering goes through `trader-risk` then
  `trader-broker`, with the user's explicit yes.
