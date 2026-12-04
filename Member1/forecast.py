import math
import random

from prosumer import Prosumer, N_STEPS, SEED

ACTUAL_PRICES = [
    0.224095,  # Hour 1
    0.200192,  # Hour 2
    0.188861,  # Hour 3
    0.199934,  # Hour 4
    0.195719,  # Hour 5
    0.191452,  # Hour 6
    0.209222,  # Hour 7
    0.223986,  # Hour 8
    0.182640,  # Hour 9
    0.183383,  # Hour 10
    0.173833,  # Hour 11
    0.171944,  # Hour 12
    0.167494,  # Hour 13
    0.164140,  # Hour 14
    0.171487,  # Hour 15
    0.193876,  # Hour 16
    0.216355,  # Hour 17
    0.238462,  # Hour 18
    0.243634,  # Hour 19
    0.246346,  # Hour 20
    0.239928,  # Hour 21
    0.236503,  # Hour 22
    0.216131,  # Hour 23
    0.198944,  # Hour 24
]

#create the expected daily solar curve
def solar_pattern(hour):
    if hour <= 6 or hour >= 18:
        return 0.0

    return math.sin(math.pi * (hour - 6) / 12)

#generate 24 hourly PV predictions with ±10% uncertainty and a capacity limit
def generate_pv_forecast(prosumer, rng):
    forecast = []

    for hour in range(N_STEPS):
        expected_pv = prosumer.pv_capacity_kw * solar_pattern(hour)

        error = rng.uniform(-0.1, 0.1)

        predicted_pv = expected_pv * (1 + error)
        predicted_pv = min(predicted_pv, prosumer.pv_capacity_kw) #to prevent the predicted one to exceed the actual pv

        forecast.append(predicted_pv)

    return forecast

def generate_price_forecast(rng):
    forecast = []

    for actual_price in ACTUAL_PRICES:
        error = rng.uniform(-0.1, 0.1)

        predicted_price = actual_price * (1 + error)

        forecast.append(predicted_price)

    return forecast









if __name__ == "__main__":
    from prosumer import generate_community

    community = generate_community()
    prosumer = community[0]

    rng = random.Random(SEED)

    # Generate price forecast
    price_forecast = generate_price_forecast(rng)

    print("Price forecast:")
    print(price_forecast)
    print("Number of forecast steps:", len(price_forecast))

    # Generate PV forecast
    pv_forecast = generate_pv_forecast(prosumer, rng)

    print(f"Prosumer: {prosumer.prosumer_id}")
    print(f"PV capacity: {prosumer.pv_capacity_kw} kW")
    print(f"PV forecast: {pv_forecast}")
    print(f"Number of forecast steps: {len(pv_forecast)}")
