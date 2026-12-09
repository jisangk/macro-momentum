"""Build the month-end 12-month-ahead forecasts and the business-cycle signal from clean/*.parquet.

Usage (from the project folder): python3 scripts/build_monthend.py

Outputs
  clean/forecasts_monthend.parquet   one row per month-end, country, variable, source
  clean/business_cycle_signal.parquet one row per month-end, country, variable (sources combined)
  reference/signal_breaks.csv         every break that stops a 1-year change

Method
  1. At each month-end t, each source uses its newest release with available_date <= t that has the
     targets it needs. Calendar-year sources (IMF, OECD, HM Treasury) give a 12-month-ahead forecast
        f = (12 - m)/12 * F(year of t) + m/12 * F(next year),   m = month of t (1..12).
     The Philadelphia Fed SPF gives it directly (4 quarters ahead, RGDP6/RGDP2 and compounded CPI).
  2. The 1-year change is f(t) - f(t - 12 months), computed only when both releases are in the same
     'segment' of the source. A new segment starts when
       - the OECD inflation measure (concept) changes, or
       - an inflation figure for a year that is already over (target = release year - 2) moves by more
         than BREAK_PP between two releases of the same source (an unlabelled change of measure).
  3. Each source's changes are divided by an expanding standard deviation of that source's changes
     (all countries, months up to t only, at least MIN_OBS values), so no future data is used.
  4. The signal is the average of the standardized changes of the sources available at t.
EA (euro area, for the euro and Euribor) uses IMF, OECD and ECB SPF from Jan 1999; before that, and in any
month without a euro-area value, it repeats Germany's signal with is_proxy = True.
"""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN, REF = ROOT / "clean", ROOT / "reference"
COUNTRIES = ["US", "DE", "CA", "ES", "FR", "IT", "JP", "NL", "GB", "AU", "CH", "DK", "HK", "SE", "NZ", "EA"]
EURO_START = "1999-01-31"  # EA uses Germany before the euro, as the Markets tab does for DEM and German rates
MONTHS = pd.date_range("1989-01-31", "2026-11-30", freq="ME")
SIGNAL_START = "1990-01-31"
BREAK_PP = 0.5
MIN_OBS = 24


def load(name):
    d = pd.read_parquet(CLEAN / f"{name}.parquet")
    d["available_date"] = pd.to_datetime(d["available_date"])
    return d


def release_order(d):
    return d.groupby("vintage")["available_date"].first().sort_values()


def cpi_breaks(d, source):
    """Releases where inflation for a year already over (release year - 2) moved more than BREAK_PP."""
    out = []
    rel = release_order(d)
    year_of = {v: t.year for v, t in rel.items()}
    for c, g in d[(d.variable == "CPI") & (d.target_type == "year")].groupby("country"):
        tab = g.pivot_table(index="target", columns="vintage", values="value")
        con = g.groupby("vintage")["concept"].first()
        vs = [v for v in rel.index if v in tab.columns]
        for prev, cur in zip(vs, vs[1:]):
            if con[prev] == con[cur] == "consumption_deflator":
                continue  # a national-accounts deflator is revised like GDP: a jump is a revision, not a new measure
            y = str(year_of[cur] - 2)
            if y in tab.index:
                a, b = tab.at[y, prev], tab.at[y, cur]
                if pd.notna(a) and pd.notna(b) and abs(b - a) > BREAK_PP:
                    out.append(dict(source=source, country=c, variable="CPI", release=cur, previous=prev,
                                    reason=f"inflation for {y} moved {a:.2f} -> {b:.2f}"))
    return out


def concept_breaks(d, source):
    out = []
    rel = release_order(d)
    for (c, v), g in d.groupby(["country", "variable"]):
        con = g.groupby("vintage")["concept"].first().reindex(rel.index).dropna()
        for prev, cur in zip(con.index, con.index[1:]):
            if con[prev] != con[cur]:
                out.append(dict(source=source, country=c, variable=v, release=cur, previous=prev,
                                reason=f"measure {con[prev]} -> {con[cur]}"))
    return out


