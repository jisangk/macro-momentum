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
- `src/portfolio.py`, `src/evaluate.py`, `src/aqr.py`: see "Code" below. `src/p2/convert_p2.py`: Person 2 data. Tests: `pytest -q`.
- `src/p1`, `src/p3`, `src/p4`: scripts that built each clean folder (inputs live on the team Google Drive, not here).
- `notebooks/00_quickstart.ipynb`: loads everything, one illustrative portfolio. `01_portfolios`, `02_extension_alpha`.
- Install: `pip install -r requirements.txt && pip install -e .` (setup.py, works with old pip). Check: `python src/load.py`.

Conventions in every file: `month_end` = last calendar day; 2-letter country codes (GB = UK, EA = euro area);
`available_date` = first month-end a value was known; `signal_z` = signal / pooled expanding std across countries
(data up to t only, 24 months minimum, NOT de-meaned); `is_proxy` = euro area copies Germany; returns in decimals.

## Data status (9 Dec 2026)
| Item | Owner | Status | Coverage |
|---|---|---|---|
| Business-cycle signal (GDP and CPI forecast changes) | P4 | done | 16 countries, 1990-02 to 2026-11 |
| Trade signal (1y change in BIS trade-weighted FX, **positive = appreciation**) | P3 | done | 16, 1967-2026 |
| Risk-sentiment signal (12m compounded equity excess return) | P1 | done | 16, 1972-2026 |
| Monetary signal (1y change in 2y yield; 3m rate before 1992) | P2 | done | 16, 1972-2026 (2y from 1992) |
| Equity excess returns | P1 | done | 15 markets, 1970-2026 (most from 1975) |
| Currency excess returns (1m forward based; EUR coded EA) | P3 | done | 8, forwards from 1989 (AUD 1984, EUR 1999) |
| Bond returns (futures; yield model for AU CH DK SE) | P2 | done | 9, 1970-2026 |
| Short-rate returns (3m rate futures, spliced to SOFR/SONIA/SARON/CORRA) | P2 | done | 7, 1986-2026; EA from 1999 |

All 32 portfolios are built (`p2-rates` branch, 9 Dec 2026). P2 open questions: `data/clean/p2_rates/README.md`.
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
- `tests/` (pytest, 26 tests: weights, scaling, timing, no look-ahead, intervals). Notebooks 01 (replication),
  02 (extensions 1 and 2), 03 (robustness, 1990-2016 only), 04 (extension 3, signal decay).

## Full results, 32 portfolios (9 Dec 2026, replication window 1990-2016)
- Aggregate: 12.2% a year, Sharpe 1.06 (t 5.5); paper 13.0%, 1.2 (1970-2016). Correlation with US equities -0.19
  (paper -0.22; ours is -0.22 on 1990-2026), with US 10-year bonds 0.03. By decade: 1990s 15.8 (paper 14.1), 2000s 14.0 (15.4), 2010-16 4.7 (6.5).
- Themes: monetary 9.6 (paper 9.8), risk sentiment 8.9 (8.8), trade 6.2 (6.5), business cycle 1.0 (6.2).
  Asset classes: equities 6.1 (8.2), currencies 8.1 (6.8), bonds 4.2 (5.6), rate futures 10.8 (8.8).
- The business cycle still fails with all four asset classes: the one theme that does not replicate.
- Extension, alpha vs own TSMOM + XSMOM (1990-2016, Newey-West): aggregate 7.8%/yr (t 3.6, 95% CI 3.5 to 12.0);
  ex risk sentiment 6.2% (t 2.6, CI 1.5 to 10.8). Correlation with own TSMOM 0.46 (paper vs its trend: 0.4).
  So the earlier "no significant alpha" came from the incomplete 12-portfolio version. AQR-factor regressions not
  rerun yet (AQR site not reachable from the cloud workspace; run notebooks 02 and 03 locally).

## Report (10 Dec 2026)
- `report/main.tex` is the write-up (LaTeX, for Overleaf via its GitHub link). `python src/make_report.py` writes every
  table (`report/tables/`), figure (`report/figures/`) and quoted number (`report/numbers.tex`, macros such as
  `\AggAlpha`). No hand-typed results in the report. `--fresh` recomputes the cached slow parts (about 20 minutes).
- `report/README.md` maps each section to its tables, figures and notebook. Text marked `\todo{}` is still to write.
- The AQR table is a placeholder until the script runs on a computer that can reach www.aqr.com.

## Extensions (organised 10 Dec 2026; three extensions, 1 and 2 have priority)
1. **Alpha vs own TSMOM + XSMOM, 1990-2016** (notebook 02, sections 1-4). Done: see "Full results" above.
2. **The same test, 2017-present, out-of-sample** (notebook 02, section 5). Done on own benchmarks, 2017-01 to
   2026-11 (119 months): aggregate 2.4% a year, Sharpe 0.19 (own TSMOM 0.56, XSMOM 0.65); alpha -1.7% (t -0.5,
   CI -8.3 to 4.8); ex risk sentiment -3.7% (t -1.2). Full 1990-2026: alpha 5.1% (t 2.7); ex risk 3.2% (t 1.6).
   Short rates keep their alpha out-of-sample (6.6%, t 2.0); equities turn negative (-5.9%, t -2.1). Worst years:
   2021 (-18.7%) and 2026 (-12.8%). The alpha of 1990-2016 is not confirmed out-of-sample; the interval is wide.
