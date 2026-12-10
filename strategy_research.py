"""
strategy_research.py  -  Handoff #9: from gross alpha to a usable, costed strategy.

    python strategy_research.py

PRE-REGISTRATION (written and committed before any net result was computed)
---------------------------------------------------------------------------
Question. Which configuration of the Handoff #8 market-neutral sleeves survives real
perp trading costs and funding, and does it hold on data no one has seen?

Grid (8 configs, fixes K in advance):
    sleeves  in { [donchian_55], [donchian_55, mom_accel_30] }
    stride   in { 1, 2 }            rebalance every 1 or 2 Mondays
    band     in { 0, 0.5% NAV }     no-trade band on non-hedge names
  Disclosure: [donchian_55] alone is included BECAUSE Handoff #8 showed it beat the
  blend gross. That is a choice informed by earlier results on overlapping data; it is
  counted in the ledger and noted in the report.

Costs (base case). Perp prices; universe = listed perp AND trailing-30d median dollar
volume >= $10M; 5 bps taker fee + tiered half-spread + square-root impact at a $10M
book; actual funding prints; drift-aware, trades only on rebalance or forced exit.

Periods.
    playground : first rebalance after warmup -> 2024-12-31   (selection happens here)
    vault era  : 2025-01-01 -> 2026-07-02   PREVIOUSLY VIEWED once (Handoff #8, gross,
                 spot). Reported, but labeled seen; it is not clean evidence.
    forward    : 2026-07-03 -> latest bar   NEVER VIEWED by any prior work. Scored once,
                 for the selected config only.

Selection rule. Highest playground NET Sharpe; configs within 0.10 Sharpe of the best
are tied and the tie goes to the lower-turnover config.

Usable-for-paper-trading decision rule (all four must hold, else "NOT USABLE"):
    (a) playground net Sharpe >= 0.75
    (b) positive net return in >= 60% of playground walk-forward folds (13 weeks)
    (c) cost margin: playground net Sharpe still > 0 at 2x base trading costs
    (d) forward holdout is not a disaster: total return > -10% and maxDD > -15%

ITERATION 1 RESULT (recorded in research/iter1/): NOT USABLE. Selected D55|2w|band0.5%,
net Sharpe +0.64, 57% folds positive, forward -7.9%.

ITERATION 2 PRE-REGISTRATION (committed before iteration 2 was run)
-------------------------------------------------------------------
Diagnosis of iteration 1 (cost decomposition, not a new backtest): impact was 63% of
trading cost and 73% of impact came from coins with $10-50M ADV; 39% of turnover was
forced exits on non-rebalance days, i.e. coins flickering across the single $10M
liquidity threshold. Both are mechanism-level problems with standard fixes, so the
only changes are:
    universe  = hysteresis: enter at ADV >= entry, leave only below entry / 2
    entry     in { $25M, $50M, $100M }
    stride    in { 2, 4 }
    sleeves   = [donchian_55] only (the blend lost on every iteration-1 config)
    band      = 0.5% (iteration-1 winner, fixed)
6 configs. Selection rule and decision rule (a)-(d) are UNCHANGED. Disclosure: the
forward window was viewed once in iteration 1, so (d) is now a second look and no
longer clean evidence; the clean test from here is forward paper trading, with the
kill rule written in the report BEFORE the first paper book.

Run:  python strategy_research.py --iter 2
"""

from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from xmom import config, engine, metrics, neutral, realism, regimes, strategy, validation
from xmom import universe as universe_mod

P = config.DATA_PROCESSED
PLAY_END = pd.Timestamp("2024-12-31")
VAULT_START, VAULT_END = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-07-02")
FWD_START = pd.Timestamp("2026-07-03")
WARMUP = 120
BASE_AUM = 10_000_000
GRIDS = {
    1: [{"sleeves": s, "stride": k, "band": b}
        for s in (["donchian_55"], ["donchian_55", "mom_accel_30"])
        for k in (1, 2) for b in (0.0, 0.005)],
    2: [{"sleeves": ["donchian_55"], "stride": k, "band": 0.005, "entry_adv": e}
        for e in (25_000_000, 50_000_000, 100_000_000) for k in (2, 4)],
}
ITER = 2 if "--iter" in __import__("sys").argv and \
    __import__("sys").argv[__import__("sys").argv.index("--iter") + 1] == "2" else 1
