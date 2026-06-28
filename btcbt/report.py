"""Research output: tidy series, optional plots, CSV/Parquet export. Phase 2.

No hard plotting dependency — matplotlib is imported lazily inside plot_* only.
"""
from __future__ import annotations

import csv
import os

import numpy as np


def report(res) -> dict:
    """All result series as plain numpy arrays, ready for a notebook."""
    eq = res.equity
    ts = np.array([t for t, _ in eq], dtype=np.int64)
    usd = np.array([e.usd for _, e in eq])
    btc = np.array([e.btc for _, e in eq])
    dd = np.array([e.dd for _, e in eq])
    g = res.greeks
    out = {
        "ts": ts,
        "equity_usd": usd,
        "equity_btc": btc,
        "drawdown": dd,
        "greeks_ts": np.array([t for t, _ in g], dtype=np.int64),
        "delta": np.array([x.delta for _, x in g]),
        "gamma": np.array([x.gamma for _, x in g]),
        "vega": np.array([x.vega for _, x in g]),
        "theta": np.array([x.theta for _, x in g]),
        "trade_pnl": np.array([t.pnl for t in res.trades]),
        "trade_exit_ts": np.array([t.exit_ts for t in res.trades], dtype=np.int64),
    }
    for key, series in res.records.items():
        out[f"rec:{key}"] = np.array([v for _, v in series])
    return out


def _daily(ts: np.ndarray, usd: np.ndarray):
    from .types import DAY_NS
    day = ts // DAY_NS
    last = {}
    for d, v in zip(day, usd):
        last[int(d)] = v
    days = sorted(last)
    vals = np.array([last[k] for k in days])
    pnl = np.diff(vals) if vals.size > 1 else np.zeros(0)
    return np.array(days[1:]), pnl


# ---- export ---------------------------------------------------------------
def export_result(res, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "equity.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "equity_usd", "equity_btc", "drawdown"])
        for t, e in res.equity:
            w.writerow([t, e.usd, e.btc, e.dd])
    with open(os.path.join(out_dir, "trades.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sym", "qty", "entry", "exit", "pnl", "fees", "entry_ts", "exit_ts"])
        for t in res.trades:
            w.writerow([t.sym, t.qty, t.entry, t.exit, t.pnl, t.fees, t.entry_ts, t.exit_ts])


# ---- plots (lazy matplotlib) ----------------------------------------------
def _ax(ax, title):
    import matplotlib.pyplot as plt
    if ax is None:
        _, ax = plt.subplots()
    ax.set_title(title)
    return ax


def plot_equity(res, ax=None):
    r = report(res)
    ax = _ax(ax, "Equity (USD)")
    ax.plot(r["ts"], r["equity_usd"])
    return ax


def plot_drawdown(res, ax=None):
    r = report(res)
    ax = _ax(ax, "Drawdown")
    ax.fill_between(r["ts"], r["drawdown"], 0.0, step="pre")
    return ax


def plot_trade_pnl(res, ax=None):
    r = report(res)
    ax = _ax(ax, "Trade PnL")
    ax.scatter(r["trade_exit_ts"], r["trade_pnl"], s=8)
    return ax


def plot_pnl_hist(res, ax=None):
    r = report(res)
    ax = _ax(ax, "PnL distribution")
    if r["trade_pnl"].size:
        ax.hist(r["trade_pnl"], bins=30)
    return ax


def plot_daily_pnl(res, ax=None):
    r = report(res)
    days, pnl = _daily(r["ts"], r["equity_usd"])
    ax = _ax(ax, "Daily PnL")
    ax.bar(days, pnl)
    return ax


def plot_greeks(res, ax=None):
    r = report(res)
    ax = _ax(ax, "Portfolio greeks")
    for k in ("delta", "gamma", "vega", "theta"):
        ax.plot(r["greeks_ts"], r[k], label=k)
    ax.legend()
    return ax
