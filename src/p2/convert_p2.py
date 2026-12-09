"""Convert Person 2's Bloomberg workbooks into parquet in the team conventions.

Usage: python3 src/p2/convert_p2.py <input_dir> [output_dir]
  input_dir holds the two Drive files, renamed:
    ayush.xlsx    "ayush eco472data clean.xlsx" (Ayush Bobra, 9 Dec 2026): 3-month rate futures, 10-year yields,
                  10-year bond futures; one sheet per Bloomberg code, columns Date / Value, plus a Notes sheet
    mchu_2y.xlsx  "p2 rates - mchu.xlsx" (7 Dec 2026): 2-year government yields, newest first, with moving averages
  output_dir defaults to data/clean/p2_rates/. P1's cash_rates.parquet (data/clean/p1_equities/) is also read.

Outputs (month_end = last calendar day; 2-letter country codes; EA = euro area):
  yields_2y.parquet             month-end 2-year government yields, 14 countries
  yields_10y.parquet            month-end 10-year government yields, 9 countries
  futures_prices.parquet        month-end roll-adjusted futures prices as delivered (for checks)
  rate_futures_returns.parquet  3-month interest-rate futures excess returns (short_rates asset class), 7 markets
  bond_returns.parquet          10-year bond excess returns (bonds asset class), 9 markets
  monetary_signal.parquet       1-year change in the 2-year yield (3-month rate before 1992), z-scored
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
LAST_FULL_MONTH = pd.Timestamp("2026-11-30")   # Bloomberg pulls on 7-8 Dec 2026: December is partial
MAX_DAYS_BEFORE_MONTH_END = 7                  # a row dated earlier in the month is a partial month (contract end)
MIN_MONTHS = 24                                # pooled z-score: months of history first (same as P1, P3, P4)
TWO_YEAR_FROM = pd.Timestamp("1992-01-31")     # paper: 2-year yields from 1992, short rates before
TENOR_YEARS = 10                               # bond duration model
RATE_FUT_TENOR = 0.25                          # a 3-month rate future: 1 price point = 0.25% on the notional

YIELD_2Y = {"USGG2YR": "US", "GDBR2": "DE", "GUKG2": "GB", "GJGB2": "JP", "GCAN2YR Canada": "CA",
            "GFRN2 France": "FR", "GSPG2YR Spain": "ES", "GACGB2 Australia": "AU", "GSWISS2 Switzerlajnd": "CH",
            "GSGB2YR Sweden": "SE", "GDGB2YR Denmark": "DK", "GNZGB2 New Zealand": "NZ", "GBTPGR2 Italy": "IT",
            "GNTH2YR Netherlands": "NL"}
NZ_SWAP = "NZ2Y Swap"   # NZ government 2-year has 63 missing months 1997-2014: the 2-year swap fills the signal there
YIELD_10Y = {"USGG10YR": "US", "GDBR10": "DE", "GUKG10": "GB", "GJGB10": "JP", "GCAN10YR": "CA",
             "GSWISS10": "CH", "GDGB10YR": "DK", "GACGB10": "AU", "GSGB10YR": "SE"}
BOND_FUT = {"TY1": "US", "RX1": "DE", "G 1": "GB", "JB1": "JP", "CN1": "CA"}   # price quotes, ratio-adjusted
BOND_FUT_CHECK_ONLY = {"XM1": "AU"}   # quoted as 100 - yield: kept for checks, AU returns come from yields
# legacy contract first, its replacement second (LIBOR / CDOR ended); EA = Euribor (no Euromark before 1999)
RATE_FUT = {"US": ["ED1", "SFR1"], "GB": ["L 1", "SFI1"], "EA": ["ER1"], "CA": ["BA1", "COR1"],
            "AU": ["IR1"], "NZ": ["ZB1"], "CH": ["ES1", "SSY1"]}


# --------------------------------------------------------------------------------------------- reading
def _month_end_series(df, date_col, value_col):
    """Month-end series from a Bloomberg sheet: drops blanks, partial months and rows after LAST_FULL_MONTH."""
    d = df[[date_col, value_col]].dropna().copy()
    d[date_col] = pd.to_datetime(d[date_col])
    d["month_end"] = d[date_col] + pd.offsets.MonthEnd(0)
    d = d[(d.month_end - d[date_col]).dt.days <= MAX_DAYS_BEFORE_MONTH_END]
    d = d[d.month_end <= LAST_FULL_MONTH].sort_values("month_end")
    assert not d.month_end.duplicated().any()
    return d.set_index("month_end")[value_col].astype(float).rename(None), d.set_index("month_end")[date_col]


def read_ayush(path):
    x = pd.ExcelFile(path)
    out = {}
    for s in x.sheet_names:
        if s == "Notes":
            continue
        out[s] = _month_end_series(pd.read_excel(x, s), "Date", "Value")
    return out


def read_mchu_2y(path):
    x = pd.ExcelFile(path)
    return {s: _month_end_series(pd.read_excel(x, s), "Date", "Last Price") for s in list(YIELD_2Y) + [NZ_SWAP]}


# ------------------------------------------------------------------------------------------- returns
def full_months(s):
    """Put a month-end series on a complete monthly calendar, so a change across a gap is missing, not a
    multi-month change recorded as one month."""
    s = s.dropna()
    if s.empty:
        return s
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq=pd.offsets.MonthEnd()))


def par_bond_mod_duration(y_pct, years=TENOR_YEARS):
    """Modified duration of a par bond with semi-annual coupons at yield y (percent): (1 - (1 + y/2)^-2n) / y."""
    y = np.asarray(y_pct, dtype=float) / 100
    n = 2 * years
    with np.errstate(divide="ignore", invalid="ignore"):
        d = (1 - (1 + y / 2) ** (-n)) / y
    return np.where(np.abs(y) < 1e-8, years, d)


def yield_bond_excess_return(y_pct, cash_pct):
    """Monthly excess return of a 10-year par bond from month-end yields (percent):
    carry y(t-1)/12 - duration(t-1) x (y(t) - y(t-1)) - cash(t-1)/12. Convexity and roll-down are left out."""
    y = full_months(y_pct.astype(float))
    dur = pd.Series(par_bond_mod_duration(y.shift(1)), index=y.index)
    return y.shift(1) / 1200 - dur * y.diff() / 100 - cash_pct.reindex(y.index).shift(1) / 1200


def rate_future_return(price):
    """Excess return of a 3-month rate future from a difference-adjusted price: 0.25 x change in price / 100.
    (Percentage changes are wrong here: the adjusted level is not the traded price.)"""
    return RATE_FUT_TENOR * full_months(price).diff() / 100


# ------------------------------------------------------------------------------------------- signal
def pooled_z(long, value="change_pp"):
    """value / pooled expanding std over all countries and months up to t (MIN_MONTHS months first)."""
    by = long.groupby("month_end")[value]
    n = by.count().cumsum()
    s1 = by.sum().cumsum()
    s2 = long.assign(q=long[value] ** 2).groupby("month_end")["q"].sum().cumsum()
    std = np.sqrt((s2 - s1 ** 2 / n) / (n - 1)).where(by.count().gt(0).cumsum() >= MIN_MONTHS)
    return long.month_end.map(std)


def monetary_change(y2, cash, y2_alt=None):
    """1-year change in percentage points. From TWO_YEAR_FROM: the 2-year government yield where it exists at t and
    t-12; else the 2-year alternative (`y2_alt`, NZ swap) where it exists at both; otherwise (and always before
    TWO_YEAR_FROM) the 3-month rate. Both ends of a change always use the same measure."""
    parts = [x.dropna() for x in (y2, cash, y2_alt) if x is not None and not x.dropna().empty]
    idx = pd.date_range(min(x.index.min() for x in parts), max(x.index.max() for x in parts),
                        freq=pd.offsets.MonthEnd())
    y2, cash = y2.reindex(idx), cash.reindex(idx)
    alt = y2_alt.reindex(idx) if y2_alt is not None else pd.Series(np.nan, index=idx)
    c2, ca, c3 = y2 - y2.shift(12), alt - alt.shift(12), cash - cash.shift(12)
    after = idx >= TWO_YEAR_FROM
    use2 = after & c2.notna()
    usea = after & ~use2 & ca.notna()
    change = pd.Series(np.where(use2, c2, np.where(usea, ca, c3)), index=idx)
    measure = pd.Series(np.where(use2, "2y", np.where(usea, "2y_swap", np.where(c3.notna(), "3m", None))), index=idx)
    return change, measure


# ----------------------------------------------------------------------------------------------- main
def main(src, out):
    out.mkdir(parents=True, exist_ok=True)
    ay = read_ayush(src / "ayush.xlsx")
    y2raw = read_mchu_2y(src / "mchu_2y.xlsx")
    cash = pd.read_parquet(ROOT / "data/clean/p1_equities/cash_rates.parquet")
    cash = cash.pivot(index="month_end", columns="country", values="rate_pct")
    cash.index = pd.to_datetime(cash.index).astype("datetime64[ns]")

    # yields
    rows = []
    for code, cc in YIELD_2Y.items():
        s, d = y2raw[code]
        rows.append(pd.DataFrame({"month_end": s.index, "country": cc, "yield_pct": s.values, "price_date": d.values,
                                  "series": code.split()[0] + " Index"}))
    y2 = pd.concat(rows).assign(available_date=lambda d: d.month_end)
    y2.to_parquet(out / "yields_2y.parquet", index=False)
    rows = []
    for code, cc in YIELD_10Y.items():
        s, d = ay[code]
        rows.append(pd.DataFrame({"month_end": s.index, "country": cc, "yield_pct": s.values, "price_date": d.values,
                                  "series": code + " Index"}))
    y10 = pd.concat(rows).assign(available_date=lambda d: d.month_end)
    y10.to_parquet(out / "yields_10y.parquet", index=False)
    y10w = y10.pivot(index="month_end", columns="country", values="yield_pct")

    # futures prices as delivered
    rows = []
    for code in list(BOND_FUT) + list(BOND_FUT_CHECK_ONLY) + sum(RATE_FUT.values(), []):
        s, d = ay[code]
        adj = "ratio" if code in BOND_FUT or code in BOND_FUT_CHECK_ONLY else "difference"
        rows.append(pd.DataFrame({"month_end": s.index, "contract": code + " Comdty", "price": s.values,
                                  "price_date": d.values, "roll_adjustment": adj}))
    pd.concat(rows).to_parquet(out / "futures_prices.parquet", index=False)

    # short rates: 3-month rate futures
    rows, splices = [], {}
    for cc, codes in RATE_FUT.items():
        parts = [rate_future_return(ay[c][0]).rename(c) for c in codes]
        if len(parts) == 1:
            r, src_ = parts[0].dropna(), pd.Series(codes[0], index=parts[0].dropna().index)
        else:
            legacy_last = ay[codes[0]][0].index.max()        # last full month-end of the legacy contract
            r = pd.concat([parts[0][parts[0].index <= legacy_last], parts[1][parts[1].index > legacy_last]]).dropna()
            src_ = pd.Series(np.where(r.index <= legacy_last, codes[0], codes[1]), index=r.index)
            ov = pd.concat(parts, axis=1, sort=True).dropna()
            splices[cc] = (codes, legacy_last, len(ov), ov.corr().iloc[0, 1] if len(ov) > 12 else np.nan)
        rows.append(pd.DataFrame({"month_end": r.index, "country": cc, "excess_return": r.values,
                                  "contract": src_.reindex(r.index).values + " Comdty"}))
    rf = pd.concat(rows).assign(available_date=lambda d: d.month_end)
    rf = rf.sort_values(["country", "month_end"]).reset_index(drop=True)
    rf.to_parquet(out / "rate_futures_returns.parquet", index=False)

    # bonds: futures where they exist, else yields
    rows, checks = [], {}
    for cc in YIELD_10Y.values():
        yr = yield_bond_excess_return(y10w[cc], cash.get(cc, pd.Series(dtype=float)))
        fut_code = {v: k for k, v in BOND_FUT.items()}.get(cc)
        if fut_code:
            p = ay[fut_code][0]
            p = full_months(p)
            fr = (p / p.shift(1) - 1).dropna()
            ov = pd.concat([fr.rename("fut"), yr.rename("yld")], axis=1, sort=True).dropna()
            checks[cc] = (fut_code, len(ov), ov.corr().iloc[0, 1], ov.std().fut * np.sqrt(12),
                          ov.std().yld * np.sqrt(12))
            r = pd.concat([yr[yr.index < fr.index.min()], fr]).dropna()
            src_ = np.where(r.index >= fr.index.min(), f"futures {fut_code} Comdty (ratio-adjusted)",
                            f"yield model {[k for k, v in YIELD_10Y.items() if v == cc][0]} Index")
        else:
            r = yr.dropna()
            src_ = np.full(len(r), f"yield model {[k for k, v in YIELD_10Y.items() if v == cc][0]} Index")
        rows.append(pd.DataFrame({"month_end": r.index, "country": cc, "excess_return": r.values, "source": src_}))
    xm = full_months(ay["XM1"][0])
    ov = pd.concat([(xm / xm.shift(1) - 1).rename("xm"),
                    yield_bond_excess_return(y10w["AU"], cash["AU"]).rename("yld")], axis=1, sort=True).dropna()
    checks["AU (XM1 check only)"] = ("XM1", len(ov), ov.corr().iloc[0, 1], np.nan, np.nan)
    br = pd.concat(rows).assign(available_date=lambda d: d.month_end)
    br = br.sort_values(["country", "month_end"]).reset_index(drop=True)
    br.to_parquet(out / "bond_returns.parquet", index=False)

    # monetary signal
    y2w = y2.pivot(index="month_end", columns="country", values="yield_pct")
    rows = []
    nz_swap = y2raw[NZ_SWAP][0]
    for cc in sorted(set(cash.columns) | set(y2w.columns)):
        ch, meas = monetary_change(y2w[cc] if cc in y2w else pd.Series(dtype=float),
                                   cash[cc] if cc in cash else pd.Series(dtype=float),
                                   nz_swap if cc == "NZ" else None)
        rows.append(pd.DataFrame({"month_end": ch.index, "country": cc, "change_pp": ch.values, "measure": meas.values}))
    ms = pd.concat(rows).dropna(subset=["change_pp"]).reset_index(drop=True)
    ms["std_used"] = pooled_z(ms)
    ms["signal_z"] = ms.change_pp / ms.std_used
    ms["is_proxy"], ms["note"] = False, ""
    ea = ms[ms.country == "DE"].copy()
    ea["country"], ea["is_proxy"], ea["note"] = "EA", True, "DE proxy: German 2-year yield / 3-month rate"
    ms = pd.concat([ms, ea]).dropna(subset=["signal_z"]).sort_values(["country", "month_end"]).reset_index(drop=True)
    ms = ms[["month_end", "country", "signal_z", "change_pp", "measure", "std_used", "is_proxy", "note"]]
    ms.to_parquet(out / "monetary_signal.parquet", index=False)

    return {"yields_2y": y2, "yields_10y": y10, "rate_futures_returns": rf, "bond_returns": br,
            "monetary_signal": ms, "splices": splices, "bond_checks": checks}


if __name__ == "__main__":
    res = main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data/clean/p2_rates")
    for k in ["yields_2y", "yields_10y", "rate_futures_returns", "bond_returns", "monetary_signal"]:
        d = res[k]
        print(f"{k}: {len(d):,} rows, {d.country.nunique()} countries, {d.month_end.min():%Y-%m} to "
              f"{d.month_end.max():%Y-%m}")
    print("rate-future splices (codes, last legacy month, overlap months, corr of returns in overlap):")
    for cc, v in res["splices"].items():
        print(f"  {cc}: {v[0]} switch after {v[1]:%Y-%m}, overlap {v[2]}, corr {v[3]:.2f}")
    print("bond futures vs yield model (code, overlap months, corr, vol futures, vol yield model):")
    for cc, v in res["bond_checks"].items():
        print(f"  {cc}: {v[0]} n={v[1]} corr={v[2]:.2f} vol_fut={v[3]:.3f} vol_yld={v[4]:.3f}")
