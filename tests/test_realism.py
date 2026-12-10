"""Handoff #9 tests: the net-of-everything simulator charges what it claims to."""

import numpy as np
import pandas as pd
import pytest

from xmom import realism


def panels(n=20, cols=("BTC", "A", "B"), price=100.0):
    idx = pd.date_range("2024-01-01", periods=n, freq="D")  # a Monday
    close = pd.DataFrame(price, index=idx, columns=list(cols))
    uni = pd.DataFrame(True, index=idx, columns=list(cols))
    adv = pd.DataFrame(5e9, index=idx, columns=list(cols))      # deep: tier 0.5 bp
    vol = pd.DataFrame(0.0, index=idx, columns=list(cols))      # zero vol: no impact
    beta = pd.DataFrame(1.0, index=idx, columns=list(cols))
    fund = pd.DataFrame(0.0, index=idx, columns=list(cols))
    return idx, close, uni, adv, vol, beta, fund


def test_long_pays_positive_funding_short_receives():
    idx, close, uni, adv, vol, beta, fund = panels()
    beta[:] = 0.0                       # no hedge so the legs stay as set
    fund["A"] = 0.001
    fund["B"] = 0.001
    tgt = pd.DataFrame({"BTC": [0.0], "A": [0.5], "B": [-0.5]}, index=[idx[0]])
    r = realism.simulate(close, tgt, uni, adv, vol, beta, fund)
    # long 0.5 pays 0.0005, short 0.5 receives 0.0005: net zero each day
    assert r.funding.iloc[1:].abs().max() == pytest.approx(0.0, abs=1e-15)
    tgt2 = pd.DataFrame({"BTC": [0.0], "A": [0.5], "B": [0.0]}, index=[idx[0]])
    r2 = realism.simulate(close, tgt2, uni, adv, vol, beta, fund)
    assert r2.funding.iloc[1] == pytest.approx(0.0005)
    assert r2.net.iloc[1] == pytest.approx(-0.0005)


def test_trade_cost_is_fee_plus_spread_when_no_impact():
    idx, close, uni, adv, vol, beta, fund = panels()
    beta[:] = 0.0
    days = [idx[0], idx[7]]
    tgt = pd.DataFrame({"BTC": [0.0, 0.0], "A": [0.5, 0.0], "B": [0.0, 0.5]}, index=days)
    r = realism.simulate(close, tgt, uni, adv, vol, beta, fund)
    expected = 1.0 * (realism.FEE + 0.00005)          # traded notional 1.0 on day 7
    assert r.costs.loc[idx[7]] == pytest.approx(expected)
    assert r.turnover.loc[idx[7]] == pytest.approx(0.5)
    assert r.costs.drop(idx[7]).abs().max() == 0.0     # inception and quiet days free


def test_no_free_retruing_between_rebalances():
    idx, close, uni, adv, vol, beta, fund = panels(n=10)
    beta[:] = 0.0
    close["A"] = 100.0 * 1.01 ** np.arange(10)         # A drifts up
    tgt = pd.DataFrame({"BTC": [0.0], "A": [0.5], "B": [-0.5]}, index=[idx[0]])
    r = realism.simulate(close, tgt, uni, adv, vol, beta, fund)
    assert r.turnover.iloc[1:].sum() == 0.0            # weights drift, nothing traded
    assert r.weights["A"].iloc[-1] > 0.5               # winner's weight grew


def test_band_suppresses_small_trades_and_hedge_resolves():
    idx, close, uni, adv, vol, beta, fund = panels()
    beta["A"], beta["B"] = 1.5, 0.5
    days = [idx[0], idx[7]]
    tgt = pd.DataFrame({"BTC": [0.0, 0.0], "A": [0.10, 0.102], "B": [-0.10, -0.10]}, index=days)
    r = realism.simulate(close, tgt, uni, adv, vol, beta, fund, band=0.005)
    w = r.weights.loc[idx[7]]
    assert w["A"] == pytest.approx(0.10)               # 0.2% gap < 0.5% band: no trade
    book_beta = w["A"] * 1.5 + w["B"] * 0.5 + w["BTC"] * 1.0
    assert book_beta == pytest.approx(0.0, abs=1e-12)  # hedge re-solved


