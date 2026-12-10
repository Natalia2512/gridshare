"""Member 1 model integrated in the simulator (prosumer.py, decision.py)."""
import dataclasses

import pytest

from gridshare import contract as C
from gridshare import decision as D
from gridshare import prosumer as P
from gridshare import prosumer_model as PM
from gridshare.simulation import config_for, load_modules, run_simulation

CFG = config_for("adaptive")


def states(step, cfg=CFG):
    return P.simulate_step(step, cfg.seed, None, cfg)


def test_real_modules_are_used():
    _, _, sources = load_modules()
    assert sources["prosumer"].startswith("real") and sources["decision"].startswith("real")


@pytest.mark.parametrize("step", list(range(24)) + [30, 47])
def test_100_valid_states_every_hour(step):
    C.validate_prosumers(states(step), 100, step)


def test_community_mix_and_reproducibility():
    com = PM.generate_community(100, 42)
    assert com == PM.generate_community(100, 42)
    assert com != PM.generate_community(100, 7)
    assert {p.archetype for p in com} == set(PM.ARCHETYPES)
    assert {p.behavior for p in com} == set(C.BEHAVIOUR_TYPES)
    owners = [p for p in com if p.pv_capacity_kw > 0]
    assert 0.3 * len(com) < len(owners) < 0.7 * len(com)
    assert all(1.5 <= p.pv_capacity_kw <= 4.0 for p in owners)


def test_daily_demand_matches_archetype():
    com = {p.prosumer_id: p for p in PM.generate_community(100, 42)}
    day = {pid: 0.0 for pid in com}
    for h in range(24):
        for s in states(h):
            day[s.prosumer_id] += s.demand_kwh
    for pid, total in day.items():
        assert total == pytest.approx(com[pid].daily_consumption_kwh, abs=1e-3)


def test_no_pv_at_night_and_forecast_close_to_reality():
    assert sum(s.pv_kwh for s in states(2)) == 0
    noon = states(12)
    for s in noon:
        if s.pv_kwh > 0:
            assert abs(s.pv_forecast_kwh - s.pv_kwh) <= 0.1 * s.pv_kwh + 1e-6
    assert all(0.10 < s.forecast_price < 0.30 for s in noon)


def test_pv_shortage_reduces_each_household_40_to_60_percent():
    full = {s.prosumer_id: s.pv_kwh for s in states(12)}
    low = {s.prosumer_id: s.pv_kwh for s in states(12, config_for("pv_shortage"))}
    for pid, v in full.items():
        if v > 0:
            assert 0.4 - 1e-9 <= 1 - low[pid] / v <= 0.6 + 1e-9


def test_member1_price_rules():
    assert D.calculate_limit_price("conservative", "BUY", 0.20) == pytest.approx(0.18)
    assert D.calculate_limit_price("aggressive", "SELL", 0.20) == pytest.approx(0.18)
    assert D.calculate_limit_price("green", "SELL", 0.20) == pytest.approx(0.19)
    assert D.make_decision("X", 0, 5.0, 3.0, 0.2, "green").side == "SELL"
    assert D.make_decision("X", 0, 1.0, 3.0, 0.2, "green").side == "BUY"
    assert D.make_decision("X", 0, 3.0, 3.0, 0.2, "green").side == D.NO_TRADE
    with pytest.raises(ValueError):
        D.calculate_limit_price("green-oriented", "BUY", 0.2)


@pytest.mark.parametrize("step", [8, 12, 17, 20])
def test_orders_respect_contract_and_reality(step):
    ps = states(step)
    orders = D.decide_orders(step, ps, CFG)
    C.validate_orders(orders, ps, step)
    by = {p.prosumer_id: p for p in ps}
    for o in orders:
        p = by[o.prosumer_id]
        expected = "SELL" if p.pv_forecast_kwh > p.demand_kwh else "BUY"
        assert o.side == expected                                 # decided from the forecast
        assert CFG.grid_feed_in_price <= o.limit_price <= CFG.grid_retail_price
        if o.side == "BUY":                                       # local price moves towards retail
            assert o.limit_price <= o.local_limit_price <= CFG.grid_retail_price
        else:                                                     # ... or towards feed-in
            assert CFG.grid_feed_in_price <= o.local_limit_price <= o.limit_price


def test_forecast_side_mismatch_places_no_order():
    p = states(12)[0]
    wrong = dataclasses.replace(p, pv_forecast_kwh=p.demand_kwh + 5, pv_kwh=0.0,
                                self_consumed_kwh=0.0, surplus_kwh=0.0, deficit_kwh=p.demand_kwh)
    assert D.decide_orders(12, [wrong], CFG) == []


@pytest.mark.parametrize("scenario", ["baseline", "fixed", "adaptive", "pv_shortage"])
def test_full_run_with_member1_model(scenario):
    r = run_simulation(config_for(scenario))
    assert r.chain_valid and r.all_trades_on_chain and r.energy_balance_ok
    assert r.module_sources["prosumer"].startswith("real")
    assert sum(m.tradable_kwh for m in r.metrics) > 50          # there is something to trade


def test_regulator_still_changes_trading():
    base = run_simulation(config_for("baseline"))
    fixed = run_simulation(config_for("fixed"))
    assert sum(m.p2p_kwh for m in fixed.metrics) > sum(m.p2p_kwh for m in base.metrics)