GRID = GRIDS[ITER]
REPORT = config.REPO_ROOT / "research" / "STRATEGY_REPORT.md"
ITER1_SUMMARY = ("Iteration 1 (pre-registered, research/iter1/): plain $10M liquidity floor, "
                 "8 configs; selected D55|2w|band0.5%; net Sharpe +0.64, 57% folds positive, "
                 "forward holdout -7.9% (Sharpe -0.88): NOT USABLE. Diagnosis: impact was 63% of "
                 "cost, concentrated in $10-50M ADV coins; 39% of turnover was forced exits from "
                 "coins flickering across the threshold.")
FROZEN = config.REPO_ROOT / "research" / "frozen_strategy.json"


def load():
    names = ["close", "adv", "vol", "funding", "universe"]
    return {n: pd.read_parquet(P / f"perp_{n}.parquet") for n in names}


def stats(r: pd.Series) -> dict:
    r = r.dropna()
    if len(r) < 20:
        return {"n_days": len(r)}
    return {"n_days": len(r), "total": metrics.total_return(r), "cagr": metrics.cagr(r),
            "vol": metrics.ann_vol(r), "sharpe": metrics.sharpe(r),
            "maxdd": metrics.max_drawdown(r), "calmar": metrics.calmar(r)}


def window(s: pd.Series, a, b=None) -> pd.Series:
    return s.loc[a:b] if b is not None else s.loc[a:]


def cfg_universe(D, cfg, cache):
    """Iteration 1: the plain $10M screen. Iteration 2: hysteresis at entry / entry*0.5."""
    if "entry_adv" not in cfg:
        return D["universe"]
    key = ("U", cfg["entry_adv"])
    if key not in cache:
        cache[key] = universe_mod.hysteresis_universe(
            D["adv"], D["close"].notna(), cfg["entry_adv"], cfg["entry_adv"] / 2)
    return cache[key]


def run_cfg(D, risk, t0, cfg, cache, **kw):
    uni = cfg_universe(D, cfg, cache)
    key = (tuple(cfg["sleeves"]), cfg["stride"], cfg.get("entry_adv"))
    if key not in cache:
        cache[key] = strategy.build_targets(D["close"], uni, risk, cfg, t0)
    return realism.simulate(D["close"], cache[key], uni, D["adv"], D["vol"],
                            risk["betas"], D["funding"], band=cfg["band"], **kw)


def fmt(x, pct=False, d=2):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x:+.1%}" if pct else f"{x:+.{d}f}"