def test_universe_exit_forces_sale_and_rehedges():
    idx, close, uni, adv, vol, beta, fund = panels()
    beta["A"], beta["B"] = 1.0, 1.0
    tgt = pd.DataFrame({"BTC": [0.0], "A": [0.2], "B": [0.1]}, index=[idx[0]])
    uni.loc[idx[3]:, "A"] = False
    r = realism.simulate(close, tgt, uni, adv, vol, beta, fund)
    w = r.weights.loc[idx[3]]
    assert w["A"] == 0.0
    assert w["BTC"] == pytest.approx(-0.1)             # hedges only what is left


def test_impact_grows_with_book_size():
    idx, close, uni, adv, vol, beta, fund = panels()
    beta[:] = 0.0
    vol[:] = 0.05
    adv[:] = 2e7
    days = [idx[0], idx[7]]
    tgt = pd.DataFrame({"BTC": [0.0, 0.0], "A": [0.3, 0.0], "B": [0.0, 0.3]}, index=days)
    small = realism.simulate(close, tgt, uni, adv, vol, beta, fund, aum=1e6).costs.sum()
    big = realism.simulate(close, tgt, uni, adv, vol, beta, fund, aum=1e8).costs.sum()
    assert big > small * 3


# --- iteration 2: hysteresis universe ------------------------------------------

def test_hysteresis_stops_boundary_flicker():
    from xmom import universe as U
    idx = pd.date_range("2024-01-01", periods=8, freq="D")
    adv = pd.DataFrame({"A": [5, 12, 9, 11, 7, 9, 4, 12]}, index=idx, dtype=float)
    listed = pd.DataFrame(True, index=idx, columns=["A"])
    m = U.hysteresis_universe(adv, listed, entry=10, exit=6)["A"].tolist()
    # in at 12, stays through 9/11/7/9 (all >= 6), out at 4, back in at 12
    assert m == [False, True, True, True, True, True, False, True]
    single = (adv["A"] >= 10).tolist()
    assert sum(a != b for a, b in zip(single, single[1:])) > sum(a != b for a, b in zip(m, m[1:]))


def test_hysteresis_is_point_in_time():
    from xmom import universe as U
    rng = np.random.default_rng(1)
    idx = pd.date_range("2024-01-01", periods=60, freq="D")
    adv = pd.DataFrame(rng.uniform(0, 20, (60, 4)), index=idx, columns=list("ABCD"))
    listed = pd.DataFrame(True, index=idx, columns=list("ABCD"))
    full = U.hysteresis_universe(adv, listed, 10, 5)
    for t in idx[::7]:
        part = U.hysteresis_universe(adv.loc[:t], listed.loc[:t], 10, 5)
        assert full.loc[t].equals(part.loc[t])


# --- paper trading: books and kill rule ----------------------------------------

def test_load_books_roundtrip(tmp_path):
    from xmom import paper
    for d, wa in (("2026-12-21", 0.10), ("2027-01-04", -0.05)):
        (tmp_path / f"book_{d}.csv").write_text(
            "# PAPER SIGNAL, NOT AN ORDER\nasset,perp,side,weight\n"
            f"A,AUSDT,X,{wa}\nBTC,BTCUSDT,X,-0.02\n")
    t = paper.load_books(tmp_path)
    assert list(t.index) == [pd.Timestamp("2026-12-21"), pd.Timestamp("2027-01-04")]
    assert t.loc["2027-01-04", "A"] == pytest.approx(-0.05)


def test_kill_rule_fires_on_drawdown_and_beta():
    from xmom import paper
    idx = pd.date_range("2026-01-01", periods=200, freq="D")
    rng = np.random.default_rng(0)
    m = pd.Series(rng.normal(0, 0.03, 200), index=idx)
    calm = pd.Series(rng.normal(0.0005, 0.005, 200), index=idx)
    k = paper.kill_check(calm, m)
    assert not k["killed"]
    crash = calm.copy()
    crash.iloc[100:110] = -0.03                          # ~-26% drawdown
    assert paper.kill_check(crash, m)["drawdown"][1]
    leaky = 0.6 * m + calm                               # beta ~0.6 to the market
    assert paper.kill_check(leaky, m)["beta_13w"][1]
