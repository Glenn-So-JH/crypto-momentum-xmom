"""
perp_build.py  -  build the tradable perp panels from data/raw/perp (Handoff #9).

Outputs (data/processed/, gitignored):
  perp_close.parquet     daily perp closes, halt/corporate-action seams split
  perp_adv.parquet       trailing 30d MEDIAN daily dollar volume (quote volume)
  perp_vol.parquet       trailing 30d daily return vol
  perp_funding.parquet   daily summed funding (fraction of notional)
  perp_flow.parquet      taker-buy share of dollar volume, minus one half
  perp_universe.parquet  point-in-time tradable mask: perp listed that day AND
                         trailing-30d median dollar volume >= PERP_MIN_ADV

Seam handling: any |daily log return| > 2.3 (+900% / -90%) is printed for review, and
dates in PERP_SPLITS sever a symbol into separate assets, as in the discovery panel.

Run:  python perp_build.py
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from xmom import config, quality

RAW = config.DATA_RAW / "perp"
PERP_MIN_ADV = 10_000_000
# Filled from the scan below after case-by-case review (relist / redenomination seams).
PERP_SPLITS: dict[str, list[str]] = {}


def noncrypto() -> set[str]:
    path = config.DATA_PROCESSED / "perp_noncrypto.json"
    if not path.exists():
        raise FileNotFoundError("perp_noncrypto.json missing: run perp_fetch.py first")
    return {b for names in json.loads(path.read_text()).values() for b in names}


def main():
    exclude = noncrypto()
    closes, qv, fund, taker = {}, {}, {}, {}
    skipped = 0
    for p in sorted(RAW.glob("*.parquet")):
        if p.stem in exclude:
            skipped += 1
            continue
        f = pd.read_parquet(p)
        parts = quality.split_on_halts(f, p.stem, gap_days=30, split_dates=PERP_SPLITS.get(p.stem))
        for name, seg in parts.items():
            closes[name] = seg["close"]
            qv[name] = seg["quote_volume"]
            fund[name] = seg["funding"]
            taker[name] = seg["taker_quote"]
    close = pd.DataFrame(closes).sort_index()
    close.index.name = "date"
    qvol = pd.DataFrame(qv).reindex(close.index)
    funding = pd.DataFrame(fund).reindex(close.index)

    lr = np.log(close / close.shift(1))
    events = [(c, d, float(np.exp(v) - 1)) for c in lr.columns
              for d, v in lr[c][lr[c].abs() > 2.3].items()]
    print(f"seam scan: {len(events)} |log return| > 2.3 events")
    for c, d, r in events:
        print(f"  {c:<14} {d.date()}  {r:+.1%}")

    adv = qvol.rolling(30, min_periods=20).median()
    vol = close.pct_change(fill_method=None).rolling(30, min_periods=20).std(ddof=1)
    universe = (adv >= PERP_MIN_ADV) & close.notna()

    out = config.DATA_PROCESSED
    close.to_parquet(out / "perp_close.parquet")
    adv.to_parquet(out / "perp_adv.parquet")
    vol.to_parquet(out / "perp_vol.parquet")
    funding.to_parquet(out / "perp_funding.parquet")
    flow = pd.DataFrame(taker).reindex(close.index) / qvol.where(qvol > 0) - 0.5
    flow.to_parquet(out / "perp_flow.parquet")
    universe.to_parquet(out / "perp_universe.parquet")

    counts = universe.sum(axis=1)
    by_year = counts.groupby(counts.index.year).median().astype(int).to_dict()
    cover = funding.notna().sum().sum() / close.notna().sum().sum()
    print(f"excluded {skipped} non-crypto perps (equities, commodities, FX, indices)")
    print(f"assets {close.shape[1]}, panel {close.index[0].date()} -> {close.index[-1].date()} "
          f"({len(close)} days)")
    print(f"universe breadth (median/day by year): {by_year}")
    print(f"funding coverage of priced asset-days: {cover:.1%}")


if __name__ == "__main__":
    main()
