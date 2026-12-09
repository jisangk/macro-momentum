# clean/ — forecast data in one long format

Built by `scripts/convert_to_parquet.py` from the unchanged files in `raw/`.
Checked by `scripts/audit_clean.py` (report: `reference/audit_report.md`, 46 checks, 0 failed on 2026-12-08).
Rebuild: `python3 scripts/convert_to_parquet.py all`, `python3 scripts/audit_clean.py`, `python3 scripts/build_monthend.py`.
Rebuilding needs two raw files that are not in the shared Drive folder: the RBA zip (458 MB, link in `manifest.csv`) and, if missing, the IMF `WEOhistorical` file. The outputs in this folder do not need them.

## Files

| File | Source | Countries | Releases | Frequency | First available |
|---|---|---|---|---|---|
| `imf_weo.parquet` | IMF World Economic Outlook | 15 | S1990–F2026 (74) | 2 per year | 1990-06 |
| `oecd_eo.parquet` | OECD Economic Outlook | 14 (no HK) | EO38–EO120 (83) | 2 per year | 1985-12 |
| `phil_spf.parquet` | Philadelphia Fed SPF | US | 1968Q4–2026Q4 | quarterly | 1968-12 |
| `ecb_spf.parquet` | ECB SPF | EA (euro area) | 1999Q1–2026Q4 | quarterly | 1999-02 |
| `hmt_uk.parquet` | HM Treasury comparison | GB | 2010-01–2026-11 | monthly | 2010-01 |

| `forecasts_monthend.parquet` | Built from the files above | 15 + EA | — | monthly | 1989-01 |
| `business_cycle_signal.parquet` | Built from the file above | 15 + EA | — | monthly | 1990-02 (HK 1991-07) |

`_parts/` holds intermediate OECD pieces used to build `oecd_eo.parquet`. Do not use them directly.

## Columns (same in every file)

| Column | Meaning |
|---|---|
| `source` | IMF_WEO, OECD_EO, PHIL_SPF, ECB_SPF, HMT_UK |
| `country` | 2-letter code; GB = United Kingdom, EA = euro area (IMF from F1999, OECD from Dec 1996, ECB SPF) |
| `variable` | Role in the signal: `GDP` (growth) or `CPI` (inflation) |
| `concept` | Exact measure: `real_gdp`, `cpi`, `hicp`, `cpi_harmonised`, `consumption_deflator` |
| `target_type` | `year`, `quarter`, `horizon` (4Q ahead), `rolling` (ECB), `long_term` |
| `target` | `2027`, `2027Q1`, `4Q`, `2027-09`, `LT` |
| `vintage` | Release label: `F2026`, `EO120`, `2026Q4`, `2026-11` |
| `vintage_date` | Exact publication day, **only** where the source gives one; otherwise empty |
| `available_date` | **Use this one.** First month-end at which the value may enter a signal |
| `value` | Percent |
| `unit` | `pct_yoy` (calendar-year average), `pct_q4q4` (Q4 over Q4), `pct_saar` (quarter, annualized), `pct_4q` (4 quarters ahead) |
| `statistic` | `imf_staff`, `oecd_staff`, `mean`, `median`, HMT: `mean_independent`, `mean_city`, `median`, `high`, `low` |
| `original_code` | Raw column or series used, to trace each number back |

## How available_date is set

| Source | Rule |
|---|---|
| IMF | `reference/weo_release_dates.csv`: later of title month and IMF-listed month; 1990–97 unverified dates +1 month |
| OECD | Month from the OECD's own edition list, else the OECD iLibrary date (RBA `Publication_dates.xlsx`); EO119 = 3 Jun 2026, EO120 = 4 Dec 2026 |
| Phil SPF | Month of the news release date; before 1990Q2 (no dates), end of the survey quarter |
| ECB SPF | End of the 2nd month of the survey quarter (release dates not in the file; safe side) |
| HMT | End of the publication month (the file gives the month only) |

## Caveats — read before building the signal

1. **OECD inflation changes measure over time.** EO38–EO70 (1985–2001): consumption deflator only. Later: CPI, or harmonised CPI where the OECD gives no national CPI (UK and euro countries, often 2002–2015). Filter or check `concept`.
2. **UK inflation before 2003 differs by source.** IMF uses the UK retail price measure; OECD uses the deflator. They can differ by several points (1990: 8.7% vs 4.6%).
3. **Phil SPF has no current-year GDP growth** (needs last year's level, not in the files). Use the `4Q` horizon (RGDP6/RGDP2) or next-year (`RGDPB/RGDPA`). SPF CPI calendar years are Q4/Q4, not annual averages.
4. **HMT January editions** cover the previous and the current year, not the next year. The "independent average" pools forecasts made in the last 3 months.
5. **ECB SPF**: `SPF.A.*` series and 2 off-cycle points (Feb 2020, Feb 2021) are left out. Rolling targets are the target month (HICP) or quarter (GDP).
6. **OECD June 2020 (EO107)** had two scenarios; the single-hit scenario is used.
7. **OECD growth before EO114** is often computed from levels in the same edition (`original_code` ends in `level, yoy`); level breaks that give impossible growth are rejected.

## Month-end forecasts and signal (`scripts/build_monthend.py`)

**`forecasts_monthend.parquet`**: one row per month-end, country, variable (GDP, CPI) and source.
- `forecast_12m`: 12-month-ahead forecast from the newest release available at that month-end.
  IMF, OECD, HM Treasury: f = ((12 − m)/12) × F(this year) + (m/12) × F(next year), m = month (1–12).
  Philadelphia Fed SPF: the 4-quarter-ahead forecast directly.
- `release`, `release_age_months`, `concept`: which release was used, how old it was, which measure.
- `segment`: a new segment starts at a break (see `reference/signal_breaks.csv`): an OECD change of
  inflation measure, or a CPI figure for a year already over that moved more than 0.5 points between
  two releases (an unlabelled change of measure, e.g. UK RPIX to CPI in the IMF spring 2004 release).
- `change_12m`: forecast_12m(t) − forecast_12m(t − 12), only inside one segment (else empty, and
  `change_blocked` = True).
- `change_z`: change_12m divided by the expanding standard deviation of that source's changes
  (all countries, data up to t only, at least 24 values). No future data is used.

**`business_cycle_signal.parquet`**: one row per month-end, country, variable.
- `signal_z`: average `change_z` over the sources available (`sources`, `n_sources`).
- `change_pp`: average raw change in percentage points, for reading only.
- `is_proxy`: True on EA rows that repeat Germany's signal (all months before Jan 1999). From Jan 1999 the EA
  signal uses IMF, OECD and, from 2002, the ECB SPF. Use EA for the euro and Euribor from 1999, as the Markets tab
  uses DEM and German rates before 1999.
- For the euro area the OECD inflation measure is the harmonised index (HICP) first; before 2002 only the deflator exists.
- Signs follow the paper: rising GDP forecasts are bullish for equities and currencies and bearish
  for bonds; rising inflation forecasts are bearish for equities and bonds, bullish for currencies.

Check against consensus surveys (official IMF+OECD signal only, excluding Mar 2020–Dec 2021):
correlation 0.80–0.85 for GDP and 0.75–0.83 for CPI, same sign in 78–86% of months (UK vs HM Treasury,
US vs Philadelphia Fed SPF). Euro area vs ECB SPF: 0.94 (GDP) and 0.90 (CPI), same sign 88%.
