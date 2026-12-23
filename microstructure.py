"""
microstructure.py  -  measure trading costs from tick data instead of assuming them.

Sample: 6 dates spread over 2023-2026, each with coins drawn at random (fixed seed) from
four liquidity buckets of that day's tradable universe, plus BTC and ETH. For every
coin-day the full Binance USDT-M aggTrades tape (price, size, aggressor flag) gives:

  half_spread   median |p_buy - p_sell| / 2 over consecutive opposite-side trades <= 1s
                apart: what a taker pays to cross. Validated against true quotes
                (bookTicker archive, 2023-24) by `--validate`.
  markout_h     what the MAKER on the other side of each trade earned, marked to mid h
                seconds later, volume weighted: sign * (p_trade - mid[t+h]) / mid.
                markout_0 is the spread captured; its decay is adverse selection.
  impact_Y      slope of 5-minute returns on sign(Q) * sigma_day * sqrt(|Q| / V_day), the
                square-root law's coefficient. This is AGGREGATE flow impact: one trader's
                parent order moves price less than correlated market-wide flow does, so it
                is an upper-end sanity check on IMPACT_COEF, not an estimate of it.

    python microstructure.py             # ~130 coin-days, writes research/microstructure.csv
    python microstructure.py --validate  # proxy vs true quoted spread
"""

from __future__ import annotations

import io
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import requests

from xmom import config
from xmom import universe as universe_mod

CDN = "https://data.binance.vision/data/futures/um/daily"
DATES = ["2023-02-15", "2023-08-16", "2024-02-14", "2024-08-14", "2025-05-14", "2026-02-11"]
BUCKETS = [(12.5e6, 50e6), (50e6, 150e6), (150e6, 600e6), (600e6, 1e13)]
PER_BUCKET = 5
HORIZONS = (0, 1, 10, 60, 300)
OUT = config.REPO_ROOT / "research" / "microstructure.csv"


def _zip_csv(url: str, **kw) -> pd.DataFrame | None:
    for _ in range(3):
        try:
            r = requests.get(url, timeout=120)
            break
        except requests.RequestException:
            continue
    else:
        return None
    if r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z, z.open(z.namelist()[0]) as fh:
        return pd.read_csv(fh, **kw)


def tape(symbol: str, date: str) -> pd.DataFrame | None:
    cols = ["id", "price", "qty", "first", "last", "time", "buyer_maker"]
    d = _zip_csv(f"{CDN}/aggTrades/{symbol}/{symbol}-aggTrades-{date}.zip", header=None,
                 names=cols, usecols=["price", "qty", "time", "buyer_maker"], dtype=str)
    if d is None:
        return None
    if not d["price"].iloc[0].replace(".", "", 1).isdigit():     # newer files carry a header
        d = d.iloc[1:]
    out = pd.DataFrame({"t": d["time"].astype("int64"), "p": d["price"].astype(float),
                        "q": d["qty"].astype(float)})
    out["s"] = np.where(d["buyer_maker"].str.lower() == "true", -1, 1)   # +1 = taker bought
    return out.sort_values("t", kind="stable").reset_index(drop=True)


def mid_proxy(x: pd.DataFrame) -> np.ndarray:
    """Midpoint of the last taker-buy price (ask side) and last taker-sell price (bid)."""
    ask = x["p"].where(x["s"] == 1).ffill()
    bid = x["p"].where(x["s"] == -1).ffill()
    return ((ask + bid) / 2).to_numpy()


