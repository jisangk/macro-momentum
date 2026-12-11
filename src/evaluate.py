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


# First year of return data in the paper, by market (the paper's exhibit of markets and data sources, as supplied by
# the team on 11 Dec 2026). None = the paper does not trade that market. EA = the paper's "Europe (Euribor)" row.
PAPER_MARKET_START = {
    "AU": (1970, 1986, 1972, 1989), "CA": (1970, 1970, 1972, 1991), "DK": (1980, 1985, None, None),
    "FR": (1970, None, None, None), "DE": (1970, 1970, 1971, None), "HK": (1980, None, None, None),
    "IT": (1970, None, None, None), "JP": (1970, 1980, 1971, None), "NL": (1970, None, None, None),
    "NZ": (1988, None, 1978, 1991), "ES": (1970, None, None, None), "SE": (1980, 1987, 1978, None),
    "CH": (1975, 1981, 1971, 1991), "GB": (1970, 1970, 1971, 1988), "US": (1970, 1970, None, 1987),
    "EA": (None, None, None, 1989)}                # order: equities, bonds, currencies, short_rates
PAPER_MARKET_SOURCE = ("Bloomberg", "Bloomberg, Datastream", "Citi, Reuters", "IFS")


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


def alpha_fit(y, X, lags=6, names=("TSMOM", "XSMOM")):
    """The statsmodels fit behind `alpha_regression`, for regression tables (stargazer).
    Returns are multiplied by 1200, so the constant ("Alpha") is in % a year; the betas do not change.
    The benchmark columns are renamed to `names`, so that fits with different benchmarks share table rows."""
    X = pd.DataFrame(X)
    d = pd.concat([y.rename("y"), X], axis=1).dropna() * 1200
    d.columns = ["y"] + list(names)[:X.shape[1]]
    exog = sm.add_constant(d.drop(columns="y")).rename(columns={"const": "Alpha"})
    return sm.OLS(d["y"], exog).fit(cov_type="HAC", cov_kwds={"maxlags": lags})


def alpha_regression(y, X, lags=6, level=0.95):
    """OLS of y on X (both monthly). Newey-West (HAC) standard errors with `lags` lags.
    Returns a Series: alpha (annualised, decimal), its standard error, t-stat and `level` confidence interval
    (normal approximation, as the HAC errors are asymptotic), each beta and its t-stat, R^2, months."""
    X = pd.DataFrame(X)
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    fit = sm.OLS(d["y"], sm.add_constant(d[X.columns])).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    lo, hi = fit.conf_int(alpha=1 - level).loc["const"]
    out = {"alpha": fit.params["const"] * 12, "se_alpha": fit.bse["const"] * 12, "t_alpha": fit.tvalues["const"],
           "ci_low": lo * 12, "ci_high": hi * 12}
    for c in X.columns:
        out[f"b_{c}"] = fit.params[c]
        out[f"t_{c}"] = fit.tvalues[c]
    out.update({"r2": fit.rsquared, "months": int(fit.nobs)})
    return pd.Series(out)


# --------------------------------------------------------------------------- extension (notebooks 02 and 03)
SAMPLES = {"1990-2016": PERIODS["1990-2016"], "2017-2026 (OOS)": PERIODS["2017-2026 (OOS)"],
           "1990-2026": ("1990-01-31", "2026-12-31")}
# Benchmarks per macro series: asset-class composites use their own asset class; the rest use the default pair.
BENCH_OWN = {"equities": ["equities_TSMOM", "equities_XSMOM"], "equities_ex_risk": ["equities_TSMOM", "equities_XSMOM"],
             "currencies": ["currencies_TSMOM", "currencies_XSMOM"],
             "currencies_ex_risk": ["currencies_TSMOM", "currencies_XSMOM"],
             "bonds": ["bonds_TSMOM", "bonds_XSMOM"], "bonds_ex_risk": ["bonds_TSMOM", "bonds_XSMOM"],
             "short_rates": ["short_rates_TSMOM", "short_rates_XSMOM"],
             "short_rates_ex_risk": ["short_rates_TSMOM", "short_rates_XSMOM"]}
DEFAULT_OWN = ("ALL_TSMOM", "ALL_XSMOM")
BENCH_AQR = {"equities": ["TSMOM_EQ", "MOM_EQ"], "equities_ex_risk": ["TSMOM_EQ", "MOM_EQ"],
             "currencies": ["TSMOM_FX", "MOM_FX"], "currencies_ex_risk": ["TSMOM_FX", "MOM_FX"],
             # AQR's fixed-income factors cover government bond futures; used for both rate asset classes
             "bonds": ["TSMOM_FI", "MOM_FI"], "bonds_ex_risk": ["TSMOM_FI", "MOM_FI"],
             "short_rates": ["TSMOM_FI", "MOM_FI"], "short_rates_ex_risk": ["TSMOM_FI", "MOM_FI"]}
