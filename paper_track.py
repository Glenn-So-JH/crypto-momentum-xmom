"""
paper_track.py  -  replay the saved paper books and check the kill rule.

    python paper_track.py            # after `make perp`; reads research/paper_books/

Simulates the filed books with the backtest's own net simulator (costs, funding, drift,
bands, hysteresis universe) from the first paper book to the latest close, appends a
row to research/paper_log.csv, and prints the kill / graduation status.
"""

from __future__ import annotations

import pandas as pd

from xmom import config, metrics, neutral, paper, realism, strategy
from generate_book import next_rebalance, tradable_universe


def main():
    frozen = strategy.frozen_strategy()
    targets = paper.load_books()
    P = config.DATA_PROCESSED
    close = pd.read_parquet(P / "perp_close.parquet")
    if targets.empty:
        print(f"No paper books yet. Next scheduled rebalance: "
              f"{next_rebalance(close.index[-1], frozen).date()} "
              f"(run `make perp && make book SAVE=1` after that day's 00:00 UTC close).")
        return
    cfg = frozen["config"]
    adv = pd.read_parquet(P / "perp_adv.parquet")
    vol = pd.read_parquet(P / "perp_vol.parquet")
    funding = pd.read_parquet(P / "perp_funding.parquet")
    uni = tradable_universe(close, adv, cfg)
    risk = neutral.precompute_risk(close)
    targets = targets.reindex(columns=close.columns, fill_value=0.0)
    res = realism.simulate(close, targets, uni, adv, vol, risk["betas"], funding,
                           band=cfg["band"], aum=frozen.get("aum_basis", 1e7))
    net = res.net.iloc[1:]
    mkt = close[config.MN_MARKET_ASSET].pct_change(fill_method=None)
    k = paper.kill_check(net, mkt)

    total = float((1 + net).prod() - 1)
    row = {"date": str(close.index[-1].date()), "books": len(targets), "days": len(net),
           "total_return": round(total, 5), "sharpe": round(metrics.sharpe(net), 3) if len(net) > 20 else None,
           "drawdown": round(k["drawdown"][0], 5), "killed": k["killed"], "graduated": k["graduated"]}
    log = config.REPO_ROOT / "research" / "paper_log.csv"
    pd.DataFrame([row]).to_csv(log, mode="a", header=not log.exists(), index=False)

    print(f"paper since {targets.index[0].date()}: {len(targets)} books, {len(net)} days, "
          f"total {total:+.2%}, drawdown {k['drawdown'][0]:+.2%}")
    for name in ("drawdown", "sharpe_26w", "beta_13w"):
        v, hit = k[name]
        print(f"  {'KILL' if hit else 'ok  '} {name}: {v if v == v else 'n/a (not enough data)'}")
    print("STATUS:", "KILLED -> stop paper trading, back to research" if k["killed"]
          else "GRADUATED -> eligible for an owner capital decision" if k["graduated"]
          else "running")


if __name__ == "__main__":
    main()
