"""Load the team's clean data into pandas.

    import sys; sys.path.append("src")
    from load import load_signals, load_returns, panel

    sig = load_signals()            # month_end, country, theme, signal_z, is_proxy
    ret = load_returns()            # month_end, country, asset_class, excess_return
    eq = panel("equities")          # one row per month_end and country: signals at t, return of month t+1

All dates are month-ends. Countries use 2-letter codes (GB = UK, EA = euro area).
A signal dated month t uses only information available at the end of month t.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
THEMES = ["business_cycle", "trade", "monetary", "risk_sentiment"]
ASSET_CLASSES = ["equities", "currencies", "bonds", "short_rates"]


def _read(path):
    return pd.read_parquet(CLEAN / path)


def load_signals():
    """All available theme signals in long format.

    business_cycle  P4: average of the GDP and CPI forecast-change z-scores (50/50, as in the paper)
    trade           P3: 1-year change in the trade-weighted exchange rate, z-scored (positive = currency stronger)
    risk_sentiment  P1: 12-month equity excess return, z-scored
    monetary        P2: not delivered yet

    signal_z is the raw direction of each measure. The sign used for each asset class (for example, whether a
    stronger currency is bullish or bearish for that country's bonds) belongs in the portfolio code.
    """
    bc = _read("p4_business_cycle/business_cycle_signal.parquet")
    bc = (bc.groupby(["month_end", "country"])
            .agg(signal_z=("signal_z", "mean"), is_proxy=("is_proxy", "any"), n_variables=("variable", "nunique"))
            .reset_index().assign(theme="business_cycle"))
    tr = _read("p3_currencies/trade_signal.parquet")[["month_end", "country", "signal_z", "is_proxy"]]
    tr = tr.assign(theme="trade")
    rs = _read("p1_equities/risk_signal.parquet")[["month_end", "country", "signal_z", "is_proxy"]]
    rs = rs.assign(theme="risk_sentiment")
    out = pd.concat([bc, tr, rs], ignore_index=True)
    out = out[["month_end", "country", "theme", "signal_z", "is_proxy", "n_variables"]]
    return out.sort_values(["theme", "country", "month_end"]).reset_index(drop=True)


def load_returns():
    """Monthly excess returns in long format, by asset class.

    equities    P1: local-currency total return minus last month's cash rate
    currencies  P3: buy the currency 1 month forward, value at spot (USD investor). The euro (Deutsche Mark
                before 1999) is coded EA, so it lines up with the euro-area signals. Missing before forwards exist.
    bonds, short_rates: P2, not delivered yet
    """
    eq = _read("p1_equities/equity_returns.parquet")
    eq = eq.assign(asset_class="equities", instrument=eq.country)[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    fx = _read("p3_currencies/fx_returns.parquet")
    fx = fx.assign(asset_class="currencies", instrument=fx.currency,
                   country=np.where(fx.currency == "EUR", "EA", fx.country))[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    out = pd.concat([eq, fx], ignore_index=True).dropna(subset=["excess_return"])
    return out.sort_values(["asset_class", "country", "month_end"]).reset_index(drop=True)


def panel(asset_class, themes=None):
    """One row per (month_end, country): theme signals known at month_end, and ret_next = the asset's excess
    return over the FOLLOWING month. Trade on signals at t, earn ret_next. Rows without ret_next are kept
    (the latest month), so filter with .dropna(subset=["ret_next"]) for backtests."""
    themes = themes or THEMES
    sig = load_signals()
    wide = sig[sig.theme.isin(themes)].pivot_table(index=["month_end", "country"], columns="theme",
                                                   values="signal_z").reset_index()
    wide.columns.name = None
    ret = load_returns()
    ret = ret[ret.asset_class == asset_class][["month_end", "country", "excess_return"]].copy()
    if ret.empty:
        raise ValueError(f"no returns for {asset_class!r} yet (bonds and short rates wait for Person 2)")
    ret["month_end"] = ret["month_end"] - pd.offsets.MonthEnd(1)   # return of month t+1, dated t
    ret = ret.rename(columns={"excess_return": "ret_next"})
    countries = set(ret.country)
    out = wide[wide.country.isin(countries)].merge(ret, on=["month_end", "country"], how="left")
    return out.sort_values(["month_end", "country"]).reset_index(drop=True)


if __name__ == "__main__":
    s, r = load_signals(), load_returns()
    print("signals:", s.groupby("theme").agg(start=("month_end", "min"), end=("month_end", "max"),
                                            countries=("country", "nunique")).to_string(), sep="\n")
    print("returns:", r.groupby("asset_class").agg(start=("month_end", "min"), end=("month_end", "max"),
                                                  markets=("country", "nunique")).to_string(), sep="\n")
    for ac in ["equities", "currencies"]:
        p = panel(ac).dropna()
        p = p[p.month_end >= "1990-01-31"]
        print(f"{ac} panel since 1990, all signals + next-month return: {len(p):,} rows, "
              f"{p.country.nunique()} countries, {p.month_end.min():%Y-%m} to {p.month_end.max():%Y-%m}")
