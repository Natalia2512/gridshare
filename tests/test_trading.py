"""Tests for Member 2's real trading module (gridshare/trading.py)."""
import time

import pytest

from gridshare import contract as C
from gridshare.fixtures import FIXTURE_STEP, load_orders, load_policy, load_prosumers
from gridshare.simulation import config_for, load_modules, run_simulation
from gridshare.trading import clear_markets

CFG = config_for("adaptive")
S = FIXTURE_STEP


def ps(pid, surplus=0.0, deficit=0.0, behaviour="conservative"):
    pv = surplus if surplus else 0.0
    demand = deficit if deficit else 0.0
    return C.ProsumerState(prosumer_id=pid, step=S, behaviour=behaviour, pv_kwh=pv, demand_kwh=demand,
                           pv_forecast_kwh=pv, forecast_price=0.15, self_consumed_kwh=0.0,
                           surplus_kwh=surplus, deficit_kwh=deficit)


def sell(pid, q, price, behaviour="conservative"):
    return C.Order(order_id=f"{pid}-S", step=S, prosumer_id=pid, side=C.SIDE_SELL,
                   quantity_kwh=q, limit_price=price, behaviour=behaviour)


def buy(pid, q, price, behaviour="conservative"):
    return C.Order(order_id=f"{pid}-B", step=S, prosumer_id=pid, side=C.SIDE_BUY,
                   quantity_kwh=q, limit_price=price, behaviour=behaviour)


def run(orders, prosumers, policy=None):
    policy = policy or C.Policy(step=S)
    m = clear_markets(S, orders, prosumers, policy, CFG)
    C.validate_market(m, orders, prosumers, policy, S)
    return m


def p2p(m):
    return [t for t in m.transactions if t.market_type == C.MARKET_P2P]


def local(m):
    return [t for t in m.transactions if t.market_type == C.MARKET_LOCAL]


# --------------------------------------------------------------------------- #
# P2P stage
# --------------------------------------------------------------------------- #
def test_fixture_inputs_valid_and_trade_p2p():
    prosumers, orders, policy = load_prosumers(), load_orders(), load_policy()
    m = run(orders, prosumers, policy)
    assert p2p(m)


def test_highest_bid_meets_cheapest_ask_with_partial_fills():
    pros = [ps("A", surplus=3), ps("B", surplus=3), ps("X", deficit=2), ps("Y", deficit=2)]
    orders = [sell("A", 3, 0.10), sell("B", 3, 0.12), buy("X", 2, 0.20), buy("Y", 2, 0.18)]
    m = run(orders, pros)
    trades = [(t.buyer_id, t.seller_id, t.quantity_kwh) for t in p2p(m)]
    assert trades == [("X", "A", 2), ("Y", "A", 1), ("Y", "B", 1)]
    assert p2p(m)[0].price_eur_per_kwh == pytest.approx(0.15)   # midpoint of 0.20 and 0.10


def test_no_trade_exceeds_offer_or_request():
    prosumers, orders = load_prosumers(), load_orders()
    m = run(orders, prosumers)
    cap = {}
    for o in orders:
        cap[(o.prosumer_id, o.side)] = cap.get((o.prosumer_id, o.side), 0) + o.quantity_kwh
    used = {}
    for t in m.transactions:
        if t.seller_id != C.AGGREGATOR_ID and t.market_type == C.MARKET_P2P:
            used[(t.seller_id, C.SIDE_SELL)] = used.get((t.seller_id, C.SIDE_SELL), 0) + t.quantity_kwh
        if t.buyer_id != C.AGGREGATOR_ID and t.market_type == C.MARKET_P2P:
            used[(t.buyer_id, C.SIDE_BUY)] = used.get((t.buyer_id, C.SIDE_BUY), 0) + t.quantity_kwh
    for key, q in used.items():
        assert q <= cap[key] + 1e-6


def test_every_trade_records_quantity_price_counterparty():
    m = run(load_orders(), load_prosumers(), load_policy())
    for t in m.transactions:
        assert t.quantity_kwh > 0 and t.price_eur_per_kwh >= 0
        assert t.buyer_id and t.seller_id and t.buyer_id != t.seller_id


# --------------------------------------------------------------------------- #
# Regulator rules (docs/regulator_spec.md)
# --------------------------------------------------------------------------- #
def test_bonus_makes_more_pairs_compatible():
    pros = [ps("A", surplus=1), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.20), buy("X", 1, 0.18)]
    assert not p2p(run(orders, pros))                                  # 0.18 < 0.20
    m = run(orders, pros, C.Policy(step=S, p2p_bonus_eur_per_kwh=0.03))
    assert len(p2p(m)) == 1                                            # 0.18 >= 0.20 - 0.03
    assert 0.17 - 1e-9 <= p2p(m)[0].price_eur_per_kwh <= 0.18


