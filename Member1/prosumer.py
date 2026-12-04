import math
import random
from dataclasses import dataclass


# Simulation parameters
N_PROSUMERS = 100
N_STEPS = 24
SEED = 42

# Prosumer trading behaviours
BEHAVIOR_TYPES = (
    "conservative",
    "aggressive",
    "green-oriented"
)

@dataclass
class Prosumer:
    prosumer_id: str
    behavior: str
    archetype: str
    pv_capacity_kw: float  #Maximum installed PV power
    daily_consumption_kwh: float
    battery_capacity_kwh: float = 0.0

@dataclass
class ProsumerState:
    prosumer_id: str
    step: int
    behavior: str
    load_kwh: float
    pv_kwh: float
    net_kwh: float
    surplus_kwh: float
    deficit_kwh: float
    pv_forecast_kwh: float
    price_forecast_eur_kwh: float

def bump(hour, centre, width, amplitude):
    """Create a peak in electricity consumption."""

    distance = abs(hour - centre)
    distance = min(distance, 24 - distance)

    return amplitude * math.exp(
        -(distance ** 2) / (2 * width ** 2)
    )


def plateau(hour, start, end, amplitude):
    """Create a period of constant electricity consumption."""

    return amplitude if start <= hour <= end else 0.0

# Household archetypes
# Each archetype: (daily consumption range, hourly consumption shape)

ARCHETYPES = {

    # Working couple: morning and evening peaks
    "working_couple": (
        (5.0, 9.0),
        lambda h: 0.35 + bump(h, 7, 1.2, 1.0)
        + bump(h, 20, 1.8, 1.8)
    ),

    # Family: morning, lunchtime and evening consumption
    "family": (
        (8.0, 14.0),
        lambda h: 0.5 + bump(h, 8, 1.3, 0.9)
        + bump(h, 13, 1.5, 0.4)
        + bump(h, 19, 1.8, 1.8)
    ),

    # Work from home: higher daytime consumption
    "work_from_home": (
        (6.0, 11.0),
        lambda h: 0.4 + plateau(h, 9, 17, 0.9)
        + bump(h, 20, 1.6, 1.1)
    ),

    # Retired: moderate consumption throughout the day
    "retired": (
        (5.0, 9.0),
        lambda h: 0.5 + bump(h, 9, 1.5, 0.7)
        + bump(h, 13, 1.5, 0.7)
        + bump(h, 19, 1.8, 1.0)
    ),

    # Student: lower consumption and late-evening peak
    "student": (
        (3.0, 6.0),
        lambda h: 0.3 + bump(h, 12, 1.5, 0.3)
        + bump(h, 22, 2.0, 1.2)
    )
}

# Probability weights for archetype selection
ARCHETYPE_WEIGHTS = (0.25, 0.25, 0.20, 0.15, 0.15)

def load_shape(archetype, daily_consumption):
    """Generate a 24-hour electricity consumption profile."""

    # Get the hourly shape function for this archetype
    shape_function = ARCHETYPES[archetype][1]

    # Calculate relative consumption weights for all 24 hours
    weights = [shape_function(hour) for hour in range(N_STEPS)]

    # Calculate the sum of all weights
    total_weight = sum(weights)

    # Normalize and convert weights into actual hourly consumption
    hourly_load = [
        (weight / total_weight) * daily_consumption
        for weight in weights
    ]

    return hourly_load

def generate_community():
    """Generate the 100 prosumers in the community."""

    rng = random.Random(SEED)

    community = []

    archetype_names = list(ARCHETYPES.keys())

    for i in range(N_PROSUMERS):

        # Assign household archetype
        archetype = rng.choices(
            archetype_names,
            weights=ARCHETYPE_WEIGHTS,
            k=1
        )[0]

        # Select daily consumption within the archetype range
        daily_min, daily_max = ARCHETYPES[archetype][0]
        daily_consumption = rng.uniform(daily_min, daily_max)

        # Assign trading behaviour
        behavior = rng.choice(BEHAVIOR_TYPES)

        # Assign different PV capacities
        pv_capacity = rng.uniform(1.5, 4.0)

        # Create the prosumer
        prosumer = Prosumer(
            prosumer_id=f"P{i + 1:03d}",
            behavior=behavior,
            archetype=archetype,
            pv_capacity_kw=round(pv_capacity, 2),
            daily_consumption_kwh = daily_consumption
        )

        community.append(prosumer)

    return community

community = generate_community()


def pv_shape():
    """Generate a 24-hour solar generation profile."""

    shape = []

    for hour in range(N_STEPS):

        if 6 <= hour <= 18:
            value = math.sin(
                math.pi * (hour - 6) / 12
            )
        else:
            value = 0.0

        shape.append(value)

    return shape

def generate_pv_profile(prosumer):
    """Generate hourly PV energy for one prosumer."""

    solar_shape = pv_shape()

    pv_profile = [
        prosumer.pv_capacity_kw * value
        for value in solar_shape
    ]

    return pv_profile

def generate_load_profile(prosumer):
    """Generate hourly electricity consumption for one prosumer."""

    daily_consumption = prosumer.daily_consumption_kwh

    load_profile = load_shape(
        prosumer.archetype,
        daily_consumption
    )

    return load_profile

def self_balance(pv_kwh, load_kwh):
    """Calculate a prosumer's hourly energy surplus or deficit."""

    net_kwh = pv_kwh - load_kwh

    surplus_kwh = max(net_kwh, 0.0)
    deficit_kwh = max(-net_kwh, 0.0)

    return net_kwh, surplus_kwh, deficit_kwh