def main():
    D = load()
    close = D["close"]
    risk = neutral.precompute_risk(close)
    t0 = engine.evaluation_window(close.index, WARMUP)
    end = close.index[-1]
    mkt = close[config.MN_MARKET_ASSET].pct_change(fill_method=None)
    print(f"perp panel {close.index[0].date()} -> {end.date()}; first rebalance {t0.date()}")
    cache, ledger, rows = {}, [], []

    # ---- 1. the grid, judged on the playground only ----------------------------
    for cfg in GRID:
        res = run_cfg(D, risk, t0, cfg, cache, aum=BASE_AUM)
        s = stats(window(res.net, t0, PLAY_END))
        g = stats(window(res.gross, t0, PLAY_END))
        n_years = (min(PLAY_END, end) - t0).days / 365
        turn = float(window(res.turnover, t0, PLAY_END).sum() / n_years)
        rows.append({"cfg": cfg, "label": strategy.label(cfg), "net_sharpe": s["sharpe"],
                     "gross_sharpe": g["sharpe"], "net_cagr": s["cagr"], "maxdd": s["maxdd"],
                     "turnover": turn,
                     "cost_drag": float(window(res.costs, t0, PLAY_END).sum() / n_years),
                     "funding_drag": float(window(res.funding, t0, PLAY_END).sum() / n_years)})
        ledger.append({"run_id": f"H9_{strategy.label(cfg)}", "strategy_family": "h9_mn_net",
                       "parameters": {**cfg, "aum": BASE_AUM, "costs": "fee5+tier+sqrt",
                                      "funding": "actual", "panel": "perp_playground"},
                       "data_window": f"{t0.date()}..{PLAY_END.date()}", "gross_or_net": "net",
                       "sharpe": round(s["sharpe"], 4), "max_drawdown": round(s["maxdd"], 4),
                       "annual_turnover": round(turn, 4),
                       "why_run": f"Handoff 9 iteration {ITER} pre-registered grid (playground)"})
        print(f"{strategy.label(cfg):<24} gross {g['sharpe']:+.2f}  net {s['sharpe']:+.2f}  "
              f"maxDD {s['maxdd']:+.1%}  turnover {turn:.0%}  "
              f"costs {rows[-1]['cost_drag']:.1%}/yr  funding {rows[-1]['funding_drag']:+.1%}/yr")

    grid = pd.DataFrame(rows)
    best = grid["net_sharpe"].max()
    tied = grid[grid["net_sharpe"] >= best - 0.10]
    pick = tied.sort_values("turnover").iloc[0]
    cfg = pick["cfg"]
    print(f"\nSELECTED by pre-registered rule: {pick['label']} "
          f"(playground net Sharpe {pick['net_sharpe']:+.2f}; {len(tied)} config(s) tied)")

    # plateau: every one-dimension neighbour of the pick
    def neighbours(c):
        out = []
        for g2 in GRID:
            diff = sum(g2.get(k) != c.get(k) for k in ("sleeves", "stride", "band", "entry_adv"))
            if diff == 1:
                out.append(g2)
        return out
    nb = grid[grid["cfg"].apply(lambda c: c in neighbours(cfg))]

    # ---- 2. the selected config, full diagnostics -------------------------------
    base = run_cfg(D, risk, t0, cfg, cache, aum=BASE_AUM)
    play = window(base.net, t0, PLAY_END)
    reb = engine.rebalance_days(close.index, start=t0)
    reb = reb[reb <= PLAY_END]
    folds = validation.walk_forward_folds(reb, config.WF_INITIAL_TRAIN_WEEKS, config.WF_TEST_WEEKS)
    fold_ret = [float((1 + play.loc[f["test_start"]:f["test_end"] + pd.Timedelta(days=6)]).prod() - 1)
                for f in folds]
    pos_frac = float(np.mean([x > 0 for x in fold_ret])) if fold_ret else np.nan

    sens = {}
    for mult in (0.0, 0.5, 1.0, 2.0, 3.0):
        r = run_cfg(D, risk, t0, cfg, cache, aum=BASE_AUM, cost_mult=mult)
        sens[mult] = stats(window(r.net, t0, PLAY_END))["sharpe"]
    nofund = stats(window(run_cfg(D, risk, t0, cfg, cache, aum=BASE_AUM,
                                  charge_funding=False).net, t0, PLAY_END))["sharpe"]
    cap = {}
    for aum in (1e6, 1e7, 5e7, 1e8, 2.5e8, 5e8):
        r = run_cfg(D, risk, t0, cfg, cache, aum=aum)
        cap[aum] = stats(window(r.net, t0, PLAY_END))["sharpe"]

    beta_play = float(play.cov(mkt.loc[play.index]) / mkt.loc[play.index].var())
    yearly = pd.DataFrame({
        "gross": base.gross.groupby(base.gross.index.year).sum(),
        "costs": -base.costs.groupby(base.costs.index.year).sum(),
        "funding": -base.funding.groupby(base.funding.index.year).sum(),
        "net": base.net.groupby(base.net.index.year).sum(),
        "sharpe": base.net.groupby(base.net.index.year).apply(metrics.sharpe),
    })

    # DSR with the TOTAL ledger count, after appending this grid
    validation.append_trials(ledger)
    led = pd.read_csv(validation.LEDGER_PATH)
    k_total = len(led)
    dsr = validation.deflated_sharpe(play, k_total,
                                     pd.to_numeric(led["sharpe"], errors="coerce").dropna().tolist())

    vault = window(base.net, VAULT_START, VAULT_END)
    fwd = window(base.net, FWD_START)
    vs, fs = stats(vault), stats(fwd)
    fwd_beta = float(fwd.cov(mkt.loc[fwd.index]) / mkt.loc[fwd.index].var()) if len(fwd) > 20 else np.nan
    btc_fwd = stats(mkt.loc[fwd.index])
    validation.append_trials([{
        "run_id": f"H9_FORWARD_iter{ITER}_{pick['label']}", "strategy_family": "h9_mn_net",
        "parameters": {**cfg, "aum": BASE_AUM, "panel": "perp_forward_holdout"},
        "data_window": f"{FWD_START.date()}..{end.date()} (FORWARD, single look)",
        "gross_or_net": "net", "sharpe": round(fs.get("sharpe", np.nan), 4),
        "max_drawdown": round(fs.get("maxdd", np.nan), 4), "annual_turnover": np.nan,
        "why_run": ("Handoff 9 forward holdout, frozen config, one look" if ITER == 1 else
                    "Handoff 9 iteration 2 forward window: SECOND look, disclosed")}])

    ps = stats(play)
    checks = {
        "(a) playground net Sharpe >= 0.75": ps["sharpe"] >= 0.75,
        "(b) >= 60% of walk-forward folds positive": pos_frac >= 0.60,
        "(c) net Sharpe > 0 at 2x trading costs": sens[2.0] > 0,
        "(d) forward holdout: return > -10% and maxDD > -15%":
            fs.get("total", -1) > -0.10 and fs.get("maxdd", -1) > -0.15,
    }
    usable = all(checks.values())
    FROZEN.write_text(json.dumps({"config": cfg, "label": pick["label"], "aum_basis": BASE_AUM,
                                  "selected_on": f"{t0.date()}..{PLAY_END.date()}",
                                  "usable_for_paper": usable, "iteration": ITER,
                                  "schedule_anchor": str(t0.date()), "warmup_days": WARMUP},
                                 indent=2))

    figures(base, t0, cap, sens, pick["label"])
    report(grid, pick, tied, nb, ps, stats(window(base.gross, t0, PLAY_END)), folds, fold_ret,
           pos_frac, sens, nofund, cap, beta_play, yearly, dsr, k_total, vs, fs, fwd_beta,
           btc_fwd, checks, usable, base, close, t0, end, play)

    print(f"\nplayground net: Sharpe {ps['sharpe']:+.2f}, CAGR {ps['cagr']:+.1%}, "
          f"maxDD {ps['maxdd']:+.1%}, beta {beta_play:+.3f}; folds positive {pos_frac:.0%}")
    print(f"cost sensitivity (Sharpe): {', '.join(f'{k}x {v:+.2f}' for k, v in sens.items())}; "
          f"no funding {nofund:+.2f}")
    print(f"capacity (Sharpe by AUM): {', '.join(f'${k/1e6:.0f}M {v:+.2f}' for k, v in cap.items())}")
    print(f"DSR {dsr['dsr']:.3f} at K={k_total} -> {dsr['verdict']}")
    print(f"vault era (seen): Sharpe {vs.get('sharpe', np.nan):+.2f}, total {vs.get('total', np.nan):+.1%}")
    print(f"FORWARD ({'unseen, one look' if ITER == 1 else 'SECOND look, not clean'}): Sharpe {fs.get('sharpe', np.nan):+.2f}, "
          f"total {fs.get('total', np.nan):+.1%}, maxDD {fs.get('maxdd', np.nan):+.1%}, "
          f"beta {fwd_beta:+.3f}, {fs.get('n_days')} days")
    for k, v in checks.items():
        print(f"  {'PASS' if v else 'FAIL'} {k}")
    print(f"VERDICT: {'USABLE FOR PAPER TRADING' if usable else 'NOT USABLE'}")


