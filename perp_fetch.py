"""
perp_fetch.py  -  Handoff #9 realism data: Binance USDT-M perpetual futures.

The firm-sim book shorts via perps, so the tradable book must be priced on perps,
restricted to coins that HAD a listed perp on each date, and charged the funding the
perp actually paid. All public data, no keys:

  - daily perp klines: data.binance.vision futures/um monthly files (2020-01 onward,
    delisted contracts retained), plus daily files for the current month,
  - funding: futures/um monthly fundingRate files (8-hourly prints), plus the public
    fapi endpoint for the current month (still-listed contracts only).

Writes data/raw/perp/{BASE}.parquet with columns
  open, high, low, close, volume, quote_volume, trades, taker_quote, funding
                                                          (funding = sum of the day's
  prints, a fraction of notional; longs PAY positive funding, shorts receive it)
and data/processed/perp_manifest.json.

Run:  python perp_fetch.py
"""

from __future__ import annotations

import io
import json
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from xml.etree import ElementTree

import pandas as pd
import requests

from xmom import config

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
CDN = "https://data.binance.vision"
NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
OUT = config.DATA_RAW / "perp"
KCOLS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
         "quote_volume", "trades", "taker_base", "taker_quote", "ignore"]
_local = threading.local()


def _s() -> requests.Session:
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
    return _local.s


def _list(prefix: str, delimiter: str = "/", marker: str = "") -> list[str]:
    out = []
    while True:
        for attempt in range(4):
            try:
                r = _s().get(S3, params={"delimiter": delimiter, "prefix": prefix,
                                         "marker": marker}, timeout=30)
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                _local.s = requests.Session()
        r.raise_for_status()
        root = ElementTree.fromstring(r.content)
        out += [p.text for p in root.findall(f"{NS}CommonPrefixes/{NS}Prefix")]
        out += [k.text for k in root.findall(f"{NS}Contents/{NS}Key")]
        if root.findtext(f"{NS}IsTruncated") != "true":
            return out
        marker = root.findtext(f"{NS}NextMarker") or out[-1]


def _csv(key: str, names=None) -> pd.DataFrame | None:
    for attempt in range(4):                       # the CDN drops idle connections
        try:
            r = _s().get(f"{CDN}/{key}", timeout=60)
            break
        except requests.RequestException:
            if attempt == 3:
                raise
            _local.s = requests.Session()
    if r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf, zf.open(zf.namelist()[0]) as fh:
        raw = fh.read().decode()
    first = raw.split("\n", 1)[0]
    has_header = not first.split(",")[0].strip().lstrip("-").isdigit()
    return pd.read_csv(io.StringIO(raw), header=0 if has_header else None,
                       names=None if has_header else names)


def enumerate_bases() -> dict[str, str]:
    syms = [p.split("/")[-2] for p in _list("data/futures/um/monthly/klines/")]
    usdt = {s[:-4]: s for s in syms if s.endswith("USDT") and "_" not in s}
    non_signal = config.STABLECOINS | config.FIAT | config.COMMODITY_TOKENS
    return {b: s for b, s in usdt.items() if b.upper() not in non_signal}


