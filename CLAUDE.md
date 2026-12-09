# CLAUDE.md: project context for Claude Code

ECO 472 (Princeton, fall 2026) team project. Replicate Jordan Brooks (AQR, Aug 2017), *A Half Century of Macro
Momentum*, then test the extension: does macro momentum earn alpha beyond time-series (TSMOM), cross-sectional
(XSMOM) and cross-asset price momentum? Team: Steven Goetz (P1 equities), Person 2 (rates/bonds), Maya Chu
(P3 currencies), Jisang Kymm (P4 business cycle, repo owner `jisangk`).

## How to work with Jisang
- Precise, plain language (about 80% ASD-STE100). Concise. Define acronyms that are not very well known.
- Balanced and critical: no flattery, no excess criticism. Say so when uncertain.
- When maths helps, work it out step by step so it can be followed.
- Python notebooks and scripts. Mac, Python 3.9, virtual environment `.venv` (run `source .venv/bin/activate`).
- Git: work on a branch, open a pull request, keep `main` runnable. Clear notebook outputs before committing.

## Repository
- `data/clean/<person>/`: parquet files, each folder has a README (data dictionary, sources, fixes, limits).
- `src/load.py`: `load_signals()`, `load_returns()`, `panel(asset_class)`. `panel` puts signals known at month-end t
  next to `ret_next`, the excess return of month t+1. Always trade on t, earn t+1.
- `src/p1`, `src/p3`, `src/p4`: scripts that built each clean folder (inputs live on the team Google Drive, not here).
- `notebooks/00_quickstart.ipynb`: loads everything, one illustrative portfolio.
- Install: `pip install -r requirements.txt && pip install -e .` (setup.py, works with old pip). Check: `python src/load.py`.

Conventions in every file: `month_end` = last calendar day; 2-letter country codes (GB = UK, EA = euro area);
`available_date` = first month-end a value was known; `signal_z` = signal / pooled expanding std across countries
(data up to t only, 24 months minimum, NOT de-meaned); `is_proxy` = euro area copies Germany; returns in decimals.

## Data status (8 Dec 2026)
| Item | Owner | Status | Coverage |
|---|---|---|---|
| Business-cycle signal (GDP and CPI forecast changes) | P4 | done | 16 countries, 1990-02 to 2026-11 |
| Trade signal (1y change in BIS trade-weighted FX, **positive = appreciation**) | P3 | done | 16, 1967-2026 |
| Risk-sentiment signal (12m compounded equity excess return) | P1 | done | 16, 1972-2026 |
| Monetary signal (1y change in 2y yield; 3m rate before 1992) | P2 | **waiting** | - |
| Equity excess returns | P1 | done | 15 markets, 1970-2026 (most from 1975) |
| Currency excess returns (1m forward based; EUR coded EA) | P3 | done | 8, forwards from 1989 (AUD 1984, EUR 1999) |
| Bond and short-rate returns | P2 | **waiting** | - |

Buildable now: 3 themes x 2 asset classes = 12 of the 32 portfolios. P2 brief (what they must send) is on Drive.
Free data only: business-cycle forecasts are IMF/OECD/central-bank surveys, not Consensus Economics
(correlation with consensus 0.75-0.94). Hong Kong: signals and equity returns exist; no currency position (peg).

## Paper method (from the paper itself; follow this)
**Signs (Exhibit 1).** + = long when the measure rises, - = short.

| Measure (as in the paper) | Equities | Currencies | 10y bonds | 3m rate futures |
|---|---|---|---|---|
| Growth forecast, 1y change | + | + | - | - |
| Inflation forecast, 1y change | - | + | - | - |
| Trade: 1y currency **depreciation** vs trade partners | + | - | - | - |
| Monetary: 1y change in 2y yield (tightening) | - | + | - | - |
| Risk sentiment: 1y equity return | + | + | - | - |

- **Our trade signal is appreciation-positive**, the opposite of the paper's measure. So with our `trade` signal_z the
  signs are: equities -, currencies +, bonds +, rates +.
- **Growth and inflation have different signs for equities.** Build a growth portfolio and an inflation portfolio
  separately, then average them into the business-cycle portfolio.

**Construction.**
- Long-short: rank assets on the raw measure each month; weight = (rank - mean rank) / std of ranks (sums to zero);
  then volatility-adjust.
- Directional: long if the trend is positive, short if negative, each position sized to the same volatility.
  Risk sentiment: compare to the country's expanding mean (equity returns are positive on average). The paper does
  not say this for other themes: use sign of the change (0 as the cut-off).