def monthly_calendar(d, source, stat=None, units=None):
    """Fixed-horizon forecast per month-end from calendar-year targets."""
    d = d[d.target_type == "year"]
    if stat:
        d = d[d.statistic == stat]
    if units:
        d = d[d.apply(lambda r: r["unit"] == units[r["variable"]], axis=1)]
    rows = []
    for (c, v), g in d.groupby(["country", "variable"]):
        rel = release_order(g)
        tab = g.set_index(["vintage", "target"])["value"]
        con = g.groupby("vintage")["concept"].first()
        for t in MONTHS:
            y = t.year
            for vin in reversed(rel.index[rel.values <= t]):  # newest release that has both targets
                a, b = tab.get((vin, str(y))), tab.get((vin, str(y + 1)))
                if a is not None and b is not None:
                    rows.append((t, c, v, source, vin, con[vin], (12 - t.month) / 12 * a + t.month / 12 * b,
                                 (t - rel[vin]).days // 30))
                    break
    return rows


def monthly_spf(d):
    d = d[(d.target == "4Q") & (d.statistic == "mean")]
    rows = []
    for v, g in d.groupby("variable"):
        rel = release_order(g)
        tab = g.set_index("vintage")["value"]
        con = g.groupby("vintage")["concept"].first()
        for t in MONTHS:
            ok = rel.index[rel.values <= t]
            if len(ok):
                vin = ok[-1]
                rows.append((t, "US", v, "PHIL_SPF", vin, con[vin], tab[vin], (t - rel[vin]).days // 30))
    return rows


def main():
    imf, oecd, hmt, spf, ecb = load("imf_weo"), load("oecd_eo"), load("hmt_uk"), load("phil_spf"), load("ecb_spf")
    rows = (monthly_calendar(imf, "IMF_WEO") + monthly_calendar(oecd, "OECD_EO")
            + monthly_calendar(hmt, "HMT_UK", stat="mean_independent", units={"GDP": "pct_yoy", "CPI": "pct_q4q4"})
            + monthly_spf(spf)
            + monthly_calendar(ecb, "ECB_SPF", stat="mean"))
    f = pd.DataFrame(rows, columns=["month_end", "country", "variable", "source", "release", "concept",
                                    "forecast_12m", "release_age_months"])

    # breaks -> segments
    br = pd.DataFrame(cpi_breaks(imf, "IMF_WEO") + cpi_breaks(oecd, "OECD_EO") + concept_breaks(oecd, "OECD_EO")
                      + cpi_breaks(hmt[hmt.statistic == "mean_independent"], "HMT_UK"))
    br = br.drop_duplicates(["source", "country", "variable", "release"])
    REF.mkdir(exist_ok=True)
    br.sort_values(["country", "variable", "source", "release"]).to_csv(REF / "signal_breaks.csv", index=False)
    order = {s: {v: i for i, v in enumerate(release_order(d).index)}
             for s, d in [("IMF_WEO", imf), ("OECD_EO", oecd), ("HMT_UK", hmt), ("PHIL_SPF", spf), ("ECB_SPF", ecb)]}
    brk = br.groupby(["source", "country", "variable"])["release"].apply(lambda s: sorted(order[s.name[0]][r] for r in s)).to_dict()
    f["rel_idx"] = [order[s][r] for s, r in zip(f.source, f.release)]
    f["segment"] = [int(np.searchsorted(brk.get((s, c, v), []), i, side="right"))
                    for s, c, v, i in zip(f.source, f.country, f.variable, f.rel_idx)]

    # 1-year change inside a segment
    f = f.sort_values(["source", "country", "variable", "month_end"])
    key = ["source", "country", "variable"]
    prev = f[key + ["month_end", "forecast_12m", "segment"]].copy()
    prev["month_end"] = prev["month_end"] + pd.offsets.MonthEnd(12)
    f = f.merge(prev, on=key + ["month_end"], how="left", suffixes=("", "_12m_ago"))
    same = f["segment"] == f["segment_12m_ago"]
    f["change_12m"] = np.where(same, f["forecast_12m"] - f["forecast_12m_12m_ago"], np.nan)
    f["change_blocked"] = f["forecast_12m_12m_ago"].notna() & ~same

    # expanding standardization per source and variable (pooled over countries, data up to t only)
    f["change_z"] = np.nan
    for (s, v), g in f.groupby(["source", "variable"]):
        by_month = g.dropna(subset=["change_12m"]).groupby("month_end")["change_12m"]
        n = by_month.count().cumsum()
        ss = by_month.apply(lambda x: (x ** 2).sum()).cumsum()
        sm = by_month.sum().cumsum()
        sd = np.sqrt((ss - sm ** 2 / n) / (n - 1)).where(n >= MIN_OBS)
        idx = g.index
        f.loc[idx, "change_z"] = g["change_12m"] / g["month_end"].map(sd)

    f = f[f.country.isin(COUNTRIES) & (f.month_end >= "1989-01-31")]
    cols = ["month_end", "country", "variable", "source", "release", "release_age_months", "concept",
            "forecast_12m", "segment", "change_12m", "change_blocked", "change_z"]
    f = f[cols].sort_values(["country", "variable", "month_end", "source"]).reset_index(drop=True)
    f.to_parquet(CLEAN / "forecasts_monthend.parquet", index=False)

    s = (f[f.month_end >= SIGNAL_START].dropna(subset=["change_z"])
         .groupby(["month_end", "country", "variable"])
         .agg(signal_z=("change_z", "mean"), change_pp=("change_12m", "mean"),
              n_sources=("source", "size"), sources=("source", lambda x: "+".join(sorted(x))))
         .reset_index())
    s["is_proxy"] = False
    ea = s[(s.country == "EA") & (s.month_end >= EURO_START)]
    de = s[s.country == "DE"].copy()
    have = set(zip(ea.month_end, ea.variable))
    proxy = de[[(m, v) not in have for m, v in zip(de.month_end, de.variable)]].copy()
    proxy["country"], proxy["is_proxy"] = "EA", True
    proxy["sources"] = "DE proxy: " + proxy["sources"]
    s = pd.concat([s[s.country != "EA"], ea, proxy]).sort_values(["month_end", "country", "variable"]).reset_index(drop=True)
    s.to_parquet(CLEAN / "business_cycle_signal.parquet", index=False)
    print(f"forecasts_monthend: {len(f):,} rows | business_cycle_signal: {len(s):,} rows | breaks: {len(br)}")


if __name__ == "__main__":
    main()
