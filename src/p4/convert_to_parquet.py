"""Convert the raw forecast files in raw/ to one long-format parquet file per source in clean/.

Usage (from the project folder):
    python3 scripts/convert_to_parquet.py imf spf ecb hmt oecd_old oecd_mid oecd_new oecd_combine
    python3 scripts/convert_to_parquet.py all

Every output file has the same columns:
    source         IMF_WEO, PHIL_SPF, ECB_SPF, HMT_UK, OECD_EO
    country        2-letter code (US, DE, ..., GB, EA = euro area)
    variable       GDP (real GDP growth) or CPI (consumer price inflation, the role in the signal)
    concept        exact measure: real_gdp, cpi, hicp, cpi_harmonised, consumption_deflator
    target_type    year | quarter | horizon | rolling | long_term
    target         e.g. '2027', '2027Q1', '4Q', '2027-09', 'LT'
    vintage        source label of the release: 'F2026', '2026Q4', 'EO120', '2026-11'
    vintage_date   exact publication day where the source gives one (else empty)
    available_date first month-end at which the value may be used in a signal
    value          percent
    unit           pct_yoy | pct_q4q4 | pct_saar | pct_4q
    statistic      mean, median, ... (forecaster aggregate)
    original_code  exact series / column used, so every number can be traced back
Raw files are never changed.
"""
import io, re, sys, glob, zipfile, warnings
from pathlib import Path
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW, CLEAN = ROOT / "raw", ROOT / "clean"
PARTS = CLEAN / "_parts"
COLS = ["source", "country", "variable", "concept", "target_type", "target", "vintage", "vintage_date",
        "available_date", "value", "unit", "statistic", "original_code"]
ISO = {"USA": "US", "DEU": "DE", "CAN": "CA", "ESP": "ES", "FRA": "FR", "ITA": "IT", "JPN": "JP",
       "NLD": "NL", "GBR": "GB", "AUS": "AU", "CHE": "CH", "DNK": "DK", "HKG": "HK", "SWE": "SE", "NZL": "NZ"}
OECD_ISO = [k for k in ISO if k != "HKG"] + ["EA"]  # the OECD does not cover Hong Kong; EA = euro area
ISO_EA = {**ISO, "EA": "EA", "G163": "EA"}  # G163 = IMF code for the euro area
RBA_ZIP = RAW / "rba_rdp2026-05" / "rdp-2026-05-supplementary-information_2026-12-08.zip"


def month_end(s):
    return pd.to_datetime(s) + pd.offsets.MonthEnd(0)


def finish(df, name):
    """Order columns, set types, drop empty values, check rules, write clean/<name>.parquet."""
    df = df[COLS].copy()
    df["value"] = pd.to_numeric(df["value"], errors="coerce").astype("float64")
    df = df.dropna(subset=["value"])
    for c in ["vintage_date", "available_date"]:
        df[c] = pd.to_datetime(df[c]).dt.date
    for c in COLS:
        if c not in ("vintage_date", "available_date", "value"):
            df[c] = df[c].astype(str)
    assert df["available_date"].notna().all(), f"{name}: missing available_date"
    vd = pd.to_datetime(df["vintage_date"])
    bad = vd.notna() & (vd > pd.to_datetime(df["available_date"]))
    assert not bad.any(), f"{name}: {bad.sum()} rows usable before publication"
    key = ["country", "variable", "concept", "target_type", "target", "vintage", "unit", "statistic"]
    dup = df.duplicated(key, keep=False)
    assert not dup.any(), f"{name}: {dup.sum()} duplicate rows, e.g.\n{df[dup].head()}"
    df = df.sort_values(["country", "variable", "available_date", "target_type", "target", "statistic"])
    out = CLEAN / f"{name}.parquet"
    df.to_parquet(out, index=False)
    print(f"{name}: {len(df):,} rows -> {out.relative_to(ROOT)}")
    return df


