"""
forward.py  -  forward record of strategy v2. Paper only: no keys, no orders.

    python perp_fetch.py && python perp_build.py    # refresh public data first
    python forward.py                               # save today's target book, then score
                                                    # every book saved so far

Each run writes forward/target_<date>.csv, the desired book computed from that day's close.
Files are never overwritten, and committing them gives each a timestamp that cannot be
back-dated, so the record builds up as genuine out-of-sample evidence. Scoring uses only
the saved books, through the same simulator as the backtest (partial adjustment, one-day
delay, measured costs, actual funding).
"""

from __future__ import annotations

import json

import pandas as pd

from run_strategy import AUM, ENTRY, OUT, load, stats
from xmom import book, config, simulate
from xmom import universe as universe_mod

BOOKS = config.REPO_ROOT / "forward"


def target_today(P: dict[str, pd.DataFrame]) -> pd.Series:
    kept = json.loads((OUT / "results.json").read_text())["kept"]
    uni = universe_mod.hysteresis_universe(P["adv"], P["close"].notna(), ENTRY, ENTRY / 2)
    recent = {k: v.tail(book.RISK_WINDOW + 130) for k, v in P.items()}     # longest lookback is 110d
    w = book.desired_book(recent, uni.tail(book.RISK_WINDOW + 130), sleeves=kept, aum=AUM).iloc[-1]
    return w[w != 0].sort_values()


def score(P: dict[str, pd.DataFrame], books: dict[pd.Timestamp, pd.Series]) -> simulate.Result:
    D = pd.DataFrame(books).T.sort_index().fillna(0.0).reindex(columns=P["close"].columns, fill_value=0.0)
    D = D.reindex(P["close"].index[P["close"].index >= D.index[0]]).ffill()
    return simulate.simulate({k: v.loc[D.index[0]:] for k, v in P.items()}, D, D.index[0], aum=AUM)


def main() -> None:
    P = load()
    day = P["close"].index[-1]
    BOOKS.mkdir(exist_ok=True)
    path = BOOKS / f"target_{day.date()}.csv"
    if path.exists():
        print(f"{path.name} already saved; not overwriting")
    else:
        w = target_today(P)
        w.rename("weight").round(6).to_csv(path, index_label="coin")
        print(f"saved {path.name}: {(w > 0).sum()} longs, {(w < 0).sum()} shorts, "
              f"gross {w.abs().sum():.2f}x, net {w.sum():+.3f}")
    books = {pd.Timestamp(f.stem.split("_")[1]): pd.read_csv(f, index_col="coin")["weight"]
             for f in sorted(BOOKS.glob("target_*.csv"))}
    if (day - min(books)).days < 1:
        print("no days to score yet")
        return
    r = score(P, books)
    s = stats(r, str(r.net.index[0].date()))
    print(f"forward since {min(books).date()}: {s['days']} days, {s['total']:+.2%} net, "
          f"max drawdown {s['max_dd']:.2%}")


if __name__ == "__main__":
    main()
