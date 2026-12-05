from dataclasses import dataclass


@dataclass
class TradingDecision:
    prosumer_id: str
    step: int    #hour
    side: str    #buy or sell
    quantity_kwh: float
    limit_price_eur_kwh: float

#function to calculate the expected energy balance
def calculate_expected_net(pv_forecast_kwh, load_kwh):
    return pv_forecast_kwh - load_kwh


#to determine prosumer side based on the expected net energy
def determine_trading_side(expected_net):

    if expected_net > 0:
        side = "SELL"

    elif expected_net < 0:
        side = "BUY"

    else:
        side = "NO TRADE"

    return side


def calculate_limit_price(behavior, side, forecast_price):

    if side == "NO TRADE":
        return 0.0

    if side not in ("BUY", "SELL"):
        raise ValueError("Invalid trading side")

    if behavior == "conservative":
        if side == "BUY":
            limit_price = forecast_price * 0.90
        elif side == "SELL":
            limit_price = forecast_price * 1.10

    elif behavior == "aggressive":
        if side == "BUY":
            limit_price = forecast_price * 1.10
        elif side == "SELL":
            limit_price = forecast_price * 0.90

    elif behavior == "green-oriented":
        if side == "BUY":
            limit_price = forecast_price * 1.05
        elif side == "SELL":
            limit_price = forecast_price * 0.95

    else:
        raise ValueError("Unknown prosumer behavior")

    return limit_price

#this function receive the prosumer info calculate its expected net, determine side and the the quantity
def make_decision(prosumer_id, step, pv_forecast_kwh, load_kwh, price_forecast_eur_kwh, 
                  behavior):

    expected_net = calculate_expected_net(
        pv_forecast_kwh,
        load_kwh
    )

    side = determine_trading_side(expected_net)

    quantity = abs(expected_net)
    limit_price = calculate_limit_price(
     behavior,
     side,
     price_forecast_eur_kwh
)

    return TradingDecision(
      prosumer_id=prosumer_id,
      step=step,
      side=side,
      quantity_kwh=quantity,
      limit_price_eur_kwh=limit_price
)

def generate_decisions(all_states):

    decisions = []

    for state in all_states:

        decision = make_decision(
            prosumer_id=state.prosumer_id,
            step=state.step,
            pv_forecast_kwh=state.pv_forecast_kwh,
            load_kwh=state.load_kwh,
            price_forecast_eur_kwh=state.price_forecast_eur_kwh,
            behavior=state.behavior
        )

        decisions.append(decision)

    return decisions



#test
if __name__ == "__main__":

    decision = make_decision(
        prosumer_id="P001",
        step=8,
        pv_forecast_kwh=5.0,
        load_kwh=3.0,
        price_forecast_eur_kwh=0.20,
        behavior="conservative"
    )

    print(decision)
    decision = make_decision(
    prosumer_id="P002",
    step=8,
    pv_forecast_kwh=2.0,
    load_kwh=5.0,
    price_forecast_eur_kwh=0.20,
    behavior="aggressive"
)

print(decision)
decision = make_decision(
    prosumer_id="P003",
    step=8,
    pv_forecast_kwh=3.0,
    load_kwh=3.0,
    price_forecast_eur_kwh=0.20,
    behavior="green-oriented"
)

print(decision)
from prosumer import generate_community, generate_profiles

community = generate_community()
all_states = generate_profiles(community)

all_decisions = generate_decisions(all_states)

print("Total decisions:", len(all_decisions))
print(all_decisions[:5])

# Validate all generated decisions

valid_sides = ("BUY", "SELL", "NO TRADE")

errors = 0

for decision in all_decisions:

    if decision.side not in valid_sides:
        errors += 1

    if decision.quantity_kwh < 0:
        errors += 1

    if decision.limit_price_eur_kwh < 0:
        errors += 1

print("Invalid decisions:", errors)

from collections import Counter

decision_counts = Counter(
    decision.side for decision in all_decisions
)

print("Decision distribution:")
print(decision_counts)
prosumer_counts = Counter(
    decision.prosumer_id for decision in all_decisions
)

print("Number of prosumers:", len(prosumer_counts))
print("Minimum decisions per prosumer:", min(prosumer_counts.values()))
print("Maximum decisions per prosumer:", max(prosumer_counts.values()))

step_errors = 0

for prosumer_id, count in prosumer_counts.items():
    steps = [
        decision.step
        for decision in all_decisions
        if decision.prosumer_id == prosumer_id
    ]

    if sorted(steps) != list(range(24)):
        step_errors += 1

print("Prosumers with missing or duplicated hours:", step_errors)

# Test 1: Expected energy surplus
decision1 = make_decision(
    "TEST1", 0, 5.0, 3.0, 0.20, "conservative"
)

# Test 2: Expected energy deficit
decision2 = make_decision(
    "TEST2", 0, 2.0, 5.0, 0.20, "aggressive"
)

# Test 3: Exact energy balance
decision3 = make_decision(
    "TEST3", 0, 3.0, 3.0, 0.20, "green-oriented"
)

print(decision1)
print(decision2)
print(decision3)

behaviors = ["conservative", "aggressive", "green-oriented"]

for behavior in behaviors:
    buy_price = calculate_limit_price(behavior, "BUY", 0.20)
    sell_price = calculate_limit_price(behavior, "SELL", 0.20)

    print(
        behavior,
        "| BUY:", round(buy_price, 3),
        "| SELL:", round(sell_price, 3)
    )

    # Edge case: zero PV and zero load
zero_decision = make_decision(
    "TEST4", 0, 0.0, 0.0, 0.20, "conservative"
)

print("Zero PV and zero load:", zero_decision)