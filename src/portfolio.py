"""Portfolio construction for Brooks (2017), "A Half Century of Macro Momentum".

    from portfolio import build
    res = build()                       # every portfolio the data allows now
    res.returns                         # monthly excess returns, columns (asset_class, theme, kind)
    res.returns["ALL", "ALL", "ALL"]    # the aggregate macro momentum portfolio

Method (see CLAUDE.md, "Paper method"):
- Long-short: rank the assets on the signal each month; weight = (rank - mean rank) / std of ranks (sums to zero);
  then divide each position by the asset's own volatility (volatility-adjust); then scale the portfolio.
- Directional: +1 / -1 from the trend of the measure, each position sized to the same volatility (1 / asset vol).
- Every portfolio is scaled to TARGET_VOL forecast annual volatility with a WINDOW-month sample covariance of the
  assets' monthly excess returns (data up to t only).
- Business cycle = equal-weight average of the growth portfolio and the inflation portfolio (re-scaled).
- Composites (asset class, theme, aggregate) = equal-weight average of the weights of their portfolios, re-scaled.
  A composite averages the portfolios that exist that month (for example, before 1990 there is no business cycle).

Timing: weights are set at month-end t with data known at t, and earn the excess return of month t+1.
`returns` is dated by the month in which the return is earned (t+1).

An asset enters a portfolio only when it has WINDOW months of returns (36 non-missing values in the last 36 months)
and a signal at t. A portfolio needs MIN_ASSETS assets in a month, else it holds nothing that month.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from load import ASSET_CLASSES, load_returns, load_signals

TARGET_VOL = 0.10
WINDOW = 36
MIN_ASSETS = 3
KINDS = ["long_short", "directional"]

# Sign of each signal for each asset class, for OUR signal definitions (Exhibit 1 of the paper, adapted).
# + = long the asset when the measure rises. Our trade signal is APPRECIATION-positive (the paper's measure is
# depreciation), so the trade row is the paper's row times -1.
SIGNS = {
    "bc_growth":      {"equities": +1, "currencies": +1, "bonds": -1, "short_rates": -1},
    "bc_inflation":   {"equities": -1, "currencies": +1, "bonds": -1, "short_rates": -1},
    "trade":          {"equities": -1, "currencies": +1, "bonds": +1, "short_rates": +1},
    "monetary":       {"equities": -1, "currencies": +1, "bonds": -1, "short_rates": -1},
    "risk_sentiment": {"equities": +1, "currencies": +1, "bonds": -1, "short_rates": -1},
}
# The paper's 4 themes, built from our signals. Business cycle = average of the growth and inflation portfolios.
THEME_PARTS = {
    "business_cycle": ["bc_growth", "bc_inflation"],
    "trade": ["trade"],
    "monetary": ["monetary"],
    "risk_sentiment": ["risk_sentiment"],
}


# ----------------------------------------------------------------------------------------------- data shaping
def _month_index(start, end):
    return pd.date_range(pd.Timestamp(start) + pd.offsets.MonthEnd(0), pd.Timestamp(end) + pd.offsets.MonthEnd(0),
                         freq=pd.offsets.MonthEnd())


def _asset_classes(returns):
    present = {c.split(":", 1)[0] for c in returns.columns}
    return [a for a in ASSET_CLASSES if a in present]


def asset_returns(asset_classes=None, returns_long=None):
    """Wide monthly excess returns: index = month_end (every month, no gaps), columns = 'asset_class:country'."""
    r = load_returns() if returns_long is None else returns_long
    if asset_classes is not None:
        r = r[r.asset_class.isin(asset_classes)]
    r = r.assign(asset=r.asset_class + ":" + r.country)
    wide = r.pivot_table(index="month_end", columns="asset", values="excess_return")
    wide.columns.name = None
    return wide.reindex(_month_index(wide.index.min(), wide.index.max()))


def asset_signals(signals_long, theme, columns, index, value="signal_z"):
    """Wide signal for one theme, laid out like the returns: column 'asset_class:country' gets that country's
    signal. Missing signal = NaN (the asset is left out that month)."""
    s = signals_long[signals_long.theme == theme]
    s = s.pivot_table(index="month_end", columns="country", values=value)
    out = pd.DataFrame(index=index, columns=columns, dtype=float)
    for col in columns:
        country = col.split(":", 1)[1]
        if country in s.columns:
            out[col] = s[country].reindex(index)
    return out


# ------------------------------------------------------------------------------------------------- risk model
class RiskModel:
    """Sample covariance of the last `window` monthly returns, annualised (x 12), data up to t only."""

    def __init__(self, returns, window=WINDOW):
        self.returns = returns
        self.window = window
        self.eligible = returns.notna().rolling(window, min_periods=window).sum() >= window
        self.vol = (returns.rolling(window, min_periods=window).std() * np.sqrt(12)).where(self.eligible)
        self._cache = {}

    def cov(self, t):
        """Annualised covariance at month-end t of every asset eligible at t."""
        if t not in self._cache:
            assets = self.eligible.columns[self.eligible.loc[t].values]
            pos = self.returns.index.get_loc(t)
            win = self.returns.iloc[pos - self.window + 1: pos + 1][assets]
            self._cache[t] = win.cov() * 12
        return self._cache[t]

    def forecast_vol(self, w):
        """Forecast annual volatility of weights w (a Series over assets) at month t = w.name."""
        w = w[w != 0].dropna()
        if w.empty:
            return np.nan
        c = self.cov(w.name).loc[w.index, w.index].values
        return float(np.sqrt(w.values @ c @ w.values))

    def scale(self, weights, target=TARGET_VOL):
        """Scale each month's weights so the forecast volatility equals `target`."""
        out = weights.fillna(0.0).copy()
        for t in out.index:
            row = out.loc[t]
            if (row != 0).any():
                out.loc[t] = row * (target / self.forecast_vol(row))
        return out