# ---------------------------------------------------------------- IMF WEO historical forecasts
def imf():
    f = RAW / "imf_weo" / "WEOhistorical_2026-12-04.xlsx"
    rel = pd.read_csv(ROOT / "reference" / "weo_release_dates.csv")
    rel = rel.set_index("vintage")
    out = []
    for sheet, var in [("ngdp_rpch", "GDP"), ("pcpi_pch", "CPI")]:
        d = pd.read_excel(f, sheet_name=sheet, na_values=["."])
        d = d[d["ISOAlpha_3Code"].isin(ISO_EA)]
        vcols = [c for c in d.columns if re.fullmatch(r"[SF]\d{4}" + sheet, str(c))]
        long = d.melt(id_vars=["ISOAlpha_3Code", "year"], value_vars=vcols, var_name="col", value_name="value")
        long["vintage"] = long["col"].str[:5]
        long["country"] = long["ISOAlpha_3Code"].map(ISO_EA)
        long["variable"], long["target_type"] = var, "year"
        long["target"] = long["year"].astype(int).astype(str)
        ok = ~rel["note"].str.contains("before title month", na=False)  # early chapter dates are not release dates
        long["vintage_date"] = pd.to_datetime(long["vintage"].map(rel["imf_listed_date"].where(ok)))
        long["concept"] = "real_gdp" if var == "GDP" else np.where(long["country"] == "EA", "hicp", "cpi")
        long["available_date"] = pd.to_datetime(long["vintage"].map(rel["available_date"]))
        long["unit"], long["statistic"] = "pct_yoy", "imf_staff"
        long["original_code"] = long["col"]
        long["source"] = "IMF_WEO"
        out.append(long)
    return finish(pd.concat(out), "imf_weo")


# ---------------------------------------------------------------- Philadelphia Fed SPF
def spf_release_dates():
    txt = (RAW / "phil_spf" / "spf-release-dates_2026-12-04.txt").read_text(errors="replace")
    rows, year = [], None
    for line in txt.splitlines():
        m = re.match(r"\s*(\d{4})?\s+Q([1-4])\s+(\d+/\d+/\d+)\**\s+(\d+/\d+/\d+)", line)
        if not m:
            continue
        year = int(m.group(1)) if m.group(1) else year
        rows.append((f"{year}Q{m.group(2)}", pd.to_datetime(m.group(4), format="%m/%d/%y")))
    return dict(rows)


def spf():
    rel = spf_release_dates()
    folder = RAW / "phil_spf"
    out = []
    for stat in ["Mean", "Median"]:
        lev = pd.read_excel(folder / f"{stat}_RGDP_Level_2026-12-04.xlsx")
        grw = pd.read_excel(folder / f"{stat}_RGDP_Growth_2026-12-04.xlsx")
        cpi = pd.read_excel(folder / f"{stat}_CPI_Level_2026-12-04.xlsx")
        for d in (lev, grw, cpi):
            for c in d.columns:
                d[c] = pd.to_numeric(d[c], errors="coerce")
        base = lev[["YEAR", "QUARTER"]].astype(int)
        recs = []

        def add(var, ttype, target, values, unit, code):
            recs.append(pd.DataFrame({"YEAR": base.YEAR, "QUARTER": base.QUARTER, "variable": var,
                                      "target_type": ttype, "target": target, "value": values.values,
                                      "unit": unit, "original_code": code}))

        qidx = pd.PeriodIndex.from_fields(year=base.YEAR, quarter=base.QUARTER, freq="Q")
        # quarterly annualized rates, current quarter (k=0) to 4 quarters ahead (k=4)
        for k in range(5):
            tq = (qidx + k).astype(str)
            add("GDP", "quarter", pd.Series(tq), grw[f"DRGDP{k + 2}"], "pct_saar", f"DRGDP{k + 2}")
            add("CPI", "quarter", pd.Series(tq), cpi[f"CPI{k + 2}"], "pct_saar", f"CPI{k + 2}")
        # 4-quarter-ahead: from the current-quarter level to the level 4 quarters later
        add("GDP", "horizon", pd.Series(["4Q"] * len(base)), (lev.RGDP6 / lev.RGDP2 - 1) * 100, "pct_4q", "RGDP6/RGDP2")
        c4 = np.prod([(1 + cpi[f"CPI{k}"] / 100) ** 0.25 for k in range(3, 7)], axis=0)
        add("CPI", "horizon", pd.Series(["4Q"] * len(base)), pd.Series((c4 - 1) * 100), "pct_4q", "compound CPI3-CPI6")
        # calendar years: GDP annual-average growth for next years (same-survey levels, so no base-year break)
        for k, (a, b) in enumerate([("RGDPA", "RGDPB"), ("RGDPB", "RGDPC"), ("RGDPC", "RGDPD")], start=1):
            add("GDP", "year", (base.YEAR + k).astype(str), (lev[b] / lev[a] - 1) * 100, "pct_yoy", f"{b}/{a}")
        # CPI calendar years are Q4-over-Q4
        for k, c in enumerate(["CPIA", "CPIB", "CPIC"]):
            add("CPI", "year", (base.YEAR + k).astype(str), cpi[c], "pct_q4q4", c)
        d = pd.concat(recs).reset_index(drop=True)
        d["vintage"] = d.YEAR.astype(str) + "Q" + d.QUARTER.astype(str)
        d["vintage_date"] = pd.to_datetime(d["vintage"].map(rel))
        # no release dates before 1990 Q2: use the end of the survey quarter
        q_end = pd.Series(pd.PeriodIndex(d["vintage"], freq="Q").end_time.normalize(), index=d.index)
        d["available_date"] = month_end(d["vintage_date"].where(d["vintage_date"].notna(), q_end))
        d["statistic"] = stat.lower()
        out.append(d)
    d = pd.concat(out)
    d["source"], d["country"] = "PHIL_SPF", "US"
    d["concept"] = d["variable"].map({"GDP": "real_gdp", "CPI": "cpi"})
    return finish(d, "phil_spf")


