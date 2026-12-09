# Person 2 rates and bonds: clean files

Built by `src/p2/convert_p2.py` from two Bloomberg workbooks on the team Drive (folder Person 2; not in Git):
- `ayush eco472data clean.xlsx` (Ayush Bobra, 9 Dec 2026): 3-month rate futures, 10-year yields, 10-year bond
  futures. One sheet per Bloomberg code (Date, Value), month-end, oldest first, plus a Notes sheet with units and roll
  method for every series.
- `p2 rates - mchu.xlsx` (7 Dec 2026): 2-year government yields (newest first, moving-average columns, partial
  December rows; all removed here).

Rebuild: put the two files in a folder as `ayush.xlsx` and `mchu_2y.xlsx`, then `python src/p2/convert_p2.py <folder>`.
Conventions as in every clean folder: `month_end` = last calendar day; 2-letter country codes; EA = euro area;
`available_date` = first month-end the value was known; returns in decimals.

## Files

| File | Rows | Period | What it holds |
|---|---|---|---|
| `yields_2y.parquet` | 6,086 | 1976-06 to 2026-11 | 2-year government yield, %, month-end, 14 countries (no HK) |
| `yields_10y.parquet` | 4,528 | 1962-01 to 2026-11 | 10-year government yield, %, month-end, 9 countries |
| `futures_prices.parquet` | 6,121 | 1982-05 to 2026-11 | Roll-adjusted futures prices as delivered (for checks) |
| `rate_futures_returns.parquet` | 3,025 | 1986-05 to 2026-11 | **Short-rate asset class**: 3-month rate futures excess returns, 7 markets |
| `bond_returns.parquet` | 4,511 | 1970-02 to 2026-11 | **Bond asset class**: 10-year bond excess returns, 9 markets |
| `monetary_signal.parquet` | 9,778 | 1972-12 to 2026-11 | **Monetary-policy signal**, 16 countries (EA = Germany proxy) |

### rate_futures_returns.parquet
`excess_return` = 0.25 x (price(t) - price(t-1)) / 100: the return on the notional of a 3-month deposit when the
futures price (100 - rate) moves. The series are **difference-adjusted** at rolls (Ayush's note: GFUT default), so
the level is not the traded price and percentage changes would be wrong; price changes are right. The 0.25 factor does
not affect any portfolio (every position is volatility-scaled). `contract` = the series used that month.

| Market | Contracts | Switch | Overlap check |
|---|---|---|---|
| US | ED1 (Eurodollar) then SFR1 (SOFR) | after 2023-05 | 60 months, corr 0.62 |
| GB | L 1 (Short Sterling) then SFI1 (SONIA) | after 2021-11 | 41 months, corr 0.51 |
| EA | ER1 (Euribor), from 1999-01 | - | no Euromark before 1999 (not on Bloomberg) |
| CA | BA1 (BAX) then COR1 (CORRA) | after 2024-05 | 47 months, corr 0.45 |
| AU | IR1 (90-day bank bills) | - | |
| NZ | ZB1 (90-day bank bills) | - | 1997-12 price missing: 1997-12 and 1998-01 returns missing |
| CH | ES1 (Euroswiss) then SSY1 (SARON) | after 2021-11 | 27 months, corr 0.69 |

The legacy contract is used up to its last full month-end, the new one after. The overlap correlations are modest
because most overlap months are near-zero-rate years with tiny moves; the switch months themselves have no jump.

### bond_returns.parquet
- **Futures** (ratio-adjusted, so percentage changes are valid; futures returns are already excess returns): US TY1
  (from 1982-06), DE RX1 (1990-12), GB G 1 (1982-12), JP JB1 (1985-11), CA CN1 (1989-10).
- **Yield model** for AU, CH, DK, SE, and for months before the futures start: month-end 10-year yield,
  `y(t-1)/12 - D(t-1) x (y(t) - y(t-1)) - cash(t-1)/12`, D = modified duration of a 10-year par bond (semi-annual
  coupons), cash = Person 1's cash rate. Convexity and roll-down are left out.
- **Check:** where both exist, the yield model and the futures returns correlate 0.97 (US), 0.99 (DE), 0.98 (GB),
  0.91 (JP), 0.98 (CA). Australia's futures (XM1) are quoted as 100 - yield, so AU uses the yield model; XM1 agrees
  with it (0.97).
- `source` = futures contract or yield series used for that month.

### monetary_signal.parquet
| Column | Meaning |
|---|---|
| `change_pp` | 1-year change in percentage points. From 1992: the 2-year government yield; before 1992, or where a 2-year change is missing, the 3-month rate (Person 1 `cash_rates`) |
| `measure` | `2y`, `2y_swap` (New Zealand: the government 2-year has 63 missing months in 1997-2014, filled by the 2-year swap) or `3m` |
| `signal_z` | `change_pp` / pooled expanding std over all countries (24 months first), as the other signals. **Positive = tightening** |
| `is_proxy` | EA rows copy Germany |

Both ends of a change always use the same measure. A few countries switch measure around short gaps in their 2-year
series in 1995-96 (CH, NL, SE). Hong Kong has no 2-year yield, so it uses the 3-month rate throughout.

## Gaps and open questions for Person 2
1. **Euromark** (German 3-month future) before 1999: not on Bloomberg, so the euro-area short-rate position starts in
   1999. Datastream on WRDS may have it.
2. **Denmark 10-year yield, Aug-Dec 2008:** missing on Bloomberg, so Danish bond returns are missing Aug 2008 - Jan 2009,
   and Denmark leaves the bond portfolios until it has 36 months of returns again (2012).
3. **ZB1 (New Zealand bank bills), Dec 1997:** missing, so New Zealand leaves the short-rate portfolios for 36 months.
4. 2-year yields came from the 7 Dec file (`p2 rates - mchu.xlsx`), not the new file. Please confirm they are the
   series to use (Bloomberg generic government yields), and whether a Hong Kong 2-year exists.
