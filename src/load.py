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
    monetary        P2: not delivered yet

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
    out = pd.concat([bc, tr], ignore_index=True)
    out["direction"] = np.sign(out.signal_z)
    out = pd.concat([out, rs], ignore_index=True)
    out["month_end"] = pd.to_datetime(out.month_end).astype("datetime64[ns]")
    out = out[["month_end", "country", "theme", "signal_z", "direction", "is_proxy"]]
    return out.sort_values(["theme", "country", "month_end"]).reset_index(drop=True)


# Currency months without a forward, filled as spot return + cash-rate differential (see fill_fx_from_rates).
# Deutsche Mark (coded EUR / EA): no DM forward in P3's delivery; the euro forward starts 1998-12.
FX_FILL = {"EUR": ("1990-01-31", "1998-12-31")}


def fill_fx_from_rates(fx, fill=None):
    """Fill missing currency excess returns from spot returns and P1's cash rates (no new data).

    Covered interest parity: buying the currency 1 month forward at t-1 earns
        S(t)/F(t-1) - 1 = (1 + spot_return(t)) x (1 + carry(t)) - 1,
        carry(t) = (1 + i_foreign(t-1)/1200) / (1 + i_US(t-1)/1200) - 1,
    with i = the 3-month cash rate in % (P1 cash_rates; monthly averages) of month t-1, known at t-1.
    Only the currencies and months in `fill` (default FX_FILL) are filled, and only where excess_return is missing.
    Adds `return_basis`: "forward" or "spot + cash-rate differential".

    Check (1989-2026, every month with a forward-based return, all 8 currencies): correlation with the forward-based
    return 0.995-0.997; monthly difference std 0.2-0.3%; the cash-rate version is higher by 0.0-0.5% a year on average
    (EUR +0.4%), because interbank rates carry small credit and term premia."""
    fill = FX_FILL if fill is None else fill
    fx = fx.copy()
    fx["return_basis"] = np.where(fx.excess_return.notna(), "forward", None)
    rates = _read("p1_equities/cash_rates.parquet").pivot_table(index="month_end", columns="country",
                                                                 values="rate_pct")
    prev = rates.shift(1)                      # rate of month t-1, used for the return of month t
    for cur, (start, end) in fill.items():
        rows = (fx.currency == cur) & fx.excess_return.isna() & fx.month_end.between(start, end)
        country = fx.loc[rows, "country"].iloc[0] if rows.any() else None
        if country is None:
            continue
        months = fx.loc[rows, "month_end"]
        carry = ((1 + prev[country] / 1200) / (1 + prev["US"] / 1200) - 1).reindex(months).values
        fx.loc[rows, "excess_return"] = (1 + fx.loc[rows, "spot_return"].values) * (1 + carry) - 1
        fx.loc[rows, "forward_carry"] = carry
        fx.loc[rows & fx.excess_return.notna(), "return_basis"] = "spot + cash-rate differential"
    return fx


def load_returns(fill_fx=True):
    """Monthly excess returns in long format, by asset class.

    equities    P1: local-currency total return minus last month's cash rate
    currencies  P3: buy the currency 1 month forward, value at spot (USD investor). The euro (Deutsche Mark
                before 1999) is coded EA, so it lines up with the euro-area signals. Missing before forwards exist,
                except the months in FX_FILL (fill_fx=True): Deutsche Mark 1990-01 to 1998-12, from the spot return
                and the German - US cash-rate differential (see fill_fx_from_rates).
    bonds, short_rates: P2, not delivered yet
    `return_basis` says how each return was built.
    """
    eq = _read("p1_equities/equity_returns.parquet")
    eq = eq.assign(asset_class="equities", instrument=eq.country, return_basis="total return - cash rate")[
        ["month_end", "country", "asset_class", "instrument", "excess_return", "return_basis"]]
    fx = _read("p3_currencies/fx_returns.parquet")
    fx = fill_fx_from_rates(fx, None if fill_fx else {})
    fx = fx.assign(asset_class="currencies", instrument=fx.currency,
                   country=np.where(fx.currency == "EUR", "EA", fx.country))[
        ["month_end", "country", "asset_class", "instrument", "excess_return", "return_basis"]]
    out = pd.concat([eq, fx], ignore_index=True).dropna(subset=["excess_return"])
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
        p = panel(ac).dropna(subset=["bc_growth", "bc_inflation", "trade", "risk_sentiment", "ret_next"])
        p = p[p.month_end >= "1990-01-31"]
        print(f"{ac} panel since 1990, all signals + next-month return: {len(p):,} rows, "
              f"{p.country.nunique()} countries, {p.month_end.min():%Y-%m} to {p.month_end.max():%Y-%m}")
