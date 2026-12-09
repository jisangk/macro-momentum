"""Tests for src/load.py. Run: pytest -q"""
import numpy as np
import pandas as pd
import pytest

from load import CLEAN, load_returns


@pytest.fixture(scope="module")
def returns():
    return load_returns(), load_returns(fill_fx=False)


def test_dm_filled_1990_to_1998(returns):
    r, _ = returns
    ea = r[(r.asset_class == "currencies") & (r.country == "EA")].set_index("month_end")
    filled = ea[ea.return_basis == "spot + cash-rate differential"]
    assert len(filled) == 108
    assert filled.index.min() == pd.Timestamp("1990-01-31") and filled.index.max() == pd.Timestamp("1998-12-31")
    assert ea.loc["1999-01-31", "return_basis"] == "forward"          # no gap, no overlap at the switch


def test_only_dm_filled_and_forward_rows_unchanged(returns):
    r, r0 = returns
    filled = r[r.return_basis == "spot + cash-rate differential"]
    assert set(filled.instrument) == {"EUR"}
    keys = ["month_end", "country", "asset_class"]
    m = r0.merge(r, on=keys, suffixes=("_0", ""))
    assert len(m) == len(r0) and np.allclose(m.excess_return_0, m.excess_return)


def test_dm_fill_formula():
    """Spot return of month t compounded with the German - US cash-rate differential of month t-1."""
    t, prev = pd.Timestamp("1995-06-30"), pd.Timestamp("1995-05-31")
    fx = pd.read_parquet(CLEAN / "p3_currencies/fx_returns.parquet")
    cash = pd.read_parquet(CLEAN / "p1_equities/cash_rates.parquet").set_index(["month_end", "country"]).rate_pct
    spot = fx[(fx.currency == "EUR") & (fx.month_end == t)].spot_return.iloc[0]
    carry = (1 + cash[(prev, "DE")] / 1200) / (1 + cash[(prev, "US")] / 1200) - 1
    r = load_returns()
    got = r[(r.instrument == "EUR") & (r.month_end == t)].excess_return.iloc[0]
    assert got == pytest.approx((1 + spot) * (1 + carry) - 1)
