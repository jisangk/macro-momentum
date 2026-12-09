"""Audit the parquet files in clean/ against their raw sources and against each other.
Writes reference/audit_report.md. Run from the project folder: python3 scripts/audit_clean.py"""
import glob, re
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, CLEAN = ROOT / "raw", ROOT / "clean"
lines, fails = [], []


def say(s=""):
    lines.append(s)
    print(s)


def check(ok, msg):
    say(f"- {'PASS' if ok else 'FAIL'}: {msg}")
    if not ok:
        fails.append(msg)


SOURCE_FILES = ["ecb_spf", "hmt_uk", "imf_weo", "oecd_eo", "phil_spf"]  # long-format source files; the signal files have their own schema
D = {k: pd.read_parquet(CLEAN / f"{k}.parquet") for k in SOURCE_FILES}
COLS = ["source", "country", "variable", "concept", "target_type", "target", "vintage", "vintage_date",
        "available_date", "value", "unit", "statistic", "original_code"]
say("# Audit of clean/ parquet files\n")

# ------------------------------------------------------------------ 1. schema and dates
say("## 1. Schema, types and dates")
for k, d in D.items():
    check(list(d.columns) == COLS, f"{k}: columns in standard order")
    check(str(d.value.dtype) == "float64" and d.value.notna().all(), f"{k}: value is float64 with no gaps")
    ad = pd.to_datetime(d.available_date)
    check((ad == ad + pd.offsets.MonthEnd(0)).all(), f"{k}: every available_date is a month-end")
    vd = pd.to_datetime(d.vintage_date)
    lag = (ad - vd).dt.days[vd.notna()]
    check((lag >= 0).all(), f"{k}: never available before publication")
    if len(lag):
        check(lag.max() <= 62, f"{k}: available at most 2 months after publication (max {lag.max()} days)")
    say(f"  {k}: {len(d):,} rows, {d.country.nunique()} countries, {d.vintage.nunique()} releases, "
        f"available {ad.min().date()} to {ad.max().date()}, concepts {sorted(d.concept.unique())}")

# ------------------------------------------------------------------ 2. labels against raw definitions
say("\n## 2. Labels against the source definitions")
spf = D["phil_spf"]
lev = pd.read_excel(RAW / "phil_spf/Mean_RGDP_Level_2026-12-04.xlsx").apply(pd.to_numeric, errors="coerce")
grw = pd.read_excel(RAW / "phil_spf/Mean_RGDP_Growth_2026-12-04.xlsx").apply(pd.to_numeric, errors="coerce")
cpi = pd.read_excel(RAW / "phil_spf/Mean_CPI_Level_2026-12-04.xlsx").apply(pd.to_numeric, errors="coerce")
q1 = cpi[cpi.QUARTER == 1].dropna(subset=["CPIA", "CPI5"])
comp = (np.prod([(1 + q1[f"CPI{k}"] / 100) ** 0.25 for k in range(2, 6)], axis=0) - 1) * 100
err = (q1.CPIA - comp).abs()
check(err.mean() < 0.15, f"SPF CPIA = Q4/Q4 of the survey year: Q1 surveys, CPIA vs compounded Q1-Q4 forecasts, "
                         f"mean gap {err.mean():.3f} pp (n={len(q1)})")
q4 = lev[lev.QUARTER == 4].dropna(subset=["RGDPB", "RGDP6"])
gap = ((q4.RGDPB / q4[[f"RGDP{k}" for k in range(3, 7)]].mean(axis=1)) - 1).abs() * 100
check(gap.mean() < 0.05, f"SPF RGDPB = next-year annual-average level: Q4 surveys, vs mean of next 4 quarters, "
                         f"mean gap {gap.mean():.4f}% (n={len(q4)})")
g3 = ((lev.RGDP3 / lev.RGDP2) ** 4 - 1) * 100
gg = (grw.DRGDP3 - g3).abs().dropna()
check(gg.mean() < 0.05, f"SPF DRGDP3 = annualized growth from RGDP2 (current qtr) to RGDP3: mean gap {gg.mean():.4f} pp")

ecb = D["ecb_spf"]
r = ecb[ecb.target_type == "rolling"].copy()
r["sq"] = r.vintage.str[-1]
h12 = r[r.original_code.str.contains("HICP.POINT.P12M") & (r.sq == "1")]
check((h12.target.str[5:] == "12").all() and (h12.target.str[:4] == h12.vintage.str[:4]).all(),
      f"ECB HICP 1-year rolling: every Q1 survey targets December of the same year (n={len(h12)})")
