import random
from collections import Counter
from prosumer import (generate_community, generate_profiles, ProsumerState, SEED)
from decision import generate_decisions

#Assign a reduction percentage to each prosumer
def assign_pv_reductions(community):
    rng = random.Random(SEED)

    reductions = {}

    for prosumer in community:
        reduction = rng.uniform(0.40, 0.60)
        reductions[prosumer.prosumer_id] = reduction

    return reductions

#create reduced PV profiles
def apply_pv_shortage(all_states, reductions):
    shortage_states = []

    for state in all_states:
        reduction = reductions[state.prosumer_id]

        reduced_pv = state.pv_kwh * (1 - reduction)

        shortage_states.append(
            ProsumerState(
                prosumer_id=state.prosumer_id,
                step=state.step,
                behavior=state.behavior,
                load_kwh=state.load_kwh,
                pv_kwh=reduced_pv,
                net_kwh=reduced_pv - state.load_kwh,
                surplus_kwh=max(reduced_pv - state.load_kwh, 0),
                deficit_kwh=max(state.load_kwh - reduced_pv, 0),
                pv_forecast_kwh=state.pv_forecast_kwh * (1 - reduction),
                price_forecast_eur_kwh=state.price_forecast_eur_kwh
            )
        )

    return shortage_states

def generate_pv_shortage_scenario():
    # Generate the normal community and hourly profiles
    community = generate_community()
    all_states = generate_profiles(community)

    # Assign PV reduction percentages
    reductions = assign_pv_reductions(community)

    # Apply PV shortage to actual generation
    shortage_states = apply_pv_shortage(all_states, reductions)

    # Generate BUY/SELL decisions
    shortage_decisions = generate_decisions(shortage_states)

    return community, reductions, shortage_states, shortage_decisions


# Tests
if __name__ == "__main__":

    # Generate PV shortage scenario
    community, reductions, shortage_states, shortage_decisions = (
        generate_pv_shortage_scenario()
    )

    print("Number of prosumers:", len(community))
    print("Number of shortage states:", len(shortage_states))
    print("Number of decisions:", len(shortage_decisions))
    print("First 5 reductions:", list(reductions.items())[:5])
    print("First 5 shortage states:", shortage_states[:5])
    print("First 5 decisions:", shortage_decisions[:5])

    # Compare normal and shortage decision distributions
    normal_states = generate_profiles(community)
    normal_decisions = generate_decisions(normal_states)

    print("Normal distribution:",
          Counter(d.side for d in normal_decisions))

    print("Shortage distribution:",
          Counter(d.side for d in shortage_decisions))

    # Validate PV reduction using the first daylight hour
    print("\n--- PV REDUCTION VALIDATION ---")

    daylight_pair = next(
        (
            (normal, shortage)
            for normal, shortage in zip(normal_states, shortage_states)
            if normal.pv_kwh > 0
        ),
        None
    )

    if daylight_pair is not None:
        normal, shortage = daylight_pair

        print(f"Prosumer: {normal.prosumer_id}, Hour: {normal.step}")
        print(f"Reduction: {reductions[normal.prosumer_id] * 100:.2f}%")
        print(f"Normal actual PV: {normal.pv_kwh:.4f}")
        print(f"Shortage actual PV: {shortage.pv_kwh:.4f}")
        print(f"Normal PV forecast: {normal.pv_forecast_kwh:.4f}")
        print(f"Shortage PV forecast: {shortage.pv_forecast_kwh:.4f}")

    # Check shortage energy balance
    total_pv = sum(state.pv_kwh for state in shortage_states)
    total_load = sum(state.load_kwh for state in shortage_states)

    total_surplus = sum(state.surplus_kwh for state in shortage_states)
    total_deficit = sum(state.deficit_kwh for state in shortage_states)

    print("\n--- SHORTAGE ENERGY BALANCE ---")
    print(f"Total PV generation: {total_pv:.2f} kWh")
    print(f"Total consumption: {total_load:.2f} kWh")
    print(f"Total surplus: {total_surplus:.2f} kWh")
    print(f"Total deficit: {total_deficit:.2f} kWh")
    print(f"Net energy: {total_pv - total_load:.2f} kWh")
    print(f"Surplus - deficit: {total_surplus - total_deficit:.2f} kWh")

    # Reproducibility test
    result1 = generate_pv_shortage_scenario()
    result2 = generate_pv_shortage_scenario()

    _, reductions1, states1, decisions1 = result1
    _, reductions2, states2, decisions2 = result2

    print("\n--- REPRODUCIBILITY TEST ---")
    print("Same reductions:", reductions1 == reductions2)
    print("Same shortage states:", states1 == states2)
    print("Same decisions:", decisions1 == decisions2)