# ---------------------------------------------------------------- ECB SPF (euro area)
def ecb():
    e = pd.read_csv(RAW / "ecb_spf" / "ecb_spf_hicp_rgdp_2026-12-04.csv")
    e = e[e.FREQ.isin(["Q", "M"])]  # SPF.A.* annual-frequency series are left out (meaning unclear)
    var = {"HICP": "CPI", "RGDP": "GDP"}
    # rolling horizons: TIME_PERIOD is the target period; shift back to the survey quarter
    roll = {("HICP", "P12M"): ("M", 11), ("HICP", "P24M"): ("M", 23),
            ("RGDP", "P9M"): ("Q", 2), ("RGDP", "P21M"): ("Q", 6)}
    rows = []
    for _, r in e.iterrows():
        topic, hz = r.FCT_TOPIC, str(r.FCT_HORIZON)
        if re.fullmatch(r"\d{4}", hz) or hz == "LT":
            survey = pd.Period(r.TIME_PERIOD.replace("-", ""), freq="Q")
            ttype, target = ("year", hz) if hz != "LT" else ("long_term", "LT")
        elif (topic, hz) in roll:
            f, lag = roll[(topic, hz)]
            tp = pd.Period(r.TIME_PERIOD.replace("-Q", "Q"), freq=f)
            if f == "M" and tp.month not in (3, 6, 9, 12):
                continue  # 2 off-cycle points (2020-02, 2021-02) that do not belong to a quarterly round
            survey = (tp - lag).asfreq("Q") if f == "M" else tp - lag
            ttype, target = "rolling", str(tp)
        else:
            continue  # nowcasts (M0M, M3M) and very long rolling horizons
        rows.append(dict(variable=var[topic], target_type=ttype, target=target, vintage=str(survey),
                         value=r.OBS_VALUE, original_code=r.KEY,
                         available_date=(survey.start_time + pd.offsets.MonthEnd(2))))
    d = pd.DataFrame(rows)
    d["source"], d["country"], d["unit"], d["statistic"] = "ECB_SPF", "EA", "pct_yoy", "mean"
    d["concept"] = d["variable"].map({"GDP": "real_gdp", "CPI": "hicp"})
    d["vintage_date"] = pd.NaT  # exact publication dates not in the file; available = end of 2nd survey month
    return finish(d, "ecb_spf")


# ---------------------------------------------------------------- HM Treasury (UK, monthly, 2010+)
def hmt():
    d = pd.read_csv(RAW / "hmt_uk" / "database_of_average_forecasts_for_the_UK_economy_2026-12-08.csv",
                    encoding="latin-1")
    keep = {"GDP": ("GDP", "pct_yoy"), "CPI (Q4)": ("CPI", "pct_q4q4"), "CPI (annual)": ("CPI", "pct_yoy")}
    d = d[d.variable.isin(keep)].copy()
    d["short"] = d.table_number.astype(str).isin(["1", "2", "4", "5"])
    d = d.sort_values("short", ascending=False).drop_duplicates(
        ["date_publication", "variable", "date_forecasted", "forecaster"])  # short-term tables first
    pub = pd.to_datetime(pd.to_numeric(d.date_publication), unit="D", origin="1899-12-30")
    stat = {"Independent": "mean_independent", "City": "mean_city", "Median": "median",
            "Highest": "high", "Lowest": "low"}
    out = pd.DataFrame({
        "source": "HMT_UK", "country": "GB", "variable": d.variable.map(lambda v: keep[v][0]),
        "target_type": "year", "target": d.date_forecasted.astype(int).astype(str),
        "concept": d.variable.map(lambda v: "real_gdp" if v == "GDP" else "cpi"),
        "vintage": pub.dt.strftime("%Y-%m"), "vintage_date": pd.NaT,  # file gives the month only
        "available_date": month_end(pub),
        "value": d.value, "unit": d.variable.map(lambda v: keep[v][1]), "statistic": d.forecaster.map(stat),
        "original_code": "table " + d.table_number.astype(str) + ": " + d.variable})
    return finish(out, "hmt_uk")