def test_green_first_wins_price_ties():
    pros = [ps("A", surplus=1), ps("G", surplus=1, behaviour="green"), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.10), sell("G", 1, 0.10, "green"), buy("X", 1, 0.20)]
    assert p2p(run(orders, pros))[0].seller_id == "A"                  # price-only: ID order
    m = run(orders, pros, C.Policy(step=S, priority_rule="green_first"))
    assert p2p(m)[0].seller_id == "G"


def test_banned_prosumer_cannot_trade_p2p_but_is_settled():
    pros = [ps("A", surplus=1), ps("B", surplus=1), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.10), sell("B", 1, 0.15), buy("X", 1, 0.20)]
    m = run(orders, pros, C.Policy(step=S, banned_prosumers=["A"]))
    assert all("A" not in (t.buyer_id, t.seller_id) for t in p2p(m))
    assert p2p(m)[0].seller_id == "B"
    sold_a = sum(t.quantity_kwh for t in m.transactions if t.seller_id == "A")
    assert sold_a == pytest.approx(1.0)                                # via the aggregator


def test_banned_majority():
    pros = [ps(f"S{i}", surplus=1) for i in range(5)] + [ps(f"B{i}", deficit=1) for i in range(5)]
    orders = [sell(f"S{i}", 1, 0.10) for i in range(5)] + [buy(f"B{i}", 1, 0.20) for i in range(5)]
    banned = [f"S{i}" for i in range(4)] + [f"B{i}" for i in range(3)]
    m = run(orders, pros, C.Policy(step=S, banned_prosumers=banned))
    assert [(t.buyer_id, t.seller_id) for t in p2p(m)] == [("B3", "S4")]


# --------------------------------------------------------------------------- #
# Local market (double auction) and grid
# --------------------------------------------------------------------------- #
def test_local_market_matches_remaining_orders_at_their_own_prices():
    # A is banned from P2P; its order still meets X's bid in the local market.
    pros = [ps("A", surplus=1), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.10), buy("X", 1, 0.20)]
    m = run(orders, pros, C.Policy(step=S, banned_prosumers=["A"]))
    loc = local(m)
    assert {(t.buyer_id, t.seller_id) for t in loc} == {(C.AGGREGATOR_ID, "A"), ("X", C.AGGREGATOR_ID)}
    assert all(t.price_eur_per_kwh == pytest.approx(0.15) for t in loc)    # not a fixed tariff
    assert m.residual_import_kwh == 0 and m.residual_export_kwh == 0       # nothing to the grid


def test_local_ranking_highest_bid_lowest_ask():
    pros = [ps("A", surplus=1), ps("B", surplus=1), ps("X", deficit=1), ps("Y", deficit=1)]
    orders = [sell("A", 1, 0.14), sell("B", 1, 0.10), buy("X", 1, 0.16), buy("Y", 1, 0.22)]
    m = run(orders, pros, C.Policy(step=S, banned_prosumers=["A", "B", "X", "Y"]))
    pairs = [t for t in local(m) if t.price_eur_per_kwh not in (CFG.grid_retail_price,
                                                                 CFG.grid_feed_in_price)]
    # Y (0.22) meets B (0.10), then X (0.16) meets A (0.14)
    assert [t.price_eur_per_kwh for t in pairs] == pytest.approx([0.16, 0.16, 0.15, 0.15])


def test_only_unmatched_energy_goes_to_grid():
    pros = [ps("A", surplus=1), ps("X", deficit=3)]
    orders = [sell("A", 1, 0.10), buy("X", 3, 0.20)]
    m = run(orders, pros)
    assert m.residual_import_kwh == pytest.approx(2.0) and m.residual_export_kwh == 0
    grid = [t for t in local(m) if t.price_eur_per_kwh == CFG.grid_retail_price]
    assert len(grid) == 1 and grid[0].quantity_kwh == pytest.approx(2.0)