def fetch_one(base: str, symbol: str) -> dict:
    keys = [k for k in _list(f"data/futures/um/monthly/klines/{symbol}/1d/", "") if k.endswith(".zip")]
    month = pd.Timestamp.now(tz="UTC").strftime("%Y-%m")
    keys += [k for k in _list(f"data/futures/um/daily/klines/{symbol}/1d/", "",
                              marker=f"data/futures/um/daily/klines/{symbol}/1d/{symbol}-1d-{month}")
             if k.endswith(".zip") and f"-{month}-" in k]
    frames = [f for f in (_csv(k, KCOLS) for k in sorted(keys)) if f is not None and len(f)]
    if not frames:
        return {"base": base, "rows": 0}
    k = pd.concat(frames, ignore_index=True)
    k = k.rename(columns={"count": "trades_h", "taker_buy_quote_volume": "taker_quote_h"})
    for col in ("trades", "taker_quote"):          # files with a header name these differently
        if f"{col}_h" in k:
            k[col] = k[col].fillna(k[f"{col}_h"]) if col in k else k[f"{col}_h"]
    k = k[pd.to_numeric(k["open_time"], errors="coerce").notna()]
    ts = pd.to_numeric(k["open_time"]).astype("int64")
    ts = ts.where(ts < 10**14, ts // 1000)
    k.index = pd.to_datetime(ts, unit="ms").dt.normalize()
    px = k[["open", "high", "low", "close", "volume", "quote_volume",
            "trades", "taker_quote"]].astype("float64")
    px = px[~px.index.duplicated(keep="last")].sort_index()

    fkeys = [x for x in _list(f"data/futures/um/monthly/fundingRate/{symbol}/", "") if x.endswith(".zip")]
    fr = [f for f in (_csv(x, ["calc_time", "funding_interval_hours", "last_funding_rate"])
                      for x in sorted(fkeys)) if f is not None and len(f)]
    if fr:
        f = pd.concat(fr, ignore_index=True)
        f.columns = [c.strip() for c in f.columns]
        t = pd.to_numeric(f["calc_time"], errors="coerce")
        f = f[t.notna()]
        day = pd.to_datetime(t[t.notna()].astype("int64"), unit="ms").dt.normalize()
        daily = pd.to_numeric(f["last_funding_rate"], errors="coerce").groupby(day.values).sum()
        px["funding"] = daily.reindex(px.index)
    else:
        px["funding"] = float("nan")

    OUT.mkdir(parents=True, exist_ok=True)
    px.to_parquet(OUT / f"{base}.parquet")
    return {"base": base, "symbol": symbol, "rows": len(px),
            "first": str(px.index.min().date()), "last": str(px.index.max().date()),
            "funding_days": int(px["funding"].notna().sum())}


def top_up_funding(results: list[dict]) -> int:
    """Current-month funding for still-listed perps via the public fapi endpoint."""
    import ccxt
    ex = ccxt.binanceusdm({"enableRateLimit": True})
    ex.load_markets()
    month_start = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize().replace(day=1)
    n = 0
    for r in results:
        if not r.get("rows"):
            continue
        sym = f"{r['base']}/USDT:USDT"
        if sym not in ex.markets or not ex.markets[sym].get("active"):
            continue
        try:
            hist = ex.fetch_funding_rate_history(sym, since=int(month_start.timestamp() * 1000), limit=1000)
        except Exception:
            continue
        if not hist:
            continue
        s = pd.Series({pd.Timestamp(h["timestamp"], unit="ms").normalize(): 0.0 for h in hist})
        for h in hist:
            s[pd.Timestamp(h["timestamp"], unit="ms").normalize()] += float(h["fundingRate"])
        path = OUT / f"{r['base']}.parquet"
        px = pd.read_parquet(path)
        mask = px.index >= month_start
        px.loc[mask, "funding"] = s.reindex(px.index[mask]).to_numpy()
        px.to_parquet(path)
        n += 1
    return n


def classify_noncrypto() -> dict[str, list[str]]:
    """
    Binance lists tokenized equities, commodities, FX and index perps alongside crypto.
    Its exchangeInfo `underlyingType` labels them; anything not COIN is excluded from the
    crypto universe downstream. Saved to data/processed/perp_noncrypto.json.
    """
    import ccxt
    ex = ccxt.binanceusdm()
    ex.load_markets()
    non: dict[str, list[str]] = {}
    for m in ex.markets.values():
        if m.get("quote") == "USDT" and m.get("swap"):
            ut = m["info"].get("underlyingType")
            if ut != "COIN":
                non.setdefault(str(ut), []).append(m["base"])
    (config.DATA_PROCESSED / "perp_noncrypto.json").write_text(json.dumps(non, indent=1))
    return non


def main():
    non = classify_noncrypto()
    print(f"non-crypto perps (excluded downstream): {sum(len(v) for v in non.values())} "
          f"across {sorted(non)}")
    bases = enumerate_bases()
    print(f"USDT-M perp symbols in archive (after exclusions): {len(bases)}")
    results, errors = [], []
    with ThreadPoolExecutor(max_workers=16) as pool:
        futs = {pool.submit(fetch_one, b, s): b for b, s in bases.items()}
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                results.append(fut.result())
            except Exception as exc:
                errors.append({"base": futs[fut], "error": str(exc)[:120]})
            if i % 100 == 0 or i == len(futs):
                print(f"  [{i}/{len(futs)}] ({len(errors)} errors)", flush=True)
    print(f"Current-month funding topped up for {top_up_funding(results)} listed perps.")
    ok = [r for r in results if r.get("rows")]
    (config.DATA_PROCESSED / "perp_manifest.json").write_text(json.dumps(
        {"symbols": len(bases), "fetched": len(ok), "errors": errors,
         "coins": sorted(ok, key=lambda r: r["base"])}, indent=2))
    lasts = sorted(r["last"] for r in ok)
    print(f"Fetched {len(ok)} perps; latest bar {lasts[-1]}; earliest {min(r['first'] for r in ok)}")


if __name__ == "__main__":
    main()