def generate_profiles(community):
    """Generate hourly profiles and self-balancing states for all prosumers."""
    from forecast import generate_pv_forecast, generate_price_forecast
    rng = random.Random(SEED)
    price_forecast = generate_price_forecast(rng)  
    all_states = []

    for prosumer in community:

        # Generate 24-hour load and PV profiles
        load_profile = generate_load_profile(prosumer)
        pv_profile = generate_pv_profile(prosumer)
        # Generate 24-hour PV forecast
        pv_forecast = generate_pv_forecast(prosumer, rng)

        # Process each hour
        for hour in range(N_STEPS):

            load_kwh = load_profile[hour]
            pv_kwh = pv_profile[hour]

            pv_forecast_kwh = pv_forecast[hour]
            price_forecast_eur_kwh = price_forecast[hour]

            # Calculate self-balancing
            net_kwh, surplus_kwh, deficit_kwh = self_balance(
                pv_kwh,
                load_kwh
            )

            # Create hourly state
            state = ProsumerState(
                prosumer_id=prosumer.prosumer_id,
                step=hour,
                behavior=prosumer.behavior,
                load_kwh=load_kwh,
                pv_kwh=pv_kwh,
                net_kwh=net_kwh,
                surplus_kwh=surplus_kwh,
                deficit_kwh=deficit_kwh,
                pv_forecast_kwh=pv_forecast_kwh,
                price_forecast_eur_kwh=price_forecast_eur_kwh
            )

            all_states.append(state)

    return all_states

# Allows testing prosumer.py directly while preventing test execution
# and unnecessary output when other project modules import its functions.


if __name__ == "__main__":

    # 1. Test community generation and reproducibility
    community1 = generate_community()
    community2 = generate_community()

    print("\n--- Community Generation ---")
    print("Number of prosumers:", len(community1))
    print("Reproducible:", community1 == community2)

    # Display the first five prosumers
    for prosumer in community1[:5]:
        print(prosumer)

    # 2. Generate hourly profiles for all prosumers
    all_states = generate_profiles(community1)

    print("\n--- Hourly Profiles ---")
    print("Total hourly states:", len(all_states))

    # 3. Test forecast integration
    print("\n--- Forecast Integration Test ---")

    for state in all_states[6:13]:
        print(
            f"{state.prosumer_id} | Hour {state.step} | "
            f"PV forecast: {state.pv_forecast_kwh:.3f} kWh | "
            f"Price forecast: {state.price_forecast_eur_kwh:.4f} €/kWh"
        )

    # 4. Test that forecasts are non-negative
    forecast_errors = 0

    for state in all_states:
        if state.pv_forecast_kwh < 0 or state.price_forecast_eur_kwh < 0:
            forecast_errors += 1

    print("\n--- Non-negative Forecast Test ---")
    print("Negative forecast errors:", forecast_errors)


    # 5. Test forecast coverage and PV capacity limits
    coverage_errors = 0
    capacity_errors = 0

    for prosumer in community1:

        # Get all hourly states belonging to this prosumer
        prosumer_states = [
            state for state in all_states
            if state.prosumer_id == prosumer.prosumer_id
        ]

        # Check that each prosumer has 24 hourly forecasts
        if len(prosumer_states) != N_STEPS:
            coverage_errors += 1

        # Check that PV forecast does not exceed installed capacity
        for state in prosumer_states:
            if state.pv_forecast_kwh > prosumer.pv_capacity_kw + 1e-9:
                capacity_errors += 1

    print("\n--- Forecast Coverage Test ---")
    print("Forecast coverage errors:", coverage_errors)

    print("\n--- PV Capacity Limit Test ---")
    print("PV capacity errors:", capacity_errors)

        # Test that all prosumers share the same hourly price forecast
    price_errors = 0

    for hour in range(N_STEPS):

        hourly_states = [
            state for state in all_states
            if state.step == hour
        ]

        prices = [
            state.price_forecast_eur_kwh
            for state in hourly_states
        ]

        if len(set(prices)) != 1:
            price_errors += 1

    print("\n--- Shared Price Forecast Test ---")
    print("Shared price forecast errors:", price_errors)


    # 5. Test energy balance for all hourly records
    balance_errors = 0

    for state in all_states:
        if abs(
            state.pv_kwh + state.deficit_kwh
            - state.load_kwh - state.surplus_kwh
        ) > 1e-9:
            balance_errors += 1

    print("\n--- Energy Balance Test ---")
    print("Energy balance errors:", balance_errors)

    # 6. Test zero PV production
    net, surplus, deficit = self_balance(0.0, 2.0)

    print("\n--- Zero PV Test ---")
    print("Net:", net)
    print("Surplus:", surplus)
    print("Deficit:", deficit)

    # 7. Test daily load profiles for all prosumers
    load_errors = 0

    for prosumer in community1:
        load_profile = generate_load_profile(prosumer)

        expected_daily_load = prosumer.daily_consumption_kwh
        actual_daily_load = sum(load_profile)

        if abs(actual_daily_load - expected_daily_load) > 1e-9:
            load_errors += 1

    print("\n--- Daily Load Profile Test ---")
    print("Daily load profile errors:", load_errors)

    # 8. Test PV profiles for all prosumers
    pv_errors = 0

    for prosumer in community1:
        pv_profile = generate_pv_profile(prosumer)

        if len(pv_profile) != N_STEPS or any(value < 0 for value in pv_profile):
            pv_errors += 1

    print("\n--- PV Profile Test ---")
    print("PV profile errors:", pv_errors)

