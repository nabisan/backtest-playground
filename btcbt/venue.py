"""Venue conventions: inverse/linear payoff, fees, settlement. Phase 1."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .types import Margin, OptType, NS


@dataclass
class VenueConfig:
    margin: Margin = Margin.INVERSE
    contract_size: float = 1.0
    trade_fee_per_contract: float = 0.0003     # BTC per contract (inverse default)
    fee_cap_rate: float = 0.125                # cap = 12.5% of premium
    settle_fee_per_contract: float = 0.00015
    twap_mins: int = 30
    funding_series: object = None              # optional (N,2) [ts_ns, rate] for PERP


def payoff(margin: Margin, otype: OptType, strike: float, settle: float) -> float:
    """Cash payoff per contract. Inverse -> BTC, linear -> USDC."""
    if otype == OptType.CALL:
        intrinsic = max(settle - strike, 0.0)
    elif otype == OptType.PUT:
        intrinsic = max(strike - settle, 0.0)
    else:
        return 0.0
    if margin == Margin.INVERSE:
        return intrinsic / settle if settle > 0 else 0.0
    return intrinsic


def trade_fee(cfg: VenueConfig, premium: float) -> float:
    return min(cfg.trade_fee_per_contract, cfg.fee_cap_rate * abs(premium))


def settle_fee(cfg: VenueConfig, payoff_amt: float) -> float:
    return min(cfg.settle_fee_per_contract, cfg.fee_cap_rate * abs(payoff_amt))


def settlement_index(index_series: np.ndarray, expiry_ts: int, mins: int) -> float:
    """TWAP of the index over `mins` ending at expiry. index_series: (N,2) [ts_ns, index]."""
    if index_series is None or len(index_series) == 0:
        return 0.0
    ts = index_series[:, 0]
    idx = index_series[:, 1]
    lo = expiry_ts - mins * 60 * NS
    w = idx[(ts >= lo) & (ts <= expiry_ts)]
    if w.size:
        return float(w.mean())
    prior = idx[ts <= expiry_ts]
    return float(prior[-1]) if prior.size else float(idx[-1])


def position_value(qty: float, entry: float, mark: float, contract_size: float) -> float:
    """Unrealized value of a position in settlement currency."""
    return qty * (mark - entry) * contract_size


def funding_rate_at(funding_series, ts: int) -> float:
    """Most recent funding rate at or before ts. 0 if no series."""
    if funding_series is None or len(funding_series) == 0:
        return 0.0
    t = funding_series[:, 0]
    prior = funding_series[t <= ts]
    return float(prior[-1, 1]) if len(prior) else 0.0


def funding(qty: float, mark: float, rate: float, contract_size: float) -> float:
    """Cash delta from one funding accrual. Long pays when rate>0."""
    return -qty * mark * rate * contract_size
