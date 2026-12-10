"""Tests for src/portfolio.py and src/evaluate.py. Run: pytest -q"""
import numpy as np
import pandas as pd
import pytest

from load import load_signals
from portfolio import (SIGNS, RiskModel, asset_returns, build, directional_weights, long_short_weights,
                       momentum_signal, portfolio_returns)
from evaluate import alpha_regression, stats

IDX = pd.date_range("2000-01-31", periods=240, freq=pd.offsets.MonthEnd())
COUNTRIES = ["AA", "BB", "CC", "DD", "EE"]


def synthetic(seed=0, predictive=0.0):
    """Long-format returns and one signal theme ('bc_growth'). If predictive > 0, the signal at t forecasts the
    equity return of t+1."""
    rng = np.random.default_rng(seed)
    sig = pd.DataFrame(rng.standard_normal((len(IDX), len(COUNTRIES))), index=IDX, columns=COUNTRIES)
    noise = pd.DataFrame(rng.standard_normal((len(IDX), len(COUNTRIES))) * 0.05, index=IDX, columns=COUNTRIES)
    ret = noise + predictive * 0.01 * sig.shift(1).fillna(0.0)
    rl = (ret.stack().rename("excess_return").rename_axis(["month_end", "country"]).reset_index()
          .assign(asset_class="equities"))
    sl = (sig.stack().rename("signal_z").rename_axis(["month_end", "country"]).reset_index()
          .assign(theme="bc_growth", is_proxy=False))
    sl["direction"] = np.sign(sl.signal_z)
    return rl, sl


# ------------------------------------------------------------------------------------------------ weights
def test_long_short_ranks_sum_to_zero_unit_std():
    s = pd.DataFrame([[3.0, 1.0, 2.0, np.nan]], columns=list("abcd"))
    elig = pd.DataFrame(True, index=s.index, columns=s.columns)
    w = long_short_weights(s, elig, vol=None, sign=1, min_assets=3)
    row = w.iloc[0]
    assert row.sum() == pytest.approx(0)
    assert row[["a", "b", "c"]].std(ddof=0) == pytest.approx(1)
    assert row["a"] > row["c"] > row["b"] and row["d"] == 0
    assert (long_short_weights(s, elig, None, sign=-1).iloc[0] == -row).all()


def test_long_short_min_assets_and_eligibility():
    s = pd.DataFrame([[3.0, 1.0, 2.0]], columns=list("abc"))
    elig = pd.DataFrame([[True, True, False]], columns=list("abc"))
    assert (long_short_weights(s, elig, None, min_assets=3).iloc[0] == 0).all()


def test_long_short_vol_adjust():
    s = pd.DataFrame([[3.0, 1.0, 2.0]], columns=list("abc"))
    elig = pd.DataFrame(True, index=s.index, columns=s.columns)
    vol = pd.DataFrame([[0.2, 0.1, 0.1]], columns=list("abc"))
    raw = long_short_weights(s, elig, None).iloc[0]
    adj = long_short_weights(s, elig, vol).iloc[0]
    assert np.allclose(adj, raw / vol.iloc[0])


def test_directional_equal_vol():
    d = pd.DataFrame([[1.0, -1.0, 1.0]], columns=list("abc"))
    elig = pd.DataFrame(True, index=d.index, columns=d.columns)
    vol = pd.DataFrame([[0.2, 0.1, 0.4]], columns=list("abc"))
    w = directional_weights(d, elig, vol, sign=-1).iloc[0]
    assert list(w) == pytest.approx([-5.0, 10.0, -2.5])
    assert (w.abs() * vol.iloc[0]).nunique() == 1          # each position carries the same volatility


def test_signs_match_paper():
    paper_depreciation = {"equities": +1, "currencies": -1, "bonds": -1, "short_rates": -1}
    assert SIGNS["trade"] == {k: -v for k, v in paper_depreciation.items()}
    assert SIGNS["bc_growth"]["equities"] == 1 and SIGNS["bc_inflation"]["equities"] == -1
    assert all(SIGNS[t]["bonds"] == -1 for t in ["bc_growth", "bc_inflation", "monetary", "risk_sentiment"])


# ------------------------------------------------------------------------------------------------ risk model
def test_eligibility_needs_full_window():
    r = pd.DataFrame({"x": np.r_[np.full(10, np.nan), np.ones(40) * 0.01]},
                     index=pd.date_range("2000-01-31", periods=50, freq=pd.offsets.MonthEnd()))
    m = RiskModel(r, window=36)
    assert not m.eligible["x"].iloc[44] and m.eligible["x"].iloc[45]      # 36th return is row 45


def test_scale_hits_target():
    rl, _ = synthetic()
    rets = asset_returns(returns_long=rl)
    m = RiskModel(rets)
    t = rets.index[100]
    w = pd.DataFrame([[1.0, -2.0, 0.5, 0.0, 1.0]], index=[t], columns=rets.columns)
    scaled = m.scale(w, 0.10)
    assert m.forecast_vol(scaled.loc[t]) == pytest.approx(0.10)


