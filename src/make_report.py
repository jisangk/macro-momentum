"""Write every table and figure of the report (report/main.tex) from the code.

    python src/make_report.py            # slow parts (signal decay, business-cycle timing) come from report/_cache
    python src/make_report.py --fresh    # recompute everything (about 20 minutes)

Outputs (all committed, so that Overleaf can read them from GitHub):
    report/tables/*.tex     one booktabs `tabular` per file; main.tex adds the caption
    report/figures/*.pdf    one figure per file
    report/numbers.tex      \\newcommand macros for the numbers quoted in the text (for example \\AggAlpha)

The report never holds a hand-typed result: change the code, run this script, and the report changes.
Sample rule: methods are fixed on 1990-2016. 2017-present appears only in the "out-of-sample" outputs.
"""
import argparse
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import evaluate as ev
from evaluate import PAPER_EXHIBIT3, PAPER_FULL_SHARPE, PERIODS, alpha_table, decay_table, stats
from load import load_returns, load_signals
from portfolio import build, build_price_momentum

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
TABLES, FIGURES, CACHE = REPORT / "tables", REPORT / "figures", REPORT / "_cache"
IS, OOS = PERIODS["1990-2016"], PERIODS["2017-2026 (OOS)"]
IS_NAME, OOS_NAME, ALL_NAME = "1990-2016", "2017-2026 (OOS)", "1990-2026"

ACS = ["equities", "currencies", "bonds", "short_rates"]
PAPER_THEMES = ["business_cycle", "trade", "monetary", "risk_sentiment"]
LABEL = {"equities": "Equities", "currencies": "Currencies", "bonds": "Bonds", "short_rates": "Short rates",
         "business_cycle": "Business cycle", "trade": "Trade", "monetary": "Monetary",
         "risk_sentiment": "Risk sentiment", "aggregate": "Aggregate",
         "aggregate_ex_risk": "Aggregate ex risk sentiment", "equities_ex_risk": "Equities ex risk sent.",
         "currencies_ex_risk": "Currencies ex risk sent.", "bonds_ex_risk": "Bonds ex risk sent.",
         "short_rates_ex_risk": "Short rates ex risk sent.", "ALL_TSMOM": "Own TSMOM", "ALL_XSMOM": "Own XSMOM",
         "long_short": "Long-short", "directional": "Directional", "bc_growth": "Growth", "bc_inflation": "Inflation"}
COMPOSITES = ACS + PAPER_THEMES + ["aggregate"]

# Colours: fixed order, one colour per series in every figure (colour-blind-safe set, checked with a validator).
BLUE, ORANGE, AQUA, YELLOW, GREY, INK = "#257de0", "#f47230", "#00b894", "#f2a600", "#9c9c9c", "#191919"
COLOR = {"aggregate": BLUE, "aggregate_ex_risk": ORANGE, "ALL_TSMOM": AQUA, "ALL_XSMOM": YELLOW,
         "business_cycle": BLUE, "trade": ORANGE, "monetary": AQUA, "risk_sentiment": YELLOW}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "axes.edgecolor": "#666666",
                     "axes.labelcolor": "#666666", "xtick.color": "#666666", "ytick.color": "#666666",
                     "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
                     "legend.frameon": False, "lines.linewidth": 1.6, "axes.axisbelow": True,
                     "pdf.fonttype": 42})


# ------------------------------------------------------------------------------------------------- writers
def fmt(x, d=1):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "--"
    if isinstance(x, str):
        return x
    s = f"{x:.{d}f}"
    if float(s) == 0:
        s = s.lstrip("-")                                               # no "-0.00"
    return s.replace("-", "$-$") if s.startswith("-") else s


def write_table(name, rows, header, align=None, groups=None, note=None):
    """rows: list of lists (already strings). header: list of column titles. groups: optional list of
    (title, n_columns) for a first header line. Writes a booktabs tabular."""
    align = align or "l" + "r" * (len(header) - 1)
    out = [f"% Written by src/make_report.py. Do not edit by hand.", f"\\begin{{tabular}}{{{align}}}", "\\toprule"]
    if groups:
        cells, rules, col = [], [], 1
        for title, n in groups:
            cells.append(f"\\multicolumn{{{n}}}{{c}}{{{title}}}" if title else ("&" * (n - 1)))
            if title:
                rules.append(f"\\cmidrule(lr){{{col}-{col + n - 1}}}")
            col += n
        out += [" & ".join(cells) + " \\\\", " ".join(rules)]
    out += [" & ".join(header) + " \\\\", "\\midrule"]
    for r in rows:
        out.append("\\midrule" if r == "---" else " & ".join(r) + " \\\\")
    out += ["\\bottomrule", "\\end{tabular}"]
    if note:
        out.append(f"\\par\\vspace{{2pt}}{{\\footnotesize {note}}}")
    (TABLES / f"{name}.tex").write_text("\n".join(out) + "\n")
    print("table ", name)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIGURES / f"{name}.pdf")
    plt.close(fig)
    print("figure", name)