g9 = r[r.original_code.str.contains("RGDP.POINT.P9M") & (r.sq == "1")]
check((g9.target.str[-2:] == "Q3").all() and (g9.target.str[:4] == g9.vintage.str[:4]).all(),
      f"ECB GDP 1-year rolling: every Q1 survey targets Q3 of the same year (n={len(g9)})")
check(r.groupby(["original_code", "vintage"]).size().max() == 1,
      "ECB rolling series: exactly one target per survey round")
cy = ecb[ecb.target_type == "year"]
check((cy.target.astype(int) >= cy.vintage.str[:4].astype(int) - 0).all(),
      "ECB calendar-year targets are never before the survey year")
check(ecb.vintage.nunique() == 112 and ecb.vintage.min() == "1999Q1" and ecb.vintage.max() == "2026Q4",
      "ECB: 112 survey rounds, 1999Q1 to 2026Q4, each once")

hmt = D["hmt_uk"]
jan = hmt[(hmt.vintage.str[5:] == "01") & (hmt.statistic == "mean_independent") & (hmt.variable == "GDP")
          & hmt.original_code.str.match(r"table [14]:")]
check(set(jan.target.astype(int) - jan.vintage.str[:4].astype(int)) <= {-1, 0},
      "HMT January editions: short-term tables cover the previous and the current year (as the Treasury labels them)")
check(set(hmt.statistic) == {"mean_independent", "mean_city", "median", "high", "low"},
      f"HMT statistics are the Treasury's 5 groups: {sorted(hmt.statistic.unique())}")

o = D["oecd_eo"].copy()
o["ed"] = o.vintage.str[2:].astype(int)
tab = o[o.variable == "CPI"].groupby(pd.cut(o.ed, [37, 59, 70, 97, 113, 120]), observed=True)["concept"] \
    .value_counts().unstack(fill_value=0)
say("\nOECD inflation measure by edition range (rows):\n")
say(tab.to_markdown())
check((o[(o.variable == "GDP")].concept == "real_gdp").all(), "OECD GDP rows are all real GDP")
eds = sorted(o.ed.unique())
check(eds == list(range(38, 121)), f"OECD editions EO38-EO120 all present ({len(eds)} editions)")
mon = pd.to_datetime(o.groupby("ed").available_date.first()).dt.month
check(mon.isin([5, 6, 7, 11, 12, 1]).all(), f"OECD editions become available in May-July or Nov-Jan: {mon.value_counts().sort_index().to_dict()}")

imf = D["imf_weo"]
mm = pd.to_datetime(imf.available_date).dt.month
check(((imf.vintage.str[0] == "S") & mm.isin([4, 5, 6])).sum() + ((imf.vintage.str[0] == "F") & mm.isin([9, 10, 11])).sum()
      == len(imf), "IMF spring releases become available in Apr-Jun, fall releases in Sep-Nov")

# ------------------------------------------------------------------ 3. plausible ranges
say("\n## 3. Plausible values")
allv = pd.concat(D.values())
yr = allv[allv.target_type.isin(["year", "horizon", "rolling"])]
out = yr[((yr.variable == "GDP") & (yr.value.abs() > 12)) | ((yr.variable == "CPI") & ((yr.value > 20) | (yr.value < -3)))]
say(f"Annual-type values outside GDP |x|<=12 or CPI in [-3, 20]: {len(out)} of {len(yr):,} rows")
if len(out):
    say(out.groupby(["source", "country", "variable", "target"]).value.agg(["min", "max", "count"]).round(1).to_markdown())

