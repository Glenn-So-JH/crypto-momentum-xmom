"""
book.py  -  from signals to a desired market-neutral book (strategy v2).

Four sleeves, each from a different economic family, signs fixed in advance from the
literature (research/PREREGISTRATION_V2.md):

    trend    + position in the trailing price channel, averaged over 28/55/110 days
    carry    - trailing 14-day mean funding (own what shorts pay you to hold)
    flow     + trailing 14-day taker buy share (persistent aggressive buying)
    lowvol   - 60-day volatility (lottery-like coins are overpriced)

Each day, for the point-in-time tradable universe:
  1. z-score each sleeve cross-sectionally (winsorised at 3), average the sleeves, re-score;
  2. raw weight = z / 60-day vol;
  3. project out dollar and BTC-beta exposure, moving the weights as little as possible in
     variance terms: w = w0 - D^-1 X (X' D^-1 X)^-1 X' w0, X = [1, beta], D = var;
  4. clip each name to 5% of NAV and to 1% of its daily dollar volume at this book size;
  5. scale to the volatility target, forecasting risk by replaying the last 90 days of
     returns through today's weights (30-day half-life). That uses the realised
     co-movement of the names actually held, so a common alt factor cannot hide.
Steps 3-5 repeat, with names at a cap held there while the rest restore neutrality.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import alphas, config, neutral

SLEEVES = ("trend", "carry", "flow", "lowvol")
VOL_TARGET = 0.15
NAME_CAP = 0.05
ADV_CAP = 0.01
GROSS_CAP = 3.0
RISK_WINDOW, RISK_HALFLIFE = 90, 30
MIN_NAMES = 10


def vol60(close: pd.DataFrame) -> pd.DataFrame:
    return close.pct_change(fill_method=None).rolling(60, min_periods=40).std(ddof=1)


def signals(P: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    c = P["close"]
    return {
        "trend": sum(alphas.donchian(c, n) for n in (28, 55, 110)) / 3,
        "carry": -P["funding"].rolling(14, min_periods=7).mean(),
        "flow": P["flow"].rolling(14, min_periods=7).mean(),
        "lowvol": -vol60(c),
    }


def _z(a: np.ndarray, ok: np.ndarray) -> np.ndarray:
    out = np.zeros_like(a)
    use = ok & np.isfinite(a)
    if use.sum() >= MIN_NAMES and np.std(a[use]) > 0:
        out[use] = np.clip((a[use] - a[use].mean()) / a[use].std(ddof=1), -3, 3)
    return out


def _project(w: np.ndarray, X: np.ndarray, var: np.ndarray, free: np.ndarray) -> np.ndarray:
    """Remove the exposures X'w by adjusting only the `free` names (those not at a cap)."""
    if free.sum() <= X.shape[1] + 2:
        free = np.ones(len(w), dtype=bool)
    XD = np.where(free[:, None], X / var[:, None], 0.0)
    return w - XD @ np.linalg.solve(X.T @ XD, X.T @ w)


def desired_book(P: dict[str, pd.DataFrame], universe: pd.DataFrame, sleeves=SLEEVES,
                 aum: float = 1e7, vol_target: float = VOL_TARGET,
                 sig: dict | None = None, betas: pd.DataFrame | None = None) -> pd.DataFrame:
    """Daily desired weights (dates x assets). Row t uses data through the close of t."""
    close = P["close"]
    sig = signals(P) if sig is None else sig
    rets = close.pct_change(fill_method=None)
    betas = neutral.rolling_beta(rets, rets[config.MN_MARKET_ASSET]) if betas is None else betas
    R = rets.fillna(0.0).to_numpy()
    S = [sig[k].to_numpy() for k in sleeves]
    beta, sig60 = betas.to_numpy(), vol60(close).to_numpy()
    adv, U = P["adv"].to_numpy(), universe.to_numpy()
    decay = 0.5 ** (np.arange(RISK_WINDOW)[::-1] / RISK_HALFLIFE)
    decay /= decay.sum()

    W = np.zeros(close.shape)
    for t in range(RISK_WINDOW, len(close)):
        ok = U[t] & np.isfinite(beta[t]) & (sig60[t] > 0)
        if ok.sum() < MIN_NAMES:
            continue
        z = _z(sum(_z(s[t], ok) for s in S), ok)[ok]
        if not np.any(z):
            continue
        sd = sig60[t, ok]
        X = np.column_stack([np.ones(ok.sum()), beta[t, ok]])
        cap = np.minimum(NAME_CAP, ADV_CAP * np.nan_to_num(adv[t, ok]) / aum)
        hist = R[t - RISK_WINDOW + 1:t + 1][:, ok]
        w = _project(z / sd, X, sd ** 2, np.ones(ok.sum(), dtype=bool))
        for _ in range(8):
            vol = np.sqrt(decay @ (hist @ w) ** 2 * config.ANNUALIZATION)
            w = np.clip(w * min(vol_target / vol, GROSS_CAP / np.abs(w).sum()), -cap, cap)
            for _ in range(3):
                w = np.clip(_project(w, X, sd ** 2, np.abs(w) < cap * 0.999), -cap, cap)
        W[t, ok] = w
    return pd.DataFrame(W, index=close.index, columns=close.columns)