def cached(name, fn, fresh):
    path = CACHE / f"{name}.pkl"
    if path.exists() and not fresh:
        return pd.read_pickle(path)
    out = fn()
    out.to_pickle(path)
    return out


NUMBERS = {}


def number(name, value, d=1):
    """Macro for the text of the report. Names: letters only."""
    assert name.isalpha(), name
    NUMBERS[name] = value if isinstance(value, str) else f"{value:.{d}f}"


def sub(r, period):
    return r.loc[period[0]:period[1]]


# ------------------------------------------------------------------------------------------- data coverage
COUNTRY = {"AU": "Australia", "CA": "Canada", "DK": "Denmark", "FR": "France", "DE": "Germany", "HK": "Hong Kong",
           "IT": "Italy", "JP": "Japan", "NL": "Netherlands", "NZ": "New Zealand", "ES": "Spain", "SE": "Sweden",
           "CH": "Switzerland", "GB": "United Kingdom", "US": "United States", "EA": "Euro area (Euribor)"}
MARKET_ORDER = ["equities", "bonds", "currencies", "short_rates"]        # column order of the paper's exhibit


def data_coverage():
    """The paper's table of markets and first years, with our first year of return data next to it."""
    from portfolio import RiskModel, asset_returns
    r = load_returns()
    r = r.assign(country=np.where((r.asset_class == "currencies") & (r.country == "EA"), "DE", r.country))
    first = r.groupby(["asset_class", "country"]).month_end.min().dt.year       # the euro is in Germany's row
    rows, n_ours, n_paper = [], [0] * 4, [0] * 4
    for c, name in COUNTRY.items():
        if c == "EA":
            rows.append("---")
        row = [name]
        for k, ac in enumerate(MARKET_ORDER):
            ours, paper = first.get((ac, c)), ev.PAPER_MARKET_START[c][k]
            n_ours[k] += ours is not None
            n_paper[k] += paper is not None
            row += [str(int(ours)) if ours is not None else "--", str(paper) if paper is not None else "--"]
        rows.append(row)
    rows += ["---", ["Markets"] + [str(v) for pair in zip(n_ours, n_paper) for v in pair]]
    write_table("markets", rows, [""] + ["Ours", "Paper"] * 4,
                groups=[("", 1), ("Equity indices", 2), ("Government bonds", 2), ("Currencies", 2),
                        ("Interest-rate futures", 2)])

    # when can each asset class be traded? (3 markets with 36 months of returns)
    rets = asset_returns()
    elig = RiskModel(rets).eligible
    tag = {"equities": "Eq", "bonds": "Bd", "currencies": "Fx", "short_rates": "Sr"}
    for ac in MARKET_ORDER:
        e = elig[[c for c in rets.columns if c.startswith(ac + ":")]].sum(axis=1)
        start = e[e >= 3].index.min() + pd.offsets.MonthEnd(1)                  # first month of returns
        number(f"First{tag[ac]}", f"{start:%B %Y}")
        number(f"Elig{tag[ac]}Ninety", f"{int(e.loc['1990-01-31'])}")
        number(f"Elig{tag[ac]}NinetyFive", f"{int(e.loc['1995-01-31'])}")


