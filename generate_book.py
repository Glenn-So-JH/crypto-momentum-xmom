"""
generate_book.py  -  today's target book for the frozen strategy. PAPER SIGNAL ONLY.

    python generate_book.py                 # $10M notional basis, latest close
    python generate_book.py --aum 2500000   # size the notionals for another book

Builds the frozen config's target weights as of the latest close in the perp panel
(run `make perp` first to refresh), and writes research/target_book_<date>.csv:

    perp, side, weight (signed fraction of NAV), notional_usd, beta_90d, adv_usd,
    est_cost_bps (fee + spread + impact for trading from flat at this size)

This is a list of target exposures. It is not an order, places nothing, and needs no
keys: order generation, venue/margin choice and capital sizing are outside the
project's hard stop. If the latest close is not a rebalance day under the frozen
cadence, the book is still produced (for monitoring) and the file says so.
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from xmom import config, engine, neutral, realism, strategy


def main(aum: float = 10_000_000.0) -> pd.DataFrame:
    frozen = strategy.frozen_strategy()
    cfg = frozen["config"]
    P = config.DATA_PROCESSED
    close = pd.read_parquet(P / "perp_close.parquet")
    universe = pd.read_parquet(P / "perp_universe.parquet")
    adv = pd.read_parquet(P / "perp_adv.parquet")
    vol = pd.read_parquet(P / "perp_vol.parquet")
    risk = neutral.precompute_risk(close)

    asof = close.index[-1]
    rows = [strategy.sleeve_targets(close, universe, risk, s, pd.DatetimeIndex([asof]))
            for s in cfg["sleeves"]]
    w = (sum(rows) / len(rows)).iloc[0]
    w = w[w.abs() > 1e-6].sort_values()

    b = risk["betas"].loc[asof, w.index]
    a = adv.loc[asof, w.index]
    sig = vol.loc[asof, w.index].fillna(0.05)
    trade = w.abs() * aum
    cost = realism.FEE + realism.half_spread(a.to_numpy()) + \
        realism.IMPACT_COEF * sig.to_numpy() * np.sqrt(trade.to_numpy() / np.maximum(a.to_numpy(), 1e6))

    book = pd.DataFrame({
        "perp": [f"{c.split('__')[0]}USDT" for c in w.index],
        "side": np.where(w > 0, "LONG", "SHORT"),
        "weight": w.round(6).to_numpy(),
        "notional_usd": (w * aum).round(0).to_numpy(),
        "beta_90d": b.round(3).to_numpy(),
        "adv_usd": a.round(0).to_numpy(),
        "est_cost_bps": (cost * 1e4).round(2),
    })

    mondays = engine.rebalance_days(close.index)
    sched = strategy.rebalance_schedule(close.index, mondays[0], cfg["stride"])
    is_reb = asof in sched
    out = config.REPO_ROOT / "research" / f"target_book_{asof.date()}.csv"
    with open(out, "w") as fh:
        fh.write(f"# PAPER SIGNAL, NOT AN ORDER. Frozen strategy {frozen['label']}, as of close "
                 f"{asof.date()}, notional basis ${aum:,.0f}. "
                 f"{'Rebalance day.' if is_reb else 'NOT a rebalance day under the frozen cadence: monitoring only.'}\n")
        book.to_csv(fh, index=False)

    net_beta = float((w * risk["betas"].loc[asof, w.index].fillna(0)).sum())
    print(f"Frozen strategy {frozen['label']}  as of {asof.date()}  "
          f"({'rebalance day' if is_reb else 'not a rebalance day'})")
    print(f"longs {int((w > 0).sum())}  shorts {int((w < 0).sum())}  gross {w.abs().sum():.2f}x  "
          f"net {w.sum():+.3f}  ex-ante beta {net_beta:+.4f}")
    print(f"largest long : {book.iloc[-1]['perp']} {book.iloc[-1]['weight']:+.2%}")
    print(f"largest short: {book.iloc[0]['perp']} {book.iloc[0]['weight']:+.2%}")
    print(f"est. cost to build from flat: {float((w.abs() * cost).sum()) * 1e4:.1f} bps of NAV")
    print(f"written: {out}")
    return book


if __name__ == "__main__":
    aum = float(sys.argv[sys.argv.index("--aum") + 1]) if "--aum" in sys.argv else 10_000_000.0
    main(aum)
