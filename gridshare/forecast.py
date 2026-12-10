"""Member 1 - PV and electricity-price forecasts.

Author of the model: Member 1 (originally Member1/forecast.py). Moved into the
package by Member 4: logic unchanged, imports made package-relative, demo
prints removed.

* Price forecast: a reference hourly price curve (EUR/kWh) with +-10 % error.
* PV forecast: expected clear-sky PV with +-10 % error, capped at the
  installed capacity.
"""
from __future__ import annotations

import math
import random
from typing import List

from .prosumer_model import HOURS, Prosumer

# Reference hourly price curve, EUR/kWh, hour 0 .. 23
ACTUAL_PRICES = [
    0.224095, 0.200192, 0.188861, 0.199934, 0.195719, 0.191452,
    0.209222, 0.223986, 0.182640, 0.183383, 0.173833, 0.171944,
    0.167494, 0.164140, 0.171487, 0.193876, 0.216355, 0.238462,
    0.243634, 0.246346, 0.239928, 0.236503, 0.216131, 0.198944,
]


def solar_pattern(hour: int) -> float:
    """Expected daily solar curve (0..1)."""
    if hour <= 6 or hour >= 18:
        return 0.0
    return math.sin(math.pi * (hour - 6) / 12)


def generate_pv_forecast(prosumer: Prosumer, rng: random.Random) -> List[float]:
    """24 hourly PV predictions (kWh) with +-10 % uncertainty and a capacity limit."""
    forecast = []
    for hour in range(HOURS):
        expected_pv = prosumer.pv_capacity_kw * solar_pattern(hour)
        predicted_pv = expected_pv * (1 + rng.uniform(-0.1, 0.1))
        forecast.append(min(predicted_pv, prosumer.pv_capacity_kw))
    return forecast


def generate_price_forecast(rng: random.Random) -> List[float]:
    """24 hourly price predictions (EUR/kWh) with +-10 % uncertainty."""
    return [p * (1 + rng.uniform(-0.1, 0.1)) for p in ACTUAL_PRICES]