- Scale each of the 32 asset-class-theme portfolios to **10% forecast annual volatility** with a **3-year rolling risk
  model on monthly returns** (covariance of the assets' last 36 monthly returns).
- Combine: asset-class portfolio = equal-weight average of its 8 theme portfolios (4 long-short + 4 directional);
  theme portfolio = equal-weight average of its 8 asset-class portfolios; aggregate = average of all 32. Composites
  are also scaled to 10% volatility.

**Paper results to compare against (Exhibit 3, annualised excess return).**

| Period | Equities | FX | Bonds | Rate futures | Bus. cycle | Trade | Monetary | Risk sent. | Aggregate |
|---|---|---|---|---|---|---|---|---|---|
| 1990s | 10.1 | 9.9 | 6.1 | 6.9 | 7.6 | 5.7 | 9.8 | 8.5 | 14.1 |
| 2000s | 6.6 | 3.3 | 6.6 | 15.1 | 8.3 | 6.3 | 11.0 | 14.8 | 15.4 |
| 2010-2016 | 5.1 | 4.4 | 0.9 | 2.2 | 2.2 | 6.9 | 6.3 | -1.5 | 6.5 |
| Full 1970-2016 (Sharpe) | 8.2 (0.7) | 6.8 (0.6) | 5.6 (0.5) | 8.8 (0.8) | 6.2 (0.5) | 6.5 (0.6) | 9.8 (0.9) | 8.8 (0.7) | 13.0 (1.2) |

Aggregate full sample: volatility 10.7%, correlation with US equities -0.22. Our sample starts 1990 (consensus-era
forecasts), so compare the 1990s, 2000s and 2010-2016 rows. Expect somewhat weaker results: free forecasts are
staler than Consensus Economics, which biases toward "no alpha". Out-of-sample test: 2017-2026.

## Next tasks, in order
1. **Fix the business-cycle signal in `load.py`.** It now averages GDP and CPI z-scores into one `business_cycle`
   signal. That is wrong for equities (growth +, inflation -). Expose `bc_growth` and `bc_inflation` as separate
   themes (from `p4_business_cycle/business_cycle_signal.parquet`, column `variable` = GDP / CPI).
2. **`src/portfolio.py`** (reusable, tested): sign table, long-short and directional weights, 36-month covariance
   risk model, 10% volatility scaling, combination into asset-class / theme / aggregate portfolios. Weights at t
   earn returns of t+1. Require 36 months of returns before an asset enters.
3. **`notebooks/01_portfolios.ipynb`**: the 12 buildable portfolios (+ growth/inflation split), performance by
   1990s / 2000s / 2010-2016 / 2017-2026, Sharpe, t-stat (about Sharpe x sqrt(years)), compared with the table above.
4. **Extension benchmarks:** own TSMOM (sign of 12m return) and XSMOM (rank of 12m return) on the same assets;
   robustness with AQR's free data library ("Time Series Momentum: Factors, Monthly" from 1985; "Value and Momentum
   Everywhere: Factors, Monthly" from 1972). Regress macro momentum returns on them; report alpha and t-stats.
5. **When P2 delivers:** `src/p2/convert_p2.py` -> `data/clean/p2_rates/` (`yields_2y`, `monetary_signal`,
   `bond_returns`, `rate_futures_returns`), same conventions; euro short-rate future = `EA`, Bund = `DE`; add to
   `load_signals` / `load_returns`; fill currency returns without forwards (EUR before 1999, others before 1989)
   as spot return + (foreign 3m - US 3m)/12 using P1 `cash_rates`; rebuild all 32 portfolios; replace Steven's v1
   portfolios (`p1_equities/risk_portfolios.parquet` uses rough return estimates for non-equity classes).

## Known data limits (details in each data README)
- P4: signal starts 1990-02 (IMF usable from 1990-06; earlier months OECD only). Hong Kong uses the IMF only and
  loses 29 CPI months to the break rule (1992-93, 1998-99), probably real moves, not redefinitions. DE CPI 2003-04 and
  GB CPI 2004 gaps are real measure changes.
- P3: spot (FRED noon) vs forwards (Bloomberg close) timing noise about 0.25%/month in carry; trade index is a
  monthly average published with about 1 month lag (handled: signal at t uses month t-1).
- P1: Italy, Netherlands, Japan excess returns start late (cash rates); NZ before 2001 less reliable.
- Large raw files (RBA 458 MB zip, IMF 10.7 MB workbook, Bloomberg sheets) are on the team Google Drive, not in Git.
