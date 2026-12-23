"""
run_strategy.py  -  strategy v2, start to finish. Design: research/PREREGISTRATION_V2.md.

    python run_strategy.py             # ~20 seconds
    python run_strategy.py --placebo   # 120 scrambled-signal runs, ~1 minute

  1. score each signal alone on the development period, apply the keep rule
  2. combine the kept signals at equal weight; score development, then test, once
  3. sensitivity checks and attribution (labelled as such, never used to choose)

Writes research/v2/results.json and research/v2/daily.csv; make_report.py turns those into
the charts and the write-up. Runs are logged once each in research/TRIALS_LEDGER.csv.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from xmom import book, config, metrics, neutral, simulate, validation
from xmom import universe as universe_mod

START, DEV_END, TEST_START = "2020-06-01", "2024-12-31", "2025-01-01"
ENTRY, AUM = 25e6, 1e7
OUT = config.REPO_ROOT / "research" / "v2"

_G: dict = {}


def load() -> dict[str, pd.DataFrame]:
    return {k: pd.read_parquet(config.DATA_PROCESSED / f"perp_{k}.parquet")
            for k in ("close", "adv", "vol", "funding", "flow")}


def _init():
    P = load()
    rets = P["close"].pct_change(fill_method=None)
    _G.update(P=P, sig=book.signals(P), betas=neutral.rolling_beta(rets, rets["BTC"]))


def run(job: dict) -> dict:
    """One backtest. job keys: sleeves, entry, aum, vol_target + simulate() arguments."""
    if not _G:
        _init()
    P, entry, aum = _G["P"], job.get("entry", ENTRY), job.get("aum", AUM)
    uni = universe_mod.hysteresis_universe(P["adv"], P["close"].notna(), entry, entry / 2)
    D = book.desired_book(P, uni, sleeves=job["sleeves"], aum=aum, sig=_G["sig"], betas=_G["betas"])
    sims = {}
    for tag, kw in job.get("sims", {"base": {}}).items():
        r = simulate.simulate(P, D, pd.Timestamp(START), aum=aum, **kw)
        sims[tag] = r if job.get("keep_weights") else simulate.Result(
            r.price, r.funding, r.cost, r.net, r.turnover, None)
    return {"name": job["name"], "sims": sims}


def stats(r: simulate.Result, a: str, b: str | None = None) -> dict:
    net, px = r.net.loc[a:b], r.price.loc[a:b]
    yrs = len(net) / 365
    return {"sharpe": metrics.sharpe(net), "sharpe_price_only": metrics.sharpe(px),
            "ann_return": float(net.mean() * 365), "cagr": metrics.cagr(net),
            "vol": metrics.ann_vol(net), "max_dd": metrics.max_drawdown(net),
            "total": metrics.total_return(net), "turnover": float(r.turnover.loc[a:b].sum() / yrs),
            "cost": float(r.cost.loc[a:b].sum() / yrs), "funding": float(-r.funding.loc[a:b].sum() / yrs),
            "days": len(net)}


def bootstrap_sharpe(x: pd.Series, block: int = 20, n: int = 5000, seed: int = 0) -> list[float]:
    """90% interval from a circular block bootstrap (20-day blocks keep autocorrelation)."""
    v, rng = x.to_numpy(), np.random.default_rng(seed)
    k = int(np.ceil(len(v) / block))
    s = rng.integers(0, len(v), (n, k))
    ix = ((s[:, :, None] + np.arange(block)) % len(v)).reshape(n, -1)[:, :len(v)]
    b = v[ix]
    return [float(q) for q in np.quantile(b.mean(1) / b.std(1, ddof=1) * np.sqrt(365), [.05, .95])]


def regress(y: pd.Series, X: pd.DataFrame, lags: int = 10) -> dict:
    """OLS with Newey-West t-statistics; alpha annualised."""
    d = X.assign(y=y.reindex(X.index)).dropna()
    A = np.column_stack([np.ones(len(d)), d[X.columns]])
    inv = np.linalg.inv(A.T @ A)
    b = inv @ A.T @ d["y"].to_numpy()
    e = d["y"].to_numpy() - A @ b
    u = A * e[:, None]
    S = u.T @ u
    for L in range(1, lags + 1):
        g = u[L:].T @ u[:-L]
        S += (1 - L / (lags + 1)) * (g + g.T)
    t = b / np.sqrt(np.diag(inv @ S @ inv))
    return {"alpha_ann": float(b[0] * 365), "alpha_t": float(t[0]), "r2": float(1 - e.var() / d["y"].var()),
            "betas": {c: [float(b[i + 1]), float(t[i + 1])] for i, c in enumerate(X.columns)}}


def placebo_run(seed: int) -> tuple[float, float]:
    """The full pipeline with every coin's signals reassigned to a random other coin."""
    if not _G:
        _init()
    P, cols = _G["P"], _G["P"]["close"].columns
    perm = np.random.default_rng(seed).permutation(len(cols))
    fake = {k: pd.DataFrame(v.to_numpy()[:, perm], index=v.index, columns=cols) for k, v in _G["sig"].items()}
    uni = universe_mod.hysteresis_universe(P["adv"], P["close"].notna(), ENTRY, ENTRY / 2)
    D = book.desired_book(P, uni, sig=fake, betas=_G["betas"])
    r = simulate.simulate(P, D, pd.Timestamp(START), aum=AUM)
    return metrics.sharpe(r.net), metrics.sharpe(r.net.loc[TEST_START:])