# -------------------------------------------------------------------------------------------- raw weights
def long_short_weights(signal, eligible, vol=None, sign=1, min_assets=MIN_ASSETS):
    """Rank weights: (rank - mean rank) / std of ranks, over the assets with a signal and enough history.
    If `vol` is given, each weight is divided by the asset's volatility. Ties get the average rank."""
    s = signal.where(eligible)
    ranks = s.rank(axis=1)
    n = ranks.notna().sum(axis=1)
    dev = ranks.sub(ranks.mean(axis=1), axis=0)
    w = dev.div(dev.std(axis=1, ddof=0), axis=0)
    if vol is not None:
        w = w / vol
    w = (sign * w).where(n >= min_assets, 0.0)
    return w.fillna(0.0)


def directional_weights(direction, eligible, vol, sign=1, min_assets=MIN_ASSETS):
    """+1 / -1 per asset from `direction`, each sized to the same volatility (1 / vol)."""
    d = direction.where(eligible)
    n = d.notna().sum(axis=1)
    w = (sign * d / vol).where(n >= min_assets, 0.0)
    return w.fillna(0.0)


def portfolio_returns(weights, returns):
    """Excess return earned in month t+1 by weights held at month-end t; dated t+1.
    A position whose next-month return is missing earns 0. Months with no position are NaN."""
    nxt = returns.shift(-1).reindex(index=weights.index, columns=weights.columns)
    held = (weights != 0).any(axis=1)
    has_ret = (nxt.notna() & (weights != 0)).any(axis=1)
    r = (weights * nxt.fillna(0.0)).sum(axis=1).where(held & has_ret)
    r.index = r.index + pd.offsets.MonthEnd(1)
    return r


def combine(parts, model, target=TARGET_VOL):
    """Equal-weight average of the weights of the portfolios that hold positions in a month, then re-scaled."""
    cols = sorted(set().union(*[p.columns for p in parts]))
    idx = parts[0].index
    stack = [p.reindex(index=idx, columns=cols).fillna(0.0) for p in parts]
    active = sum((p != 0).any(axis=1).astype(int) for p in stack)
    avg = sum(stack).div(active.replace(0, np.nan), axis=0).fillna(0.0)
    return model.scale(avg, target)


# ----------------------------------------------------------------------------------------------------- build
@dataclass
class Result:
    weights: dict = field(default_factory=dict)        # key (asset_class, theme, kind) -> weights DataFrame
    returns: pd.DataFrame = None                         # columns MultiIndex (asset_class, theme, kind)
    model: RiskModel = None

    def add(self, key, w):
        self.weights[key] = w