# --------------------------------------------------------------------------------------------- replication
def replication(macro):
    comp = {c: macro[c, "ALL", "ALL"] for c in ACS}
    comp.update({t: macro["ALL", t, "ALL"] for t in PAPER_THEMES})
    comp["aggregate"] = macro["ALL", "ALL", "ALL"]
    rows = []
    for c in COMPOSITES:
        if c in ("business_cycle", "aggregate"):
            rows.append("---")
        r = [LABEL[c]]
        for p, paper_row in [("1990s", "1990s"), ("2000s", "2000s"), ("2010-2016", "2010-2016")]:
            r += [fmt(stats(sub(comp[c], PERIODS[p]))["ann_ret"] * 100), fmt(float(PAPER_EXHIBIT3.loc[paper_row, c]))]
        s = stats(sub(comp[c], IS))
        r += [fmt(s["ann_ret"] * 100), fmt(s["ann_vol"] * 100), fmt(s["sharpe"], 2),
              fmt(float(PAPER_EXHIBIT3.loc["1970-2016", c])), fmt(float(PAPER_FULL_SHARPE[c]), 1)]
        rows.append(r)
    write_table("replication_composites", rows,
                ["", "Ours", "Paper", "Ours", "Paper", "Ours", "Paper", "Return", "Vol.", "Sharpe", "Return",
                 "Sharpe"],
                groups=[("", 1), ("1990s", 2), ("2000s", 2), ("2010--2016", 2), ("Ours, 1990--2016", 3),
                        ("Paper, 1970--2016", 2)])

    rows = []
    for ac in ACS:
        rows.append([LABEL[ac]] + [fmt(stats(sub(macro[ac, t, k], IS))["sharpe"], 2)
                                   for t in PAPER_THEMES for k in ["long_short", "directional"]])
    write_table("replication_32", rows, [""] + ["L-S", "Dir."] * 4,
                groups=[("", 1)] + [(LABEL[t], 2) for t in PAPER_THEMES])
    rows = []
    for ac in ACS:
        rows.append([LABEL[ac]] + [fmt(stats(sub(macro[ac, t, k], IS))["ann_vol"] * 100)
                                   for t in PAPER_THEMES for k in ["long_short", "directional"]])
    write_table("replication_32_vol", rows, [""] + ["L-S", "Dir."] * 4,
                groups=[("", 1)] + [(LABEL[t], 2) for t in PAPER_THEMES])

    agg = stats(sub(comp["aggregate"], IS))
    number("AggRet", agg["ann_ret"] * 100)
    number("AggSharpe", agg["sharpe"], 2)
    number("AggVol", agg["ann_vol"] * 100)
    number("AggT", agg["t_stat"])
    number("BcRet", stats(sub(comp["business_cycle"], IS))["ann_ret"] * 100)
    number("BcSharpe", stats(sub(comp["business_cycle"], IS))["sharpe"], 2)
    r = load_returns()
    us_eq = r[(r.asset_class == "equities") & (r.country == "US")].set_index("month_end").excess_return
    number("CorrUsEq", sub(pd.concat([comp["aggregate"], us_eq], axis=1, sort=True), IS).corr().iloc[0, 1], 2)

    # figure: ours against the paper, annual excess return
    fig, ax = plt.subplots(figsize=(6.5, 3.0))
    x = np.arange(len(COMPOSITES))
    ours = [stats(sub(comp[c], IS))["ann_ret"] * 100 for c in COMPOSITES]
    paper = [float(PAPER_EXHIBIT3.loc["1970-2016", c]) for c in COMPOSITES]
    ax.bar(x - 0.2, ours, 0.36, color=BLUE, label="Ours, 1990-2016")
    ax.bar(x + 0.2, paper, 0.36, color=GREY, label="Paper, 1970-2016")
    for xi, v in zip(x - 0.2, ours):
        ax.text(xi, v + 0.25, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels([LABEL[c].replace(" ", "\n") for c in COMPOSITES], fontsize=8)
    ax.set_ylabel("% a year")
    ax.set_title("Annual excess return of each composite portfolio")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left")
    save(fig, "replication_vs_paper")
    return comp


# ------------------------------------------------------------------------------------ extensions 1 and 2
SERIES_MAIN = ["aggregate", "aggregate_ex_risk", "business_cycle", "trade", "monetary", "risk_sentiment",
               "equities", "currencies", "bonds", "short_rates"]


def extensions_1_2(Y, PM):
    own = alpha_table(Y, PM, ev.BENCH_OWN, ev.DEFAULT_OWN)

    def block(sample, cols_d):
        rows = []
        for y in SERIES_MAIN:
            if y in ("business_cycle", "equities"):
                rows.append("---")
            o = own.loc[(y, sample)]
            rows.append([LABEL[y]] + [fmt(float(o[c]), d) for c, d in cols_d])
        return rows

    cols = [("alpha", 1), ("ci_low", 1), ("ci_high", 1), ("t_alpha", 1), ("b_TS", 2), ("b_XS", 2), ("r2", 2)]
    head = ["", "Alpha", "95\\% low", "95\\% high", "$t$", "$\\beta_{TS}$", "$\\beta_{XS}$", "$R^2$"]
    write_table("alpha_insample", block(IS_NAME, cols), head)
    write_table("alpha_oos", block(OOS_NAME, cols), head)

    # alpha in the three samples + out-of-sample alpha with the betas fixed on 1990-2016
    rows = []
    for y in SERIES_MAIN:
        if y in ("business_cycle", "equities"):
            rows.append("---")
        b = ev.BENCH_OWN.get(y, list(ev.DEFAULT_OWN))
        beta = own.loc[(y, IS_NAME), ["b_TS", "b_XS"]].astype(float).values
        resid = stats(sub(Y[y] - PM[b].values @ beta, OOS))
        r = [LABEL[y]]
        for s in [IS_NAME, OOS_NAME, ALL_NAME]:
            r += [fmt(float(own.loc[(y, s), "alpha"])), fmt(float(own.loc[(y, s), "t_alpha"]))]
        rows.append(r + [fmt(resid["ann_ret"] * 100), fmt(resid["t_stat"])])
    write_table("alpha_samples", rows, ["", "Alpha", "$t$", "Alpha", "$t$", "Alpha", "$t$", "Alpha", "$t$"],
                groups=[("", 1), ("1990--2016", 2), ("2017--present", 2), ("1990--present", 2),
                        ("2017--present, fixed betas", 2)])

    # performance in and out of sample
    both = pd.concat([Y[SERIES_MAIN], PM[["ALL_TSMOM", "ALL_XSMOM"]]], axis=1)
    rows = []
    for c in both.columns:
        if c in ("business_cycle", "equities", "ALL_TSMOM"):
            rows.append("---")
        a, b = stats(sub(both[c], IS)), stats(sub(both[c], OOS))
        rows.append([LABEL[c], fmt(a["ann_ret"] * 100), fmt(a["ann_vol"] * 100), fmt(a["sharpe"], 2),
                     fmt(b["ann_ret"] * 100), fmt(b["ann_vol"] * 100), fmt(b["sharpe"], 2)])
    write_table("oos_performance", rows, ["", "Return", "Vol.", "Sharpe", "Return", "Vol.", "Sharpe"],
                groups=[("", 1), ("1990--2016", 3), ("2017--present", 3)])

    # correlation of each strategy with equity and bond returns (US market, and the equal-weight average of all
    # markets in our data), monthly excess returns
    r = load_returns()
    mk = {}
    for ac, lab in [("equities", "eq"), ("bonds", "bd")]:
        w = r[r.asset_class == ac].pivot(index="month_end", columns="country", values="excess_return")
        mk[f"us_{lab}"], mk[f"all_{lab}"] = w["US"], w.mean(axis=1)
    mk = pd.DataFrame(mk)
    rows = []
    for c in both.columns:
        if c in ("business_cycle", "equities", "ALL_TSMOM"):
            rows.append("---")
        row = [LABEL[c]]
        for period in (IS, OOS):
            d = sub(pd.concat([both[c], mk], axis=1, sort=True), period)
            row += [fmt(d[c].corr(d[m]), 2) for m in ["us_eq", "all_eq", "us_bd", "all_bd"]]
        rows.append(row)
    write_table("correlations", rows, [""] + ["US", "All", "US", "All"] * 2,
                groups=[("", 1), ("Equities, 1990--2016", 2), ("Bonds, 1990--2016", 2),
                        ("Equities, 2017--present", 2), ("Bonds, 2017--present", 2)])
    d = sub(pd.concat([both["aggregate"], mk], axis=1, sort=True), IS)
    number("CorrUsBd", d["aggregate"].corr(d["us_bd"]), 2)

    yr = sub(both[["aggregate", "aggregate_ex_risk", "ALL_TSMOM", "ALL_XSMOM"]], OOS)
    yr = yr.groupby(yr.index.year).sum() * 100
    write_table("oos_years", [[str(i)] + [fmt(v) for v in r] for i, r in yr.iterrows()],
                ["Year"] + [LABEL[c] for c in yr.columns])

    # correlations and Sharpe of the benchmarks, 1990-2016
    d = sub(both[["aggregate", "ALL_TSMOM", "ALL_XSMOM"]], IS)
    number("CorrTs", d.corr().loc["aggregate", "ALL_TSMOM"], 2)
    number("CorrXs", d.corr().loc["aggregate", "ALL_XSMOM"], 2)
    number("TsSharpe", stats(d["ALL_TSMOM"])["sharpe"], 2)
    number("XsSharpe", stats(d["ALL_XSMOM"])["sharpe"], 2)
    for tag, y in [("Agg", "aggregate"), ("ExRisk", "aggregate_ex_risk")]:
        for stag, s in [("", IS_NAME), ("Oos", OOS_NAME), ("Full", ALL_NAME)]:
            o = own.loc[(y, s)]
            number(f"{tag}Alpha{stag}", float(o["alpha"]))
            number(f"{tag}AlphaT{stag}", float(o["t_alpha"]))
            number(f"{tag}AlphaLo{stag}", float(o["ci_low"]))
            number(f"{tag}AlphaHi{stag}", float(o["ci_high"]))
    o = stats(sub(both["aggregate"], OOS))
    number("AggRetOos", o["ann_ret"] * 100)
    number("AggSharpeOos", o["sharpe"], 2)
    number("OosMonths", f"{int(o['months'])}")
    number("OosEnd", f"{sub(both['aggregate'], OOS).dropna().index.max():%B %Y}")
    number("TsSharpeOos", stats(sub(both["ALL_TSMOM"], OOS))["sharpe"], 2)
    number("XsSharpeOos", stats(sub(both["ALL_XSMOM"], OOS))["sharpe"], 2)

    # figure: cumulative returns, with the out-of-sample period marked
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    cum = both[["aggregate", "aggregate_ex_risk", "ALL_TSMOM", "ALL_XSMOM"]].loc["1990-01-31":].cumsum() * 100
    ax.axvspan(pd.Timestamp(OOS[0]), cum.index.max(), color="#f3f3f3", lw=0)
    ax.text(pd.Timestamp("2017-04-30"), 4, "out-of-sample", fontsize=8, color="#666666", va="bottom")
    ends = cum.iloc[-1].sort_values()
    ypos, last = {}, -1e9
    for c, v in ends.items():                      # keep the end labels at least 14 points of y apart
        ypos[c] = max(v, last + cum.max().max() * 0.055)
        last = ypos[c]
    for c in cum.columns:
        ax.plot(cum.index, cum[c], color=COLOR[c])
        ax.text(cum.index[-1] + pd.offsets.MonthEnd(5), ypos[c], LABEL[c].replace("Aggregate ex risk sentiment",
                "Aggregate ex\nrisk sentiment"), color=INK, fontsize=8, va="center")
        ax.plot([cum.index[-1]], [cum[c].iloc[-1]], "o", ms=4, color=COLOR[c])
    ax.set_xlim(cum.index[0], cum.index[-1] + pd.offsets.MonthEnd(75))
    ax.set_xticks([pd.Timestamp(f"{y}-01-01") for y in range(1990, cum.index[-1].year + 1, 5)])
    ax.set_xticklabels([str(y) for y in range(1990, cum.index[-1].year + 1, 5)])
    ax.spines["bottom"].set_bounds(ax.get_xlim()[0], matplotlib.dates.date2num(cum.index[-1]))
    ax.set_ylabel("sum of monthly returns, %")
    ax.set_title("Cumulative excess return, macro momentum and price momentum")
    save(fig, "cumulative")

    # figure: alpha and 95% interval, in sample and out of sample
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ys = np.arange(len(SERIES_MAIN))[::-1]
    for off, s, col, lab in [(0.17, IS_NAME, BLUE, "1990-2016"), (-0.17, OOS_NAME, ORANGE, "2017-present")]:
        a = np.array([float(own.loc[(y, s), "alpha"]) for y in SERIES_MAIN])
        lo = np.array([float(own.loc[(y, s), "ci_low"]) for y in SERIES_MAIN])
        hi = np.array([float(own.loc[(y, s), "ci_high"]) for y in SERIES_MAIN])
        ax.hlines(ys + off, lo, hi, color=col, lw=1.6)
        ax.plot(a, ys + off, "o", ms=5, color=col, label=lab)
    ax.axvline(0, color="#666666", lw=0.8)
    ax.set_yticks(ys)
    ax.set_yticklabels([LABEL[y] for y in SERIES_MAIN])
    ax.set_xlabel("alpha against own TSMOM + XSMOM, % a year (point and 95% interval)")
    ax.set_title("Alpha in the replication window and out of sample")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), borderaxespad=0)
    save(fig, "alpha_intervals")
    return own


