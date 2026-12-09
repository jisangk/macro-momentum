"""Performance statistics, the paper's reference numbers, and alpha regressions.

    from evaluate import perf_table, PERIODS, PAPER_EXHIBIT3, alpha_regression
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm

PERIODS = {
    "1990s": ("1990-01-31", "1999-12-31"),
    "2000s": ("2000-01-31", "2009-12-31"),
    "2010-2016": ("2010-01-31", "2016-12-31"),
    "1990-2016": ("1990-01-31", "2016-12-31"),
    "2017-2026 (OOS)": ("2017-01-31", "2026-12-31"),
    "Full": ("1900-01-31", "2100-12-31"),
}

# Exhibit 3 of Brooks (2017): annualised excess return in %, 10% target volatility. Full period also gives Sharpe.
PAPER_EXHIBIT3 = pd.DataFrame(
    {"equities": [10.1, 6.6, 5.1, 8.2], "currencies": [9.9, 3.3, 4.4, 6.8], "bonds": [6.1, 6.6, 0.9, 5.6],
     "short_rates": [6.9, 15.1, 2.2, 8.8], "business_cycle": [7.6, 8.3, 2.2, 6.2], "trade": [5.7, 6.3, 6.9, 6.5],
     "monetary": [9.8, 11.0, 6.3, 9.8], "risk_sentiment": [8.5, 14.8, -1.5, 8.8],
     "aggregate": [14.1, 15.4, 6.5, 13.0]},
    index=["1990s", "2000s", "2010-2016", "1970-2016"])
PAPER_FULL_SHARPE = pd.Series({"equities": 0.7, "currencies": 0.6, "bonds": 0.5, "short_rates": 0.8,
                               "business_cycle": 0.5, "trade": 0.6, "monetary": 0.9, "risk_sentiment": 0.7,
                               "aggregate": 1.2})


def stats(r):
    """Annualised mean and volatility (decimals), Sharpe, t-stat of the mean (= Sharpe x sqrt(years)), months."""
    r = r.dropna()
    n = len(r)
    if n < 12:
        return pd.Series({"ann_ret": np.nan, "ann_vol": np.nan, "sharpe": np.nan, "t_stat": np.nan, "months": n})
    mu, sd = r.mean() * 12, r.std() * np.sqrt(12)
    sr = mu / sd
    return pd.Series({"ann_ret": mu, "ann_vol": sd, "sharpe": sr, "t_stat": sr * np.sqrt(n / 12), "months": n})


def perf_table(returns, periods=None, stat="ann_ret"):
    """One statistic for each column of `returns` (rows) and each period (columns)."""
    periods = periods or PERIODS
    out = {}
    for name, (a, b) in periods.items():
        sub = returns.loc[(returns.index >= a) & (returns.index <= b)]
        out[name] = sub.apply(lambda c: stats(c)[stat])
    return pd.DataFrame(out)


def alpha_regression(y, X, lags=6):
    """OLS of y on X (both monthly). Newey-West (HAC) standard errors with `lags` lags.
    Returns a Series: alpha (annualised, decimal), its t-stat, each beta and its t-stat, R^2, months."""
    X = pd.DataFrame(X)
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    fit = sm.OLS(d["y"], sm.add_constant(d[X.columns])).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    out = {"alpha": fit.params["const"] * 12, "t_alpha": fit.tvalues["const"]}
    for c in X.columns:
        out[f"b_{c}"] = fit.params[c]
        out[f"t_{c}"] = fit.tvalues[c]
    out.update({"r2": fit.rsquared, "months": int(fit.nobs)})
    return pd.Series(out)
