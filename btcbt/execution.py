"""Fill models. Phase 3.

Snapshot-only data (bid/ask/mark, no OHLC/tick), so all fills are bar-level:
- market: fill against the touch, with spread fallback + slippage + optional size impact
- limit: APPROXIMATE — fills only if the limit is at least as good as the current
  touch this bar. We cannot prove an intrabar touch without OHLC/tick data.
"""
from __future__ import annotations

from dataclasses import dataclass

from .types import Fill, Order, OrderKind, Side
from .venue import VenueConfig, trade_fee


class FillModel:
    def fill(self, o: Order, snap, v: VenueConfig) -> Fill | None:
        raise NotImplementedError


@dataclass
class DefaultFill(FillModel):
    half_spread_bps: float = 5.0     # fallback when the touch is empty
    slippage_bps: float = 1.0
    impact_bps_per_oi: float = 0.0   # extra slippage when qty is large vs OI (0 = off)
    approximate_limit: bool = True

    def _impact(self, o, snap, r, d) -> float:
        if self.impact_bps_per_oi <= 0:
            return 0.0
        oi = snap.oi[r] if snap.oi[r] > 0 else 1.0
        return self.impact_bps_per_oi * (o.qty / oi) * 1e-4 * d

    def fill(self, o: Order, snap, v: VenueConfig) -> Fill | None:
        r = snap.row(o.sym)
        if r is None or not snap.valid[r]:
            return None
        d = 1.0 if o.side == Side.BUY else -1.0

        if o.kind == OrderKind.MARKET:
            base = snap.ask[r] if o.side == Side.BUY else snap.bid[r]
            if not base or base <= 0:
                base = snap.mark[r] * (1.0 + self.half_spread_bps * 1e-4 * d)
            if base <= 0:
                return None
            px = base * (1.0 + self.slippage_bps * 1e-4 * d + self._impact(o, snap, r, d))
            return Fill(o.sym, o.side, o.qty, px, trade_fee(v, px), snap.ts, o.group)

        # LIMIT (approximate)
        if not self.approximate_limit or o.limit is None:
            return None
        touch = snap.ask[r] if o.side == Side.BUY else snap.bid[r]
        if not touch or touch <= 0:
            touch = snap.mark[r]
        crossed = (o.side == Side.BUY and touch <= o.limit) or \
                  (o.side == Side.SELL and touch >= o.limit)
        if not crossed:
            return None
        px = o.limit  # conservative: fill at the limit, not the better touch
        return Fill(o.sym, o.side, o.qty, px, trade_fee(v, px), snap.ts, o.group)


@dataclass
class MidFill(FillModel):
    """Optimistic sanity-check model: fill at mid (or mark) with no slippage/fees toggle."""
    fee: bool = True

    def fill(self, o: Order, snap, v: VenueConfig) -> Fill | None:
        r = snap.row(o.sym)
        if r is None or not snap.valid[r]:
            return None
        px = snap.mid(r)
        if px <= 0:
            return None
        f = trade_fee(v, px) if self.fee else 0.0
        return Fill(o.sym, o.side, o.qty, px, f, snap.ts, o.group)