def aqr_table(Y):
    """Robustness of extensions 1 and 2 with AQR's published factors. Needs www.aqr.com once (run locally)."""
    try:
        from aqr import load_aqr
        aqr = load_aqr()
    except Exception as e:                                             # no network: keep the report compilable
        (TABLES / "alpha_aqr.tex").write_text(
            "% Written by src/make_report.py.\n\\emph{AQR factors were not available when the tables were built "
            "(the download needs www.aqr.com). Run \\texttt{python src/make\\_report.py} on a computer with "
            "internet access.}\n")
        print("table  alpha_aqr: placeholder (AQR download failed:", type(e).__name__ + ")")
        return
    t = alpha_table(Y, aqr, ev.BENCH_AQR, ev.DEFAULT_AQR)
    rows = []
    for y in SERIES_MAIN:
        if y in ("business_cycle", "equities"):
            rows.append("---")
        r = [LABEL[y]]
        for s in [IS_NAME, OOS_NAME]:
            o = t.loc[(y, s)]
            r += [fmt(float(o["alpha"])), fmt(float(o["t_alpha"])), fmt(float(o["r2"]), 2)]
        rows.append(r)
    write_table("alpha_aqr", rows, ["", "Alpha", "$t$", "$R^2$", "Alpha", "$t$", "$R^2$"],
                groups=[("", 1), ("1990--2016", 3), ("2017--present", 3)])


