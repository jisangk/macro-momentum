# Person 3 currency data: clean files

Built from Maya Chu's originals in the Person 3 folder (`fx_trade_weighted_bis.xlsx`, `fx_spot_monthend.csv`,
`forwards.xlsx`) by `clean_p3_fx.py`. The originals are not changed. Checks are in `audit_p3_fx.txt`.

Conventions, the same as Person 4's files:
- `month_end`: the last calendar day of the month (a Saturday month-end is still dated the 31st/30th).
- 2-letter country codes: US, DE, CA, ES, FR, IT, JP, NL, GB, AU, CH, DK, HK, SE, NZ, and EA (euro area).
- `available_date`: the first month-end at which the value was known. Never use a value before this date.

## Files

| File | Rows | Period | What it holds |
|---|---|---|---|
| `fx_trade_weighted.parquet` | 11,310 | 1964-01 to 2026-10 | BIS narrow trade-weighted exchange rate, 15 countries |
| `trade_signal.parquet` | 11,504 | 1967-01 to 2026-11 | **International-trade signal**, 16 countries (incl. EA) |
| `fx_spot.parquet` | 5,492 | 1960-01 to 2026-10 | Spot rate, USD per 1 unit of foreign currency, 8 currencies |
| `fx_forward_1m.parquet` | 3,588 | 1983-12 to 2026-11 | 1-month outright forward, USD per 1 unit of foreign currency |
| `fx_returns.parquet` | 5,484 | 1960-02 to 2026-10 | Monthly spot return, excess return and forward carry |

### trade_signal.parquet (the one to use for the theme)

| Column | Meaning |
|---|---|
| `month_end` | the date you stand at |
| `country` | 2-letter code |
| `change_pct` | % change of the trade-weighted index from month t-13 to month t-1. **Positive = the currency got stronger** against its trading partners |
| `signal_z` | `change_pct` / pooled standard deviation of all countries' `change_pct` up to month t (no look-ahead; needs 24 months of history) |
| `std_used` | that standard deviation |
| `neer_month` | the index month used (always month t-1, because BIS publishes about 3 weeks after the month ends) |
| `is_proxy`, `note` | EA rows copy Germany's index (no euro index in the delivery). Identical to the Deutsche Mark before 1999 |

**Sign:** `signal_z` is "currency appreciation". The direction for each asset class (for example, whether a
stronger currency is good or bad for that country's equities, bonds, rates and currency) is set in the
portfolio code, from the paper's table of themes. It is not built into this file.

### fx_returns.parquet

| Column | Meaning |
|---|---|
| `spot_return` | S(t)/S(t-1) - 1, with S in USD per unit. Positive = foreign currency gained against USD |
| `excess_return` | S(t)/F(t-1) - 1: buy the currency 1 month forward at t-1, value it at spot at t. This is the currency asset-class return |
| `forward_carry` | S(t-1)/F(t-1) - 1. Positive = foreign interest rates higher than US rates |
| `has_forward` | False where no forward exists |

## What was fixed in the originals

1. **Spot column names.** The CSV used FRED codes (DEXJPUS, DEXSZUS, DEXCAUS, DEXSDUS) that mean "foreign
   currency per USD", but the values were already flipped to USD per unit. The columns are now named by currency.
2. **Spot dates.** "1/1/60" style dates (first of month, 2-digit year) are now month-end dates.
   The trailing blank row is dropped.
3. **Germany/euro splice.** `GERMANY` = OECD series CCUSSP01DEM650N (Deutsche Mark in euro terms) to Dec 1998,
   then FRED DEXUSEU. Stored as currency `EUR`. The two sources agree within 1.6% over 300 months of overlap.
4. **Forward quote directions.** EUR, GBP, AUD, NZD were USD per unit; JPY, CHF, CAD, SEK were units per USD.
   All are now USD per unit. The original quote is kept in `quote_original`.
5. **Forward frequency.** The JPY sheet was daily; all currencies now keep only the last trading day of each month
   (`price_date` = that day).
6. **Partial rows.** The 2026-12-07 rows (a partial month) are dropped. The Bloomberg moving-average columns are dropped.

## Known limits

- **Euro before 1999:** no Deutsche Mark forward, so `excess_return` is missing in this file for EUR from 1990-01
  to 1998-12 (108 months). `load.load_returns()` fills these months from the spot return and the German - US
  3-month cash rates of the previous month (Person 1's `cash_rates.parquet`), with `return_basis` =
  "spot + cash-rate differential". This file is not changed. See `load.fill_fx_from_rates` for the check against
  forward-based returns (correlation 0.995-0.997, bias +0.4% a year for EUR).
- **Before the forwards start** (AUD 1984-01, others 1989-01): only `spot_return` exists. The same rate-difference fill applies.
- **Two price sources:** spot is FRED (New York noon rates); forwards are Bloomberg closing prices. On a day when the
  dollar moved in the afternoon, the two differ. For example, on 2022-11-30 every forward is about 1% above spot,
  which matches a large afternoon dollar fall that day. The noise in `forward_carry` has a standard deviation of
  about 0.25% a month, against a 2.9% monthly standard deviation of spot returns. It averages out over time, so the
  mean return is not biased, and it adds less than 1% to the variance.
- **Trade index timing:** the BIS index is a monthly average, not a month-end value, so the signal is slightly smoother
  than a month-end version would be.
- **Early z-scores:** in 1967-1969 the pooled standard deviation is based on few months, so the 1967 sterling and NZ
  devaluations give z-scores down to -12. From 1990 on, z-scores range from -3.8 to 5.8 (std 0.84).
- **Hong Kong** has a trade signal but no currency position (the HKD is pegged to the USD).
- Spot ends 2026-10; forwards end 2026-11.
