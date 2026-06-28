"""Pluggable margin model + forced liquidation. Phase 3.

Approximate, coin-margined-style: initial/maintenance scale with option notional
and short-option risk. Good enough to bound leverage in research; not Deribit's
exact portfolio-margin SPAN.
"""
from __future__ import annotations

from dataclasses import dataclass

from .types import Side, market


class MarginModel:
    def initial(self, p, snap, v) -> float:
        raise NotImplementedError

    def maintenance(self, p, snap, v) -> float:
        raise NotImplementedError


@dataclass
class SimpleMargin(MarginModel):
    short_rate: float = 0.15        # fraction of underlying per short option contract
    long_rate: float = 0.0          # longs are paid for, no extra margin
    maint_frac: float = 0.6         # maintenance = maint_frac * initial

    def _req(self, p, snap, v) -> float:
        cs = v.contract_size
        req = 0.0
        for sym, pos in p.positions.items():
            if pos.qty == 0:
                continue
            r = snap.row(sym)
            mark = snap.mark[r] if r is not None else 0.0
            rate = self.short_rate if pos.qty < 0 else self.long_rate
            # notional in the book's settlement unit
            notional = abs(pos.qty) * max(mark, 0.0) * cs
            req += rate * notional
        return req

    def initial(self, p, snap, v) -> float:
        return self._req(p, snap, v)

    def maintenance(self, p, snap, v) -> float:
        return self.maint_frac * self._req(p, snap, v)


def liquidate(p, snap, v, m: MarginModel):
    """Market orders that flatten the whole book (forced close)."""
    orders = []
    for sym, pos in p.positions.items():
        if pos.qty == 0:
            continue
        side = Side.SELL if pos.qty > 0 else Side.BUY
        orders.append(market(sym, side, abs(pos.qty)))
    return orders