# ------------------------------------------------------------------------------------ regression tables
def regression_tables(Y, PM):
    """Regression tables in the usual journal layout (stargazer): one column per regression, coefficients with
    Newey-West standard errors in parentheses and significance stars. Same fits as `alpha_table`."""
    from stargazer.stargazer import Stargazer

    def fit(y, sample):
        b = ev.BENCH_OWN.get(y, list(ev.DEFAULT_OWN))
        a, z = ev.SAMPLES[sample]
        return ev.alpha_fit(Y[y].loc[a:z], PM[b].loc[a:z])

    def table(name, fits, columns, groups=None, lines=()):
        sg = Stargazer(fits)
        sg.covariate_order(["Alpha", "TSMOM", "XSMOM"])
        sg.rename_covariates({"Alpha": "Alpha (\\% a year)"})
        sg.dependent_variable_name("monthly excess return of macro momentum")
        if groups:
            sg.custom_columns([g for g, _ in groups], [n for _, n in groups])
        sg.show_model_numbers(True)
        sg.show_degrees_of_freedom(False)
        sg.show_residual_std_err = sg.show_f_statistic = sg.show_adj_r2 = False
        sg.significant_digits(2)
        for label, values in [("Sample", columns)] + list(lines):
            sg.add_line(label, values)
        sg.add_custom_notes(["Newey--West standard errors (6 lags) in parentheses."])
        tex = sg.render_latex(only_tabular=True)
        tex = re.sub(r"(?<=[ (])-(?=\d)", "$-$", tex).replace("$^{}$", "")          # minus signs; no empty stars
        (TABLES / f"{name}.tex").write_text("% Written by src/make_report.py (stargazer). Do not edit by hand.\n"
                                            + tex + "\n")
        print("table ", name)

    three = [IS_NAME, OOS_NAME, ALL_NAME]
    labels = ["1990--2016", "2017--present", "1990--present"]
    table("reg_aggregate", [fit(y, s) for y in ["aggregate", "aggregate_ex_risk"] for s in three], labels * 2,
          groups=[("All four themes", 3), ("Without risk sentiment", 3)])
    table("reg_themes", [fit(y, s) for y in PAPER_THEMES for s in [IS_NAME, OOS_NAME]],
          ["1990--2016", "2017--present"] * 4, groups=[(LABEL[t], 2) for t in PAPER_THEMES])
    table("reg_asset_classes", [fit(y, s) for y in ACS for s in [IS_NAME, OOS_NAME]],
          ["1990--2016", "2017--present"] * 4, groups=[(LABEL[a], 2) for a in ACS])


