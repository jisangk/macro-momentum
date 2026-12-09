"""Tests for src/p2/convert_p2.py and the Person 2 data in load.py. Run: pytest -q"""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from load import load_returns, load_signals

_spec = importlib.util.spec_from_file_location(
    "convert_p2", Path(__file__).resolve().parents[1] / "src" / "p2" / "convert_p2.py")
cp2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp2)

M = lambda start, n: pd.date_range(start, periods=n, freq=pd.offsets.MonthEnd())   # noqa: E731


def test_par_bond_duration():
    # 10-year par bond, semi-annual coupons, 5% yield: (1 - 1.025^-20) / 0.05 = 7.79
    assert float(cp2.par_bond_mod_duration(5.0)) == pytest.approx(7.795, abs=0.01)
    assert float(cp2.par_bond_mod_duration(0.0)) == pytest.approx(10.0)
    assert float(cp2.par_bond_mod_duration(-0.5)) > 10          # negative yields: longer duration, no error


def test_yield_bond_return():
    idx = M("2000-01-31", 3)
    y = pd.Series([5.0, 5.0, 6.0], index=idx)
    cash = pd.Series([3.0, 3.0, 3.0], index=idx)
    r = cp2.yield_bond_excess_return(y, cash)
    assert np.isnan(r.iloc[0])
    assert r.iloc[1] == pytest.approx(5 / 1200 - 3 / 1200)                     # flat yield: carry - cash
    assert r.iloc[2] == pytest.approx(5 / 1200 - 7.795 * 0.01 - 3 / 1200, abs=1e-4)   # +1pp: about -7.8%


def test_rate_future_return_and_gap():
    idx = M("2000-01-31", 4)
    p = pd.Series([95.0, 95.4, np.nan, 95.0], index=idx).dropna()     # month 3 missing in the delivery
    r = cp2.rate_future_return(p)
    assert r.loc[idx[1]] == pytest.approx(0.25 * 0.4 / 100)
    assert np.isnan(r.loc[idx[3]])            # change across the gap is missing, not a 2-month move in one month


def test_monetary_change_measures():
    idx = M("1990-01-31", 48)
    cash = pd.Series(np.arange(48, dtype=float), index=idx)            # rises 1 pp a month
    y2 = pd.Series(np.arange(48, dtype=float) * 0.5, index=idx)        # rises 0.5 pp a month
    y2[idx >= "1993-01-31"] = np.nan                                   # gap in the 2-year series
    alt = pd.Series(np.arange(48, dtype=float) * 0.25, index=idx)      # swap: 0.25 pp a month
    ch, meas = cp2.monetary_change(y2, cash, alt)
    assert meas.loc["1991-12-31"] == "3m" and ch.loc["1991-12-31"] == pytest.approx(12)
    assert meas.loc["1992-06-30"] == "2y" and ch.loc["1992-06-30"] == pytest.approx(6)
    assert meas.loc["1993-06-30"] == "2y_swap" and ch.loc["1993-06-30"] == pytest.approx(3)
    ch2, meas2 = cp2.monetary_change(y2, cash)                         # no swap: back to the 3-month rate
    assert meas2.loc["1993-06-30"] == "3m" and ch2.loc["1993-06-30"] == pytest.approx(12)


def test_pooled_z_no_look_ahead():
    rng = np.random.default_rng(0)
    idx = M("1990-01-31", 60)
    long = pd.DataFrame({"month_end": np.repeat(idx, 3), "country": list("ABC") * 60,
                         "change_pp": rng.standard_normal(180)})
    a = cp2.pooled_z(long)
    late = long.copy()
    late.loc[late.month_end > idx[40], "change_pp"] *= 10
    b = cp2.pooled_z(late)
    early = long.month_end <= idx[40]
    assert np.allclose(a[early].fillna(-1), b[early].fillna(-1))
    assert a[long.month_end < idx[23]].isna().all() and a[long.month_end >= idx[23]].notna().all()


# ------------------------------------------------------------------------------------------------ real data
def test_p2_in_loader():
    s = load_signals()
    mo = s[s.theme == "monetary"]
    assert mo.country.nunique() == 16 and mo.month_end.min() <= pd.Timestamp("1990-01-31")
    r = load_returns()
    assert {"bonds", "short_rates"} <= set(r.asset_class)
    sr = r[r.asset_class == "short_rates"]
    assert set(sr.country) == {"US", "GB", "EA", "CA", "AU", "NZ", "CH"}
    assert sr[sr.country == "EA"].month_end.min() == pd.Timestamp("1999-01-31")     # Euribor; no Euromark
    assert not r.duplicated(["month_end", "country", "asset_class"]).any()
    assert r[r.asset_class.isin(["bonds", "short_rates"])].excess_return.abs().max() < 0.15
