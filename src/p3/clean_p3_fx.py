"""Clean Person 3's currency files into parquet and build the international-trade signal.

Usage: python3 -I clean_p3_fx.py <input_dir> <output_dir>
  input_dir holds Maya's originals, renamed: p3_neer.xlsx (fx_trade_weighted_bis.xlsx),
  p3_fx_spot.csv (fx_spot_monthend.csv), p3_forwards.xlsx (forwards.xlsx).

Outputs (all month-end dated, 2-letter country codes as in Person 4's files):
  fx_trade_weighted.parquet  BIS narrow nominal effective exchange rate, long format
  trade_signal.parquet       1-year change in the trade-weighted rate, lagged 1 month, z-scored
  fx_spot.parquet            spot rate, USD per 1 unit of foreign currency
  fx_forward_1m.parquet      1-month outright forward, USD per 1 unit of foreign currency
  fx_returns.parquet         spot return and currency excess return (forward-based) per month
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
MIN_MONTHS = 24          # months of pooled history before a z-score is given (same as Person 4)
LAST_FULL_MONTH = "2026-11-30"  # data rows after this are partial (Bloomberg pull on 2026-12-07)

NEER_COUNTRY = {"US": "US", "Germany": "DE", "Canada": "CA", "Spain": "ES", "France": "FR", "Italy": "IT",
                "Japan": "JP", "Netherlands": "NL", "UK": "GB", "Australia": "AU", "Switzerland": "CH",
                "Denmark": "DK", "HongKong": "HK", "Sweden": "SE", "NewZealand": "NZ"}
NEER_CODE = {"US": "NNUSBIS", "DE": "NNDEBIS", "CA": "NNCABIS", "ES": "NNESBIS", "FR": "NNFRBIS",
             "IT": "NNITBIS", "JP": "NNJPBIS", "NL": "NNNLBIS", "GB": "NNGBBIS", "AU": "NNAUBIS",
             "CH": "NNCHBIS", "DK": "NNDKBIS", "HK": "NNHKBIS", "SE": "NNSEBIS", "NZ": "NNNZBIS"}
CCY_COUNTRY = {"EUR": "DE", "JPY": "JP", "CHF": "CH", "GBP": "GB", "AUD": "AU", "CAD": "CA", "NZD": "NZ", "SEK": "SE"}
# spot CSV column -> (currency, already USD per unit?). Values in the CSV are ALREADY USD per unit for
# every column (Maya flipped JPY, CHF, CAD, SEK); only the column names are the FRED codes.
SPOT_COLS = {"GERMANY": "EUR", "DEXJPUS": "JPY", "DEXSZUS": "CHF", "DEXUSUK": "GBP", "DEXUSAL": "AUD",
             "DEXCAUS": "CAD", "DEXUSNZ": "NZD", "DEXSDUS": "SEK"}
SPOT_SOURCE = {"EUR": "FRED CCUSSP01DEM650N (synthetic euro, to 1998-12) then DEXUSEU",
               "JPY": "FRED 1/DEXJPUS", "CHF": "FRED 1/DEXSZUS", "GBP": "FRED DEXUSUK", "AUD": "FRED DEXUSAL",
               "CAD": "FRED 1/DEXCAUS", "NZD": "FRED DEXUSNZ", "SEK": "FRED 1/DEXSDUS"}
# forward sheet -> (currency, Bloomberg quote is units of foreign currency per USD?)
FWD_SHEETS = {"EUR1M": ("EUR", False), "JPY1M": ("JPY", True), "CHF1M": ("CHF", True), "GBP1M": ("GBP", False),
              "AUD1M": ("AUD", False), "CAD1M": ("CAD", True), "NZD1M": ("NZD", False), "SEK1M": ("SEK", True)}


def month_end(s):
    return pd.to_datetime(s) + pd.offsets.MonthEnd(0)


# ------------------------------------------------------------------ 1. trade-weighted rate
w = pd.read_excel(SRC / "p3_neer.xlsx", sheet_name="neer_narrow")
w = w.rename(columns=NEER_COUNTRY)
w["month_end"] = month_end(w["month"])
neer = w.melt(id_vars="month_end", value_vars=list(NEER_CODE), var_name="country", value_name="value")
neer["value"] = neer["value"].astype(float)
neer["available_date"] = neer["month_end"] + pd.offsets.MonthEnd(1)  # BIS publishes ~3rd week of next month
neer["series"] = "neer_narrow_monthly_avg"
neer["unit"] = "index_2020=100"
neer["source"] = "BIS via FRED"
neer["original_code"] = neer["country"].map(NEER_CODE)
neer = neer.dropna(subset=["value"]).sort_values(["country", "month_end"]).reset_index(drop=True)
neer = neer[["month_end", "country", "series", "value", "unit", "available_date", "source", "original_code"]]
assert not neer.duplicated(["month_end", "country"]).any()
neer.to_parquet(OUT / "fx_trade_weighted.parquet", index=False)

# ------------------------------------------------------------------ 2. trade signal
# At month-end t the latest published month is t-1. change = % change of the index from t-13 to t-1.
# Positive = the currency got STRONGER against its trading partners over the past year.
p = neer.pivot(index="month_end", columns="country", values="value").sort_index()
p = p.reindex(p.index.append(pd.DatetimeIndex([p.index[-1] + pd.offsets.MonthEnd(1)])))  # month after the last
p.index.name = "month_end"
# published value: that value is known by then
known = p.shift(1)                      # value known at month-end t
chg = 100 * (known / known.shift(12) - 1)
sig = chg.stack().rename("change_pct").reset_index()
sig["neer_month"] = sig["month_end"] - pd.offsets.MonthEnd(1)
# pooled expanding std, using only data up to and including month t (no look-ahead)
by_month = sig.groupby("month_end")["change_pct"]
n_cum = by_month.count().cumsum()
s1 = by_month.sum().cumsum()
s2 = (sig.assign(sq=sig.change_pct ** 2).groupby("month_end")["sq"].sum()).cumsum()
var = (s2 - s1 ** 2 / n_cum) / (n_cum - 1)
n_months = by_month.count().gt(0).cumsum()
std = np.sqrt(var).where(n_months >= MIN_MONTHS)
sig["std_used"] = sig["month_end"].map(std)
sig["signal_z"] = sig["change_pct"] / sig["std_used"]
sig["is_proxy"] = False
sig["note"] = ""
# Euro area: no euro NEER in the delivery, so EA uses Germany's index (identical history before 1999,
# and Germany is the largest euro-area trader after). Flagged as a proxy.
ea = sig[sig.country == "DE"].copy()
ea["country"], ea["is_proxy"], ea["note"] = "EA", True, "DE proxy: Germany's trade-weighted rate"
sig = pd.concat([sig, ea]).dropna(subset=["signal_z"])
sig = sig.sort_values(["country", "month_end"]).reset_index(drop=True)
sig = sig[["month_end", "country", "signal_z", "change_pct", "std_used", "neer_month", "is_proxy", "note"]]
sig.to_parquet(OUT / "trade_signal.parquet", index=False)

# ------------------------------------------------------------------ 3. spot
s = pd.read_csv(SRC / "p3_fx_spot.csv").dropna(subset=["observation_date"])
s["month_end"] = month_end(pd.to_datetime(s["observation_date"], format="%m/%d/%y"))
# 2-digit years: pandas maps 60-68 to 2060-2068; data run 1960-2026, so fix years after 2026
s.loc[s.month_end > "2026-12-31", "month_end"] -= pd.DateOffset(years=100)
s["month_end"] = s["month_end"] + pd.offsets.MonthEnd(0)
spot = s.rename(columns=SPOT_COLS).melt(id_vars="month_end", value_vars=list(SPOT_COLS.values()),
                                        var_name="currency", value_name="usd_per_unit").dropna()
spot["country"] = spot["currency"].map(CCY_COUNTRY)
spot["source"] = spot["currency"].map(SPOT_SOURCE)
spot["available_date"] = spot["month_end"]
spot = spot.sort_values(["currency", "month_end"]).reset_index(drop=True)
spot = spot[["month_end", "currency", "country", "usd_per_unit", "available_date", "source"]]
assert not spot.duplicated(["month_end", "currency"]).any()
spot.to_parquet(OUT / "fx_spot.parquet", index=False)

# ------------------------------------------------------------------ 4. forwards
rows = []
for sheet, (ccy, per_usd) in FWD_SHEETS.items():
    f = pd.read_excel(SRC / "p3_forwards.xlsx", sheet_name=sheet)[["Date", "Last Price"]].dropna()
    f["Date"] = pd.to_datetime(f["Date"])
    f = f.sort_values("Date")
    f["month_end"] = f["Date"] + pd.offsets.MonthEnd(0)
    f = f.groupby("month_end").tail(1)              # last trading day of each month (JPY sheet is daily)
    f = f[f.month_end <= LAST_FULL_MONTH]           # drop the partial December 2026 row
    f["currency"] = ccy
    f["quote_original"] = f["Last Price"].astype(float)
    f["usd_per_unit"] = 1 / f["quote_original"] if per_usd else f["quote_original"]
    f["original_quote_convention"] = f"{ccy} per USD" if per_usd else f"USD per {ccy}"
    f["price_date"] = f["Date"]
    rows.append(f)
fwd = pd.concat(rows)
fwd["country"] = fwd["currency"].map(CCY_COUNTRY)
fwd["source"] = "Bloomberg " + fwd["currency"] + "1M Curncy (outright)"
fwd["available_date"] = fwd["month_end"]
fwd = fwd.sort_values(["currency", "month_end"]).reset_index(drop=True)
fwd = fwd[["month_end", "currency", "country", "usd_per_unit", "price_date", "quote_original",
           "original_quote_convention", "available_date", "source"]]
assert not fwd.duplicated(["month_end", "currency"]).any()
fwd.to_parquet(OUT / "fx_forward_1m.parquet", index=False)

# ------------------------------------------------------------------ 5. returns
sp = spot.pivot(index="month_end", columns="currency", values="usd_per_unit")
fw = fwd.pivot(index="month_end", columns="currency", values="usd_per_unit").reindex(sp.index)
spot_ret = sp / sp.shift(1) - 1                 # % change in USD value of 1 unit of foreign currency
excess = sp / fw.shift(1) - 1                    # buy foreign currency 1 month forward at t-1, value at spot t
carry = sp.shift(1) / fw.shift(1) - 1            # = excess - spot return (approx. interest differential)
ret = pd.concat({"spot_return": spot_ret, "excess_return": excess, "forward_carry": carry}, axis=1)
ret = ret.stack(level=1, future_stack=True).reset_index().rename(columns={"level_1": "currency"})
ret = ret.dropna(subset=["spot_return"])
ret["country"] = ret["currency"].map(CCY_COUNTRY)
ret["has_forward"] = ret["excess_return"].notna()
ret = ret.sort_values(["currency", "month_end"]).reset_index(drop=True)
ret = ret[["month_end", "currency", "country", "spot_return", "excess_return", "forward_carry", "has_forward"]]
ret.to_parquet(OUT / "fx_returns.parquet", index=False)

for k, d in {"fx_trade_weighted": neer, "trade_signal": sig, "fx_spot": spot, "fx_forward_1m": fwd,
             "fx_returns": ret}.items():
    print(f"{k}: {len(d):,} rows, {d.month_end.min().date()} to {d.month_end.max().date()}")