# --------------------------------------------------------------------------------------------- extension 3
def extension_3(fresh):
    decay = cached("decay", decay_table, fresh)
    rows = []
    for n, r in decay.iterrows():
        rows.append([str(n)] + [fmt(r["sharpe", c], 2) for c in ["aggregate", "aggregate_ex_risk"] + PAPER_THEMES]
                    + [fmt(r["alpha", "aggregate"]), fmt(r["t_alpha", "aggregate"]),
                       fmt(r["alpha", "aggregate_ex_risk"]), fmt(r["t_alpha", "aggregate_ex_risk"])])
    write_table("decay", rows, ["Age", "Agg.", "Ex risk", "Bus. cycle", "Trade", "Monetary", "Risk sent.",
                                "Alpha", "$t$", "Alpha", "$t$"],
                groups=[("", 1), ("Sharpe ratio", 6), ("Aggregate", 2), ("Ex risk sent.", 2)])
    for n, tag in [(0, "Zero"), (1, "One"), (3, "Three"), (6, "Six")]:
        number(f"DecaySharpe{tag}", decay.loc[n, ("sharpe", "aggregate")], 2)
        number(f"DecayAlpha{tag}", decay.loc[n, ("alpha", "aggregate")])
        number(f"DecayT{tag}", decay.loc[n, ("t_alpha", "aggregate")])

    # the chart leaves out the risk-sentiment theme (a price signal) and stops at 9 months: the later values are
    # near zero and noisy (the table keeps every delay and both aggregates)
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 2.9))
    d = decay.loc[:9]
    for c in [c for c in PAPER_THEMES if c != "risk_sentiment"]:
        axes[0].plot(d.index, d["sharpe", c], color=COLOR[c], marker="o", ms=3, label=LABEL[c])
    axes[0].plot(d.index, d["sharpe", "aggregate_ex_risk"], color=INK, marker="o", ms=3, lw=2.2,
                 label="Aggregate, 3 themes")
    axes[0].set_title("Sharpe ratio")
    axes[0].legend(fontsize=7, loc="lower left", ncol=2, columnspacing=1.0, handlelength=1.4)
    axes[0].set_ylim(-0.42, 0.92)
    axes[1].set_ylim(-2.6, 7.4)
    axes[1].plot(d.index, d["alpha", "aggregate_ex_risk"], color=INK, marker="o", ms=3, lw=2.2)
    for n, r in d.iterrows():
        axes[1].annotate(f"t = {r['t_alpha', 'aggregate_ex_risk']:.1f}", (n, r["alpha", "aggregate_ex_risk"]),
                         textcoords="offset points", xytext=(4, 5), fontsize=6.5, color="#555555")
    axes[1].set_title("Alpha vs own TSMOM + XSMOM, % a year")
    for ax in axes:
        ax.axhline(0, color="#666666", lw=0.8)
        ax.set_xlabel("age of the signal when traded (months)")
        ax.set_xticks([0, 1, 2, 3, 4, 5, 6, 9])
    save(fig, "decay")


