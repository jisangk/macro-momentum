"""Load the team's clean data into pandas.

    import sys; sys.path.append("src")
    from load import load_signals, load_returns, panel

    sig = load_signals()            # month_end, country, theme, signal_z, direction, is_proxy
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
THEMES = ["bc_growth", "bc_inflation", "trade", "monetary", "risk_sentiment"]
ASSET_CLASSES = ["equities", "currencies", "bonds", "short_rates"]
MIN_HISTORY = 24     # months of a country's own history before its risk-sentiment mean is used


def _read(path):
    return pd.read_parquet(CLEAN / path)


def load_signals():
    """All available theme signals in long format.

    bc_growth       P4: 1-year change in the 12-month-ahead GDP growth forecast, z-scored
    bc_inflation    P4: 1-year change in the 12-month-ahead CPI inflation forecast, z-scored
    trade           P3: 1-year change in the trade-weighted exchange rate, z-scored (positive = currency stronger)
    risk_sentiment  P1: 12-month equity excess return, z-scored
    monetary        P2: 1-year change in the 2-year government yield (3-month rate before 1992 or before a country's
                    2-year series starts), z-scored (positive = tightening). EA copies Germany.

    The paper's business-cycle theme is the equal-weight average of the growth PORTFOLIO and the inflation
    PORTFOLIO (not of the two signals): growth and inflation have opposite signs for equities.

    Columns:
    signal_z   the measure / pooled expanding std. Use it to rank countries (long-short portfolios).
    direction  +1 / -1 / 0: the trend used by directional portfolios, before the asset-class sign.
               Sign of signal_z (cut-off 0), except risk sentiment: sign of the 12-month equity return minus the
               country's own expanding mean (data up to t, MIN_HISTORY months first), because equity returns are
               positive on average.

    signal_z is the raw direction of each measure. The sign used for each asset class (for example, whether a
    stronger currency is bullish or bearish for that country's bonds) is in portfolio.SIGNS.
    """
    bc = _read("p4_business_cycle/business_cycle_signal.parquet")
    bc = bc.assign(theme=bc.variable.map({"GDP": "bc_growth", "CPI": "bc_inflation"}))
    bc = bc[["month_end", "country", "theme", "signal_z", "is_proxy"]]
    tr = _read("p3_currencies/trade_signal.parquet")[["month_end", "country", "signal_z", "is_proxy"]]
    tr = tr.assign(theme="trade")
    rs = _read("p1_equities/risk_signal.parquet").sort_values(["country", "month_end"])
    own_mean = rs.groupby("country").change_pct.transform(
        lambda x: x.expanding(min_periods=MIN_HISTORY).mean())
    rs = rs.assign(theme="risk_sentiment", direction=np.sign(rs.change_pct - own_mean))
    rs = rs[["month_end", "country", "theme", "signal_z", "is_proxy", "direction"]]
    mo = _read("p2_rates/monetary_signal.parquet")[["month_end", "country", "signal_z", "is_proxy"]]
    mo = mo.assign(theme="monetary")
    out = pd.concat([bc, tr, mo], ignore_index=True)
    out["direction"] = np.sign(out.signal_z)
    out = pd.concat([out, rs], ignore_index=True)
    out["month_end"] = pd.to_datetime(out.month_end).astype("datetime64[ns]")
    out = out[["month_end", "country", "theme", "signal_z", "direction", "is_proxy"]]
    return out.sort_values(["theme", "country", "month_end"]).reset_index(drop=True)


def load_returns():
    """Monthly excess returns in long format, by asset class.

    equities    P1: local-currency total return minus last month's cash rate
    currencies  P3: buy the currency 1 month forward, value at spot (USD investor). The euro (Deutsche Mark
                before 1999) is coded EA, so it lines up with the euro-area signals. Missing before forwards exist.
    bonds       P2: 10-year government bond futures (US, DE, GB, JP, CA; ratio-adjusted), else a duration model on
                month-end 10-year yields minus last month's cash rate (AU, CH, DK, SE, and before futures start)
    short_rates P2: 3-month interest-rate futures, 0.25 x price change / 100 (difference-adjusted series; LIBOR / CDOR
                contracts spliced to SOFR, SONIA, SARON, CORRA). Euro area = Euribor from 1999 (coded EA).
    """
    eq = _read("p1_equities/equity_returns.parquet")
    eq = eq.assign(asset_class="equities", instrument=eq.country)[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    fx = _read("p3_currencies/fx_returns.parquet")
    fx = fx.assign(asset_class="currencies", instrument=fx.currency,
                   country=np.where(fx.currency == "EUR", "EA", fx.country))[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    bo = _read("p2_rates/bond_returns.parquet")
    bo = bo.assign(asset_class="bonds", instrument=bo.source)[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    sr = _read("p2_rates/rate_futures_returns.parquet")
    sr = sr.assign(asset_class="short_rates", instrument=sr.contract)[
        ["month_end", "country", "asset_class", "instrument", "excess_return"]]
    out = pd.concat([eq, fx, bo, sr], ignore_index=True).dropna(subset=["excess_return"])
    out["month_end"] = pd.to_datetime(out.month_end).astype("datetime64[ns]")
    return out.sort_values(["asset_class", "country", "month_end"]).reset_index(drop=True)


def panel(asset_class, themes=None):
    """One row per (month_end, country): theme signals known at month_end (signal_z in a column named after the
    theme, direction in dir_<theme>), and ret_next = the asset's excess
    return over the FOLLOWING month. Trade on signals at t, earn ret_next. Rows without ret_next are kept
    (the latest month), so filter with .dropna(subset=["ret_next"]) for backtests."""
    themes = themes or THEMES
    sig = load_signals()
    sig = sig[sig.theme.isin(themes)]
    wide = sig.pivot_table(index=["month_end", "country"], columns="theme", values="signal_z")
    dirs = sig.pivot_table(index=["month_end", "country"], columns="theme", values="direction")
    wide = wide.join(dirs.add_prefix("dir_")).reset_index()
    wide.columns.name = None
    ret = load_returns()
    ret = ret[ret.asset_class == asset_class][["month_end", "country", "excess_return"]].copy()
    if ret.empty:
        raise ValueError(f"no returns for asset class {asset_class!r}")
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
    for ac in ASSET_CLASSES:
        p = panel(ac).dropna(subset=["bc_growth", "bc_inflation", "trade", "monetary", "risk_sentiment", "ret_next"])
        p = p[p.month_end >= "1990-01-31"]
        print(f"{ac} panel since 1990, all signals + next-month return: {len(p):,} rows, "
              f"{p.country.nunique()} countries, {p.month_end.min():%Y-%m} to {p.month_end.max():%Y-%m}")
