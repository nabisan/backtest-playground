"""Local web app: serve the strategy builder and run backtests.

    pip install fastapi uvicorn
    BTCBT_DATA=/path/to/btc_usdc_last7d.parquet python -m webapp.server
    open http://127.0.0.1:8000
"""
from __future__ import annotations

import math
import os
import sys
import traceback

import numpy as np
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

# allow `python webapp/server.py` from repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from btcbt import DataConfig, DefaultFill, Margin, RunConfig, VenueConfig, run_one  # noqa: E402
from btcbt.runner import _load_dataset  # noqa: E402
from btcbt.spec import compile_spec, spec_from_dict  # noqa: E402

DATA_PATH = os.environ.get("BTCBT_DATA", "/Users/nabi/Downloads/btc_usdc_last7d.parquet")
HERE = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="btcbt builder")


def _clean(o):
    """Make a response JSON-safe: NaN/Inf -> None (recursively)."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(HERE, "index.html")) as f:
        return f.read()


@app.get("/meta")
def meta():
    import datetime as dt
    try:
        ds = _load_dataset(DataConfig(DATA_PATH))
        ts = ds.timestamps()
        iso = lambda ns: dt.datetime.fromtimestamp(int(ns) / 1e9, dt.timezone.utc).strftime("%Y-%m-%d")
        return {"ok": True, "file": os.path.basename(DATA_PATH),
                "bars": int(len(ts)), "instruments": int(len(ds.metas)),
                "start": iso(ts[0]), "end": iso(ts[-1]),
                "margin": "linear" if int(ds.margin) == 1 else "inverse"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.post("/sweep")
def sweep(payload: dict):
    specs = payload.get("specs", [])
    cash = float(payload.get("run", {}).get("cash", 100000.0))
    margin = Margin.LINEAR if payload.get("run", {}).get("margin", "linear") == "linear" else Margin.INVERSE
    rows = []
    for sp in specs:
        try:
            cfg = RunConfig(DataConfig(DATA_PATH), VenueConfig(margin=margin), DefaultFill(),
                            compile_spec(spec_from_dict(sp)), cash=cash)
            s = run_one(cfg).stats
            rows.append({"name": sp.get("name", "?"), "trades": s.overview.trades,
                         "total_pnl": round(s.overview.total_pnl, 2), "max_dd": round(s.overview.max_dd, 4),
                         "win_rate": round(s.overview.win_rate, 4), "sharpe": round(s.ratios.sharpe, 2),
                         "sortino": round(s.ratios.sortino, 2), "calmar": round(s.ratios.calmar, 2),
                         "profit_factor": round(s.ratios.profit_factor, 2), "fees": round(s.costs.total_fees, 4)})
        except Exception as exc:
            rows.append({"name": sp.get("name", "?"), "error": f"{type(exc).__name__}: {exc}"})
    return _clean({"ok": True, "rows": rows})


@app.post("/backtest")
def backtest(payload: dict):
    try:
        spec = spec_from_dict(payload)
        cash = float(payload.get("run", {}).get("cash", 100000.0))
        margin = Margin.LINEAR if payload.get("run", {}).get("margin", "linear") == "linear" else Margin.INVERSE
        cfg = RunConfig(DataConfig(DATA_PATH), VenueConfig(margin=margin),
                        DefaultFill(), compile_spec(spec), cash=cash)
        res = run_one(cfg)
        s = res.stats
        ds = _load_dataset(DataConfig(DATA_PATH))
        metas, cols = ds.metas, ds.cols
        name_of = lambda sym: metas[sym].name if sym in metas else str(sym)

        # per-sym row index (cached) for trade-level greeks / last-price lookups
        sr = getattr(ds, "_sym_rows", None)
        if sr is None:
            sr = {}
            for i, sym in enumerate(cols["sym"]):
                sr.setdefault(int(sym), []).append(i)
            sr = {k: np.array(v) for k, v in sr.items()}
            ds._sym_rows = sr

        def extras(t):
            rows = sr.get(int(t.sym))
            if rows is None or len(rows) == 0:
                return {}
            tss, mks = cols["ts"][rows], cols["mark"][rows]
            ei = min(int(np.searchsorted(tss, t.entry_ts)), len(rows) - 1)
            if tss[ei] != t.entry_ts and ei > 0 and abs(int(tss[ei - 1]) - t.entry_ts) < abs(int(tss[ei]) - t.entry_ts):
                ei -= 1
            gi = int(rows[ei])
            m = (tss <= t.exit_ts) & (mks > 0)
            return {"d": round(float(cols["delta"][gi]), 4), "g": round(float(cols["gamma"][gi]), 6),
                    "v": round(float(cols["vega"][gi]), 4), "th": round(float(cols["theta"][gi]), 4),
                    "spot": round(float(cols["index"][gi]), 2),
                    "last_px": round(float(mks[m][-1]) if m.any() else 0.0, 4)}

        eq = [(int(t // 1_000_000), round(e.usd, 2)) for t, e in res.equity]
        dd = [round(e.dd, 5) for _, e in res.equity]
        price = [(int(t // 1_000_000), round(float(v), 2)) for t, v in ds.index_series]
        step = max(1, len(eq) // 1500)

        def gstat(a):
            a = np.array(a) if a else np.zeros(1)
            return [round(float(a.mean()), 3), round(float(np.abs(a).max()), 3)]
        gr = res.greeks
        greeks_net = {"delta": gstat([x.delta for _, x in gr]), "gamma": gstat([x.gamma for _, x in gr]),
                      "vega": gstat([x.vega for _, x in gr]), "theta": gstat([x.theta for _, x in gr])}

        trades = []
        for t in res.trades[:3000]:
            row = {"name": name_of(t.sym), "qty": round(t.qty, 4),
                   "entry": round(t.entry, 6), "exit": round(t.exit, 6),
                   "pnl": round(t.pnl, 2), "fees": round(t.fees, 6),
                   "entry_ts": int(t.entry_ts // 1_000_000), "exit_ts": int(t.exit_ts // 1_000_000)}
            row.update(extras(t))
            trades.append(row)

        return _clean({
            "ok": True,
            "overview": vars(s.overview), "winning": vars(s.winning),
            "losing": vars(s.losing), "ratios": vars(s.ratios), "costs": vars(s.costs),
            "greeks_net": greeks_net,
            "equity": eq[::step], "drawdown": dd[::step], "price": price[::step],
            "trades": trades,
        })
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()[-1200:]}


def main():
    import uvicorn
    if not os.path.exists(DATA_PATH):
        print(f"warning: dataset not found at {DATA_PATH} (set BTCBT_DATA)", file=sys.stderr)
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
