"""Backtest the agent's trend signal on real history, with costs and no look-ahead.

Rebuilds the same trend score as `market_data.score_momentum` for every past
day, goes long when score >= threshold (flat otherwise), trades at the NEXT
day's close, and charges costs on every position change. Compares against
buy-and-hold of the ticker and of the benchmark.

    python -m src.backtest NVDA
    python -m src.backtest NVDA AMD MSFT --years 5 --threshold 0.25 --json
"""
from __future__ import annotations

import argparse
import json
import sys

import numpy as np
import pandas as pd


def trend_scores(close: pd.Series, bench: pd.Series) -> pd.Series:
    """Vectorised score_momentum(price_features(...)) for every day."""
    s = close.dropna()
    b = bench.reindex(s.index).ffill()
    rel = (s / s.shift(20) - 1) - (b / b.shift(20) - 1)
    rel_score = (rel * 100 / 10).clip(-1, 1)
    ma50, ma200 = s.rolling(50).mean(), s.rolling(200).mean()
    reg50 = np.where(s > ma50, 0.5, -0.5)
    reg200 = np.where(s > ma200, 0.5, -0.5)
    regime = np.where(ma200.notna(), reg50 + reg200, reg50 * 2)
    score = 0.6 * rel_score + 0.4 * regime
    score[ma50.isna() | rel.isna()] = np.nan
    return score.round(3)


def _stats(daily: pd.Series) -> dict:
    daily = daily.dropna()
    if daily.empty:
        return {}
    equity = (1 + daily).cumprod()
    years = len(daily) / 252
    cagr = equity.iloc[-1] ** (1 / years) - 1 if years > 0 else 0.0
    vol = daily.std() * np.sqrt(252)
    dd = (equity / equity.cummax() - 1).min()
    return {
        "total_return_pct": round(100 * (equity.iloc[-1] - 1), 2),
        "cagr_pct": round(100 * cagr, 2),
        "volatility_pct": round(100 * vol, 2),
        "sharpe": round(daily.mean() / daily.std() * np.sqrt(252), 2) if daily.std() > 0 else 0.0,
        "max_drawdown_pct": round(100 * dd, 2),
    }


def backtest(close: pd.Series, bench: pd.Series, threshold: float = 0.25,
             cost_bps: float = 10.0) -> dict:
    s = close.dropna()
    b = bench.reindex(s.index).ffill()
    score = trend_scores(s, b)
    # signal known at close t -> position held from close t+1 (no look-ahead)
    pos = (score >= threshold).astype(float).where(score.notna()).shift(1).fillna(0.0)
    ret = s.pct_change().fillna(0.0)
    trades = pos.diff().abs().fillna(pos.iloc[0])
    strat = pos.shift(1).fillna(0.0) * ret - trades.shift(1).fillna(0.0) * cost_bps / 10_000
    start = score.first_valid_index()
    strat, hold, bhold = strat.loc[start:], ret.loc[start:], b.pct_change().loc[start:]
    return {
        "period": f"{start.date()} to {s.index[-1].date()}",
        "days": int(len(strat)),
        "time_in_market_pct": round(100 * float(pos.loc[start:].mean()), 1),
        "round_trips": int(trades.loc[start:].sum() // 2),
        "strategy": _stats(strat),
        "buy_and_hold": _stats(hold),
        "benchmark": _stats(bhold),
        "today_score": None if pd.isna(score.iloc[-1]) else float(score.iloc[-1]),
    }


def verdict(r: dict) -> str:
    st, bh, bm = r["strategy"], r["buy_and_hold"], r["benchmark"]
    if not st:
        return "not enough data"
    beats_bm = st["cagr_pct"] > bm.get("cagr_pct", -1e9)
    smoother = st["max_drawdown_pct"] > bh.get("max_drawdown_pct", -1e9)
    if beats_bm and st["sharpe"] > bh.get("sharpe", 0):
        return "signal added value here (beat the benchmark with better risk-adjusted return)"
    if smoother and not beats_bm:
        return "signal cut drawdowns but lagged the benchmark: a risk filter, not an edge"
    return "signal did NOT add value here: holding the benchmark was better"


def render(ticker: str, r: dict, bench: str) -> str:
    def row(name, d):
        return (f"  {name:<14}{d.get('cagr_pct', 0):>8}%{d.get('sharpe', 0):>8}"
                f"{d.get('max_drawdown_pct', 0):>9}%{d.get('total_return_pct', 0):>10}%")
    return "\n".join([
        f"Backtest: {ticker} trend signal  ({r['period']}, {r['days']} days)",
        f"  in market {r['time_in_market_pct']}% of the time, {r['round_trips']} round trips",
        f"  {'':<14}{'CAGR':>9}{'Sharpe':>8}{'MaxDD':>10}{'Total':>11}",
        row("Signal", r["strategy"]),
        row(f"Hold {ticker}", r["buy_and_hold"]),
        row(f"Hold {bench}", r["benchmark"]),
        f"  Today's score: {r['today_score']}",
        "  Verdict: " + verdict(r),
    ])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--threshold", type=float, default=0.25)
    ap.add_argument("--cost-bps", type=float, default=10.0)
    ap.add_argument("--benchmark", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    from .market_data import get_closes
    try:
        from .settings import BENCHMARK as default_bench
    except Exception:
        default_bench = "QQQ"
    bench = a.benchmark or default_bench
    tickers = [t.upper() for t in a.tickers]
    closes = get_closes(tickers + [bench], period=f"{a.years}y")
    if bench not in closes:
        print(f"No data for benchmark {bench}", file=sys.stderr)
        return 1
    out = {}
    for t in tickers:
        if t not in closes or closes[t].dropna().shape[0] < 260:
            print(f"{t}: not enough history", file=sys.stderr)
            continue
        out[t] = backtest(closes[t], closes[bench], a.threshold, a.cost_bps)
        out[t]["verdict"] = verdict(out[t])
        if not a.json:
            print(render(t, out[t], bench) + "\n")
    if a.json:
        print(json.dumps({"benchmark": bench, "results": out}, indent=2))
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main())
