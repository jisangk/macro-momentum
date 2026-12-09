# Audit of clean/ parquet files

## 1. Schema, types and dates
- PASS: ecb_spf: columns in standard order
- PASS: ecb_spf: value is float64 with no gaps
- PASS: ecb_spf: every available_date is a month-end
- PASS: ecb_spf: never available before publication
  ecb_spf: 1,484 rows, 1 countries, 112 releases, available 1999-02-28 to 2026-11-30, concepts ['hicp', 'real_gdp']
- PASS: hmt_uk: columns in standard order
- PASS: hmt_uk: value is float64 with no gaps
- PASS: hmt_uk: every available_date is a month-end
- PASS: hmt_uk: never available before publication
  hmt_uk: 5,520 rows, 1 countries, 201 releases, available 2010-01-31 to 2026-11-30, concepts ['cpi', 'real_gdp']
- PASS: imf_weo: columns in standard order
- PASS: imf_weo: value is float64 with no gaps
- PASS: imf_weo: every available_date is a month-end
- PASS: imf_weo: never available before publication
- PASS: imf_weo: available at most 2 months after publication (max 30.0 days)
  imf_weo: 18,492 rows, 16 countries, 74 releases, available 1990-06-30 to 2026-10-31, concepts ['cpi', 'hicp', 'real_gdp']
- PASS: oecd_eo: columns in standard order
- PASS: oecd_eo: value is float64 with no gaps
- PASS: oecd_eo: every available_date is a month-end
- PASS: oecd_eo: never available before publication
- PASS: oecd_eo: available at most 2 months after publication (max 30.0 days)
  oecd_eo: 10,870 rows, 15 countries, 83 releases, available 1985-12-31 to 2026-12-31, concepts ['consumption_deflator', 'cpi', 'cpi_harmonised', 'real_gdp']
- PASS: phil_spf: columns in standard order
- PASS: phil_spf: value is float64 with no gaps
- PASS: phil_spf: every available_date is a month-end
- PASS: phil_spf: never available before publication
- PASS: phil_spf: available at most 2 months after publication (max 30.0 days)
  phil_spf: 6,508 rows, 1 countries, 233 releases, available 1968-12-31 to 2026-11-30, concepts ['cpi', 'real_gdp']

## 2. Labels against the source definitions
- PASS: SPF CPIA = Q4/Q4 of the survey year: Q1 surveys, CPIA vs compounded Q1-Q4 forecasts, mean gap 0.085 pp (n=45)
- PASS: SPF RGDPB = next-year annual-average level: Q4 surveys, vs mean of next 4 quarters, mean gap 0.0222% (n=46)
- PASS: SPF DRGDP3 = annualized growth from RGDP2 (current qtr) to RGDP3: mean gap 0.0000 pp
- PASS: ECB HICP 1-year rolling: every Q1 survey targets December of the same year (n=28)
- PASS: ECB GDP 1-year rolling: every Q1 survey targets Q3 of the same year (n=28)
- PASS: ECB rolling series: exactly one target per survey round
- PASS: ECB calendar-year targets are never before the survey year
- PASS: ECB: 112 survey rounds, 1999Q1 to 2026Q4, each once
- PASS: HMT January editions: short-term tables cover the previous and the current year (as the Treasury labels them)
- PASS: HMT statistics are the Treasury's 5 groups: ['high', 'low', 'mean_city', 'mean_independent', 'median']

OECD inflation measure by edition range (rows):

| ed         |   consumption_deflator |   cpi |   cpi_harmonised |
|:-----------|-----------------------:|------:|-----------------:|
| (37, 59]   |                   1346 |     0 |                0 |
| (59, 70]   |                    671 |    40 |               30 |
| (70, 97]   |                     13 |  1324 |              478 |
| (97, 113]  |                      0 |   576 |              504 |
| (113, 120] |                      0 |   256 |              170 |
- PASS: OECD GDP rows are all real GDP
- PASS: OECD editions EO38-EO120 all present (83 editions)
- PASS: OECD editions become available in May-July or Nov-Jan: {5: 1, 6: 40, 11: 2, 12: 40}
- PASS: IMF spring releases become available in Apr-Jun, fall releases in Sep-Nov

## 3. Plausible values
Annual-type values outside GDP |x|<=12 or CPI in [-3, 20]: 24 of 38,522 rows
|                                    |   min |   max |   count |
|:-----------------------------------|------:|------:|--------:|
| ('ECB_SPF', 'EA', 'GDP', '2021Q2') |  12.7 |  12.7 |       1 |
| ('HMT_UK', 'GB', 'GDP', '2020')    | -14.2 | -12.4 |       6 |
| ('IMF_WEO', 'ES', 'GDP', '2020')   | -12.8 | -12.8 |       1 |
| ('IMF_WEO', 'HK', 'CPI', '1999')   |  -4   |  -3.1 |       6 |
| ('IMF_WEO', 'HK', 'CPI', '2000')   |  -3.7 |  -3   |       5 |
| ('IMF_WEO', 'HK', 'CPI', '2002')   |  -3   |  -3   |       5 |

