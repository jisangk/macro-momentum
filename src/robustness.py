"""Robustness helpers (notebook 03): survey-only vs official (IMF/OECD) growth signals.

    from robustness import growth_signals, market_returns, directional_by_market

The business-cycle growth signal (`load.load_signals`, theme bc_growth) averages every source available for a
country. Here the sources are split:
  survey    one professional-forecaster survey per market: US = Philadelphia Fed SPF, GB = HM Treasury comparison
            of independent forecasts, EA = ECB SPF
  official  average of the IMF WEO and OECD Economic Outlook change_z (the free official forecasts)
Both use `change_z` from forecasts_monthend.parquet: the 1-year change in the 12-month-ahead forecast divided by the
expanding std of that source's changes (data up to t only). Data up to month-end t only; no look-ahead.
"""
import numpy as np
import pandas as pd

from load import CLEAN, load_returns

SURVEY = {"US": "PHIL_SPF", "GB": "HMT_UK", "EA": "ECB_SPF"}
OFFICIAL = ["IMF_WEO", "OECD_EO"]
EA_EQUITY = ["DE", "FR", "IT", "NL", "ES"]     # euro-area equity market = equal-weight average of these


def growth_signals(variable="GDP"):
    """Wide table: index (month_end, country), columns survey_z, official_z, survey_pp, official_pp (raw 1-year
    change of the 12-month-ahead forecast, percentage points), survey_age, official_age (release age, months)."""
    f = pd.read_parquet(CLEAN / "p4_business_cycle/forecasts_monthend.parquet")
    f = f[(f.variable == variable) & f.country.isin(list(SURVEY))]
    sv = f[f.source == f.country.map(SURVEY)].set_index(["month_end", "country"])
    of = (f[f.source.isin(OFFICIAL)].groupby(["month_end", "country"])
          .agg(official_z=("change_z", "mean"), official_pp=("change_12m", "mean"),
               official_age=("release_age_months", "mean")))
    out = pd.concat([sv[["change_z", "change_12m", "release_age_months"]]
                     .set_axis(["survey_z", "survey_pp", "survey_age"], axis=1), of], axis=1)
    return out.sort_index()


def market_returns():
    """Monthly excess returns of the markets that match the three survey regions, wide by 'asset_class:country'.
    Equities: US, GB, and EA = equal-weight average of DE FR IT NL ES. Currencies: GB (GBP), EA (EUR); the US has
    no currency position (returns are in USD)."""
    r = load_returns()
    eq = r[r.asset_class == "equities"].pivot_table(index="month_end", columns="country", values="excess_return")
    fx = r[r.asset_class == "currencies"].pivot_table(index="month_end", columns="country", values="excess_return")
    out = pd.DataFrame({"equities:US": eq["US"], "equities:GB": eq["GB"],
                        "equities:EA": eq[EA_EQUITY].mean(axis=1, skipna=True),
                        "currencies:GB": fx["GB"], "currencies:EA": fx["EA"]})
    idx = pd.date_range(out.index.min(), out.index.max(), freq=pd.offsets.MonthEnd())
    return out.reindex(idx)


def directional_by_market(signal, returns, sign=1, target=0.10, window=36):
    """One directional position per market: sign(signal at t) x target / (36-month vol at t), earning the return
    of month t+1. `signal` and `returns` are wide with the same columns. Result dated by the return month (t+1).
    A month with no signal (or no 36-month history) holds nothing (NaN)."""
    vol = returns.rolling(window, min_periods=window).std() * np.sqrt(12)
    sig = signal.reindex(index=returns.index, columns=returns.columns)
    w = sign * np.sign(sig) * target / vol
    r = w * returns.shift(-1)
    r.index = r.index + pd.offsets.MonthEnd(1)
    return r.dropna(how="all")


def lead_lag(a, b, lags=range(-6, 7)):
    """Correlation of a(t) with b(t+k) for each k, within each country, pooled. Positive k with the highest
    correlation means b follows a (a leads by k months)."""
    out = {}
    for k in lags:
        shifted = b.groupby(level="country").shift(-k)
        d = pd.concat([a, shifted], axis=1).dropna()
        out[k] = d.iloc[:, 0].corr(d.iloc[:, 1])
    return pd.Series(out, name="corr")
