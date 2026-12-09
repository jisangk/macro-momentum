"""Tests for src/robustness.py. Run: pytest -q"""
import numpy as np
import pandas as pd
import pytest

from robustness import SURVEY, directional_by_market, growth_signals, lead_lag, market_returns


def test_directional_by_market_timing_and_size():
    idx = pd.date_range("2000-01-31", periods=40, freq=pd.offsets.MonthEnd())
    rng = np.random.default_rng(0)
    ret = pd.DataFrame({"m": rng.standard_normal(40) * 0.03}, index=idx)
    sig = pd.DataFrame({"m": -1.0}, index=idx)
    out = directional_by_market(sig, ret)["m"]
    t = idx[35]                                   # first month with 36 returns
    vol = ret["m"].iloc[:36].std() * np.sqrt(12)
    assert out.index[0] == idx[36]                # set at t, earned in t+1
    assert out.iloc[0] == pytest.approx(-0.10 / vol * ret["m"].loc[idx[36]])


def test_lead_lag_finds_lead():
    idx = pd.MultiIndex.from_product([pd.date_range("2000-01-31", periods=200, freq=pd.offsets.MonthEnd()), ["US"]],
                                     names=["month_end", "country"])
    a = pd.Series(np.random.default_rng(0).standard_normal(200), index=idx)
    b = a.groupby(level="country").shift(2)       # b repeats a two months later
    ll = lead_lag(a, b)
    assert ll.idxmax() == 2 and ll[2] == pytest.approx(1.0)


def test_growth_signals_sources():
    g = growth_signals()
    assert set(g.index.get_level_values("country")) == set(SURVEY)
    first = g.dropna(subset=["survey_z"]).reset_index().groupby("country").month_end.min()
    assert first["US"] < first["EA"] < first["GB"]          # Phil SPF, then ECB SPF, then HM Treasury


def test_market_returns_columns():
    r = market_returns()
    assert list(r.columns) == ["equities:US", "equities:GB", "equities:EA", "currencies:GB", "currencies:EA"]
