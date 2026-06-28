import numpy as np

from btcbt import Margin, OptType, VenueConfig, payoff, settle_fee, settlement_index, trade_fee
from btcbt.types import NS


def test_inverse_payoff():
    # call ITM: (S-K)/S
    assert payoff(Margin.INVERSE, OptType.CALL, 50000, 60000) == (10000 / 60000)
    # put ITM: (K-S)/S
    assert payoff(Margin.INVERSE, OptType.PUT, 60000, 50000) == (10000 / 50000)
    # OTM -> 0
    assert payoff(Margin.INVERSE, OptType.CALL, 60000, 50000) == 0.0


def test_linear_payoff():
    assert payoff(Margin.LINEAR, OptType.CALL, 50000, 60000) == 10000
    assert payoff(Margin.LINEAR, OptType.PUT, 60000, 50000) == 10000
    assert payoff(Margin.LINEAR, OptType.PUT, 50000, 60000) == 0.0


def test_fee_cap():
    cfg = VenueConfig()
    # tiny premium -> capped at 12.5% of premium
    assert trade_fee(cfg, 0.001) == 0.000125
    # large premium -> flat per-contract fee
    assert trade_fee(cfg, 1.0) == cfg.trade_fee_per_contract
    assert settle_fee(cfg, 0.0001) == 0.125 * 0.0001


def test_settlement_twap():
    # index ramps; TWAP over last 30 min ending at expiry
    expiry = 1000 * NS
    ts = np.array([expiry - i * 60 * NS for i in range(60, -1, -1)], dtype=np.float64)
    idx = np.linspace(100.0, 160.0, ts.size)
    series = np.column_stack([ts, idx])
    sx = settlement_index(series, int(expiry), 30)
    # last 30 min span index 130..160 -> mean 145
    assert abs(sx - 145.0) < 1.0