# ------------------------------------------------------------------------------- business-cycle diagnosis
LOOKAHEAD = (-9, -6, -3, -2, -1, 0, 1, 3, 6)


def _bc_timing():
    rows = {}
    for n in LOOKAHEAD:
        R = build(themes=["business_cycle"], delay=n).returns
        row = {"business_cycle": stats(sub(R["ALL", "business_cycle", "ALL"], IS))["sharpe"]}
        for th in ["bc_growth", "bc_inflation"]:
            row[th] = np.mean([stats(sub(R[ac, th, k], IS))["sharpe"] for ac in ACS
                               for k in ["long_short", "directional"]])
        rows[n] = row
    return pd.DataFrame(rows).T


def business_cycle(macro, fresh):
    rows = []
    for ac in ACS:
        rows.append([LABEL[ac]] + [fmt(stats(sub(macro[ac, th, k], IS))["sharpe"], 2)
                                   for th in ["bc_growth", "bc_inflation"] for k in ["long_short", "directional"]])
    write_table("bc_cells", rows, ["", "Long-short", "Directional", "Long-short", "Directional"],
                groups=[("", 1), ("Growth forecasts", 2), ("Inflation forecasts", 2)])

    # do markets move before the forecasts? correlation of the forecast signal at t with a market signal at t - k
    sig = load_signals()
    sig = sig[(sig.month_end >= IS[0]) & (sig.month_end <= IS[1])]
    W = {th: sig[sig.theme == th].pivot(index="month_end", columns="country", values="signal_z")
         for th in ["bc_growth", "bc_inflation", "risk_sentiment", "monetary"]}
    ks = [-6, -3, 0, 3, 6, 9, 12]

    def leadlag(x, y):
        return [np.nanmean([x[c].corr(y[c].shift(k)) for c in x.columns if c in y.columns]) for k in ks]
    ll = {"Growth forecasts vs 12-month equity return": leadlag(W["bc_growth"], W["risk_sentiment"]),
          "Inflation forecasts vs change in 2-year yield": leadlag(W["bc_inflation"], W["monetary"])}
    write_table("bc_leadlag", [[k] + [fmt(v, 2) for v in vals] for k, vals in ll.items()],
                ["Market signal measured $k$ months earlier, $k=$"] + [fmt(float(k), 0) for k in ks])

    timing = cached("bc_timing", _bc_timing, fresh)
    write_table("bc_timing", [[fmt(float(-n), 0)] + [fmt(timing.loc[n, c], 2) for c in
                                                    ["business_cycle", "bc_growth", "bc_inflation"]]
                              for n in LOOKAHEAD],
                ["Months earlier", "Business cycle", "Growth (mean of 8)", "Inflation (mean of 8)"])
    number("BcTimingThree", timing.loc[-3, "business_cycle"], 2)
    number("BcTimingSix", timing.loc[-6, "business_cycle"], 2)
    f = pd.read_parquet(ROOT / "data/clean/p4_business_cycle/forecasts_monthend.parquet")
    f = f[(f.month_end >= IS[0]) & (f.month_end <= IS[1]) & f.source.isin(["IMF_WEO", "OECD_EO"])]
    number("ReleaseAge", f.release_age_months.mean())
    number("LeadLagSame", ll["Growth forecasts vs 12-month equity return"][ks.index(0)], 2)
    number("LeadLagSix", ll["Growth forecasts vs 12-month equity return"][ks.index(6)], 2)

    fig, ax = plt.subplots(figsize=(6.5, 2.9))
    x = [-n for n in LOOKAHEAD]
    ax.axvspan(0, max(x), color="#f3f3f3", lw=0)
    ax.text(0.2, timing["business_cycle"].max(), "not tradable: signal known\nearlier than we have it",
            fontsize=8, color="#666666", va="top", ha="left")
    ax.plot(x, timing["business_cycle"], color=BLUE, marker="o", ms=4)
    ax.axhline(float(PAPER_FULL_SHARPE["business_cycle"]), color=GREY, lw=1.2, ls="--")
    ax.text(min(x), float(PAPER_FULL_SHARPE["business_cycle"]) + 0.03, "paper, 1970-2016 (signal on time)", fontsize=8,
            color="#666666")
    ax.axhline(0, color="#666666", lw=0.8)
    ax.set_xlabel("months by which the signal is moved earlier (negative = traded late)")
    ax.set_ylabel("Sharpe ratio, 1990-2016")
    ax.set_title("Business-cycle theme: Sharpe ratio if the same signal were known earlier")
    save(fig, "bc_timing")