DEFAULT_AQR = ("TSMOM", "MOM_AA")


def extension_inputs():
    """Macro momentum series Y, own price momentum PM, AQR factors: the inputs of the alpha regressions."""
    from portfolio import build, build_price_momentum
    from aqr import load_aqr
    macro = build().returns
    macro_ex = build(themes=["business_cycle", "trade", "monetary"]).returns       # no risk sentiment
    pm, _ = build_price_momentum()
    Y = pd.DataFrame({
        "aggregate": macro["ALL", "ALL", "ALL"],
        "aggregate_ex_risk": macro_ex["ALL", "ALL", "ALL"],
        "business_cycle": macro["ALL", "business_cycle", "ALL"],
        "trade": macro["ALL", "trade", "ALL"],
        "risk_sentiment": macro["ALL", "risk_sentiment", "ALL"],
        "equities": macro["equities", "ALL", "ALL"],
        "equities_ex_risk": macro_ex["equities", "ALL", "ALL"],
        "currencies": macro["currencies", "ALL", "ALL"],
        "currencies_ex_risk": macro_ex["currencies", "ALL", "ALL"],
        "monetary": macro["ALL", "monetary", "ALL"],
        "bonds": macro["bonds", "ALL", "ALL"],
        "bonds_ex_risk": macro_ex["bonds", "ALL", "ALL"],
        "short_rates": macro["short_rates", "ALL", "ALL"],
        "short_rates_ex_risk": macro_ex["short_rates", "ALL", "ALL"],
    })
    PM = pd.DataFrame({f"{a}_{s}": pm[a, s] for a, s in pm.columns})
    return Y, PM, load_aqr()


def alpha_table(Y, X, bench, default, samples=None):
    """alpha_regression for every column of Y and every sample. Alpha and its interval in % a year.
    Benchmark betas are renamed b_TS / b_XS (first and second benchmark)."""
    samples = samples or SAMPLES
    rows = {}
    for y in Y.columns:
        cols = bench.get(y, list(default))
        for name, (a, b) in samples.items():
            d = pd.concat([Y[y], X[cols]], axis=1).loc[a:b]
            out = alpha_regression(d[y], d[cols])
            out.index = [i.replace(cols[0], "TS").replace(cols[1], "XS") for i in out.index]
            out["benchmarks"] = " + ".join(cols)
            rows[(y, name)] = out
    t = pd.DataFrame(rows).T
    for c in ["alpha", "se_alpha", "ci_low", "ci_high"]:
        t[c] = t[c].astype(float) * 100
    num = [c for c in t.columns if c != "benchmarks"]
    t[num] = t[num].astype(float)
    return t


# --------------------------------------------------------------------------- extension 3: signal decay
DECAY_SAMPLE = ("1993-01-31", "2016-12-31")     # same months for every delay up to 24 (signals start 1990-02)


def decay_table(delays=(0, 1, 2, 3, 4, 5, 6, 9, 12, 18, 24), sample=DECAY_SAMPLE):
    """Extension 3: trade on signals that are n months old (portfolio.build(delay=n)).
    One row per delay: Sharpe ratio of the aggregate, the aggregate without risk sentiment and the four themes, and
    the alpha (% a year, with t-stat) of the two aggregates against own TSMOM + XSMOM (never delayed)."""
    from portfolio import build, build_price_momentum
    pm, _ = build_price_momentum()
    bench = pd.DataFrame({"TSMOM": pm["ALL", "TSMOM"], "XSMOM": pm["ALL", "XSMOM"]})
    a, b = sample
    rows = {}
    for n in delays:
        R = build(delay=n).returns
        Rx = build(delay=n, themes=["business_cycle", "trade", "monetary"]).returns
        series = {"aggregate": R["ALL", "ALL", "ALL"], "aggregate_ex_risk": Rx["ALL", "ALL", "ALL"],
                  "business_cycle": R["ALL", "business_cycle", "ALL"], "trade": R["ALL", "trade", "ALL"],
                  "monetary": R["ALL", "monetary", "ALL"], "risk_sentiment": R["ALL", "risk_sentiment", "ALL"]}
        row = {("sharpe", k): stats(v.loc[a:b])["sharpe"] for k, v in series.items()}
        for k in ["aggregate", "aggregate_ex_risk"]:
            d = pd.concat([series[k], bench], axis=1).loc[a:b]
            out = alpha_regression(d.iloc[:, 0], d.iloc[:, 1:])
            row[("alpha", k)], row[("t_alpha", k)] = out["alpha"] * 100, out["t_alpha"]
        rows[n] = row
    t = pd.DataFrame(rows).T
    t.columns = pd.MultiIndex.from_tuples(t.columns)
    t.index.name = "delay_months"
    return t
