"""Convert Person 1's equity and risk-sentiment sheets (Steven Goetz, pulled 3 Dec 2026) to parquet.

Usage: python3 -I convert_p1.py <in_dir> <raw_dir> <out_dir>
  in_dir : xlsx exports of the Person 1 Google Sheets (excess, total, cash, signal, portfolios, flags)
  raw_dir: hkma_hibor_3m_endperiod.txt and zip/ (Steven's raw_data.zip, extracted)

Outputs (month-end dates, 2-letter country codes as in Persons 3 and 4):
  equity_returns.parquet   total and excess return per market, with the cash rate used and the return source
  cash_rates.parquet       the cash rate per market and month, with the series it comes from
  risk_signal.parquet      12-month compounded equity excess return, pooled z-score and risk-on flag
  risk_portfolios.parquet  Steven's 8 risk-sentiment portfolio returns (version 1: approximate returns)
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

IN, RAW, OUT = (Path(a) for a in sys.argv[1:4])
OUT.mkdir(parents=True, exist_ok=True)
MIN_MONTHS = 24     # pooled z-score: months of history first (same as Persons 3 and 4)
MEAN_MIN = 60       # risk-on flag: months of signal history before the expanding mean is used (Steven's choice)
CC = {"United States": "US", "Germany": "DE", "Canada": "CA", "Spain": "ES", "France": "FR", "Italy": "IT",
      "Japan": "JP", "Netherlands": "NL", "United Kingdom": "GB", "Australia": "AU", "Switzerland": "CH",
      "Denmark": "DK", "Hong Kong": "HK", "Sweden": "SE", "New Zealand": "NZ"}


def sheet(name):
    d = pd.read_excel(IN / f"{name}.xlsx", index_col=0)
    d.index = pd.to_datetime(d.index) + pd.offsets.MonthEnd(0)
    d.index.name = "month_end"
    return d


total, excess, cash, signal, flags = (sheet(k) for k in ["total", "excess", "cash", "signal", "flags"])

# ------------------------------------------------------------------ Hong Kong cash rate
# The sheets leave Hong Kong blank, but Steven's notebook (and his Hong Kong signal) uses HKMA 3-month HIBOR,
# end of month, from 1996-07, and the US rate before that (HKD pegged to USD). Rebuilt here; it reproduces his
# Hong Kong signal to 3e-6.
hib = pd.Series({pd.Timestamp(k) + pd.offsets.MonthEnd(0): float(v) for k, v in
                 (x.split(",") for x in (RAW / "hkma_hibor_3m_endperiod.txt").read_text().strip().split(";"))})
hk_src = pd.Series(np.where(hib.reindex(cash.index).notna(), "HKMA 3m HIBOR (end of month)",
                            "US rate (proxy, HKD pegged)"), index=cash.index)
cash["Hong Kong"] = hib.reindex(cash.index).combine_first(cash["United States"])
excess["Hong Kong"] = total["Hong Kong"] - cash["Hong Kong"].shift(1) / 1200

# ------------------------------------------------------------------ cash rate source labels
r3 = pd.read_csv(RAW / "zip/raw_fred_3m_interbank_rates.csv", index_col=0, parse_dates=True)
call = pd.read_csv(RAW / "zip/raw_fred_call_money_rates.csv", index_col=0, parse_dates=True)
tb = pd.read_csv(RAW / "zip/raw_fred_us_tbill_3m.csv", index_col=0, parse_dates=True)["TB3MS"]
lab = pd.DataFrame("", index=cash.index, columns=cash.columns, dtype=object)
for m, cc in CC.items():
    if m == "Hong Kong":
        lab[m] = hk_src
        continue
    a = r3[m].reindex(cash.index) if m in r3 else pd.Series(np.nan, index=cash.index)
    b = call[m].reindex(cash.index) if m in call else pd.Series(np.nan, index=cash.index)
    lab[m] = np.where(a.notna(), f"OECD 3m interbank (FRED IR3TIB01{cc}M156N)",
                      np.where(b.notna(), f"OECD call money (FRED IRSTCI01{cc}M156N)",
                               "US 3m T-bill (FRED TB3MS)" if m == "United States" else ""))
    # check: the labelled series gives the value in Steven's sheet
    pick = a.combine_first(b) if m != "United States" else a.combine_first(b).combine_first(tb.reindex(cash.index))
    ok = cash[m].notna()
    assert np.allclose(pick[ok], cash[m][ok], atol=1e-6), m


def long(d, name):
    x = d.rename(columns=CC).stack(future_stack=True).rename(name)
    x.index.names = ["month_end", "country"]
    return x


cr = pd.concat([long(cash, "rate_pct"), long(lab, "series")], axis=1).dropna(subset=["rate_pct"]).reset_index()
cr["statistic"] = np.where(cr.series.str.startswith("HKMA"), "end_of_month", "monthly_average")
cr["available_date"] = cr["month_end"]
cr = cr.sort_values(["country", "month_end"]).reset_index(drop=True)
cr.to_parquet(OUT / "cash_rates.parquet", index=False)

# ------------------------------------------------------------------ equity returns
er = pd.concat([long(total, "total_return"), long(excess, "excess_return"),
                long(cash.shift(1), "cash_rate_used_pct"), long(flags, "return_source")], axis=1)
er = er.dropna(subset=["total_return"]).reset_index()
er["cash_is_proxy"] = (er.country == "HK") & (er.month_end <= "1996-07-31")   # uses the US rate of the month before
er["available_date"] = er["month_end"]
er = er.sort_values(["country", "month_end"]).reset_index(drop=True)
assert not er.duplicated(["month_end", "country"]).any()
er.to_parquet(OUT / "equity_returns.parquet", index=False)

# ------------------------------------------------------------------ risk-sentiment signal
sig = (1 + excess).rolling(12, min_periods=12).apply(np.prod, raw=True) - 1
assert (sig - signal).abs().max().max() < 1e-5          # matches Steven's sheet, Hong Kong included
exp_mean = sig.expanding(min_periods=MEAN_MIN).mean()
risk_on = np.sign(sig - exp_mean)
s = pd.concat([long(sig * 100, "change_pct"), long(risk_on, "risk_on")], axis=1).dropna(subset=["change_pct"])
s = s.reset_index()
by = s.groupby("month_end")["change_pct"]
n = by.count().cumsum(); s1 = by.sum().cumsum()
s2 = s.assign(q=s.change_pct ** 2).groupby("month_end")["q"].sum().cumsum()
std = np.sqrt((s2 - s1 ** 2 / n) / (n - 1)).where(by.count().gt(0).cumsum() >= MIN_MONTHS)
s["std_used"] = s.month_end.map(std)
s["signal_z"] = s.change_pct / s.std_used
s["is_proxy"], s["note"] = False, ""
s.loc[(s.country == "HK") & (s.month_end <= "1997-07-31"), "note"] = "uses US cash rate for some months"
ea = s[s.country == "DE"].copy()
ea["country"], ea["is_proxy"], ea["note"] = "EA", True, "DE proxy: German equity market"
s = pd.concat([s, ea]).dropna(subset=["signal_z"]).sort_values(["country", "month_end"]).reset_index(drop=True)
s = s[["month_end", "country", "signal_z", "change_pct", "std_used", "risk_on", "is_proxy", "note"]]
s.to_parquet(OUT / "risk_signal.parquet", index=False)

# ------------------------------------------------------------------ portfolios
p = sheet("portfolios")
# 2026-11: bonds and short rates have no November yields or rates yet. Bonds are blank; short rates show 0.0,
# which comes from the US rate alone (other markets missing). Both are set to missing.
p.loc["2026-11-30", [c for c in p.columns if c.startswith(("Bonds", "Short rates"))]] = np.nan
pl = p.stack().dropna().rename("return").reset_index().rename(columns={"level_1": "portfolio"})
pl[["asset_class", "portfolio_type"]] = pl.portfolio.str.split(" / ", expand=True)
pl["asset_class"] = pl.asset_class.str.lower().str.replace(" ", "_")
pl["portfolio_type"] = pl.portfolio_type.str.lower().str.replace("-", "_")
pl["theme"] = "risk_sentiment"
pl["return_basis"] = pl.asset_class.map({
    "equities": "cash index excess return (MSCI / Ken French)",
    "currencies": "APPROX: spot change + 3m rate gap (no forwards)",
    "bonds": "APPROX: from 10y yield monthly averages, duration model",
    "short_rates": "APPROX: -0.25 x change in 3m rate (no futures)"})
pl = pl[["month_end", "theme", "asset_class", "portfolio_type", "return", "return_basis"]]
pl.to_parquet(OUT / "risk_portfolios.parquet", index=False)

for k, d in {"equity_returns": er, "cash_rates": cr, "risk_signal": s, "risk_portfolios": pl}.items():
    print(f"{k}: {len(d):,} rows, {d.month_end.min().date()} to {d.month_end.max().date()}")