def placebo(n: int = 120) -> None:
    with ProcessPoolExecutor(max_workers=6, initializer=_init) as ex:
        d = pd.DataFrame(list(ex.map(placebo_run, range(n))), columns=["full", "test"])
    d.round(4).to_csv(OUT / "placebo.csv", index_label="seed")
    real = json.loads((OUT / "results.json").read_text())["combined"]
    for k in d:
        print(f"placebo {k}: mean {d[k].mean():+.2f}, sd {d[k].std():.2f}, best of {n} {d[k].max():+.2f}; "
              f"strategy {real[k]['sharpe']:+.2f}, beaten by {(d[k] >= real[k]['sharpe']).sum()}")


def log_once(rows: list[dict]) -> int:
    """Append to the trials ledger, skipping runs already recorded (re-runs are not new trials)."""
    seen = set(pd.read_csv(validation.LEDGER_PATH)["run_id"])
    return validation.append_trials([r for r in rows if r["run_id"] not in seen])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    all4 = book.SLEEVES
    jobs = [{"name": s, "sleeves": (s,)} for s in all4]
    with ProcessPoolExecutor(max_workers=6, initializer=_init) as ex:
        solo = {o["name"]: o["sims"]["base"] for o in ex.map(run, jobs)}
        kept = tuple(s for s in all4 if stats(solo[s], START, DEV_END)["sharpe"] > 0)
        print("kept by rule:", kept)
        base = {"sleeves": kept}
        jobs = [{**base, "name": "combined", "keep_weights": True, "sims": {
                    "base": {}, "delay0": {"delay": 0}, "delay2": {"delay": 2}, "delay3": {"delay": 3},
                    "cost0": {"cost_mult": 0.0}, "cost2": {"cost_mult": 2.0}, "cost3": {"cost_mult": 3.0},
                    "kappa_x2": {"kappa": 4 / 15}, "kappa_half": {"kappa": 1 / 15}}}]
        jobs += [{**base, "name": f"entry_{int(e/1e6)}M", "entry": e} for e in (1e7, 5e7, 1e8)]
        jobs += [{**base, "name": f"aum_{int(a/1e6)}M", "aum": a} for a in (1e6, 5e7, 1e8, 2.5e8, 5e8)]
        jobs += [{"name": f"without_{s}", "sleeves": tuple(k for k in kept if k != s)} for s in kept]
        res = {o["name"]: o["sims"] for o in ex.map(run, jobs)}

    C = res["combined"]["base"]
    P = load()
    R = P["close"].pct_change(fill_method=None)
    uni = universe_mod.hysteresis_universe(P["adv"], P["close"].notna(), ENTRY, ENTRY / 2)
    alts = R.where(uni.shift(1, fill_value=False)).drop(columns="BTC").mean(axis=1)
    F = pd.DataFrame({"BTC": R["BTC"], "ALT_minus_BTC": alts - R["BTC"]}).loc[START:]

    W1 = C.weights.shift(1)
    pnl = (W1 * R.reindex(W1.index)).fillna(0.0) - (W1 * P["funding"].reindex(W1.index)).fillna(0.0)
    by_coin = pnl.sum().sort_values()
    periods = {"dev": (START, DEV_END), "test": (TEST_START, None), "full": (START, None)}
    three = lambda r: {k: stats(r, *v) for k, v in periods.items()}

    rows = []
    def led(rid, sims_or_r, why):
        for per, (a, b) in periods.items():
            if per == "full":
                continue
            s = stats(sims_or_r, a, b)
            rows.append({"run_id": f"V2_{rid}_{per}", "strategy_family": "v2", "parameters": {"id": rid},
                         "data_window": f"{a}..{b or C.net.index[-1].date()}", "gross_or_net": "net",
                         "sharpe": round(s["sharpe"], 4), "max_drawdown": round(s["max_dd"], 4),
                         "annual_turnover": round(s["turnover"], 4), "why_run": why})
    for s in all4:
        led(s, solo[s], "v2 pre-registered single signal")
    for n, sims in res.items():
        for t, r in sims.items():
            led(f"{n}_{t}", r, "v2 combined book" if (n, t) == ("combined", "base") else "v2 sensitivity check")
    print("ledger rows added:", log_once(rows))
    L = pd.read_csv(validation.LEDGER_PATH)
    sh = pd.to_numeric(L["sharpe"], errors="coerce").dropna()
    dsr = {k: validation.deflated_sharpe(C.net.loc[a:b], len(L), sh.tolist())["dsr"]
           for k, (a, b) in periods.items()}

    nets = pd.DataFrame({s: solo[s].net for s in all4})
    q = lambda r: {k: {m: stats(r, *v)[m] for m in ("sharpe", "ann_return", "vol")}
                   for k, v in periods.items()}
    # does the funding income depend on timing or on a few extreme prints?
    net_with = lambda f: {k: metrics.sharpe((C.price - C.cost - f).loc[a:b]) for k, (a, b) in periods.items()}
    Fd = P["funding"].reindex(W1.index).fillna(0.0)
    checks = {"funding earned one day late": net_with((C.weights.shift(2) * Fd).sum(axis=1)),
              "funding capped at 0.3% a day": net_with((W1 * Fd.clip(-0.003, 0.003)).sum(axis=1)),
              "no funding at all": net_with(0.0)}
    out = {
        "as_of": str(C.net.index[-1].date()), "kept": kept, "trials": len(L),
        "signals": {s: three(solo[s]) for s in all4},
        "signal_corr": nets.corr().round(3).to_dict(),
        "combined": three(C),
        "ci90": {k: bootstrap_sharpe(C.net.loc[a:b]) for k, (a, b) in periods.items()},
        "deflated_sharpe": dsr,
        "by_year": {str(y): {"net": float(g.sum()), "price": float(C.price[g.index].sum()),
                             "funding": float(-C.funding[g.index].sum()), "cost": float(-C.cost[g.index].sum()),
                             "sharpe": metrics.sharpe(g)} for y, g in C.net.groupby(C.net.index.year)},
        "factors": {k: regress(C.net.loc[a:b], F) for k, (a, b) in periods.items()},
        "sensitivity": {f"{n}/{t}": q(r) for n, sims in res.items() for t, r in sims.items()},
        "checks": checks,
        "exposure": {"gross": float(C.weights.abs().sum(axis=1).mean()),
                     "net": float(C.weights.sum(axis=1).mean()),
                     "names": float((C.weights.abs() > 1e-4).sum(axis=1).mean()),
                     "max_name": float(C.weights.abs().max().max())},
        "coins": {"top": by_coin.tail(5)[::-1].round(4).to_dict(), "bottom": by_coin.head(5).round(4).to_dict(),
                  "total": float(by_coin.sum()), "n": int((by_coin != 0).sum()),
                  "share_positive": float((by_coin[by_coin != 0] > 0).mean())},
        "legs": {"long": float(pnl.where(W1 > 0, 0).sum().sum()), "short": float(pnl.where(W1 < 0, 0).sum().sum())},
        "worst_days": {str(k.date()): round(float(v), 4) for k, v in C.net.nsmallest(5).items()},
        "btc": {k: {"sharpe": metrics.sharpe(R["BTC"].loc[a:b]), "total": metrics.total_return(R["BTC"].loc[a:b]),
                    "max_dd": metrics.max_drawdown(R["BTC"].loc[a:b])} for k, (a, b) in periods.items()},
    }
    (OUT / "results.json").write_text(json.dumps(out, indent=1))
    pd.DataFrame({"net": C.net, "price": C.price, "funding": -C.funding, "cost": -C.cost,
                  "turnover": C.turnover, "btc": R["BTC"].reindex(C.net.index),
                  **{f"net_{s}": solo[s].net for s in all4}}).round(7).to_csv(OUT / "daily.csv", index_label="date")
    C.weights.iloc[[-1]].T.pipe(lambda d: d[d.iloc[:, 0].abs() > 1e-4]).round(5).to_csv(OUT / "latest_weights.csv")

    show = lambda n, s: print(f"{n:<16} dev {s['dev']['sharpe']:+.2f} (price moves only {s['dev']['sharpe_price_only']:+.2f})"
                              f"  test {s['test']['sharpe']:+.2f}  turnover {s['full']['turnover']:.1f}x")
    for s in all4:
        show(s, out["signals"][s])
    show("COMBINED", out["combined"])
    print("90% intervals", {k: [round(x, 2) for x in v] for k, v in out["ci90"].items()},
          " deflated Sharpe", {k: round(v, 2) for k, v in dsr.items()}, f"({len(L)} trials)")


if __name__ == "__main__":
    placebo() if "--placebo" in sys.argv else main()