# ---------------------------------------------------------------- OECD Economic Outlook
def oecd_dates():
    """Edition number -> (vintage_date, available_date) from the RBA publication-date file."""
    z = zipfile.ZipFile(RBA_ZIP)
    s = pd.read_excel(io.BytesIO(z.read("Raw_data/Publication_dates/Publication_dates.xlsx")), sheet_name="OECD")
    ed = s.columns[0]
    datecols = [c for c in s.columns if c.startswith("Publication date") or c.startswith("Estimated date")]
    s = s.dropna(subset=[ed])
    meyer = [c for c in datecols if "Meyer" in c][0]
    ilib = [c for c in datecols if "ilibrary" in c][0]
    est = [c for c in datecols if c.startswith("Estimated")][0]
    res = {}
    for _, r in s.iterrows():
        # Month of publication: the OECD's own edition list first, then the OECD iLibrary date.
        # The 'estimated' column is a last resort (it is months off for EO114-EO117).
        pub = next((pd.Timestamp(r[c]) for c in (meyer, ilib, est) if pd.notna(r[c])), None)
        if pub is None:
            continue
        il = pd.Timestamp(r[ilib]) if pd.notna(r[ilib]) else None
        exact = il if il is not None and il.to_period("M") == pub.to_period("M") else pd.NaT
        res[int(r[ed])] = (exact, month_end(pub))
    res[119] = (pd.Timestamp("2026-06-03"), month_end("2026-06-03"))  # OECD media advisory
    res[120] = (pd.Timestamp("2026-12-04"), month_end("2026-12-04"))  # OECD launch remarks
    return res


def euro_code(locations):
    """The euro-area code in an OECD.Stat file: EUZ (to 2009), then EA13...EA17 as members joined.
    Where a file has two, the larger membership (the current one at the time) is used."""
    cands = [c for c in locations if re.fullmatch(r"EA\d\d|EUZ", str(c))]
    if not cands:
        return "__none__"
    ea = [c for c in cands if c.startswith("EA")]
    return max(ea, key=lambda c: int(c[2:])) if ea else "EUZ"


def oecd_edition_for(month_year, dates):
    """Map a file name like 'dec1996' to the edition published within 45 days of that month."""
    t = pd.Timestamp(pd.to_datetime(month_year[:3] + month_year[3:7], format="%b%Y")) + pd.Timedelta(days=14)
    near = [e for e, (_, ad) in dates.items() if abs((ad - pd.Timedelta(days=15) - t).days) <= 45]
    assert len(near) == 1, f"{month_year}: editions {near}"
    return near[0]


OECD_MEASURES = ["GDPV", "GDPV_ANNPCT", "CPI", "CPI_YTYPCT", "CPIH", "CPIH_YTYPCT", "PCP"]
# Order of preference. The first measure with both current- and next-year values is used.
# CPIH = harmonised CPI (often the only CPI for the UK and euro countries in 2002-2015);
# PCP = private consumption deflator (the only inflation measure before about 2002).
OECD_CANDIDATES = {"GDP": [("rate", "GDPV_ANNPCT"), ("level", "GDPV")],
                   "CPI": [("rate", "CPI_YTYPCT"), ("level", "CPI"), ("rate", "CPIH_YTYPCT"),
                           ("level", "CPIH"), ("level", "PCP")]}


