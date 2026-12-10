"""
generate_book.py  -  the frozen strategy's target book. PAPER SIGNAL ONLY.

    python generate_book.py                      # book as of the latest close (monitoring)
    python generate_book.py --save               # also file it as a paper book, if the
                                                 # latest close is a scheduled rebalance
    python generate_book.py --aum 2500000        # size notionals for another book size
    python generate_book.py --asof 2026-12-07    # book as of an earlier close

Run `make perp` first so the panels include the latest close. Writes
research/target_book_<date>.csv (and, with --save on a rebalance day,
research/paper_books/book_<date>.csv) with columns:

    asset, perp, side, weight (signed NAV fraction), notional_usd, beta_90d, adv_usd,
    est_cost_bps (fee + spread + impact to trade from flat at this size)

These are target exposures. Nothing here places an order or needs keys: order
generation, venue/margin choice and capital sizing are outside the project's hard stop.
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from xmom import config, neutral, paper, realism, strategy
from xmom import universe as universe_mod


def schedule(index: pd.DatetimeIndex, frozen: dict) -> pd.DatetimeIndex:
    """The frozen cadence: every `stride` Mondays from the research anchor."""
    anchor = pd.Timestamp(frozen["schedule_anchor"])
    return strategy.rebalance_schedule(index, anchor, frozen["config"]["stride"])


def next_rebalance(after: pd.Timestamp, frozen: dict) -> pd.Timestamp:
    anchor = pd.Timestamp(frozen["schedule_anchor"])
    step = pd.Timedelta(weeks=frozen["config"]["stride"])
    n = int(np.ceil((after - anchor) / step))
    d = anchor + n * step
    return d if d > after else d + step


def tradable_universe(close: pd.DataFrame, adv: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    if cfg.get("entry_adv"):
        return universe_mod.hysteresis_universe(adv, close.notna(), cfg["entry_adv"],
                                                cfg["entry_adv"] / 2)
    return pd.read_parquet(config.DATA_PROCESSED / "perp_universe.parquet")


def main(aum: float = 10_000_000.0, save: bool = False, asof: str | None = None) -> pd.DataFrame:
    frozen = strategy.frozen_strategy()
    if not frozen.get("usable_for_paper"):
        print("WARNING: the frozen strategy did not pass its decision rule; book is for study only.")
    cfg = frozen["config"]
    P = config.DATA_PROCESSED
    close = pd.read_parquet(P / "perp_close.parquet")
    adv = pd.read_parquet(P / "perp_adv.parquet")
    vol = pd.read_parquet(P / "perp_vol.parquet")
    if asof:
        cut = pd.Timestamp(asof)
        close, adv, vol = close.loc[:cut], adv.loc[:cut], vol.loc[:cut]
    uni = tradable_universe(close, adv, cfg)
    risk = neutral.precompute_risk(close)
    d = close.index[-1]

    rows = [strategy.sleeve_targets(close, uni, risk, s, pd.DatetimeIndex([d])) for s in cfg["sleeves"]]
    w = (sum(rows) / len(rows)).iloc[0]
    w = w[w.abs() > 1e-6].sort_values()

    a = adv.loc[d, w.index]
    sig = vol.loc[d, w.index].fillna(0.05)
    cost = realism.FEE + realism.half_spread(a.to_numpy()) + realism.IMPACT_COEF * sig.to_numpy() * \
        np.sqrt((w.abs() * aum).to_numpy() / np.maximum(a.to_numpy(), 1e6))
    book = pd.DataFrame({
        "asset": w.index,
        "perp": [f"{c.split('__')[0]}USDT" for c in w.index],
        "side": np.where(w > 0, "LONG", "SHORT"),
        "weight": w.round(6).to_numpy(),
        "notional_usd": (w * aum).round(0).to_numpy(),
        "beta_90d": risk["betas"].loc[d, w.index].round(3).to_numpy(),
        "adv_usd": a.round(0).to_numpy(),
        "est_cost_bps": (cost * 1e4).round(2),
    })

    sched = schedule(close.index, frozen)
    is_reb = d in sched
    last_reb = sched[sched <= d][-1] if (sched <= d).any() else None
    header = (f"# PAPER SIGNAL, NOT AN ORDER. Frozen strategy {frozen['label']}, as of close "
              f"{d.date()}, notional basis ${aum:,.0f}. "
              f"{'Scheduled rebalance.' if is_reb else 'Not a scheduled rebalance: monitoring only.'}\n")
    out = config.REPO_ROOT / "research" / f"target_book_{d.date()}.csv"
    with open(out, "w") as fh:
        fh.write(header)
        book.to_csv(fh, index=False)
    if save:
        if is_reb:
            paper.BOOKS.mkdir(parents=True, exist_ok=True)
            pb = paper.BOOKS / f"book_{d.date()}.csv"
            with open(pb, "w") as fh:
                fh.write(header)
                book.to_csv(fh, index=False)
            print(f"paper book filed: {pb}")
        else:
            print("--save ignored: the latest close is not a scheduled rebalance.")

    beta = float((w * risk["betas"].loc[d, w.index].fillna(0)).sum())
    print(f"Frozen strategy {frozen['label']}  as of close {d.date()}  "
          f"({'scheduled rebalance' if is_reb else 'monitoring only'})")
    print(f"last scheduled rebalance {last_reb.date() if last_reb is not None else '-'}; "
          f"next {next_rebalance(d, frozen).date()}")
    print(f"longs {int((w > 0).sum())}  shorts {int((w < 0).sum())}  gross {w.abs().sum():.2f}x  "
          f"net {w.sum():+.3f}  ex-ante beta {beta:+.4f}  universe {int(uni.loc[d].sum())} coins")
    print(f"largest long : {book.iloc[-1]['perp']} {book.iloc[-1]['weight']:+.2%}   "
          f"largest short: {book.iloc[0]['perp']} {book.iloc[0]['weight']:+.2%}")
    print(f"est. cost to build from flat at ${aum/1e6:,.0f}M: {float((w.abs() * cost).sum()) * 1e4:.1f} bps of NAV")
    print(f"written: {out}")
    return book


if __name__ == "__main__":
    args = sys.argv
    main(aum=float(args[args.index("--aum") + 1]) if "--aum" in args else 10_000_000.0,
         save="--save" in args,
         asof=args[args.index("--asof") + 1] if "--asof" in args else None)
