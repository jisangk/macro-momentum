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
- `src/portfolio.py`, `src/evaluate.py`, `src/aqr.py`: see "Code" below. Tests: `pytest -q`.
- `src/p1`, `src/p3`, `src/p4`: scripts that built each clean folder (inputs live on the team Google Drive, not here).
- `notebooks/00_quickstart.ipynb`: loads everything, one illustrative portfolio. `01_portfolios`, `02_extension_alpha`.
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
| Currency excess returns (1m forward based; EUR coded EA) | P3 | done | 8, forwards from 1989 (AUD 1984, EUR 1999); DM 1990-98 filled (below) |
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
staler than Consensus Economics, which biases toward "no alpha".

**Sample rule (decided 8 Dec 2026).** The replication window is **1990-2016**. **2017-2026 is out-of-sample only**:
report it as a separate check, and never use it to choose a method, signal, parameter or robustness variant.
Robustness work (notebook 03 and later) uses 1990-2016 only. A 2017-2026 check (for example, the COVID period)
comes after the method is fixed.

## Code (built 8 Dec 2026, branch `portfolios-and-benchmarks`)
- `load.py`: business cycle is two themes, `bc_growth` and `bc_inflation` (no averaged signal any more). Each signal
  row has `direction` (+1/-1) for directional portfolios: sign of signal_z, except risk sentiment = sign of the 12m
  return minus the country's own expanding mean (24 months first).
- `portfolio.py`: `SIGNS`, `build()` (all portfolios + composites; returns columns (asset_class, theme, kind)),
  `build_price_momentum()` (own TSMOM / XSMOM on the same assets and risk model). Long-short weights are divided by
  asset volatility (`ls_vol_adjust=True`; the paper's wording is unclear; False gives almost the same results).
  Portfolios need 3 assets with 36 months of returns. Composites average the portfolios that exist that month.
- `evaluate.py`: `perf_table`, `PERIODS`, `PAPER_EXHIBIT3`, `alpha_regression` (Newey-West, 6 lags; alpha SE and 95%
  interval), `extension_inputs()` + `alpha_table()` (the regressions of notebooks 02 and 03).
- `robustness.py`: survey-only (Phil SPF, HM Treasury, ECB SPF) vs IMF/OECD growth signals for US, GB, EA.
- `aqr.py`: AQR TSMOM (1985-2026-05) and VME momentum (1972; asset-class series end 2025-01), into `data/external/`.
- Deutsche Mark (EUR / EA) 1990-01 to 1998-12: `load.fill_fx_from_rates` fills the 108 months without a forward
  as (1 + spot return) x (1 + carry) - 1, carry from the DE - US 3m cash rates of month t-1 (P1 `cash_rates`);
  `return_basis` labels it. Check on all forward months 1989-2026: correlation 0.995-0.997 with forward returns,
  bias +0.0 to +0.5%/yr (EUR +0.4%). `load_returns(fill_fx=False)` turns it off. The DM trades from 1993-01.
- `tests/` (pytest, 22 tests: weights, scaling, timing, no look-ahead, intervals, DM fill). Notebooks 01 (replication),
  02 (extension), 03 (robustness, 1990-2016 only).

## First results (12 portfolios: 3 themes x equities, currencies; no monetary, bonds, rate futures; with DM fill)
- Aggregate Sharpe: 1990s 0.96, 2000s 0.42, 2010-16 0.41, 1990-2016 0.64 (t 3.3); 2017-2026 -0.32. Paper 1.2.
  The DM fill raised currencies in the 1990s from 9.9% to 11.5% a year (paper 9.9%); no change after 2001.
- Trade and risk sentiment work (1990-2016 Sharpe 0.45, 0.59). Business cycle is weak (0.11), mainly because
  equity growth has the wrong sign in most periods; inflation works in the 1990s. Free forecasts are a likely cause.
- Extension: alpha vs own TSMOM + XSMOM, 1990-2016: aggregate 2.9%/yr (t 1.8), ex risk sentiment 0.9% (t 0.5).
  AQR factors give similar results. No significant alpha yet. Equity risk-sentiment long-short = equity XSMOM
  (same signal), so "ex risk sentiment" is the clean test.
- Robustness (notebook 03, 1990-2016): survey growth forecasts lead IMF/OECD by 1-4 months (peak lag US 3, GB 4,
  EA 1), but the survey signal does not earn more: directional growth Sharpe about 0 for both on US/GB/EA markets.
  So staleness does not explain the weak growth theme there. GB survey has only 48 months (2013-2016).
- 95% intervals of the 1990-2016 alphas all include 0; widths about +/-3.5 to 4.5% a year. Minimum detectable
  alpha (5% test, 80% power) is 4-7% a year: the test can only rule out large alphas.

## Next tasks, in order
1. **When P2 delivers:** `src/p2/convert_p2.py` -> `data/clean/p2_rates/` (`yields_2y`, `monetary_signal`,
   `bond_returns`, `rate_futures_returns`), same conventions; euro short-rate future = `EA`, Bund = `DE`; add to
   `load_signals` / `load_returns` (asset classes `bonds`, `short_rates`; `build()` picks them up); rebuild all 32
   portfolios; replace Steven's v1 portfolios (`p1_equities/risk_portfolios.parquet`).
2. Done for the Deutsche Mark 1990-1998. Optional: fill earlier months (DM before 1990, other currencies before
   their forwards) by extending `FX_FILL`, so currencies trade from 1990-01 instead of 1992-1993.
3. Business-cycle growth signal: staleness checked (notebook 03, not the cause on US/GB/EA). Still open: whether
   IMF/OECD revisions follow markets, and the cross-asset momentum benchmark (now: risk sentiment in currencies).
4. Write-up: tables from notebooks 01 and 02; report alpha confidence intervals (tests have low power).
5. Later (after the method is fixed): 2017-2026 out-of-sample check, including the COVID period (Mar 2020 - Dec 2021).

## Known data limits (details in each data README)
- P4: signal starts 1990-02 (IMF usable from 1990-06; earlier months OECD only). Hong Kong uses the IMF only and
  loses 29 CPI months to the break rule (1992-93, 1998-99), probably real moves, not redefinitions. DE CPI 2003-04 and
  GB CPI 2004 gaps are real measure changes.
- P3: spot (FRED noon) vs forwards (Bloomberg close) timing noise about 0.25%/month in carry; trade index is a
  monthly average published with about 1 month lag (handled: signal at t uses month t-1).
- P1: Italy, Netherlands, Japan excess returns start late (cash rates); NZ before 2001 less reliable.
- Large raw files (RBA 458 MB zip, IMF 10.7 MB workbook, Bloomberg sheets) are on the team Google Drive, not in Git.
