"""Local web app: serve the strategy builder and run backtests.

    pip install fastapi uvicorn
    BTCBT_DATA=/path/to/btc_usdc_last7d.parquet python -m webapp.server
    open http://127.0.0.1:8000
"""
from __future__ import annotations

import os
import sys
import traceback

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

# allow `python webapp/server.py` from repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from btcbt import DataConfig, DefaultFill, Margin, RunConfig, VenueConfig, run_one  # noqa: E402
from btcbt.spec import compile_spec, spec_from_dict  # noqa: E402

DATA_PATH = os.environ.get("BTCBT_DATA", "/Users/nabi/Downloads/btc_usdc_last7d.parquet")
HERE = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(title="btcbt builder")


@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(HERE, "index.html")) as f:
        return f.read()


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
        eq = [(int(t // 1_000_000), round(e.usd, 2)) for t, e in res.equity]
        step = max(1, len(eq) // 1500)
        return {
            "ok": True,
            "overview": vars(s.overview), "winning": vars(s.winning),
            "losing": vars(s.losing), "ratios": vars(s.ratios), "costs": vars(s.costs),
            "equity": eq[::step],
            "trades": [{"sym": t.sym, "pnl": round(t.pnl, 2),
                        "entry": round(t.entry, 4), "exit": round(t.exit, 4)}
                       for t in res.trades[:300]],
        }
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