# ------------------------------------------------------------------ 4. off-by-one target years
say("\n## 4. Target years are not shifted (errors grow with horizon)")
raw_imf = pd.read_excel(RAW / "imf_weo/WEOhistorical_2026-12-04.xlsx", sheet_name=None, na_values=["."])
act = []
for sh, var in [("ngdp_rpch", "GDP"), ("pcpi_pch", "CPI")]:
    x = raw_imf[sh]
    x = x.assign(country=x.ISOAlpha_3Code.map({"USA": "US", "DEU": "DE", "CAN": "CA", "ESP": "ES", "FRA": "FR",
        "ITA": "IT", "JPN": "JP", "NLD": "NL", "GBR": "GB", "AUS": "AU", "CHE": "CH", "DNK": "DK", "HKG": "HK",
        "SWE": "SE", "NZL": "NZ"}))
    x.loc[x.country.isna() & x.country.isna() & x.iloc[:, 0].astype(str).str.contains("Euro area", case=False), "country"] = "EA"
    act.append(pd.DataFrame({"country": x.country, "variable": var, "target": x.year.astype("Int64").astype(str),
                             "actual": x[f"F2026{sh}"]}).dropna())
act = pd.concat(act)
act = act[act.target.astype(int) <= 2024]
say("Mean absolute error vs the IMF's latest estimate (F2026), by horizon h = target year - year available:\n")
rows = []
for k, d in D.items():
    y = d[(d.target_type == "year")].copy()
    if k == "hmt_uk":
        y = y[y.statistic == "mean_independent"]
    if k == "phil_spf":
        y = y[y.statistic == "mean"]
    y["h"] = y.target.astype(int) - pd.to_datetime(y.available_date).dt.year
    m = y.merge(act, on=["country", "variable", "target"])
    for (v, h), g in m[m.h.between(-1, 1)].groupby(["variable", "h"]):
        rows.append(dict(source=k, variable=v, h=h, n=len(g), mae=(g.value - g.actual).abs().mean()))
t = pd.DataFrame(rows).pivot_table(index=["source", "variable"], columns="h", values="mae").round(2)
say(t.to_markdown())
for (k, v), r_ in t.iterrows():
    vals = [r_.get(h) for h in (-1, 0, 1) if pd.notna(r_.get(h))]
    check(all(a <= b + 0.05 for a, b in zip(vals, vals[1:])), f"{k} {v}: error does not fall as horizon grows")

# ------------------------------------------------------------------ 5. countries are not mislabelled
say("\n## 5. Countries are not swapped: each source vs IMF, same country, same target year, current-year forecasts")
say("(inflation compared from 2003 only: before that the OECD mostly gives the consumption deflator, a different measure)\n")
imf_cur = imf[imf.target.astype(int) == pd.to_datetime(imf.available_date).dt.year]
rows = []
for k, d in D.items():
    if k in ("imf_weo",):
        continue
    y = d[(d.target_type == "year")]
    y = y[y.target.astype(int) == pd.to_datetime(y.available_date).dt.year]
    if k == "hmt_uk":
        y = y[(y.statistic == "mean_independent") & (y.unit == "pct_yoy")]
    if k == "phil_spf":
        continue  # SPF has no current-year GDP and Q4/Q4 CPI; covered by section 4
    y = y[(y.variable == "GDP") | (y.target.astype(int) >= 2003)]  # before 2003 OECD inflation is mostly the deflator
    for c in sorted(y.country.unique()):
        for v in ["GDP", "CPI"]:
            a = y[(y.country == c) & (y.variable == v)].groupby("target").value.mean()
            same = imf_cur[(imf_cur.country == c) & (imf_cur.variable == v)].groupby("target").value.mean()
            j = pd.concat([a, same], axis=1, keys=["src", "imf"]).dropna()
            if len(j) >= 8:
                # best-matching IMF country: should be the same country
                best = max(sorted(imf_cur.country.unique()), key=lambda cc: pd.concat([a, imf_cur[(imf_cur.country == cc) & (imf_cur.variable == v)].groupby("target").value.mean()], axis=1).dropna().corr().iloc[0, 1] if len(pd.concat([a, imf_cur[(imf_cur.country == cc) & (imf_cur.variable == v)].groupby("target").value.mean()], axis=1).dropna()) >= 8 else -1)
                rows.append(dict(source=k, country=c, variable=v, years=len(j), corr=round(j.corr().iloc[0, 1], 3),
                                 best_match=best))
t = pd.DataFrame(rows)
say(t.to_markdown(index=False))
bad = t[(t.best_match != t.country) & (t.country != "EA")]
check(bad.empty, f"every source/country series matches the IMF series of the same country best ({len(bad)} exceptions)")

say(f"\n## Result: {len(fails)} failed checks")
for f in fails:
    say(f"- {f}")
(ROOT / "reference" / "audit_report.md").write_text("\n".join(lines) + "\n")