3. **Signal decay** (notebook 04; `build(delay=n)`, `evaluate.decay_table`; 1993-2016). Done. Aggregate Sharpe by
   signal age: 0 months 1.02, 1 month 0.84, 3 months 0.70, 6 months 0.49, 9 months 0.16. Alpha vs TSMOM + XSMOM:
   7.1% (t 3.1), 5.0% (t 2.1) at 1 month, 2.2% (t 1.1) at 3 months. The alpha needs fast trading.
4. **Credit spreads and commodity prices: future research, not an extension** (decided 10 Dec 2026). Not built.
   The report lists it in the section "Future research" with the Consensus Economics test, the paper-style trend
   benchmark and trading costs.

**Business-cycle diagnosis (10 Dec 2026, 1990-2016; in `make_report.py` and the report, not in a notebook).** All 16 growth / inflation portfolios
have Sharpe near 0 (-0.23 to 0.37): no sign error, the signal has little information. IMF/OECD releases are 2.5
months old on average. Markets lead the forecasts: the growth signal correlates most with the 12-month equity return
of 3-6 months earlier (0.5; same month 0.33). With the signal known n months earlier (`delay=-n`, not tradable, an
upper bound) the theme Sharpe is 0.09 (n=0), 0.25 (3), 0.60 (6), 0.94 (9); paper 0.5. Timeliness explains part of
the gap; a real test needs Consensus Economics data.

## Earlier results (12 portfolios: 3 themes x equities, currencies; superseded)
- Aggregate Sharpe: 1990s 0.92, 2000s 0.42, 2010-16 0.41, 1990-2016 0.62 (t 3.2); 2017-2026 -0.32. Paper 1.2.
- Trade and risk sentiment work (1990-2016 Sharpe 0.46, 0.57). Business cycle is weak (0.09), mainly because
  equity growth has the wrong sign in most periods; inflation works in the 1990s. Free forecasts are a likely cause.
- Extension: alpha vs own TSMOM + XSMOM, 1990-2016: aggregate 2.4%/yr (t 1.5), ex risk sentiment 0.6% (t 0.3).
  AQR factors give similar results. No significant alpha yet. Equity risk-sentiment long-short = equity XSMOM
  (same signal), so "ex risk sentiment" is the clean test.
- Robustness (notebook 03, 1990-2016): survey growth forecasts lead IMF/OECD by 1-4 months (peak lag US 3, GB 4,
  EA 1), but the survey signal does not earn more: directional growth Sharpe about 0 for both on US/GB/EA markets.
  So staleness does not explain the weak growth theme there. GB survey has only 48 months (2013-2016).
- 95% intervals of the 1990-2016 alphas all include 0; widths about +/-3.5 to 4.5% a year. Minimum detectable
  alpha (5% test, 80% power) is 4-7% a year: the test can only rule out large alphas.

## Next tasks, in order
1. **Done 9 Dec (branch `p2-rates`):** P2 data converted (`src/p2/convert_p2.py`), monetary theme, bonds and short
   rates in `load.py`; all 32 portfolios built. Open: P2 questions in `data/clean/p2_rates/README.md` (Euromark,
   Denmark 2008 yields, NZ Dec 1997); rerun notebooks 02 and 03 locally for the AQR-factor results; the paper-style
   trend benchmark (average of 1-, 3-, 12-month TSMOM) for a like-for-like test of the paper's 0.4 correlation.
2. Fill currency returns without forwards (EUR before 1999, others before 1989) as spot return + (foreign 3m - US
   3m)/12. P1 `cash_rates` already allows this; it adds the Deutsche Mark to the 1990s currency portfolios.
3. Business-cycle growth signal: staleness checked (notebook 03, not the cause on US/GB/EA). Still open: whether
   IMF/OECD revisions follow markets, and the cross-asset momentum benchmark (now: risk sentiment in currencies).
4. Write-up: tables from notebooks 01 and 02; report alpha confidence intervals (tests have low power).
5. Later (after the method is fixed): 2017-2026 out-of-sample check, including the COVID period (Mar 2020 - Dec 2021).

## Known data limits (details in each data README)
- Markets: the same set as the paper (15 equities, 9 bonds, 8 currencies, 7 short rates), but later starts
  (`report/tables/markets.tex`). With the 36-month rule, currency portfolios start 1992-01 and short-rate portfolios
  1992-07; in 1990-91 the aggregate holds equities and bonds only (1 eligible currency and short-rate market in 1990-01).
- P4: signal starts 1990-02 (IMF usable from 1990-06; earlier months OECD only). Hong Kong uses the IMF only and
  loses 29 CPI months to the break rule (1992-93, 1998-99), probably real moves, not redefinitions. DE CPI 2003-04 and
  GB CPI 2004 gaps are real measure changes.
- P3: spot (FRED noon) vs forwards (Bloomberg close) timing noise about 0.25%/month in carry; trade index is a
  monthly average published with about 1 month lag (handled: signal at t uses month t-1).
- P1: Italy, Netherlands, Japan excess returns start late (cash rates); NZ before 2001 less reliable.
- Large raw files (RBA 458 MB zip, IMF 10.7 MB workbook, Bloomberg sheets) are on the team Google Drive, not in Git.
