"""AQR data library factors used as price-momentum benchmarks.

    from aqr import load_aqr
    f = load_aqr()     # monthly decimals, index = month_end

Columns:
  TSMOM, TSMOM_EQ, TSMOM_FX, TSMOM_FI, TSMOM_CM   Moskowitz, Ooi, Pedersen (2012) time-series momentum, from 1985
  MOM, MOM_AA, MOM_EQ, MOM_FX, MOM_FI, MOM_CM     Asness, Moskowitz, Pedersen (2013) cross-sectional momentum
                                                  (Value and Momentum Everywhere), from 1972; AA = asset allocation,
                                                  EQ = equity indices, FX = currencies
The workbooks are downloaded once to data/external/aqr/ (not in Git: AQR's terms, see the Disclosures sheet).
AQR dates are the last business day; here they are moved to the calendar month-end.
"""
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "external" / "aqr"
BASE = "https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/"
FILES = {"tsmom": "Time-Series-Momentum-Factors-Monthly.xlsx",
         "vme": "Value-and-Momentum-Everywhere-Factors-Monthly.xlsx"}


def _get(name, refresh=False):
    path = DIR / FILES[name]
    if refresh or not path.exists():
        DIR.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(BASE + FILES[name], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            path.write_bytes(r.read())
    return path


def _find_header(raw, first_cell):
    return raw.index[raw.iloc[:, 0].astype(str).str.strip().eq(first_cell)
                     | raw.iloc[:, 1].astype(str).str.strip().eq(first_cell)][0]


def load_aqr(refresh=False):
    raw = pd.read_excel(_get("tsmom", refresh), sheet_name=0, header=None)
    h = _find_header(raw, "TSMOM")
    ts = raw.iloc[h + 1:, :6].copy()
    ts.columns = ["date", "TSMOM", "TSMOM_CM", "TSMOM_EQ", "TSMOM_FI", "TSMOM_FX"]

    raw = pd.read_excel(_get("vme", refresh), sheet_name=0, header=None)
    h = _find_header(raw, "DATE")
    vm = raw.iloc[h + 1:].copy()
    vm.columns = [str(c).strip() for c in raw.iloc[h]]
    vm = vm[["DATE", "MOM", "MOM^AA", "MOMLS_VME_EQ", "MOMLS_VME_FX", "MOMLS_VME_FI", "MOMLS_VME_COM"]]
    vm.columns = ["date", "MOM", "MOM_AA", "MOM_EQ", "MOM_FX", "MOM_FI", "MOM_CM"]

    out = []
    for d in (ts, vm):
        d = d.dropna(subset=["date"])
        d["date"] = pd.to_datetime(d["date"]) + pd.offsets.MonthEnd(0)
        out.append(d.set_index("date").apply(pd.to_numeric, errors="coerce"))
    f = pd.concat(out, axis=1).dropna(how="all")
    f.index.name = "month_end"
    return f


if __name__ == "__main__":
    f = load_aqr()
    print(f.apply(lambda c: pd.Series({"start": c.first_valid_index(), "end": c.last_valid_index()})).T)