def test_returns_timing():
    idx = pd.date_range("2000-01-31", periods=3, freq=pd.offsets.MonthEnd())
    r = pd.DataFrame({"a": [0.01, 0.02, 0.03]}, index=idx)
    w = pd.DataFrame({"a": [2.0, 0.0, 0.0]}, index=idx)
    out = portfolio_returns(w, r).dropna()
    assert list(out.index) == [idx[1]] and out.iloc[0] == pytest.approx(0.04)   # held at Jan, earns Feb


def test_momentum_signal():
    r = pd.DataFrame({"a": [0.1] * 12})
    assert momentum_signal(r, 12)["a"].iloc[-1] == pytest.approx(1.1 ** 12 - 1)
    assert np.isnan(momentum_signal(r, 12)["a"].iloc[-2])


# ------------------------------------------------------------------------------------------------ full build
def test_no_look_ahead():
    """Changing returns after month T must not change any weight set at or before T."""
    rl, sl = synthetic()
    a = build(signals_long=sl, returns_long=rl)
    t_cut = IDX[150]
    rl2 = rl.copy()
    rl2.loc[rl2.month_end > t_cut, "excess_return"] *= 3
    sl2 = sl.copy()
    sl2.loc[sl2.month_end > t_cut, ["signal_z", "direction"]] *= -1
    b = build(signals_long=sl2, returns_long=rl2)
    for k in a.weights:
        pd.testing.assert_frame_equal(a.weights[k].loc[:t_cut], b.weights[k].loc[:t_cut])


def test_realised_vol_near_target_and_signal_pays():
    rl, sl = synthetic(seed=1, predictive=1.0)
    res = build(signals_long=sl, returns_long=rl)
    r = res.returns[("equities", "business_cycle", "long_short")].dropna()
    st = stats(r)
    assert 0.08 < st.ann_vol < 0.12
    assert st.t_stat > 2           # a truly predictive signal must make money
    rl0, sl0 = synthetic(seed=1, predictive=0.0)
    r0 = build(signals_long=sl0, returns_long=rl0).returns[("ALL", "ALL", "ALL")].dropna()
    assert abs(stats(r0).t_stat) < 3


def test_first_position_after_36_months():
    rl, sl = synthetic()
    res = build(signals_long=sl, returns_long=rl)
    first = res.returns[("equities", "bc_growth", "long_short")].first_valid_index()
    assert first == IDX[36]      # weights set at IDX[35] (36th return), earned in IDX[36]


def test_alpha_regression_recovers_alpha():
    rng = np.random.default_rng(0)
    x = pd.Series(rng.standard_normal(600) * 0.03)
    y = 0.005 + 0.5 * x + pd.Series(rng.standard_normal(600) * 0.01)
    out = alpha_regression(y, x.rename("x"))
    assert out.alpha == pytest.approx(0.06, abs=0.01) and out.b_x == pytest.approx(0.5, abs=0.05)


# ------------------------------------------------------------------------------------------------ real data
def test_load_signals_split_business_cycle():
    s = load_signals()
    assert {"bc_growth", "bc_inflation", "trade", "risk_sentiment"} <= set(s.theme)
    assert "business_cycle" not in set(s.theme)
    assert set(s.direction.dropna().unique()) <= {-1.0, 0.0, 1.0}
    nonrisk = s[s.theme != "risk_sentiment"].dropna(subset=["signal_z"])
    assert (np.sign(nonrisk.signal_z) == nonrisk.direction).all()


def test_alpha_confidence_interval():
    rng = np.random.default_rng(1)
    x = pd.Series(rng.standard_normal(600) * 0.03)
    y = 0.005 + 0.5 * x + pd.Series(rng.standard_normal(600) * 0.01)
    out = alpha_regression(y, x.rename("x"))
    assert out.ci_low < out.alpha < out.ci_high
    assert out.ci_high - out.alpha == pytest.approx(1.959964 * out.se_alpha, rel=1e-6)
    assert out.alpha / out.se_alpha == pytest.approx(out.t_alpha)


def test_delay_uses_older_signal():
    """delay=n trades on the signal of t-n: with a signal that forecasts only the next month, the pay-off is gone."""
    rl, sl = synthetic(seed=3, predictive=3.0)
    kw = dict(asset_classes=["equities"], themes=["business_cycle"], signals_long=sl, returns_long=rl)
    key = ("equities", "business_cycle", "long_short")
    r0, r2 = build(**kw).returns[key], build(delay=2, **kw).returns[key]
    assert stats(r0)["sharpe"] > 1.0 and abs(stats(r2)["sharpe"]) < 0.6
    # the weights of delay=2 at t are built from the signal of t-2: changing the last two signal months changes nothing
    cut = IDX[-3]
    sl2 = sl.copy()
    sl2.loc[sl2.month_end > cut, ["signal_z", "direction"]] *= -1
    w_a = build(delay=2, **kw).weights[key]
    w_b = build(delay=2, **{**kw, "signals_long": sl2}).weights[key]
    pd.testing.assert_frame_equal(w_a, w_b)