def oecd_rows(levels, rates, edition, dates, code_prefix=""):
    """levels/rates: DataFrames with iso3, measure, year, value. Growth from a published rate if present,
    otherwise the year-on-year change of the annual level within the same edition."""
    vdate, adate = dates[edition]
    y0 = adate.year
    out = []
    for iso3 in OECD_ISO:
        for var, cands in OECD_CANDIDATES.items():
            if iso3 == "EA" and var == "CPI":  # HICP is the euro area's own inflation measure
                cands = [c for c in cands if "CPIH" in c[1]] + [c for c in cands if "CPIH" not in c[1]]
            options = []
            for kind, code in cands:
                src = rates if kind == "rate" else levels
                if src is None:
                    continue
                s = src[(src.iso3 == iso3) & (src.measure == code)].set_index("year")["value"].sort_index()
                s = s[~s.index.duplicated()].dropna()
                if kind == "level":
                    if len(s) < 2:
                        continue
                    full = s.reindex(range(s.index.min(), s.index.max() + 1)).where(lambda x: x > 0)
                    s, code = ((full / full.shift(1) - 1) * 100).dropna(), f"{code} level, yoy"
                    s = s[s.between(-30, 60)]  # a jump outside this range is a series break, not growth
                s = s[(s.index >= y0 - 2) & (s.index <= y0 + 3)]
                if not s.empty:
                    options.append((s, code))
            full_options = [o for o in options if y0 in o[0].index and y0 + 1 in o[0].index]
            if not (full_options or options):
                continue
            ser, code = (full_options or options)[0]
            out.append(pd.DataFrame({"country": ISO_EA[iso3], "variable": var, "target": ser.index.astype(str),
                                     "value": ser.values, "original_code": code_prefix + code}))
    d = pd.concat(out)
    d["vintage"], d["vintage_date"], d["available_date"] = f"EO{edition:03d}", vdate, adate
    return d


def oecd_old():
    """1985-1996: Excel files per country, codes like 'Y.USA.GDPV' in column 2."""
    import xlrd
    dates = oecd_dates()
    z = zipfile.ZipFile(RBA_ZIP)
    P = "Raw_data/OECD_data/all_variables_1985_1996/"
    names = [n for n in z.namelist() if n.startswith(P) and n.lower().endswith(".xls")]
    parts = []
    for folder in sorted({n[len(P):].split("/")[0] for n in names}):
        edition = int(re.match(r"EO(\d+)", folder).group(1))
        recs = []
        files = sorted([n for n in names if n.startswith(P + folder + "/")],
                       key=lambda n: (0 if re.search(r"[A-Z]{3}C\d", n.split("/")[-1]) else 1, n))  # 'C' files first
        for n in files:
            try:
                sh = xlrd.open_workbook(file_contents=z.read(n)).sheet_by_index(0)
            except Exception:
                continue
            years = [str(int(y)) if isinstance(y, float) else str(y).strip() for y in sh.row_values(0)[2:]]
            for r in range(1, sh.nrows):
                m = re.fullmatch(r"Y\.([A-Z]{3})\.(GDPV|PCP|CPIH|CPI)", str(sh.cell_value(r, 1)).strip())
                if not m or m.group(1) not in OECD_ISO:
                    continue
                for yr, v in zip(years, sh.row_values(r)[2:]):
                    if re.fullmatch(r"\d{4}", str(yr).strip()) and isinstance(v, float):
                        recs.append((m.group(1), m.group(2), int(str(yr).strip()), v))
        lv = pd.DataFrame(recs, columns=["iso3", "measure", "year", "value"]).drop_duplicates(
            ["iso3", "measure", "year"], keep="first")
        parts.append(oecd_rows(lv, None, edition, dates, code_prefix=f"{folder}: "))
        print("  ", folder, "->", f"EO{edition}", len(parts[-1]), "rows")
    PARTS.mkdir(parents=True, exist_ok=True)
    pd.concat(parts).to_parquet(PARTS / "oecd_old.parquet", index=False)


def oecd_mid():
    """Dec 1996 - Jun 2015 (all variables) and Nov 2015 - Jun 2023 (ready-made growth): OECD.Stat csv files."""
    dates = oecd_dates()
    z = zipfile.ZipFile(RBA_ZIP)
    parts = []
    for sub in ["all_variables_1996_2015", "ready_made_growth_2015_2023"]:
        P = f"Raw_data/OECD_data/{sub}/"
        for n in sorted(x for x in z.namelist() if x.startswith(P) and x.endswith(".csv")):
            fname = n[len(P):-4]
            if fname == "jun2020_doublehit":
                continue  # June 2020 had two scenarios; the single-hit scenario is kept
            edition = oecd_edition_for(fname[:7], dates)
            d = pd.read_csv(z.open(n), encoding="utf-8-sig", dtype=str)
            d.columns = [c.strip().strip('"') for c in d.columns]
            d = d.rename(columns={"VAR": "VARIABLE"})  # dec2004, jun2005, dec2005 use 'VAR'
            d["LOCATION"] = d["LOCATION"].replace(euro_code(d["LOCATION"].unique()), "EA")
            d = d[d.LOCATION.isin(OECD_ISO) & (d.FREQUENCY == "A") &
                  d.VARIABLE.isin(OECD_MEASURES)]
            d = pd.DataFrame({"iso3": d.LOCATION, "measure": d.VARIABLE, "year": d.TIME.astype(int),
                              "value": pd.to_numeric(d.Value, errors="coerce")})
            parts.append(oecd_rows(d, d, edition, dates, code_prefix=f"{fname}: "))
            print("  ", fname, "->", f"EO{edition}", len(parts[-1]), "rows")
    PARTS.mkdir(parents=True, exist_ok=True)
    pd.concat(parts).to_parquet(PARTS / "oecd_mid.parquet", index=False)


