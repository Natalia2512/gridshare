"""Member 1 - prosumers, forecasts and self-balancing for the simulator.

Contract entry point: simulate_step(step, seed, prev_state, config)
returns one ProsumerState per household for that hour.

The household model (archetypes, PV, behaviours) is Member 1's, in
gridshare/prosumer_model.py; the forecasts are in gridshare/forecast.py.
This module only turns them into the contract format (integration: Member 4).

* 1 step = 1 hour; step 24, 48, ... start a new day with the same households
  and fresh forecast errors (day 0 reproduces Member 1's original run exactly).
* Self-balancing: each household first covers its own demand with its own PV;
  what is left is its surplus or deficit.
* PV shortage (config.pv_scale < 1): Member 1's stress test. Each household
  loses a random share of its PV, drawn around 1 - pv_scale (+-10 points);
  pv_scale = 0.5 gives Member 1's original 40-60 % reduction.
"""
from __future__ import annotations

import random
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from .contract import ProsumerState, SimConfig
from .forecast import generate_price_forecast, generate_pv_forecast
from .prosumer_model import (HOURS, Prosumer, generate_community, generate_load_profile,
                             generate_pv_profile, self_balance)

DEC = 6   # decimals kept for kWh values


def pv_reductions(community: List[Prosumer], seed: int, pv_scale: float) -> Dict[str, float]:
    """Share of PV lost by each household (0 = no shortage)."""
    if pv_scale >= 1.0:
        return {p.prosumer_id: 0.0 for p in community}
    centre = 1.0 - pv_scale
    rng = random.Random(seed)
    return {p.prosumer_id: min(1.0, max(0.0, rng.uniform(centre - 0.1, centre + 0.1)))
            for p in community}


@lru_cache(maxsize=64)
def _day(n_prosumers: int, seed: int, day: int, pv_scale: float) -> Tuple[Tuple, ...]:
    """All households x 24 hours for one day:
    tuple per household of (prosumer, load[24], pv[24], pv_forecast[24]), plus prices."""
    community = generate_community(n_prosumers, seed)
    rng = random.Random(seed if day == 0 else seed * 1000 + day)
    prices = generate_price_forecast(rng)
    cuts = pv_reductions(community, seed, pv_scale)
    scale_up = pv_scale if pv_scale > 1.0 else 1.0
    rows = []
    for p in community:
        load = generate_load_profile(p)
        pv = generate_pv_profile(p)
        pv_fc = generate_pv_forecast(p, rng)
        keep = (1.0 - cuts[p.prosumer_id]) * scale_up
        rows.append((p, tuple(load), tuple(x * keep for x in pv), tuple(x * keep for x in pv_fc)))
    return tuple(rows), tuple(prices)


def simulate_step(step: int, seed: int, prev_state: Optional[List[ProsumerState]],
                  config: SimConfig) -> List[ProsumerState]:
    rows, prices = _day(config.n_prosumers, seed, step // HOURS, float(config.pv_scale))
    hour = step % HOURS
    out: List[ProsumerState] = []
    for p, load, pv, pv_fc in rows:
        demand = round(load[hour], DEC)
        gen = round(pv[hour], DEC)
        _, surplus, deficit = self_balance(gen, demand)
        self_c = round(min(gen, demand), DEC)
        out.append(ProsumerState(
            prosumer_id=p.prosumer_id, step=step, behaviour=p.behavior,
            pv_kwh=gen, demand_kwh=demand, pv_forecast_kwh=round(max(pv_fc[hour], 0.0), DEC),
            forecast_price=round(prices[hour], 6),
            self_consumed_kwh=self_c,
            surplus_kwh=round(gen - self_c, DEC), deficit_kwh=round(demand - self_c, DEC),
        ))
    return out
