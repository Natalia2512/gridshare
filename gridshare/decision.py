"""Member 1 - prosumer trading decisions (side, quantity, prices).

Contract entry point: decide_orders(step, prosumers, config) -> list[Order].

Decision rule (Member 1, originally Member1/decision.py):
* Each household decides BEFORE the hour from its PV FORECAST and its demand:
  expected net = forecast PV - demand -> SELL if positive, BUY if negative.
* Limit price from the behaviour and the price forecast f:
      conservative: buys up to 0.90 f, sells from 1.10 f   (trades only at a good price)
      aggressive  : buys up to 1.10 f, sells from 0.90 f   (eager to trade)
      green       : buys up to 1.05 f, sells from 0.95 f   (values local PV)

Integration rules added by Member 4 (to keep the energy balance exact):
* The order cannot exceed the real surplus/deficit measured in the hour, and
  is only placed if the forecast side matches the real side. Whatever is not
  offered is settled by the aggregator, so no energy is lost or created.
* Local-market price (contract 1.2, course: "with which quantity and what
  price" in the local market): for the part not traded P2P, each prosumer
  concedes part of the way towards its outside option, the grid tariff
  (buyers towards the retail price, sellers towards the feed-in price):
      local price = limit + c * (grid tariff - limit),
      c = 0.25 conservative, 0.75 aggressive, 0.50 green.
  Proposed by Member 4: Member 1 can change the factors in LOCAL_CONCESSION.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, List

from .contract import SIDE_BUY, SIDE_SELL, Order, ProsumerState, SimConfig

NO_TRADE = "NO TRADE"
MIN_QTY = 1e-6

BUY_FACTOR = {"conservative": 0.90, "aggressive": 1.10, "green": 1.05}
SELL_FACTOR = {"conservative": 1.10, "aggressive": 0.90, "green": 0.95}
LOCAL_CONCESSION = {"conservative": 0.25, "aggressive": 0.75, "green": 0.50}
# After a P2P ban a seller asks no more than a green seller does (0.95 f).
SANCTIONED_SELL_FACTOR = 0.95


@dataclass
class TradingDecision:
    prosumer_id: str
    step: int
    side: str
    quantity_kwh: float
    limit_price_eur_kwh: float


def calculate_expected_net(pv_forecast_kwh: float, load_kwh: float) -> float:
    """Expected energy balance of the hour, from the PV forecast."""
    return pv_forecast_kwh - load_kwh


def determine_trading_side(expected_net: float) -> str:
    if expected_net > 0:
        return SIDE_SELL
    if expected_net < 0:
        return SIDE_BUY
    return NO_TRADE


def calculate_limit_price(behavior: str, side: str, forecast_price: float) -> float:
    if side == NO_TRADE:
        return 0.0
    if side not in (SIDE_BUY, SIDE_SELL):
        raise ValueError("Invalid trading side")
    if behavior not in BUY_FACTOR:
        raise ValueError(f"Unknown prosumer behavior {behavior!r}")
    factor = BUY_FACTOR[behavior] if side == SIDE_BUY else SELL_FACTOR[behavior]
    return forecast_price * factor


def make_decision(prosumer_id: str, step: int, pv_forecast_kwh: float, load_kwh: float,
                  price_forecast_eur_kwh: float, behavior: str) -> TradingDecision:
    """Member 1's decision for one household (from the forecast only)."""
    expected_net = calculate_expected_net(pv_forecast_kwh, load_kwh)
    side = determine_trading_side(expected_net)
    return TradingDecision(prosumer_id=prosumer_id, step=step, side=side,
                           quantity_kwh=abs(expected_net),
                           limit_price_eur_kwh=calculate_limit_price(behavior, side,
                                                                     price_forecast_eur_kwh))


def local_market_price(limit: float, side: str, behavior: str, config: SimConfig) -> float:
    """Price for the local market: concede towards the grid tariff."""
    target = config.grid_retail_price if side == SIDE_BUY else config.grid_feed_in_price
    return limit + LOCAL_CONCESSION[behavior] * (target - limit)


def decide_orders(step: int, prosumers: List[ProsumerState], config: SimConfig,
                  sanctioned: Collection[str] = ()) -> List[Order]:
    """One order per household. ``sanctioned``: households banned by the regulator
    in this hour or earlier; as sellers they ask at most 0.95 x the price forecast."""
    orders: List[Order] = []
    lo, hi = config.grid_feed_in_price, config.grid_retail_price
    for p in prosumers:
        d = make_decision(p.prosumer_id, step, p.pv_forecast_kwh, p.demand_kwh,
                          p.forecast_price, p.behaviour)
        if d.side == NO_TRADE:
            continue
        real = p.surplus_kwh if d.side == SIDE_SELL else p.deficit_kwh
        qty = round(min(d.quantity_kwh, real), 6)
        if qty <= MIN_QTY:
            continue            # forecast side differs from reality: aggregator settles it
        limit = d.limit_price_eur_kwh
        if d.side == SIDE_SELL and p.prosumer_id in sanctioned:
            limit = min(limit, SANCTIONED_SELL_FACTOR * p.forecast_price)
        limit = min(hi, max(lo, limit))
        local = min(hi, max(lo, local_market_price(limit, d.side, p.behaviour, config)))
        tag = "S" if d.side == SIDE_SELL else "B"
        orders.append(Order(order_id=f"O-{step:03d}-{p.prosumer_id}-{tag}", step=step,
                            prosumer_id=p.prosumer_id, side=d.side, quantity_kwh=qty,
                            limit_price=round(limit, 4), behaviour=p.behaviour,
                            local_limit_price=round(local, 4)))
    return orders
