# report/: the write-up

| File | What it is | Who writes it |
|---|---|---|
| `main.tex` | The report. Text marked `[TO DO: ...]` (red in the PDF) is still to write | the team |
| `tables/*.tex` | One table per file (`\input` by `main.tex`) | `src/make_report.py` |
| `figures/*.pdf` | One figure per file | `src/make_report.py` |
| `numbers.tex` | Macros for numbers quoted in the text, for example `\AggAlpha` | `src/make_report.py` |
| `_cache/` | Saved slow results (not in Git) | `src/make_report.py` |

**Rule: no hand-typed results.** To change a number, change the code and run the script again.

```bash
python src/make_report.py            # about 3 minutes; slow parts come from report/_cache
```

```bash
python src/make_report.py --fresh    # recompute everything, about 20 minutes (first run, or after a data change)
```

Run it on a computer that can reach www.aqr.com: only then is the AQR table (appendix) filled in.

## Where each result is

| Section of `main.tex` | Tables | Figures | Notebook with the same analysis |
|---|---|---|---|
| Data | `markets` (ours against the paper's exhibit of markets) | | none |
| Replication | `replication_composites`, `replication_32`, `replication_32_vol` | `replication_vs_paper` | `01_portfolios` |
| Extension 1: alpha, 1990-2016 | `alpha_insample`, `reg_aggregate` (stargazer) | `alpha_intervals` | `02_extension_alpha` |
| Extension 2: 2017-present | `oos_performance`, `correlations`, `alpha_samples`, `alpha_oos`, `oos_years`, `reg_themes`, `reg_asset_classes` (stargazer) | `cumulative`, `alpha_intervals` | `02_extension_alpha` |
| Extension 3: signal decay | `decay` | `decay` | `04_signal_decay` |
| Business-cycle diagnosis | `bc_cells`, `bc_leadlag`, `bc_timing` | `bc_timing` | none (only here) |
| Appendix: AQR factors | `alpha_aqr` | | `02_extension_alpha` |

## Overleaf

1. Overleaf > New Project > Import from GitHub > `jisangk/macro-momentum` (needs Overleaf premium and the GitHub link
   in Overleaf's account settings).
2. In the project: Menu > Main document > `report/main.tex`.
3. After new results are pushed to GitHub: Menu > GitHub > Pull changes. To send text edits back: Push changes.

`main.tex` finds its files from `report/` and from the repository root, so it compiles in both places.
Locally: `cd report && pdflatex main.tex && pdflatex main.tex`.
