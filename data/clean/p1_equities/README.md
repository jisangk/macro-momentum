# Person 1 equity data: clean files

Converted from Steven Goetz's Google Sheets in the Person 1 folder (pulled 3 Dec 2026) by `convert_p1.py`.
The sheets are not changed. Same conventions as Persons 3 and 4:
- `month_end`: last calendar day of the month.
- 2-letter country codes: US, DE, CA, ES, FR, IT, JP, NL, GB, AU, CH, DK, HK, SE, NZ (EA in the signal file only).
- `available_date`: first month-end at which the value was known.
- Returns are decimals (0.024 = 2.4%). Rates and `change_pct` are in percent.

## Files

| File | Rows | Period | What it holds |
|---|---|---|---|
| `equity_returns.parquet` | 9,057 | 1970-01 to 2026-11 | Total and excess return per equity market (the equity asset class) |
| `cash_rates.parquet` | 9,481 | 1970-01 to 2026-11 | The cash rate per market and month, with its source series |
| `risk_signal.parquet` | 9,222 | 1972-12 to 2026-11 | **Risk-sentiment signal**, 16 countries (EA = Germany proxy) |
| `risk_portfolios.parquet` | 4,620 | 1976-01 to 2026-11 | Steven's 8 risk-sentiment portfolio returns (version 1, see below) |

### equity_returns.parquet
`total_return` (local currency, dividends included), `excess_return` = total return minus last month's cash rate / 12,
`cash_rate_used_pct` (that rate), `return_source` (MSCI from 2001; Ken French 1975-2000; US before 2001 = Fama-French market),
`cash_is_proxy` (Hong Kong up to 1996-07, which uses the US rate).

### risk_signal.parquet
| Column | Meaning |
|---|---|
| `change_pct` | 12 monthly excess returns compounded, in % (Steven's signal, unchanged). Known at `month_end` |
| `signal_z` | `change_pct` / pooled standard deviation of all countries' `change_pct` up to that month (24 months first). The same method as the trade and business-cycle signals. Not de-meaned: equity returns are positive on average, so the mean z since 1990 is 0.3 |
| `risk_on` | Steven's directional flag: +1 if `change_pct` is above that country's own expanding mean (60 months first), -1 if below |
| `is_proxy`, `note` | EA rows copy Germany |

### risk_portfolios.parquet
`theme`, `asset_class` (equities, currencies, bonds, short_rates), `portfolio_type` (long_short, directional), `return`,
`return_basis`. **Version 1:** only the equity portfolios use final data. Currencies, bonds and short rates use Steven's
free approximations (see `return_basis`). Rebuild them with Person 3's forward-based currency returns and Person 2's data.

## What changed from the sheets

1. **Hong Kong cash rate and excess returns added.** The sheets left them blank, but Steven's notebook and his Hong Kong
   signal use HKMA 3-month HIBOR (end of month, from 1996-07) and the US rate before that. The HIBOR series was
   downloaded again from the HKMA API (`hkma_hibor_3m_endperiod.txt`). It reproduces his Hong Kong signal to 3e-6.
2. **Cash rate sources labelled** per month, and checked against the raw FRED files in `raw_data.zip`.
3. **2026-11 bond and short-rate portfolio returns removed.** November yields and rates were not out yet: bonds were blank,
   and short rates showed 0.0, which came from the US rate alone.
4. Wide sheets turned into long tables; country names into codes.

## Checks
- Excess return = total return - last month's cash rate / 12: matches the sheet to 1e-6 for every market.
- The 12-month signal rebuilt from the excess returns matches Steven's signal sheet to 4e-6 for all 15 markets.
- Every monthly return beyond +/-25% is a known event (Oct 1987 crash, Jan 1975 UK rebound, 1997-98 Asian crisis).

## Known limits (from Steven's README, still true)
- No data 1970-1974 except the US. Canada starts 1977, Denmark 1989, New Zealand 1988 (MSCI and Ken French agree
  less well for New Zealand before 2001: correlation 0.88).
- Excess returns start late where the cash rate starts late: Italy 1978-11, Netherlands 1982-02, Japan 1985-08.
- Cash rates are monthly averages (HIBOR is end of month). Some markets switch series: Switzerland and Spain use call
  money in early years, Japan uses call money before 2002-04, the UK uses call money from 2026-02 (OECD 3-month
  series stops in 2026-01).
- The short-rate directional portfolio has a realised volatility of 14.5%, above the 10% target. This is a Steven
  version-1 result and changes when real short-rate returns replace the approximation.