# ---------------------------------------------------------------------------------------------------- main
def main(fresh=False):
    for d in (TABLES, FIGURES, CACHE):
        d.mkdir(parents=True, exist_ok=True)
    print("building the portfolios ...")
    macro = build().returns
    macro_ex = build(themes=["business_cycle", "trade", "monetary"]).returns
    pm, _ = build_price_momentum()
    Y = pd.DataFrame({"aggregate": macro["ALL", "ALL", "ALL"], "aggregate_ex_risk": macro_ex["ALL", "ALL", "ALL"],
                      **{t: macro["ALL", t, "ALL"] for t in PAPER_THEMES},
                      **{a: macro[a, "ALL", "ALL"] for a in ACS},
                      **{f"{a}_ex_risk": macro_ex[a, "ALL", "ALL"] for a in ACS}})
    PM = pd.DataFrame({f"{a}_{s}": pm[a, s] for a, s in pm.columns})

    data_coverage()
    replication(macro)
    extensions_1_2(Y, PM)
    regression_tables(Y, PM)
    aqr_table(Y)
    extension_3(fresh)
    business_cycle(macro, fresh)

    lines = ["% Written by src/make_report.py. Do not edit by hand."]
    lines += [f"\\newcommand{{\\{k}}}{{{v.replace('-', '$-$') if v[:1] == '-' else v}}}" for k, v in NUMBERS.items()]
    (REPORT / "numbers.tex").write_text("\n".join(lines) + "\n")
    print(f"numbers.tex: {len(NUMBERS)} macros\ndone: {REPORT}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--fresh", action="store_true", help="recompute the slow parts (ignore report/_cache)")
    main(p.parse_args().fresh)
