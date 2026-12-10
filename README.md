# macro-momentum

ECO 472 (Princeton) team project: replication and extension of Jordan Brooks (AQR, 2017),
*A Half Century of Macro Momentum*. The extension tests whether macro momentum earns returns beyond
time-series, cross-sectional and cross-asset price momentum.

Team: Steven Goetz (Person 1, equities), Person 2 (rates and bonds), Maya Chu (Person 3, currencies),
Jisang Kymm (Person 4, business cycle).

## Quick start

```bash
git clone https://github.com/jisangk/macro-momentum.git
cd macro-momentum
python3 -m venv .venv               # once: a project environment (needs Python 3.9+)
source .venv/bin/activate           # every new terminal (Windows: .venv\Scripts\activate)
pip install -r requirements.txt
pip install -e .                    # makes `from load import ...` work in any notebook or script
python src/load.py                  # check: prints the coverage of every signal and return
```

In VS Code, pick `.venv` as the Python interpreter (Cmd+Shift+P > "Python: Select Interpreter") and as the
notebook kernel. On a Mac, `pip` alone is often not found until the environment is active.

```python
from load import load_signals, load_returns, panel

sig = load_signals()        # month_end, country, theme, signal_z, direction
ret = load_returns()        # month_end, country, asset_class, excess_return
eq = panel("equities")      # signals at month t + ret_next (return of month t+1)

from portfolio import build, build_price_momentum
res = build()               # every macro momentum portfolio the data allows; res.returns[asset_class, theme, kind]
```

Start with `notebooks/00_quickstart.ipynb`, then `01_portfolios.ipynb` (replication against the paper) and
`02_extension_alpha.ipynb` (alpha against TSMOM / XSMOM; downloads AQR's free factors to `data/external/` on first run).
Tests: `pytest -q`.

**On WRDS:** open a terminal in WRDS JupyterHub (or SSH to the WRDS Cloud) and run the same commands. The
repository is private, so git asks for your GitHub username and a personal access token
(GitHub > Settings > Developer settings > Personal access tokens) in place of a password.

## Data status

| Theme / asset class | Owner | Status | Files |
|---|---|---|---|
| Business-cycle signals (growth, inflation) | P4 | Done | `data/clean/p4_business_cycle/` |
| International-trade signal | P3 | Done | `data/clean/p3_currencies/trade_signal.parquet` |
| Risk-sentiment signal | P1 | Done | `data/clean/p1_equities/risk_signal.parquet` |
| Monetary-policy signal | P2 | Done | `data/clean/p2_rates/monetary_signal.parquet` |
| Equity returns | P1 | Done | `data/clean/p1_equities/equity_returns.parquet` |
| Currency returns | P3 | Done (from 1984/1989; euro from 1999) | `data/clean/p3_currencies/fx_returns.parquet` |
| Bond returns | P2 | Done (futures + yield model) | `data/clean/p2_rates/bond_returns.parquet` |
| Short-rate returns | P2 | Done (3-month rate futures; euro area from 1999) | `data/clean/p2_rates/rate_futures_returns.parquet` |

All 4 themes x 4 asset classes: the paper's 32 portfolios.

## Layout

```
data/
  clean/
    p1_equities/         equity returns, cash rates, risk-sentiment signal, Steven's v1 portfolios
    p2_rates/            2- and 10-year yields, rate futures and bond returns, monetary-policy signal
    p3_currencies/       spot, 1-month forwards, currency returns, trade-weighted FX, trade signal
    p4_business_cycle/   IMF, OECD, Philadelphia Fed, ECB, HM Treasury forecasts; month-end forecasts; signal
  raw/p1/                HKMA 3-month HIBOR (small raw file used by Person 1)
  reference/             audits, release-date tables, signal breaks, P4 raw-file manifest
src/
  load.py                shared loader (load_signals, load_returns, panel)
  portfolio.py           sign table, long-short / directional weights, 36-month risk model, 10% scaling, composites,
                         own TSMOM / XSMOM benchmarks
  evaluate.py            performance by period, the paper's Exhibit 3 numbers, Newey-West alpha regressions
  aqr.py                 AQR data library momentum factors (downloaded, not in Git)
  robustness.py          survey-only vs IMF/OECD growth signals (US, GB, EA)
  p1/ p2/ p3/ p4/        the scripts that built each person's clean files
tests/                   pytest tests (pytest -q)
notebooks/               00_quickstart, 01_portfolios (replication),
                         02_extension_alpha (extensions 1 and 2: alpha vs TSMOM + XSMOM, 1990-2016 and 2017-present),
                         03_robustness (survey signal, decade table, alpha confidence intervals; 1990-2016 only),
                         04_signal_decay (extension 3: trade on signals that are n months old)
```

Each `data/clean/*/README.md` is the data dictionary for that folder: columns, sources, what was fixed, known limits.

## Conventions (all files)

- `month_end`: last calendar day of the month.
- `country`: 2-letter codes. AU CA CH DE DK ES FR GB HK IT JP NL NZ SE US, plus EA (euro area).
- `available_date`: first month-end at which a value was known. Never use a value before it.
- A signal dated month *t* uses only information known at the end of month *t*. `panel()` pairs it with the
  return of month *t+1*.
- `signal_z`: the signal divided by the pooled standard deviation of all countries, using data up to *t* only.
- `is_proxy = True`: the euro area copies Germany (before 1999, and wherever no euro-area series exists).
- Returns are decimals (0.024 = 2.4%); rates and `change_pct` are in percent.

**Signs are not built in.** Each `signal_z` is the raw direction of its measure (trade: positive = currency got
stronger; risk sentiment: positive = equities went up). The paper's direction per asset class (for example,
short bonds when growth forecasts rise) is `portfolio.SIGNS`.

The business cycle comes as two themes, `bc_growth` and `bc_inflation`: they have opposite signs for equities, so
the paper builds a growth portfolio and an inflation portfolio and averages the two portfolios.

## Known limits

- Free data only. The business-cycle signal uses IMF, OECD and central-bank surveys, not Consensus Economics.
  Tested against professional consensus forecasts: correlation 0.75-0.94.
- Steven's v1 portfolios (`risk_portfolios.parquet`) are superseded by `portfolio.build()`; they use rough return estimates for currencies, bonds and
  short rates. Rebuild them with P3's currency returns and P2's data.
- Large raw downloads (RBA 458 MB zip, IMF 10.7 MB workbook, Bloomberg sheets) are on the team Google Drive,
  not in Git. `data/reference/p4/raw_manifest.csv` lists sources and checksums.

## Working together

- Work on a branch and open a pull request; keep `main` runnable.
- Clear notebook outputs before committing (Jupyter: Edit > Clear All Outputs) to keep diffs small.
- New clean data goes in `data/clean/<person>/` with a README, in the conventions above.
