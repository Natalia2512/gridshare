"""Member 1 - prosumer community model (household archetypes, load and PV).

Author of the model: Member 1 (originally Member1/prosumer.py on branch
member1-prosumer-forecast). Moved into the package by Member 4 for integration:
the logic is unchanged; the module-level constants N_PROSUMERS and SEED became
parameters so the simulator can choose them, and the demo prints were removed.

* 5 household archetypes with their own daily consumption range and hourly
  shape (working couple, family, work from home, retired, student).
* Households with rooftop PV have 1.5-4.0 kW (sine-shaped day); a share of
  them (PV_OWNERSHIP_SHARE) own PV, the others are pure consumers.
* Each household gets a trading behaviour: conservative, aggressive or green.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Tuple

N_PROSUMERS = 100
HOURS = 24
SEED = 42

# Share of households with rooftop PV. Member 1's original model gave PV to
# every household; then at midday everybody has a surplus and in the evening
# everybody has a deficit, so there is almost nothing to trade P2P (about
# 2.5 kWh per day). With half of the households as pure consumers the
# community has real buyers next to sellers. Proposed by Member 4 during
# integration - Member 1 can change it (1.0 = original model).
PV_OWNERSHIP_SHARE = 0.5

# Contract names (gridshare/contract.py BEHAVIOUR_TYPES). Member 1's original
# label "green-oriented" is the contract's "green".
BEHAVIOR_TYPES = ("conservative", "aggressive", "green")


@dataclass(frozen=True)
class Prosumer:
    prosumer_id: str
    behavior: str
    archetype: str
    pv_capacity_kw: float          # maximum installed PV power
    daily_consumption_kwh: float
    battery_capacity_kwh: float = 0.0


def bump(hour, centre, width, amplitude):
    """Create a peak in electricity consumption."""
    distance = abs(hour - centre)
    distance = min(distance, 24 - distance)
    return amplitude * math.exp(-(distance ** 2) / (2 * width ** 2))


def plateau(hour, start, end, amplitude):
    """Create a period of constant electricity consumption."""
    return amplitude if start <= hour <= end else 0.0


# Household archetypes: (daily consumption range kWh, hourly consumption shape)
ARCHETYPES = {
    # Working couple: morning and evening peaks
    "working_couple": ((5.0, 9.0),
                       lambda h: 0.35 + bump(h, 7, 1.2, 1.0) + bump(h, 20, 1.8, 1.8)),
    # Family: morning, lunchtime and evening consumption
    "family": ((8.0, 14.0),
               lambda h: 0.5 + bump(h, 8, 1.3, 0.9) + bump(h, 13, 1.5, 0.4) + bump(h, 19, 1.8, 1.8)),
    # Work from home: higher daytime consumption
    "work_from_home": ((6.0, 11.0),
                       lambda h: 0.4 + plateau(h, 9, 17, 0.9) + bump(h, 20, 1.6, 1.1)),
    # Retired: moderate consumption throughout the day
    "retired": ((5.0, 9.0),
                lambda h: 0.5 + bump(h, 9, 1.5, 0.7) + bump(h, 13, 1.5, 0.7) + bump(h, 19, 1.8, 1.0)),
    # Student: lower consumption and late-evening peak
    "student": ((3.0, 6.0),
                lambda h: 0.3 + bump(h, 12, 1.5, 0.3) + bump(h, 22, 2.0, 1.2)),
}

# Probability weights for archetype selection
ARCHETYPE_WEIGHTS = (0.25, 0.25, 0.20, 0.15, 0.15)


def load_shape(archetype: str, daily_consumption: float) -> List[float]:
    """24-hour consumption profile (kWh per hour) that sums to daily_consumption."""
    shape_function = ARCHETYPES[archetype][1]
    weights = [shape_function(hour) for hour in range(HOURS)]
    total_weight = sum(weights)
    return [(w / total_weight) * daily_consumption for w in weights]


def generate_community(n_prosumers: int = N_PROSUMERS, seed: int = SEED) -> List[Prosumer]:
    """Generate the prosumers of the community (reproducible for a given seed)."""
    return list(_community(n_prosumers, seed))


@lru_cache(maxsize=16)
def _community(n_prosumers: int, seed: int) -> Tuple[Prosumer, ...]:
    rng = random.Random(seed)
    names = list(ARCHETYPES.keys())
    out = []
    for i in range(n_prosumers):
        archetype = rng.choices(names, weights=ARCHETYPE_WEIGHTS, k=1)[0]
        daily_min, daily_max = ARCHETYPES[archetype][0]
        daily_consumption = rng.uniform(daily_min, daily_max)
        behavior = rng.choice(BEHAVIOR_TYPES)
        pv_capacity = rng.uniform(1.5, 4.0)
        out.append(Prosumer(prosumer_id=f"P{i + 1:03d}", behavior=behavior, archetype=archetype,
                            pv_capacity_kw=round(pv_capacity, 2),
                            daily_consumption_kwh=daily_consumption))
    # Separate random stream, so Member 1's draws above are unchanged.
    owner_rng = random.Random(seed + 7)
    return tuple(p if owner_rng.random() < PV_OWNERSHIP_SHARE
                 else Prosumer(p.prosumer_id, p.behavior, p.archetype, 0.0, p.daily_consumption_kwh)
                 for p in out)


def pv_shape() -> List[float]:
    """Normalised 24-hour solar generation profile (0..1)."""
    return [math.sin(math.pi * (h - 6) / 12) if 6 <= h <= 18 else 0.0 for h in range(HOURS)]


def generate_pv_profile(prosumer: Prosumer) -> List[float]:
    """Hourly PV energy (kWh) for one prosumer on a clear day."""
    return [prosumer.pv_capacity_kw * v for v in pv_shape()]


def generate_load_profile(prosumer: Prosumer) -> List[float]:
    """Hourly electricity consumption (kWh) for one prosumer."""
    return load_shape(prosumer.archetype, prosumer.daily_consumption_kwh)


def self_balance(pv_kwh: float, load_kwh: float) -> Tuple[float, float, float]:
    """Hourly self-balancing: (net, surplus, deficit) in kWh."""
    net_kwh = pv_kwh - load_kwh
    return net_kwh, max(net_kwh, 0.0), max(-net_kwh, 0.0)