def measure(job: tuple[str, str, float]) -> dict | None:
    asset, date, adv = job
    x = tape(f"{asset}USDT", date)
    if x is None or len(x) < 2000:
        return None
    t, p, q, s = (x[c].to_numpy() for c in "tpqs")
    mid = mid_proxy(x)
    flip = (s[1:] != s[:-1]) & (t[1:] - t[:-1] <= 1000)
    hs = np.median(np.abs(p[1:] - p[:-1])[flip] / 2 / p[1:][flip])
    ok = np.isfinite(mid)
    row = {"asset": asset, "date": date, "adv": adv, "trades": len(x), "half_spread_bps": hs * 1e4}
    usd = p * q
    for h in HORIZONS:
        j = np.searchsorted(t, t + h * 1000, side="right") - 1
        use = ok & (t + h * 1000 <= t[-1]) & np.isfinite(mid[j])
        m = s[use] * (p[use] - mid[j][use]) / mid[use]
        row[f"markout_{h}s_bps"] = float(np.average(m, weights=usd[use]) * 1e4)
    b = (t - t[0]) // 300_000
    g = pd.DataFrame({"b": b, "p": p, "f": s * usd}).groupby("b").agg(p=("p", "last"), f=("f", "sum"))
    r = np.log(g["p"]).diff().to_numpy()[1:]
    f = g["f"].to_numpy()[1:]
    sigma = np.nanstd(r) * np.sqrt(288)
    X = np.sign(f) * sigma * np.sqrt(np.abs(f) / usd.sum())
    row["impact_Y"] = float((X @ r) / (X @ X))
    row["impact_R2"] = float(1 - ((r - row["impact_Y"] * X) ** 2).sum() / (r ** 2).sum())
    return row


def jobs() -> list[tuple[str, str, float]]:
    adv = pd.read_parquet(config.DATA_PROCESSED / "perp_adv.parquet")
    close = pd.read_parquet(config.DATA_PROCESSED / "perp_close.parquet")
    uni = universe_mod.hysteresis_universe(adv, close.notna(), 25e6, 12.5e6)
    rng, out = np.random.default_rng(7), []
    for d in DATES:
        a = adv.loc[d][uni.loc[d]]
        out += [(c, d, float(a[c])) for c in ("BTC", "ETH")]
        for lo, hi in BUCKETS:
            pool = sorted(c for c in a[(a >= lo) & (a < hi)].index
                          if c not in ("BTC", "ETH") and "__" not in c)
            out += [(c, d, float(a[c])) for c in rng.permutation(pool)[:PER_BUCKET]]
    return out


def validate() -> None:
    """Proxy half-spread vs time-weighted true quoted half-spread from bookTicker."""
    for sym, d in (("ARBUSDT", "2024-02-14"), ("GALAUSDT", "2023-08-16"), ("LTCUSDT", "2023-08-16")):
        b = _zip_csv(f"{CDN}/bookTicker/{sym}/{sym}-bookTicker-{d}.zip",
                     usecols=["best_bid_price", "best_ask_price", "transaction_time"])
        if b is None:
            print(sym, d, "no quote file")
            continue
        dt = b["transaction_time"].diff().shift(-1).fillna(0).clip(lower=0)
        rel = (b["best_ask_price"] - b["best_bid_price"]) / (b["best_ask_price"] + b["best_bid_price"])
        print(f"{sym} {d}: true quoted half-spread {np.average(rel, weights=dt) * 1e4:.2f} bps, "
              f"tape proxy {measure((sym[:-4], d, 0.0))['half_spread_bps']:.2f} bps")


def main() -> None:
    js = jobs()
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = [r for r in ex.map(measure, js) if r]
    df = pd.DataFrame(rows).sort_values(["date", "adv"], ascending=[True, False])
    df.round(4).to_csv(OUT, index=False)
    df["bucket"] = pd.cut(df["adv"], [0, 50e6, 150e6, 600e6, 1e13],
                          labels=["<$50M", "$50-150M", "$150-600M", ">$600M"])
    print(f"{len(df)} coin-days of {len(js)} requested, {df['trades'].sum():,} trades")
    print(df.groupby("bucket", observed=True)[["half_spread_bps"] + [f"markout_{h}s_bps" for h in HORIZONS]
                                              + ["impact_Y", "impact_R2"]].median().round(2).to_string())


if __name__ == "__main__":
    validate() if "--validate" in sys.argv else main()
