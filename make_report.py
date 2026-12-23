"""
make_report.py  -  build the write-up from research/v2/ so no number is typed by hand.

    python make_report.py     # report/index.html, report/*.png (README charts), report/report.pdf
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from xmom import config

V2, OUT = config.REPO_ROOT / "research" / "v2", config.REPO_ROOT / "report"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
BLUE, RED, GREY, INK = "#0a5cff", "#e6261f", "#9aa0a8", "#111418"
NAMES = {"trend": "Trend", "carry": "Carry", "flow": "Order flow", "lowvol": "Low volatility"}
BUCKETS = ["Under $50M", "$50-150M", "$150-600M", "Over $600M"]
HORIZONS = [0, 1, 10, 60, 300]


def collect() -> tuple[dict, dict]:
    r = json.loads((V2 / "results.json").read_text())
    d = pd.read_csv(V2 / "daily.csv", index_col="date", parse_dates=True)
    eq = (1 + d["net"]).cumprod()
    btc = (1 + d["btc"] * d["net"].std() / d["btc"].std()).cumprod()
    wk = eq.index[::7].union([eq.index[-1]])
    m = pd.read_csv(config.REPO_ROOT / "research" / "microstructure.csv")
    m["b"] = pd.cut(m["adv"], [0, 50e6, 150e6, 600e6, 1e13], labels=BUCKETS)
    g = m.groupby("b", observed=True)
    pl = pd.read_csv(V2 / "placebo.csv")
    data = {
        "dates": [str(x.date()) for x in wk], "eq": eq[wk].round(4).tolist(), "btc": btc[wk].round(4).tolist(),
        "dd": (eq / eq.cummax() - 1).rolling(7, min_periods=1).min()[wk].round(4).tolist(), "split": "2025-01-01",
        "signals": [{"n": NAMES[k], "dev": v["dev"]["sharpe"], "test": v["test"]["sharpe"]}
                    for k, v in r["signals"].items()]
                   + [{"n": "Combined", "dev": r["combined"]["dev"]["sharpe"],
                       "test": r["combined"]["test"]["sharpe"]}],
        "markout": [{"n": b, "v": [round(float(g[f"markout_{h}s_bps"].median()[b]), 2) for h in HORIZONS]}
                    for b in BUCKETS],
        "placebo": pl["full"].round(3).tolist(), "real": r["combined"]["full"]["sharpe"],
        "years": [{"y": y, **{k: round(v[k], 4) for k in ("net", "price", "funding", "cost")}}
                  for y, v in r["by_year"].items()],
    }
    c, s = r["combined"], r["sensitivity"]
    hs = g["half_spread_bps"].median()
    f = lambda x, n=2: f"{x:.{n}f}".replace("-", "\u2212")
    p = lambda x, n=0: f"{x * 100:.{n}f}%".replace("-", "\u2212")
    t = lambda k, per="test", mm="sharpe": s[k][per][mm]
    fac = r["factors"]
    words = {
        "ASOF": pd.Timestamp(r["as_of"]).strftime("%-d %B %Y"), "TRIALS": str(r["trials"]),
        "T_SR": f(c["test"]["sharpe"]), "D_SR": f(c["dev"]["sharpe"]), "F_SR": f(c["full"]["sharpe"]),
        "T_LO": f(r["ci90"]["test"][0]), "T_HI": f(r["ci90"]["test"][1]),
        "T_TOT": p(c["test"]["total"]), "T_DD": p(c["test"]["max_dd"], 1), "D_DD": p(c["dev"]["max_dd"], 1),
        "F_DD": p(c["full"]["max_dd"], 1), "F_VOL": p(c["full"]["vol"], 1), "T_VOL": p(c["test"]["vol"], 1),
        "D_VOL": p(c["dev"]["vol"], 1), "D_ANN": p(c["dev"]["ann_return"], 1), "T_ANN": p(c["test"]["ann_return"], 1),
        "F_ANN": p(c["full"]["ann_return"], 1), "BTC_TOT": p(r["btc"]["test"]["total"]),
        "BTC_DD": p(r["btc"]["test"]["max_dd"]), "TURN": f(c["full"]["turnover"], 0),
        "COST_YR": p(c["full"]["cost"], 1), "FUND_YR": p(c["full"]["funding"], 1), "FUND_T": p(c["test"]["funding"], 1),
        "COST_BPS": f(-d["cost"].sum() / (2 * d["turnover"].sum()) * 1e4, 0),
        "DSR": f(r["deflated_sharpe"]["full"]), "NAMES": f(r["exposure"]["names"], 0),
        "MAXNAME": p(r["exposure"]["max_name"], 1), "GROSS": f(r["exposure"]["gross"]),
        "BTC_BETA_T": f(fac["test"]["betas"]["BTC"][0]), "ALT_BETA_T": f(fac["test"]["betas"]["ALT_minus_BTC"][0]),
        "ALPHA_T": p(fac["test"]["alpha_ann"], 1), "ALPHA_TT": f(fac["test"]["alpha_t"], 1),
        "ALPHA_F": p(fac["full"]["alpha_ann"], 1), "ALPHA_FT": f(fac["full"]["alpha_t"], 1),
        "TILT": p(1 - fac["test"]["alpha_ann"] / c["test"]["ann_return"]),
        "NOFUND_T": f(r["checks"]["no funding at all"]["test"]),
        "CAP_T": f(r["checks"]["funding capped at 0.3% a day"]["test"]),
        "LATE_T": f(r["checks"]["funding earned one day late"]["test"]),
        "NOTREND_T": f(t("without_trend/base")), "NOFLOW_T": f(t("without_flow/base")),
        "PL_MEAN": f(pl["full"].mean()), "PL_BEST": f(pl["full"].max()), "PL_N": str(len(pl)),
        "PL_FBEAT": str(int((pl["full"] >= c["full"]["sharpe"]).sum())),
        "PL_TBEAT": str(int((pl["test"] >= c["test"]["sharpe"]).sum())),
        "TRADES": f"{m['trades'].sum() / 1e6:.0f} million", "COINDAYS": str(len(m)),
        "HS_HI": f(hs.iloc[0], 1), "HS_LO": f(hs.iloc[-1]),
        "MK10": f(-float(np.median([x["v"][2] for x in data["markout"]])), 1),
        "Y26P": p(r["by_year"]["2026"]["price"], 1), "Y26F": p(r["by_year"]["2026"]["funding"], 1),
        "CARRY_F": p(r["signals"]["carry"]["test"]["funding"]),
        "LOWV_F": p(-r["signals"]["lowvol"]["test"]["funding"]),
        "WORST_D": p(min(r["worst_days"].values()), 1),
        "MONTHS": p(((1 + d["net"]).resample("ME").prod() > 1).mean()),
        "WORST_M": p((1 + d["net"]).resample("ME").prod().min() - 1, 1),
    }
    assert words["PL_FBEAT"] == "0", "template says no placebo beat the strategy"
    rows = [("As designed", "combined/base"), ("Trade a day later still", "combined/delay2"),
            ("Trading costs doubled", "combined/cost2"), ("Trade twice as fast", "combined/kappa_x2"),
            ("Trade half as fast", "combined/kappa_half"), ("Coins above $10M a day", "entry_10M/base"),
            ("Coins above $50M a day", "entry_50M/base"), ("Coins above $100M a day", "entry_100M/base"),
            ("Without order flow", "without_flow/base"), ("Without trend", "without_trend/base"),
            ("Without carry", "without_carry/base"), ("Without low volatility", "without_lowvol/base")]
    words["SENS"] = "".join(f"<tr><td>{n}</td><td>{f(t(k, 'dev'))}</td><td>{f(t(k))}</td></tr>" for n, k in rows)
    aums = [("$1M", "aum_1M"), ("$10M", "combined"), ("$50M", "aum_50M"), ("$100M", "aum_100M"),
            ("$250M", "aum_250M"), ("$500M", "aum_500M")]
    money = {"$1M": 1, "$10M": 10, "$50M": 50, "$100M": 100, "$250M": 250, "$500M": 500}
    words["CAPACITY"] = "".join(
        f"<tr><td>{n}</td><td>{f(t(k + '/base', 'full'))}</td><td>{p(t(k + '/base', 'full', 'ann_return'), 1)}</td>"
        f"<td>${money[n] * t(k + '/base', 'full', 'ann_return'):.1f}M</td></tr>" for n, k in aums)
    return data, words


def pngs(D: dict) -> None:
    plt.rcParams.update({"font.family": ["Helvetica Neue", "Arial"], "font.size": 11, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#c9ccd1", "text.color": INK,
                         "axes.labelcolor": "#555b63", "xtick.color": "#555b63", "ytick.color": "#555b63",
                         "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlesize": 13})
    x = pd.to_datetime(D["dates"])
    split = pd.Timestamp(D["split"])
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 6.2), sharex=True, height_ratios=[3, 1])
    a.plot(x, D["eq"], color=BLUE, lw=2.4)
    a.plot(x, D["btc"], color=GREY, lw=1.4)
    a.set_yscale("log")
    a.set_yticks([1, 1.5, 2, 3], ["1.0", "1.5", "2.0", "3.0"])
    a.minorticks_off()
    a.set_title("Growth of $1, net of fees, spread, impact and funding")
    a.annotate("Strategy", (x[-1], D["eq"][-1]), xytext=(6, 0), textcoords="offset points", color=BLUE,
               weight="bold", va="center")
    a.annotate("Bitcoin at the\nsame volatility", (x[-1], D["btc"][-1]), xytext=(6, 0),
               textcoords="offset points", color="#6b7178", va="center")
    b.fill_between(x, np.array(D["dd"]) * 100, color=BLUE, alpha=.25, lw=0)
    b.set_title("Drawdown, %", fontsize=11)
    for ax in (a, b):
        ax.axvspan(split, x[-1], color="#eef3ff", zorder=0)
        ax.grid(axis="y", color="#eceef1")
    a.text(split + pd.Timedelta(days=12), 0.97, "Test period", transform=a.get_xaxis_transform(), va="top",
           color="#3a5fb0")
    fig.subplots_adjust(right=.86, hspace=.22)
    fig.savefig(OUT / "equity.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 3.7))
    a.hist(D["placebo"], bins=24, color="#c3c8d0")
    a.axvline(D["real"], color=BLUE, lw=2.6)
    a.text(D["real"] - .04, a.get_ylim()[1] * .95, "Strategy", color=BLUE, weight="bold", ha="right", va="top")
    a.set_title("Net Sharpe of 120 scrambled-signal runs")
    a.set_yticks([])
    a.spines["left"].set_visible(False)
    shades = ["#0a5cff", "#4f8bff", "#93b6ff", "#5d6570"]
    for c, k in zip(shades, D["markout"]):
        b.plot(range(5), k["v"], marker="o", ms=4, lw=2, color=c, label=k["n"])
    b.axhline(0, color="#9aa0a8", lw=1)
    b.set_xticks(range(5), ["fill", "1 s", "10 s", "1 min", "5 min"])
    b.set_title("What a passive fill is worth, bps before fees")
    b.legend(frameon=False, fontsize=9, title="Daily volume", title_fontsize=9)
    fig.tight_layout(w_pad=3)
    fig.savefig(OUT / "checks.png", dpi=160)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    data, words = collect()
    html = (OUT / "template.html").read_text()
    for k, v in words.items():
        html = html.replace("{{" + k + "}}", v)
    assert "{{" not in html.replace("{{DATA}}", ""), html[html.replace("{{DATA}}", "").find("{{"):][:60]
    (OUT / "index.html").write_text(html.replace("{{DATA}}", json.dumps(data)))
    pngs(data)
    (V2 / "summary.json").write_text(json.dumps({k: v for k, v in words.items() if "<" not in v}, indent=1,
                                                ensure_ascii=False))
    if CHROME.exists():
        subprocess.run([str(CHROME), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        "--virtual-time-budget=8000", f"--print-to-pdf={OUT / 'report.pdf'}",
                        (OUT / "index.html").as_uri()], check=True, capture_output=True, timeout=90)
    print("wrote", ", ".join(sorted(q.name for q in OUT.iterdir())))


if __name__ == "__main__":
    main()
