"""Member 2 - bilateral P2P negotiation and local market through the aggregator.

Every prosumer chooses its own quantity and limit price (Member 1's orders).
Member 2 only matches those orders; it never imposes a fixed price on a match.

Stage 2 - bilateral P2P negotiation (regulator rules enforced here)
    * Banned prosumers (``policy.banned_prosumers``) are excluded from P2P for
      this step (docs/regulator_spec.md, one-step ban).
    * The regulator bonus is paid to P2P sellers, so a seller accepts
      ``effective ask = limit price - bonus`` (never below 0).
    * Asks are sorted from the cheapest effective ask; with
      ``priority_rule == "green_first"`` green sellers go first on price ties.
      Bids are sorted from the highest limit price.
    * The best bid trades with the best ask while ``bid >= effective ask``,
      with partial fills; each pair trades at the midpoint of the buyer's bid
      and the seller's effective ask.

Stage 3 - local market (double auction run by the aggregator)
    * Every order quantity left after P2P (including the orders of banned
      prosumers, who may still settle through the aggregator) enters the local
      order book with its OWN local-market price (Order.local_limit_price, falling
      back to the P2P limit price); no regulator bonus applies here.
    * Remaining bids are ranked from highest to lowest price, remaining asks
      from lowest to highest, and matched while ``bid >= ask``, with partial
      fills, at the midpoint of bid and ask.
    * The aggregator ("AGGREGATOR") is the counterparty of every local trade
      (contract rule), so one local match is recorded as two LOCAL
      transactions at the same price: seller -> AGGREGATOR and
      AGGREGATOR -> buyer. The aggregator is budget-balanced on these.

Stage 4 - external grid (only what is left)
    * Whatever is still unmatched (orders whose prices never crossed, and any
      part of a surplus/deficit a prosumer did not put in an order) is settled
      with the aggregator at the grid tariffs: buyers pay
      ``config.grid_retail_price``, sellers receive ``config.grid_feed_in_price``.
    * The aggregator imports/exports only the physical net remainder from/to
      the external grid: ``residual_import - residual_export`` equals
      local buys minus local sells.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .contract import (AGGREGATOR_ID, MARKET_LOCAL, MARKET_P2P, SIDE_BUY, SIDE_SELL,
                       MarketResult, Order, Policy, ProsumerState, SimConfig, Transaction)

Q_EPS = 1e-6       # kWh below which a remaining quantity counts as zero
Q_DEC = 6          # decimals kept for quantities
P_DEC = 4          # decimals kept for prices


@dataclass
class _Book:
    """One order with the quantity still open and the price used for sorting."""
    order: Order
    left: float
    price: float            # bid limit (BUY) or effective ask (SELL)

    @property
    def pid(self) -> str:
        return self.order.prosumer_id


# --------------------------------------------------------------------------- #
# Sorting (deterministic: ties broken by prosumer ID, then order ID)
# --------------------------------------------------------------------------- #
def _sort_asks(asks: List[_Book], green_first: bool) -> None:
    if green_first:
        asks.sort(key=lambda a: (round(a.price, 6), 0 if a.order.behaviour == "green" else 1,
                                 a.pid, a.order.order_id))
    else:
        asks.sort(key=lambda a: (round(a.price, 6), a.pid, a.order.order_id))


def _sort_bids(bids: List[_Book]) -> None:
    bids.sort(key=lambda b: (-round(b.price, 6), b.pid, b.order.order_id))


def _match(bids: List[_Book], asks: List[_Book]) -> List[Tuple[_Book, _Book, float, float]]:
    """Greedy sorted matching with partial fills.

    ``bids`` must be sorted highest first and ``asks`` cheapest first. Returns
    (bid, ask, quantity, price) for every match and reduces ``left`` in place.
    Buyer and seller are always different prosumers.
    """
    matches = []
    open_asks = [a for a in asks if a.left > Q_EPS]
    for bid in bids:
        if bid.left <= Q_EPS:
            continue
        for ask in open_asks:
            if bid.left <= Q_EPS:
                break
            if ask.left <= Q_EPS or ask.pid == bid.pid:
                continue
            if bid.price + 1e-12 < ask.price:
                break           # asks are sorted: no cheaper ask further down
            q = round(min(bid.left, ask.left), Q_DEC)
            if q <= Q_EPS:
                continue
            price = round((bid.price + ask.price) / 2.0, P_DEC)
            matches.append((bid, ask, q, price))
            bid.left -= q
            ask.left -= q
        open_asks = [a for a in open_asks if a.left > Q_EPS]
        if not open_asks:
            break
    return matches


# --------------------------------------------------------------------------- #
# Stage 2: bilateral P2P negotiation
# --------------------------------------------------------------------------- #
def p2p_stage(step: int, orders: List[Order], policy: Policy
              ) -> Tuple[List[Transaction], Dict[str, float]]:
    """P2P matching with bonus, priority and bans. Returns the trades and the
    quantity still open on every order (order_id -> kWh)."""
    banned = set(policy.banned_prosumers)
    bonus = policy.p2p_bonus_eur_per_kwh
    asks = [_Book(o, o.quantity_kwh, max(0.0, o.limit_price - bonus))
            for o in orders if o.side == SIDE_SELL and o.prosumer_id not in banned]
    bids = [_Book(o, o.quantity_kwh, o.limit_price)
            for o in orders if o.side == SIDE_BUY and o.prosumer_id not in banned]
    _sort_asks(asks, policy.priority_rule == "green_first")
    _sort_bids(bids)

    txs = [Transaction(transaction_id=f"T{step:03d}-P{k:04d}", step=step, buyer_id=b.pid,
                       seller_id=a.pid, quantity_kwh=q, price_eur_per_kwh=p,
                       market_type=MARKET_P2P)
           for k, (b, a, q, p) in enumerate(_match(bids, asks), start=1)]

    open_qty = {o.order_id: o.quantity_kwh for o in orders}
    for book in asks + bids:
        open_qty[book.order.order_id] = max(0.0, book.left)
    return txs, open_qty


# --------------------------------------------------------------------------- #
# Stage 3 + 4: local market, then external grid via the aggregator
# --------------------------------------------------------------------------- #
def local_market_stage(step: int, orders: List[Order], open_qty: Dict[str, float],
                       prosumers: List[ProsumerState], traded: Dict[str, float],
                       config: SimConfig) -> Tuple[List[Transaction], float, float]:
    """Double auction on the orders left after P2P, then grid settlement of the
    rest. ``traded`` maps prosumer ID -> kWh already traded P2P (bought or
    sold). Returns (LOCAL transactions, residual import, residual export)."""
    # Each prosumer uses its own LOCAL-market price (contract 1.2); falls back
    # to the P2P limit price when the decision model does not set one.
    asks = [_Book(o, open_qty[o.order_id], o.local_price)
            for o in orders if o.side == SIDE_SELL and open_qty[o.order_id] > Q_EPS]
    bids = [_Book(o, open_qty[o.order_id], o.local_price)
            for o in orders if o.side == SIDE_BUY and open_qty[o.order_id] > Q_EPS]
    _sort_asks(asks, green_first=False)
    _sort_bids(bids)

    txs: List[Transaction] = []
    k = 0

    def add(buyer: str, seller: str, q: float, price: float) -> None:
        nonlocal k
        k += 1
        txs.append(Transaction(transaction_id=f"T{step:03d}-L{k:04d}", step=step, buyer_id=buyer,
                               seller_id=seller, quantity_kwh=q, price_eur_per_kwh=price,
                               market_type=MARKET_LOCAL))

    settled: Dict[str, float] = dict(traded)
    for bid, ask, q, price in _match(bids, asks):
        add(AGGREGATOR_ID, ask.pid, q, price)     # seller -> aggregator
        add(bid.pid, AGGREGATOR_ID, q, price)     # aggregator -> buyer
        settled[ask.pid] = settled.get(ask.pid, 0.0) + q
        settled[bid.pid] = settled.get(bid.pid, 0.0) + q

    # Stage 4: everything still open goes to/from the external grid.
    grid_buy = grid_sell = 0.0
    for p in prosumers:
        if p.deficit_kwh > Q_EPS:
            rest = round(p.deficit_kwh - settled.get(p.prosumer_id, 0.0), Q_DEC)
            if rest > Q_EPS:
                add(p.prosumer_id, AGGREGATOR_ID, rest, round(config.grid_retail_price, P_DEC))
                grid_buy += rest
        elif p.surplus_kwh > Q_EPS:
            rest = round(p.surplus_kwh - settled.get(p.prosumer_id, 0.0), Q_DEC)
            if rest > Q_EPS:
                add(AGGREGATOR_ID, p.prosumer_id, rest, round(config.grid_feed_in_price, P_DEC))
                grid_sell += rest

    # The aggregator nets what it buys and sells; only the remainder crosses
    # the connection to the external grid.
    net = grid_buy - grid_sell
    return txs, round(max(net, 0.0), Q_DEC), round(max(-net, 0.0), Q_DEC)


# --------------------------------------------------------------------------- #
# Contract entry point
# --------------------------------------------------------------------------- #
def clear_markets(step: int, orders: List[Order], prosumers: List[ProsumerState],
                  policy: Policy, config: SimConfig) -> MarketResult:
    p2p_txs, open_qty = p2p_stage(step, orders, policy)
    traded: Dict[str, float] = {}
    for t in p2p_txs:
        traded[t.buyer_id] = traded.get(t.buyer_id, 0.0) + t.quantity_kwh
        traded[t.seller_id] = traded.get(t.seller_id, 0.0) + t.quantity_kwh
    local_txs, imp, exp = local_market_stage(step, orders, open_qty, prosumers, traded, config)
    return MarketResult(step=step, transactions=p2p_txs + local_txs,
                        residual_import_kwh=imp, residual_export_kwh=exp)