def build(asset_classes=None, themes=None, target=TARGET_VOL, window=WINDOW, min_assets=MIN_ASSETS,
          ls_vol_adjust=True, signals_long=None, returns_long=None, delay=0):
    """Build every portfolio the data allows.

    delay: trade on signals that are `delay` months old (weights at t use the signal of t - delay, and earn the
    return of t + 1). The risk model and the eligible assets are still those of month t. 0 = the paper's timing.

    Keys (asset_class, theme, kind):
      (ac, signal_theme, kind)   one portfolio, e.g. ("equities", "bc_growth", "long_short")
      (ac, paper_theme, kind)    paper theme, e.g. ("equities", "business_cycle", "directional")
      (ac, "ALL", "ALL")         asset-class composite: its 4 themes x 2 kinds
      ("ALL", paper_theme, "ALL") theme composite: its asset classes x 2 kinds
      ("ALL", "ALL", kind)       all long-short (or all directional) portfolios
      ("ALL", "ALL", "ALL")      aggregate: average of all (asset class, paper theme, kind) portfolios
    """
    sig = load_signals() if signals_long is None else signals_long
    rets = asset_returns(asset_classes, returns_long)
    end = max(rets.index.max(), sig.month_end.max())
    rets = rets.reindex(_month_index(rets.index.min(), end))
    model = RiskModel(rets, window)
    acs = _asset_classes(rets)
    themes = themes or [t for t in THEME_PARTS if any(p in set(sig.theme) for p in THEME_PARTS[t])]
    res = Result(model=model)

    level1 = {}   # (ac, paper_theme, kind) -> weights
    for ac in acs:
        cols = [c for c in rets.columns if c.startswith(ac + ":")]
        elig, vol = model.eligible[cols], model.vol[cols]
        for theme in themes:
            for kind in KINDS:
                parts = []
                for sub in THEME_PARTS[theme]:
                    if sub not in set(sig.theme):
                        continue
                    sign = SIGNS[sub][ac]
                    if kind == "long_short":
                        s = asset_signals(sig, sub, cols, rets.index, "signal_z").shift(delay)
                        w = long_short_weights(s, elig, vol if ls_vol_adjust else None, sign, min_assets)
                    else:
                        d = asset_signals(sig, sub, cols, rets.index, "direction").shift(delay)
                        w = directional_weights(d, elig, vol, sign, min_assets)
                    w = model.scale(w, target)
                    if len(THEME_PARTS[theme]) > 1:
                        res.add((ac, sub, kind), w)
                    parts.append(w)
                if parts:
                    w = parts[0] if len(parts) == 1 else combine(parts, model, target)
                    res.add((ac, theme, kind), w)
                    level1[(ac, theme, kind)] = w
        res.add((ac, "ALL", "ALL"), combine([w for k, w in level1.items() if k[0] == ac], model, target))
    for theme in themes:
        res.add(("ALL", theme, "ALL"), combine([w for k, w in level1.items() if k[1] == theme], model, target))
    for kind in KINDS:
        res.add(("ALL", "ALL", kind), combine([w for k, w in level1.items() if k[2] == kind], model, target))
    res.add(("ALL", "ALL", "ALL"), combine(list(level1.values()), model, target))

    res.returns = pd.DataFrame({k: portfolio_returns(w, rets) for k, w in res.weights.items()})
    res.returns.columns = pd.MultiIndex.from_tuples(res.returns.columns, names=["asset_class", "theme", "kind"])
    res.returns = res.returns.dropna(how="all")
    return res


# ------------------------------------------------------------------------------------------ price momentum
def momentum_signal(returns, lookback=12):
    """Compounded excess return over the last `lookback` months up to and including t (all months needed)."""
    return np.exp(np.log1p(returns).rolling(lookback, min_periods=lookback).sum()) - 1


def build_price_momentum(asset_classes=None, lookback=12, target=TARGET_VOL, window=WINDOW,
                         min_assets=MIN_ASSETS, returns_long=None):
    """Benchmarks on the same assets and risk model as the macro portfolios.

    TSMOM: long if the asset's own 12-month excess return > 0, short if < 0, each sized to the same volatility.
    XSMOM: rank weights on the 12-month excess return, divided by asset volatility.
    Keys: (ac, "TSMOM"|"XSMOM"), ("ALL", "TSMOM"|"XSMOM") (average over asset classes), ("ALL", "PRICE_MOM")
    (average of both). Returns (DataFrame of returns, dict of weights)."""
    rets = asset_returns(asset_classes, returns_long)
    model = RiskModel(rets, window)
    mom = momentum_signal(rets, lookback)
    acs = _asset_classes(rets)
    w = {}
    for ac in acs:
        cols = [c for c in rets.columns if c.startswith(ac + ":")]
        elig, vol = model.eligible[cols], model.vol[cols]
        w[(ac, "TSMOM")] = model.scale(directional_weights(np.sign(mom[cols]), elig, vol, 1, min_assets), target)
        w[(ac, "XSMOM")] = model.scale(long_short_weights(mom[cols], elig, vol, 1, min_assets), target)
    for kind in ["TSMOM", "XSMOM"]:
        w[("ALL", kind)] = combine([v for k, v in w.items() if k[1] == kind and k[0] != "ALL"], model, target)
    w[("ALL", "PRICE_MOM")] = combine([v for k, v in w.items() if k[0] != "ALL"], model, target)
    out = pd.DataFrame({k: portfolio_returns(v, rets) for k, v in w.items()}).dropna(how="all")
    out.columns = pd.MultiIndex.from_tuples(out.columns, names=["asset_class", "strategy"])
    return out, w
