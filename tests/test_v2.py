"""v2 book and simulator: neutrality, caps, timing, accounting."""

import numpy as np
import pandas as pd
import pytest

from xmom import book, costs, neutral, simulate


@pytest.fixture(scope="module")
def panel():
    rng = np.random.default_rng(3)
    idx = pd.date_range("2022-01-01", periods=260, freq="D")
    cols = ["BTC"] + [f"C{i}" for i in range(24)]
    mkt = rng.normal(0, 0.03, 260)
    beta = np.r_[1.0, rng.uniform(0.5, 1.8, 24)]
    r = mkt[:, None] * beta + rng.normal(0, 0.03, (260, 25)) * np.r_[0.0, np.ones(24)]
    df = lambda a: pd.DataFrame(a, index=idx, columns=cols)
    close = df(100 * np.exp(np.cumsum(r, axis=0)))
    return {"close": close, "adv": df(np.full((260, 25), 5e8)), "vol": df(np.full((260, 25), 0.04)),
            "funding": df(rng.normal(1e-4, 3e-4, (260, 25))), "flow": df(rng.normal(0, 0.02, (260, 25)))}


def everything(P):
    return pd.DataFrame(True, index=P["close"].index, columns=P["close"].columns)


def test_desired_book_is_neutral_and_capped(panel):
    W = book.desired_book(panel, everything(panel))
    beta = neutral.precompute_risk(panel["close"])["betas"]
    last = W.iloc[-60:]
    assert last.abs().sum(axis=1).min() > 0.3
    assert last.sum(axis=1).abs().max() < 0.02
    assert (last * beta).sum(axis=1).abs().max() < 0.02
    assert last.abs().max().max() <= book.NAME_CAP + 1e-12


def test_liquidity_cap_binds_for_large_books(panel):
    W = book.desired_book(panel, everything(panel), aum=1e9)       # 1% of $500M = 0.5% NAV
    assert W.abs().max().max() <= 0.005 + 1e-12


def test_desired_book_cannot_see_the_future(panel):
    full = book.desired_book(panel, everything(panel))
    cut = 200
    bent = {k: v.copy() for k, v in panel.items()}
    for v in bent.values():
        v.iloc[cut + 1:] = v.iloc[cut + 1:] * 3 + 0.01
    alt = book.desired_book(bent, everything(panel))
    pd.testing.assert_frame_equal(full.iloc[:cut + 1], alt.iloc[:cut + 1])


def flat(n=30):
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    df = lambda v: pd.DataFrame(v, index=idx, columns=["BTC", "A"])
    return {"close": df(100.0), "adv": df(1e8), "vol": df(0.04), "funding": df(0.0)}, df(0.0)


def test_execution_waits_a_day_then_closes_kappa_of_the_gap():
    P, D = flat()
    D.loc[D.index[5]:, "A"] = 0.04
    r = simulate.simulate(P, D, P["close"].index[0], kappa=0.25, delay=1)
    assert r.weights["A"].iloc[5] == 0.0
    assert r.weights["A"].iloc[6] == pytest.approx(0.01, rel=1e-4)
    assert r.weights["A"].iloc[7] == pytest.approx(0.0175, rel=1e-3)


def test_cost_and_funding_arithmetic():
    P, D = flat()
    P["funding"].loc[:, "A"] = 0.001
    D["A"] = -0.04
    r = simulate.simulate(P, D, P["close"].index[0], kappa=1.0, delay=0, aum=1e7)
    rate = costs.cost_rate(np.array([0.04e7]), np.array([1e8]), np.array([0.04]))[0]
    assert r.cost.iloc[0] == pytest.approx(0.04 * rate)
    assert r.funding.iloc[1] == pytest.approx(-0.04 * 0.001)        # the short is paid
    assert r.net.iloc[1] > 0


def test_delisted_contract_is_closed():
    P, D = flat()
    P["close"].loc[P["close"].index[15]:, "A"] = np.nan
    D["A"] = 0.04
    r = simulate.simulate(P, D, P["close"].index[0], kappa=1.0, delay=0)
    assert r.weights["A"].iloc[14] == pytest.approx(0.04) and (r.weights["A"].iloc[15:] == 0).all()


def test_impact_follows_square_root_law():
    a = np.array([1e8])
    base = costs.FEE + costs.half_spread(a)
    imp = lambda q: costs.cost_rate(np.array([q]), a, np.array([0.05])) - base
    assert (imp(4e6) / imp(1e6))[0] == pytest.approx(2.0)