def figures(base, t0, cap, sens, lab):
    config.FIGURES.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12.5, 6))
    for s, name, lw, c in ((base.gross, "gross", 1.1, "#86b6ef"), (base.net, "net of costs + funding", 2.0, "#2a78d6")):
        eq = (1 + window(s, t0)).cumprod()
        ax.plot(eq, label=name, linewidth=lw, color=c)
    ax.axvspan(VAULT_START, VAULT_END, color="#f0efec", zorder=0, label="vault era (previously viewed)")
    ax.axvspan(FWD_START, base.net.index[-1], color="#cde2fb", zorder=0, label="forward holdout (unseen)" if ITER == 1 else "forward window (second look)")
    ax.set_yscale("log")
    ax.set_title(f"Frozen strategy {lab}: market-neutral perp book, equity (start = 1.0)", loc="left")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper left", frameon=False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(config.FIGURES / "h9_equity.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.5))
    axes[0].plot(list(sens.keys()), list(sens.values()), marker="o", color="#2a78d6")
    axes[0].axhline(0, color="#c3c2b7")
    axes[0].set_title("Net Sharpe vs trading-cost multiplier (playground)", loc="left", fontsize=11)
    axes[0].set_xlabel("x base trading costs")
    axes[1].plot([k / 1e6 for k in cap], list(cap.values()), marker="o", color="#2a78d6")
    axes[1].set_xscale("log")
    axes[1].axhline(0, color="#c3c2b7")
    axes[1].set_title("Net Sharpe vs book size (square-root impact)", loc="left", fontsize=11)
    axes[1].set_xlabel("AUM, $M (log)")
    for a in axes:
        a.grid(True, alpha=0.3)
        for s in ("top", "right"):
            a.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(config.FIGURES / "h9_costs_capacity.png", dpi=150)
    plt.close(fig)


