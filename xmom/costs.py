"""
costs.py  -  trading-cost model for the v2 book, calibrated on tick data.

    cost of trading $q of coin i  =  |q| * (fee + half_spread_i + impact_i)

fee          5.0 bps: Binance USDT-M taker, lowest tier, no rebates or discounts.
half_spread  power law in ADV fitted to 122 coin-days of aggressor-flagged trades
             (microstructure.py), shifted up to the 75th percentile of the fit.
impact       IMPACT * sigma_daily * sqrt(|q| / ADV). The square-root law with Y = 1 and the
             usual 2/3 for average (rather than final) price paid.
"""

from __future__ import annotations

import numpy as np

FEE = 5.0e-4
SPREAD_AT_100M = 1.42e-4  # median fit 0.68 bps x 2.09 (75th percentile of residuals)
SPREAD_ELASTICITY = -0.62
IMPACT = 2.0 / 3.0
ADV_FLOOR = 1e6


def half_spread(adv: np.ndarray) -> np.ndarray:
    adv = np.maximum(np.nan_to_num(adv, nan=ADV_FLOOR), ADV_FLOOR)
    return SPREAD_AT_100M * (adv / 1e8) ** SPREAD_ELASTICITY


def cost_rate(trade_usd: np.ndarray, adv: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    """Cost per dollar traded, elementwise."""
    adv = np.maximum(np.nan_to_num(adv, nan=ADV_FLOOR), ADV_FLOOR)
    sigma = np.nan_to_num(sigma, nan=0.08)
    return FEE + half_spread(adv) + IMPACT * sigma * np.sqrt(np.abs(trade_usd) / adv)
