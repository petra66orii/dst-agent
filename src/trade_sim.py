"""Trade simulator ("time machine"): replay a trade over thousands of possible futures.

Builds price paths by block-bootstrapping the ticker's own historical daily
returns (keeps fat tails and some volatility clustering, makes no normal-curve
assumption), then plays a stop-loss / take-profit / time-exit trade on each path.

It answers "what are the odds and what does a bad case cost?", not "what will
happen". The future is only sampled from the past, so a regime change the past
never showed will not appear.

    python -m src.trade_sim NVDA --stop 8 --target 15 --days 20 --capital 500 --risk 2
    python -m src.trade_sim NVDA --json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass
class TradeSpec:
    stop_pct: float = 8.0       # exit if price closes this % below entry (0 = no stop)
    target_pct: float = 15.0    # exit if price closes this % above entry (0 = no target)
    days: int = 20              # max holding period in trading days
    cost_bps: float = 10.0      # round-trip cost: commission + spread + slippage, basis points
    side: str = "long"          # "long" or "short"


def block_bootstrap_paths(returns: np.ndarray, days: int, n_paths: int,
                          block: int = 5, seed: int | None = 42) -> np.ndarray:
    """(n_paths, days) array of simulated daily log returns, sampled in contiguous blocks."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < block + 1:
        raise ValueError("not enough return history to simulate")
    rng = np.random.default_rng(seed)
    n_blocks = -(-days // block)
    starts = rng.integers(0, len(r) - block + 1, size=(n_paths, n_blocks))
    idx = (starts[..., None] + np.arange(block)).reshape(n_paths, -1)[:, :days]
    return r[idx]


def play_trade(log_paths: np.ndarray, spec: TradeSpec) -> dict:
    """Run the exit rules on each path. Returns per-path outcomes as arrays."""
    sign = 1.0 if spec.side == "long" else -1.0
    price = np.exp(np.cumsum(log_paths, axis=1))           # price relative to entry
    pnl = sign * (price - 1.0)                              # trade return before costs
    n, days = pnl.shape
    hit_stop = pnl <= -spec.stop_pct / 100 if spec.stop_pct > 0 else np.zeros_like(pnl, bool)
    hit_tgt = pnl >= spec.target_pct / 100 if spec.target_pct > 0 else np.zeros_like(pnl, bool)
    hit = hit_stop | hit_tgt
    first = np.where(hit.any(axis=1), hit.argmax(axis=1), days - 1)
    rows = np.arange(n)
    exit_ret = pnl[rows, first] - spec.cost_bps / 10_000
    reason = np.where(hit_tgt[rows, first], "target",
                      np.where(hit_stop[rows, first], "stop", "time"))
    # worst point reached before exit (drawdown you'd have to sit through)
    mask = np.arange(days)[None, :] <= first[:, None]
    worst = np.where(mask, pnl, np.inf).min(axis=1)
    return {"ret": exit_ret, "reason": reason, "held": first + 1, "worst": worst}


def summarise(out: dict, capital: float, risk_pct: float, spec: TradeSpec) -> dict:
    ret, reason = out["ret"], out["reason"]
    wins, losses = ret[ret > 0], ret[ret <= 0]
    p_win = float((ret > 0).mean())
    avg_win = float(wins.mean()) if len(wins) else 0.0
    avg_loss = float(-losses.mean()) if len(losses) else 0.0
    q05 = float(np.percentile(ret, 5))
    cvar = float(ret[ret <= q05].mean())

    # Kelly fraction for a win/loss bet, then quarter-Kelly (full Kelly is far too aggressive
    # when the odds themselves are estimates).
    b = avg_win / avg_loss if avg_loss > 0 else 0.0
    kelly = (p_win - (1 - p_win) / b) if b > 0 else 0.0
    kelly = max(kelly, 0.0)

    # Fixed-risk sizing: lose at most risk_pct of capital if the stop is hit (after costs).
    stop_loss = (spec.stop_pct / 100 if spec.stop_pct > 0 else abs(q05)) + spec.cost_bps / 10_000
    risk_size = capital * (risk_pct / 100) / stop_loss if stop_loss > 0 else 0.0
    size = min(risk_size, capital * kelly / 4, capital)

    pct = lambda x: round(100 * x, 2)  # noqa: E731
    return {
        "paths": int(len(ret)),
        "p_win": pct(p_win),
        "p_target": pct((reason == "target").mean()),
        "p_stop": pct((reason == "stop").mean()),
        "p_time_exit": pct((reason == "time").mean()),
        "expected_return_pct": pct(ret.mean()),
        "median_return_pct": pct(np.median(ret)),
        "avg_win_pct": pct(avg_win),
        "avg_loss_pct": pct(-avg_loss),
        "bad_case_5pct": pct(q05),
        "avg_of_worst_5pct": pct(cvar),
        "best_case_95pct": pct(np.percentile(ret, 95)),
        "avg_days_held": round(float(out["held"].mean()), 1),
        "median_worst_dip_pct": pct(np.median(out["worst"])),
        "kelly_fraction": round(kelly, 3),
        "suggested_position": round(size, 2),
        "suggested_position_reason": (
            "smaller of: risk-budget size, quarter-Kelly, capital" if kelly > 0
            else "0: the simulated edge is negative, the maths says don't take it"),
        "expected_profit_on_position": round(size * float(ret.mean()), 2),
    }


def simulate(closes: pd.Series, spec: TradeSpec, n_paths: int = 10_000,
             lookback_days: int = 750, capital: float = 500.0, risk_pct: float = 2.0,
             seed: int | None = 42) -> dict:
    s = closes.dropna().iloc[-(lookback_days + 1):]
    logret = np.diff(np.log(s.to_numpy(dtype=float)))
    paths = block_bootstrap_paths(logret, spec.days, n_paths, seed=seed)
    result = summarise(play_trade(paths, spec), capital, risk_pct, spec)
    result["history_days_used"] = int(len(logret))
    result["last_close"] = round(float(s.iloc[-1]), 4)
    result["spec"] = asdict(spec)
    result["stop_pct_effective"] = spec.stop_pct if spec.stop_pct > 0 else abs(result["bad_case_5pct"])
    return result


def verdict(sim: dict, hold: dict | None) -> str:
    ev = sim["expected_return_pct"]
    if ev <= 0:
        return "NEGATIVE EDGE: the trade loses money on average after costs. Skip it."
    if hold is not None and ev <= hold["expected_return_pct"]:
        return ("POSITIVE but no better than just holding the benchmark for the same days. "
                "Not worth the single-stock risk.")
    if sim["avg_of_worst_5pct"] < -2 * sim["stop_pct_effective"]:
        return "POSITIVE edge but the tail is ugly: gaps can blow through the stop."
    return "POSITIVE edge vs the benchmark in simulation. Paper-trade it first."


def render(ticker: str, sim: dict, hold: dict | None, bench: str) -> str:
    s = sim["spec"]
    lines = [
        f"Trade simulator: {s['side'].upper()} {ticker} @ {sim['last_close']}",
        f"Rules: stop -{s['stop_pct']}%  target +{s['target_pct']}%  max {s['days']} days  "
        f"costs {s['cost_bps']}bps   ({sim['paths']:,} paths from {sim['history_days_used']} days of history)",
        "",
        f"  Win chance            {sim['p_win']}%",
        f"  Hits target / stop    {sim['p_target']}% / {sim['p_stop']}%  (time exit {sim['p_time_exit']}%)",
        f"  Expected return       {sim['expected_return_pct']}%   (median {sim['median_return_pct']}%)",
        f"  Average win / loss    {sim['avg_win_pct']}% / {sim['avg_loss_pct']}%",
        f"  Bad case (1 in 20)    {sim['bad_case_5pct']}%   avg of worst 5%: {sim['avg_of_worst_5pct']}%",
        f"  Good case (1 in 20)   {sim['best_case_95pct']}%",
        f"  Typical dip en route  {sim['median_worst_dip_pct']}%   avg days held {sim['avg_days_held']}",
    ]
    if hold is not None:
        lines.append(f"  {bench} held same days  {hold['expected_return_pct']}% expected")
    lines += [
        "",
        f"  Position size         {sim['suggested_position']}  ({sim['suggested_position_reason']})",
        f"  Expected profit       {sim['expected_profit_on_position']}",
        "",
        "Verdict: " + verdict(sim, hold),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ticker")
    ap.add_argument("--stop", type=float, default=8.0, help="stop-loss %% (0 = none)")
    ap.add_argument("--target", type=float, default=15.0, help="take-profit %% (0 = none)")
    ap.add_argument("--days", type=int, default=20, help="max holding days")
    ap.add_argument("--side", choices=["long", "short"], default="long")
    ap.add_argument("--cost-bps", type=float, default=10.0)
    ap.add_argument("--capital", type=float, default=500.0)
    ap.add_argument("--risk", type=float, default=2.0, help="%% of capital to risk on the stop")
    ap.add_argument("--paths", type=int, default=10_000)
    ap.add_argument("--lookback", type=int, default=750, help="trading days of history to sample")
    ap.add_argument("--benchmark", default=None, help="default: BENCHMARK setting (QQQ)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    from .market_data import get_closes
    try:
        from .settings import BENCHMARK as default_bench
    except Exception:  # settings may need env; fall back quietly
        default_bench = "QQQ"
    bench = a.benchmark or default_bench
    ticker = a.ticker.upper()

    closes = get_closes([ticker, bench], period="5y")
    if ticker not in closes or closes[ticker].dropna().empty:
        print(f"No price data for {ticker}", file=sys.stderr)
        return 1
    spec = TradeSpec(a.stop, a.target, a.days, a.cost_bps, a.side)
    sim = simulate(closes[ticker], spec, a.paths, a.lookback, a.capital, a.risk)
    hold = None
    if bench in closes and ticker != bench:
        hold = simulate(closes[bench], TradeSpec(0, 0, a.days, a.cost_bps, "long"),
                        a.paths, a.lookback, a.capital, a.risk)
    if a.json:
        print(json.dumps({"ticker": ticker, "benchmark": bench, "trade": sim,
                          "benchmark_hold": hold, "verdict": verdict(sim, hold)}, indent=2))
    else:
        print(render(ticker, sim, hold, bench))
    return 0


if __name__ == "__main__":
    sys.exit(main())