def test_prices_that_never_cross_settle_at_grid_tariffs():
    pros = [ps("A", surplus=1), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.25), buy("X", 1, 0.12)]
    m = run(orders, pros)
    assert not p2p(m)
    prices = {(t.buyer_id, t.seller_id): t.price_eur_per_kwh for t in local(m)}
    assert prices[("X", C.AGGREGATOR_ID)] == CFG.grid_retail_price
    assert prices[(C.AGGREGATOR_ID, "A")] == CFG.grid_feed_in_price
    assert m.residual_import_kwh == 0 and m.residual_export_kwh == 0   # aggregator nets them


def test_quantity_not_in_an_order_is_still_settled():
    pros = [ps("A", surplus=2), ps("X", deficit=1)]
    orders = [sell("A", 1, 0.10), buy("X", 1, 0.20)]     # A keeps 1 kWh out of the market
    m = run(orders, pros)
    assert m.residual_export_kwh == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# Edge cases (week 4)
# --------------------------------------------------------------------------- #
def test_no_sellers():
    pros = [ps("X", deficit=1), ps("Y", deficit=2)]
    m = run([buy("X", 1, 0.2), buy("Y", 2, 0.2)], pros)
    assert not p2p(m) and m.residual_import_kwh == pytest.approx(3.0)


def test_no_buyers():
    pros = [ps("A", surplus=1)]
    m = run([sell("A", 1, 0.1)], pros)
    assert not p2p(m) and m.residual_export_kwh == pytest.approx(1.0)


def test_one_buyer_many_sellers():
    pros = [ps(f"S{i}", surplus=0.5) for i in range(4)] + [ps("X", deficit=1.2)]
    orders = [sell(f"S{i}", 0.5, 0.10 + i / 100) for i in range(4)] + [buy("X", 1.2, 0.20)]
    m = run(orders, pros)
    assert [t.seller_id for t in p2p(m)] == ["S0", "S1", "S2"]
    assert sum(t.quantity_kwh for t in p2p(m)) == pytest.approx(1.2)


def test_no_orders_at_all():
    m = run([], [ps("A"), ps("X")])
    assert m.transactions == [] and m.residual_import_kwh == 0


def test_deterministic():
    a = clear_markets(S, load_orders(), load_prosumers(), load_policy(), CFG)
    b = clear_markets(S, load_orders(), load_prosumers(), load_policy(), CFG)
    assert a == b


def test_speed_100_agents():
    prosumers, orders, policy = load_prosumers(), load_orders(), load_policy()
    t0 = time.perf_counter()
    for _ in range(20):
        clear_markets(S, orders, prosumers, policy, CFG)
    assert (time.perf_counter() - t0) / 20 < 0.1


def test_real_module_is_loaded_and_full_run_passes():
    _, _, sources = load_modules()
    assert sources["trading"].startswith("real")
    for scenario in ("baseline", "fixed", "adaptive", "pv_shortage"):
        r = run_simulation(config_for(scenario))
        assert r.chain_valid and r.all_trades_on_chain and r.energy_balance_ok


def test_local_market_uses_each_prosumers_local_price():
    """Contract 1.2: the local auction ranks the prosumers' own local prices."""
    import dataclasses
    from gridshare import contract as C
    from gridshare.trading import clear_markets
    cfg = C.SimConfig()
    ps = [C.ProsumerState("S1", 0, "conservative", 2.0, 0.0, 2.0, 0.2, 0.0, 2.0, 0.0),
          C.ProsumerState("B1", 0, "conservative", 0.0, 2.0, 0.0, 0.2, 0.0, 0.0, 2.0)]
    # P2P prices do not cross (ask 0.22 > bid 0.18) but local prices do (0.15 <= 0.25)
    orders = [C.Order("s", 0, "S1", "SELL", 2.0, 0.22, "conservative", local_limit_price=0.15),
              C.Order("b", 0, "B1", "BUY", 2.0, 0.18, "conservative", local_limit_price=0.25)]
    m = clear_markets(0, orders, ps, C.Policy(0), cfg)
    C.validate_market(m, orders, ps, C.Policy(0), 0)
    assert not [t for t in m.transactions if t.market_type == "P2P"]
    legs = [t for t in m.transactions if t.market_type == "LOCAL"]
    assert len(legs) == 2 and all(t.price_eur_per_kwh == pytest.approx(0.20) for t in legs)
    assert m.residual_import_kwh == 0 and m.residual_export_kwh == 0
    # without local prices the same orders go to the grid tariffs
    plain = [dataclasses.replace(o, local_limit_price=None) for o in orders]
    m2 = clear_markets(0, plain, ps, C.Policy(0), cfg)
    assert {t.price_eur_per_kwh for t in m2.transactions} == {cfg.grid_retail_price, cfg.grid_feed_in_price}