## 4. Target years are not shifted (errors grow with horizon)
Mean absolute error vs the IMF's latest estimate (F2026), by horizon h = target year - year available:

|                     |     -1 |      0 |    1 |
|:--------------------|-------:|-------:|-----:|
| ('hmt_uk', 'CPI')   |   0.04 |   0.17 | 0.19 |
| ('hmt_uk', 'GDP')   |   0.3  |   0.37 | 0.42 |
| ('imf_weo', 'CPI')  |   0    |   0.23 | 0.68 |
| ('imf_weo', 'GDP')  |   0.25 |   0.62 | 0.86 |
| ('oecd_eo', 'CPI')  |   0.07 |   0.24 | 0.71 |
| ('oecd_eo', 'GDP')  |   0.3  |   0.62 | 0.99 |
| ('phil_spf', 'CPI') | nan    |   0.34 | 0.38 |
| ('phil_spf', 'GDP') | nan    | nan    | 1.47 |
- PASS: hmt_uk CPI: error does not fall as horizon grows
- PASS: hmt_uk GDP: error does not fall as horizon grows
- PASS: imf_weo CPI: error does not fall as horizon grows
- PASS: imf_weo GDP: error does not fall as horizon grows
- PASS: oecd_eo CPI: error does not fall as horizon grows
- PASS: oecd_eo GDP: error does not fall as horizon grows
- PASS: phil_spf CPI: error does not fall as horizon grows
- PASS: phil_spf GDP: error does not fall as horizon grows

## 5. Countries are not swapped: each source vs IMF, same country, same target year, current-year forecasts
(inflation compared from 2003 only: before that the OECD mostly gives the consumption deflator, a different measure)

| source   | country   | variable   |   years |   corr | best_match   |
|:---------|:----------|:-----------|--------:|-------:|:-------------|
| ecb_spf  | EA        | GDP        |      27 |  0.985 | EA           |
| ecb_spf  | EA        | CPI        |      24 |  0.995 | EA           |
| hmt_uk   | GB        | GDP        |      17 |  0.995 | GB           |
| hmt_uk   | GB        | CPI        |      17 |  0.995 | GB           |
| oecd_eo  | AU        | GDP        |      37 |  0.977 | AU           |
| oecd_eo  | AU        | CPI        |      24 |  0.98  | AU           |
| oecd_eo  | CA        | GDP        |      37 |  0.996 | CA           |
| oecd_eo  | CA        | CPI        |      24 |  0.992 | CA           |
| oecd_eo  | CH        | GDP        |      37 |  0.985 | CH           |
| oecd_eo  | CH        | CPI        |      24 |  0.988 | CH           |
| oecd_eo  | DE        | GDP        |      37 |  0.987 | DE           |
| oecd_eo  | DE        | CPI        |      23 |  0.994 | DE           |
| oecd_eo  | DK        | GDP        |      37 |  0.965 | DK           |
| oecd_eo  | DK        | CPI        |      24 |  0.964 | DK           |
| oecd_eo  | EA        | GDP        |      27 |  0.994 | EA           |
| oecd_eo  | EA        | CPI        |      24 |  0.996 | EA           |
| oecd_eo  | ES        | GDP        |      37 |  0.995 | ES           |
| oecd_eo  | ES        | CPI        |      23 |  0.989 | ES           |
| oecd_eo  | FR        | GDP        |      37 |  0.995 | FR           |
| oecd_eo  | FR        | CPI        |      23 |  0.989 | FR           |
| oecd_eo  | GB        | GDP        |      37 |  0.989 | GB           |
| oecd_eo  | GB        | CPI        |      23 |  0.976 | GB           |
| oecd_eo  | IT        | GDP        |      37 |  0.995 | IT           |
| oecd_eo  | IT        | CPI        |      23 |  0.988 | IT           |
| oecd_eo  | JP        | GDP        |      37 |  0.984 | JP           |
| oecd_eo  | JP        | CPI        |      24 |  0.985 | JP           |
| oecd_eo  | NL        | GDP        |      37 |  0.993 | NL           |
| oecd_eo  | NL        | CPI        |      23 |  0.982 | NL           |
| oecd_eo  | NZ        | GDP        |      37 |  0.928 | NZ           |
| oecd_eo  | NZ        | CPI        |      24 |  0.98  | NZ           |
| oecd_eo  | SE        | GDP        |      37 |  0.987 | SE           |
| oecd_eo  | SE        | CPI        |      24 |  0.972 | SE           |
| oecd_eo  | US        | GDP        |      37 |  0.994 | US           |
| oecd_eo  | US        | CPI        |      24 |  0.987 | US           |
- PASS: every source/country series matches the IMF series of the same country best (0 exceptions)

## Result: 0 failed checks