def oecd_new(which=None):
    """EO114 (Nov 2023) - EO118 (Dec 2025) from the RBA zip, EO119-EO120 downloaded from OECD Data Explorer.
    which: optional list of edition numbers, to split the slow large files across runs."""
    dates = oecd_dates()
    z = zipfile.ZipFile(RBA_ZIP)
    srcs = {}
    for n in z.namelist():
        if "all_variables_2024_2025/" in n and n.endswith(".csv"):
            srcs.setdefault(int(re.search(r"EO_(\d+)@", n).group(1)), []).append(("zip", n))
    for f in sorted(glob.glob(str(RAW / "oecd_eo" / "oecd_EO*_gdp_cpi_*.csv"))):
        srcs.setdefault(int(re.search(r"EO(\d+)_", Path(f).name).group(1)), []).append(("file", f))
    PARTS.mkdir(parents=True, exist_ok=True)
    for edition in sorted(srcs):
        if which and edition not in which:
            continue
        keep = []
        for kind, n in srcs[edition]:
            fh = z.open(n) if kind == "zip" else open(n, "rb")
            for ch in pd.read_csv(fh, usecols=["REF_AREA", "MEASURE", "FREQ", "TIME_PERIOD", "OBS_VALUE"],
                                  dtype=str, chunksize=500_000):
                ch = ch.assign(REF_AREA=ch.REF_AREA.replace("EA17", "EA"))  # OECD euro-area aggregate
                keep.append(ch[ch.REF_AREA.isin(OECD_ISO) & (ch.FREQ == "A") &
                               ch.MEASURE.isin(OECD_MEASURES)])
        d = pd.concat(keep).drop_duplicates(["REF_AREA", "MEASURE", "TIME_PERIOD"])
        d = pd.DataFrame({"iso3": d.REF_AREA, "measure": d.MEASURE, "year": d.TIME_PERIOD.astype(int),
                          "value": pd.to_numeric(d.OBS_VALUE, errors="coerce")})
        part = oecd_rows(d, d, edition, dates, code_prefix=f"DF_EO_{edition}: ")
        part.to_parquet(PARTS / f"oecd_new_EO{edition}.parquet", index=False)
        print("  ", f"EO{edition}", [k for k, _ in srcs[edition]], len(part), "rows")


def oecd_combine():
    d = pd.concat([pd.read_parquet(p) for p in sorted(PARTS.glob("oecd_*.parquet"))])
    d["source"], d["target_type"], d["statistic"] = "OECD_EO", "year", "oecd_staff"
    d["unit"] = "pct_yoy"
    m = d["original_code"].str.split(": ").str[-1].str.split(" ").str[0]
    d["concept"] = m.map({"GDPV_ANNPCT": "real_gdp", "GDPV": "real_gdp", "CPI_YTYPCT": "cpi", "CPI": "cpi",
                          "CPIH_YTYPCT": "cpi_harmonised", "CPIH": "cpi_harmonised", "PCP": "consumption_deflator"})
    assert d["concept"].notna().all(), d.loc[d["concept"].isna(), "original_code"].unique()
    return finish(d, "oecd_eo")


if __name__ == "__main__":
    steps = sys.argv[1:] or ["all"]
    if steps == ["all"]:
        steps = ["imf", "spf", "ecb", "hmt", "oecd_old", "oecd_mid", "oecd_new", "oecd_combine"]
    CLEAN.mkdir(exist_ok=True)
    for s in steps:
        if s.startswith("oecd_new:"):  # e.g. oecd_new:114,115
            oecd_new([int(x) for x in s.split(":")[1].split(",")])
        else:
            globals()[s]()
