"""Offline tests for the trade simulator and backtest (synthetic data only)."""
import numpy as np
import pandas as pd

from src import backtest, market_data, trade_sim


def _prices(n=800, drift=0.0005, vol=0.02, seed=1, start=100.0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.Series(start * np.exp(np.cumsum(rng.normal(drift, vol, n))), index=idx)


def test_bootstrap_shape_and_values_come_from_history():
    r = np.array([0.01, -0.02, 0.03, 0.0, 0.015, -0.01, 0.02])
    p = trade_sim.block_bootstrap_paths(r, days=12, n_paths=50, block=3)
    assert p.shape == (50, 12)
    assert set(np.round(p.ravel(), 6)) <= set(np.round(r, 6))


def test_exit_rules_stop_target_time():
    spec = trade_sim.TradeSpec(stop_pct=5, target_pct=10, days=3, cost_bps=0)
    paths = np.log(np.array([
        [1.12, 1.0, 1.0],     # target on day 1
        [0.94, 1.5, 1.0],     # stop on day 1 (before the rally)
        [1.01, 1.01, 0.99],   # time exit
    ]))
    out = trade_sim.play_trade(paths, spec)
    assert list(out["reason"]) == ["target", "stop", "time"]
    assert list(out["held"]) == [1, 1, 3]
    assert abs(out["ret"][0] - 0.12) < 1e-9


def test_short_side_flips_pnl():
    spec = trade_sim.TradeSpec(stop_pct=0, target_pct=0, days=1, cost_bps=0, side="short")
    out = trade_sim.play_trade(np.log(np.array([[0.9]])), spec)
    assert abs(out["ret"][0] - 0.1) < 1e-9


def test_negative_edge_gives_zero_position():
    s = _prices(drift=-0.003, seed=3)
    sim = trade_sim.simulate(s, trade_sim.TradeSpec(), n_paths=2000)
    assert sim["expected_return_pct"] < 0
    assert sim["suggested_position"] == 0
    assert "NEGATIVE" in trade_sim.verdict(sim, None)


def test_position_never_exceeds_capital_and_probabilities_sum():
    sim = trade_sim.simulate(_prices(drift=0.002, seed=4), trade_sim.TradeSpec(),
                             n_paths=2000, capital=500, risk_pct=50)
    assert 0 <= sim["suggested_position"] <= 500
    total = sim["p_target"] + sim["p_stop"] + sim["p_time_exit"]
    assert abs(total - 100) < 0.05


def test_vectorised_score_matches_live_scoring():
    s, b = _prices(seed=5), _prices(seed=6)
    vec = backtest.trend_scores(s, b)
    live = market_data.score_momentum(market_data.price_features(s, b))
    assert abs(vec.iloc[-1] - live) < 1e-3


def test_backtest_reports_all_three_legs():
    s, b = _prices(seed=7), _prices(seed=8)
    r = backtest.backtest(s, b, threshold=0.25, cost_bps=10)
    assert r["strategy"] and r["buy_and_hold"] and r["benchmark"]
    assert isinstance(backtest.verdict(r), str)