def report(grid, pick, tied, nb, ps, pg, folds, fold_ret, pos_frac, sens, nofund, cap,
           beta_play, yearly, dsr, k_total, vs, fs, fwd_beta, btc_fwd, checks, usable,
           base, close, t0, end, play):
    L = ["# Strategy report: a costed, market-neutral crypto momentum book (Handoff #9)", ""]
    L.append(f"**Verdict: {'USABLE FOR PAPER TRADING' if usable else 'NOT USABLE'}** under the "
             f"decision rule pre-registered in `strategy_research.py`. Frozen config: "
             f"**{pick['label']}** (`research/frozen_strategy.json`). Research and paper only: "
             f"no keys, no orders, nothing deployed.")
    L.append("")
    if ITER == 2:
        L.append(f"> {ITER1_SUMMARY} Iteration 2 changes only the universe rule (hysteresis) and "
                 f"cadence, pre-registered in `strategy_research.py` before it ran.")
        L.append("")
    L.append("## 1. What the strategy is")
    L.append("")
    sl = " + ".join(pick["cfg"]["sleeves"])
    L.append(f"- **Signals:** {sl}. `donchian_55` = where each coin's close sits in its trailing "
             f"55-day range (-1 at the low, +1 at the high); `mom_accel_30` = 14-day change in "
             f"30-day momentum.")
    L.append("- **Construction (per sleeve, each rebalance):** cross-sectional z-score over the "
             "tradable universe (winsorized at 3), weights proportional to z / 30d vol, a BTC perp "
             "hedge leg that sets ex-ante beta to zero (rolling 90d betas), scaled to 15% "
             "forecast vol under a 200% gross cap and 10% per-name cap. Sleeves blended at equal "
             "capital.")
    L.append(f"- **Trading:** rebalance every {pick['cfg']['stride']} Monday close(s); no-trade band "
             f"{pick['cfg']['band']*100:.1f}% of NAV per name (hedge always re-solved); forced exit "
             f"when a coin leaves the universe.")
    ent = pick["cfg"].get("entry_adv")
    if ent:
        L.append(f"- **Instruments and universe:** Binance USDT-margined crypto perpetuals (equity, "
                 f"commodity, FX and index perps excluded). A coin ENTERS the universe when its "
                 f"trailing-30d median dollar volume reaches ${ent/1e6:,.0f}M and LEAVES only below "
                 f"${ent/2e6:,.0f}M (hysteresis, point in time, delisted contracts included).")
    else:
        L.append("- **Instruments and universe:** Binance USDT-margined crypto perpetuals; a coin is "
                 "tradable on a date only if its perp was listed and its trailing-30d median dollar "
                 "volume was >= $10M (point in time, delisted contracts included).")
    L.append("- **Costs charged:** 5 bps taker fee + liquidity-tiered half-spread (0.5 to 6 bps) + "
             "square-root impact 0.5 x daily vol x sqrt(trade / ADV) at a $10M book, and the "
             "actual 8-hourly funding each position paid or received.")
    L.append("")
    L.append("## 2. The pre-registered grid (playground, net)")
    L.append("")
    L.append(f"Playground {t0.date()} to {PLAY_END.date()}. Eight configs, fixed before any net "
             f"result. Selection: best net Sharpe, ties within 0.10 to the lower-turnover config.")
    L.append("")
    L.append("| config | gross Sharpe | net Sharpe | net CAGR | maxDD | turnover/yr | costs/yr | funding/yr |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for _, r in grid.sort_values("net_sharpe", ascending=False).iterrows():
        mark = " **(selected)**" if r["label"] == pick["label"] else ""
        L.append(f"| {r['label']}{mark} | {fmt(r['gross_sharpe'])} | {fmt(r['net_sharpe'])} | "
                 f"{fmt(r['net_cagr'], True)} | {fmt(r['maxdd'], True)} | {r['turnover']:.0%} | "
                 f"{r['cost_drag']:.1%} | {r['funding_drag']:+.1%} |")
    L.append("")
    nb_ok = bool((nb["net_sharpe"] > 0).all()) if len(nb) else False
    L.append(f"Plateau check: the {len(nb)} one-step neighbours of the pick have net Sharpe "
             f"{', '.join(fmt(x) for x in nb['net_sharpe'])}: "
             f"{'all positive, the pick sits on a plateau' if nb_ok else 'NOT all positive: fragile'}. "
             f"{len(tied)} config(s) fell inside the 0.10 tie band.")
    L.append("")
    L.append("Disclosure: the `donchian_55`-alone sleeve was added to the grid because Handoff #8 "
             "showed it beating the blend gross on overlapping data. That is earlier-results-"
             "informed choice; it is counted in K and is one more reason the forward holdout "
             "below matters more than the playground.")
    L.append("")
    L.append("## 3. The frozen config: where the money goes")
    L.append("")
    L.append(f"Playground: gross Sharpe {fmt(pg['sharpe'])} -> **net Sharpe {fmt(ps['sharpe'])}**, "
             f"net CAGR {fmt(ps['cagr'], True)}, vol {ps['vol']:.1%}, maxDD {fmt(ps['maxdd'], True)}, "
             f"Calmar {fmt(ps['calmar'])}, realized beta to BTC {beta_play:+.3f}.")
    L.append("")
    L.append("| year | gross P&L | trading costs | funding | net P&L | net Sharpe |")
    L.append("|---|---:|---:|---:|---:|---:|")
    for y, r in yearly.iterrows():
        L.append(f"| {y} | {fmt(r['gross'], True)} | {fmt(r['costs'], True)} | {fmt(r['funding'], True)} | "
                 f"{fmt(r['net'], True)} | {fmt(r['sharpe'])} |")
    L.append("")
    L.append("(Yearly P&L columns are simple sums of daily returns, so they add across; Sharpe "
             "is annualized with 365.)")
    L.append("")
    L.append("![equity](figures/h9_equity.png)")
    L.append("")
    L += regimes.regime_report_lines(play, close, "frozen config, net, playground")
    L.append("## 4. Robustness: costs, funding, capacity, folds")
    L.append("")
    L.append("| trading-cost multiplier | 0x | 0.5x | 1x (base) | 2x | 3x |")
    L.append("|---|---:|---:|---:|---:|---:|")
    L.append("| net Sharpe (playground) | " + " | ".join(fmt(sens[m]) for m in (0.0, 0.5, 1.0, 2.0, 3.0)) + " |")
    L.append("")
    L.append(f"Funding switched off entirely: net Sharpe {fmt(nofund)} (vs {fmt(ps['sharpe'])} with "
             f"funding), so funding is worth {fmt(nofund - ps['sharpe'])} Sharpe to this book.")
    L.append("")
    L.append("| book size | " + " | ".join(f"${k/1e6:,.0f}M" for k in cap) + " |")
    L.append("|---|" + "---:|" * len(cap))
    L.append("| net Sharpe | " + " | ".join(fmt(v) for v in cap.values()) + " |")
    L.append("")
    L.append("![costs and capacity](figures/h9_costs_capacity.png)")
    L.append("")
    L.append(f"Walk-forward consistency (anchored, {config.WF_TEST_WEEKS}-week folds, frozen params): "
             f"positive in {sum(x > 0 for x in fold_ret)}/{len(fold_ret)} folds ({pos_frac:.0%}). "
             f"Fold returns: {', '.join(f'{x:+.1%}' for x in fold_ret)}.")
    L.append("")
    L.append(f"Deflated Sharpe: DSR = {dsr['dsr']:.3f} with K = {k_total} (every backtest in the "
             f"project ledger). Verdict: {dsr['verdict']}.")
    L.append("")
    L.append("## 5. Out-of-sample")
    L.append("")
    L.append(f"- **Vault era {VAULT_START.date()} to {VAULT_END.date()} (previously viewed once in "
             f"Handoff #8, so NOT clean):** net Sharpe {fmt(vs.get('sharpe'))}, total "
             f"{fmt(vs.get('total'), True)}, maxDD {fmt(vs.get('maxdd'), True)}.")
    fwd_tag = ("never viewed; one look, frozen config only" if ITER == 1 else
               "SECOND look: this window was viewed once in iteration 1, so it is no longer clean")
    L.append(f"- **Forward window {FWD_START.date()} to {end.date()} ({fwd_tag}):** net Sharpe {fmt(fs.get('sharpe'))}, total "
             f"{fmt(fs.get('total'), True)}, maxDD {fmt(fs.get('maxdd'), True)}, realized beta "
             f"{fwd_beta:+.3f}, over {fs.get('n_days')} days. BTC over the same window: total "
             f"{fmt(btc_fwd.get('total'), True)}, maxDD {fmt(btc_fwd.get('maxdd'), True)}.")
    L.append(f"  At ~{fs.get('n_days', 0)//7} weekly observations the Sharpe standard error is "
             f"about {np.sqrt(52 / max(fs.get('n_days', 7)//7, 1)):.1f}: this checks for disaster "
             f"and breakage, it cannot certify an edge.")
    L.append("")
    L.append("## 6. Decision rule (pre-registered)")
    L.append("")
    for k, v in checks.items():
        L.append(f"- {'PASS' if v else 'FAIL'}: {k}")
    L.append("")
    L.append(f"**{'USABLE FOR PAPER TRADING' if usable else 'NOT USABLE'}.**")
    L.append("")
    L.append("## 7. Paper-trading protocol and kill rule (written before the first paper book)")
    L.append("")
    L.append("No clean historical holdout remains, so the real out-of-sample test is forward paper "
             "trading. Protocol, fixed now:")
    L.append("")
    L.append(f"1. Every rebalance Monday (cadence: every {pick['cfg']['stride']} weeks) run `make perp && "
             "make book` after the 00:00 UTC close and record the target book.")
    L.append("2. Track the paper book with the same cost and funding model as this backtest; "
             "log every book and the realized P&L in `research/paper_log.csv`.")
    L.append("3. **Kill (stop paper trading, return to research) if any of:** paper drawdown "
             "worse than -15%; 26-week paper Sharpe below -1.0; realized beta to BTC outside "
             "+/-0.25 over any 13 weeks; or a cost-per-turnover more than 1.5x the model.")
    L.append("4. **Graduate (eligible for a capital decision, owner's call) only after** 52 weeks "
             "of paper trading with net Sharpe >= 0.5 and no kill trigger. With ~52 weekly "
             "observations the Sharpe standard error is ~1.0, so even graduation is evidence, "
             "not proof.")
    L.append("")
    L.append("## 8. How to use it")
    L.append("")
    L.append("```bash")
    L.append("make perp            # refresh perp prices + funding, rebuild panels")
    L.append("make book            # today's target book -> research/target_book_<date>.csv")
    L.append("make strategy        # re-run this research (appends to the trials ledger)")
    L.append("```")
    L.append("")
    L.append("The target book is a list of perp weights (fraction of NAV, signed) and dollar "
             "notionals for a chosen book size, plus its ex-ante beta and gross. It is a paper "
             "signal: placing orders, sizing real capital, and venue/margin choices are outside "
             "this project's hard stop.")
    L.append("")
    L.append("## 9. Limitations")
    L.append("")
    L.append("- **Statistics:** one market cycle of perp history; the DSR above is the honest "
             "multiple-testing view, and the forward window is short"
             + (" and, for iteration 2, no longer clean." if ITER == 2 else "."))
    L.append("- **Two iterations:** iteration 2 was designed after seeing iteration 1 fail. "
             "Its changes are mechanism-level (liquidity buffer, cadence), but the act of "
             "iterating is itself a degree of freedom the ledger counts in K.")
    L.append("- **Cost model is a model:** fee and funding are real; spread tiers and the impact "
             "coefficient are standard assumptions, not measured fills. The cost multiplier table "
             "shows how much error the result tolerates.")
    L.append("- **Execution at the daily close** is assumed; real fills slip around it.")
    L.append("- **Single-factor neutrality** (BTC): residual sector/size tilts may remain.")
    L.append("- **Exchange risk:** a single venue (Binance) for data and, notionally, execution.")
    REPORT.write_text("\n".join(L) + "\n")
    print(f"report: {REPORT}")


if __name__ == "__main__":
    main()
