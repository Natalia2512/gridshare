# GridShare 100 – P2P energy trading in a prosumer community

Smart Grids course project (Politecnico di Torino). A community of **100
prosumers** balances its energy every hour in three stages, in this order:

1. **self-balancing** – each household covers its own demand with its own PV;
2. **self-organised bilateral (P2P) negotiation** – households with a surplus sell
   to households with a deficit, at prices they choose;
3. **local market through the load aggregator** – what is left is traded in a
   local auction, and only the final remainder is exchanged with the external grid.

A **regulator** steers the community towards its objective (more local P2P trading
of renewable energy) with rewards and one-step trading bans, and **every agreed
transaction** (P2P and local market) is recorded on a **Proof-of-Stake blockchain
with 10+ validators**. The simulation runs for 24 hourly steps (or more).

## 1. Setup

Requires Python 3.9 or newer (tested on 3.11 and 3.13; ArcGIS Pro's Python also works).

```bash
python -m venv .venv
# Windows (cmd):         .venv\Scripts\activate
# Windows (PowerShell):  .venv\Scripts\Activate.ps1
#   (if blocked: Set-ExecutionPolicy -Scope Process RemoteSigned)
# macOS/Linux:           source .venv/bin/activate
pip install -r requirements.txt
```

The simulator uses only the Python standard library; `matplotlib` is needed for
the charts and `pytest` for the tests.

## 2. Run

```bash
python run_demo.py --scenario all              # all four scenarios + comparison table + HTML report
python run_demo.py --scenario all --seed 2026  # a community where bans also change the adaptive P2P trades
python run_demo.py                             # adaptive regulator only, prints every hour
python run_demo.py --scenario baseline --steps 48 --seed 7
python run_demo.py --faulty-validators 2       # 2 of 10 validators refuse to sign: blocks still final
python run_demo.py --help
```

Every run prints, for each scenario, the automatic checks (blockchain valid, every
agreed trade on the chain, tamper test, energy balance) and ends with
`ALL CHECKS PASSED` or `SOME CHECKS FAILED`. It then writes and opens
**`results/report.html`**: one self-contained page (no internet needed) in the
style of the terminal, with the scenario comparison, one day hour by hour, the last
blocks of the chain and the checks. The charts are in `results/charts/`. Use `--no-open` to write
it without opening the browser.

| Output (in `results/`) | Content |
|---|---|
| `<scenario>/steps.csv` | KPIs for every hour |
| `<scenario>/transactions.csv` | every agreed trade (P2P and LOCAL) |
| `<scenario>/ledger.json` | the full blockchain |
| `<scenario>/summary.json` | totals and checks |
| `comparison.csv`, `charts/*.png`, `report.html` | scenario comparison |

## 3. Players and models

Units: 1 step = 1 hour, energy in kWh, prices in EUR/kWh. Grid tariffs:
retail price *P_ret* = 0.30 (what the community pays to import), feed-in price
*P_fi* = 0.06 (what it receives to export).

### Prosumers (Member 1 – `prosumer_model.py`, `forecast.py`, `prosumer.py`)
* **Households.** 5 archetypes (working couple, family, work from home, retired,
  student), each with its own daily consumption range and hourly shape built from
  peaks and plateaus; the shape is normalised so the 24 hourly values add up to the
  household's daily consumption *E_day*: `D_h = w_h / Σw · E_day`.
  About half of the households own rooftop PV, the others are pure consumers (otherwise
  every house has a surplus at noon and nobody would buy). Each household has a
  trading behaviour: conservative, aggressive or green.
* **PV.** `PV_h = C · sin(π (h − 6) / 12)` for 6 ≤ h ≤ 18, else 0, where *C* is the
  installed power (1.5–4 kW): production follows the sun, zero at night, peak at
  noon.
* **Forecasts.** PV forecast `PV̂_h = PV_h · (1 + ε)` and price forecast
  `f_h = p_h · (1 + ε)`, with ε uniform in ±10 % and *p_h* a reference hourly price
  curve (cheap at midday, expensive in the evening). Decisions are taken on the
  forecasts, before the hour.
* **Self-balancing.** `s = min(PV, D)` is used at home; surplus `S = PV − s`,
  deficit `Δ = D − s` (a household never has both).

### Decisions (Member 1 – `decision.py`)
* **Side and quantity.** Expected net energy `n̂ = PV̂ − D`: SELL if positive, BUY if
  negative. The quantity offered is `q = min(|n̂|, real surplus or deficit)`; the
  household only trades energy it really has (any mismatch is settled by the
  aggregator).
* **P2P price** from the price forecast *f*, by behaviour:
  conservative buys up to 0.90 f / sells from 1.10 f (trades only at a good price),
  aggressive 1.10 f / 0.90 f (eager to trade), green 1.05 f / 0.95 f (values local PV).
* **After a ban.** A household banned by the regulator lowers its asking price: from then
  on it sells from at most 0.95 f, like a green household, so it is not banned again.
* **Local-market price.** For what is not sold/bought P2P, the household concedes
  part of the way towards its outside option, the grid tariff *T* (*P_ret* for a
  buyer, *P_fi* for a seller): `ℓ = p + c (T − p)`, with c = 0.25 conservative,
  0.75 aggressive, 0.50 green. This is the quantity and price it brings to the
  local market.

### P2P negotiation and local market (Member 2 – `trading.py`)
* **P2P.** Banned households are excluded. The regulator bonus *b* is paid to P2P
  sellers, so a seller accepts the effective ask `a' = max(0, a − b)`. Asks are
  sorted from the cheapest (green sellers first on ties), bids from the highest;
  the best bid trades with the best ask while `bid ≥ a'`, with partial fills, at
  `price = (bid + a') / 2` (the gain from trade is shared). This decides **with
  whom** each household trades.
* **Local market.** The remaining orders enter a double auction with their local
  prices *ℓ*, ranked and matched in the same way. The aggregator is the
  counterparty of every local trade (two LOCAL transactions per match).
* **External grid.** Whatever is still open is settled with the aggregator at
  *P_ret* / *P_fi*; the aggregator imports or exports only the net remainder.

### Regulator (Member 3 – `regulator.py`, `metrics.py`, `charts.py`, `docs/regulator_spec.md`)
* **Objective:** maximise the P2P utilisation
  `u = P2P kWh / min(Σ surplus, Σ deficit)`, the share of the energy that *could*
  be traded between neighbours in that hour that actually *was*. (Without storage,
  grid import − export = demand − PV is fixed by physics, so the regulator acts on
  how energy is traded, not on how much is imported.)
* **Reward:** P2P seller bonus. Fixed policy: *b* = 0.0125. Adaptive policy:
  `b_t = clip(0.0125 + 0.01 · (0.90 − u_{t−1}), 0, 0.06)` – below the 90 % target
  the bonus rises, above it falls; after an hour with nothing to trade (night) it
  goes back to the base 0.0125 instead of reacting to a meaningless 0 %.
* **Priority:** green sellers first on price ties.
* **Punishment:** a seller asking more than 1.05 × its price forecast or more than
  0.27 (90 % of the retail tariff) is banned from P2P for the next hour (it can
  still use the aggregator).

### Blockchain (Member 4 – `blockchain.py`)
* **Validators:** 10 (configurable, ≥ 10), each with a stake (initially 50–150) and
  a secret signing key.
* **Proposer:** chosen with probability proportional to stake,
  `P(v) = stake_v / Σ stake`, using the previous block hash as random seed
  (reproducible); faulty validators never propose.
* **Block:** one per hour, containing every P2P and LOCAL transaction of that hour,
  the SHA-256 Merkle root of the transactions, the hash of the previous block and
  a snapshot of the stakes. The block hash is SHA-256 of this header, so changing
  any trade changes the Merkle root and breaks every following link.
* **Validation and finality:** every validator re-checks the trades (quantity > 0,
  price ≥ 0, buyer ≠ seller, local trades with the aggregator, no double spend),
  the Merkle root, the link and the hash, then signs (HMAC-SHA256). A block is final
  when the signing validators hold **more than 2/3 of the total stake**, so the
  validators that refuse to sign must hold less than 1/3 of it (with seed 42, the chain
  works with 3 faulty validators out of 10 and stops with 4). The proposer earns +1 stake.
* **Audit:** `verify_chain()` recomputes every hash, root, link, signature, quorum,
  proposer choice and stake; the demo modifies one recorded trade in a copy of the
  chain and shows that the change is detected.

### Simulation controller (Member 4 – `simulation.py`, `run_demo.py`, `report.py`)
Every hour: prosumers → regulator policy → decisions → P2P + local market →
blockchain → metrics (fed back to the regulator). Every hand-over is checked
against `contract.py` (100 records, no negative or NaN values, energy balance,
orders within capacity, every surplus and deficit settled, banned households not
trading P2P, P2P prices between ask − bonus and bid).

## 4. Scenarios and results

| Scenario | Regulator | PV |
|---|---|---|
| `baseline` | none (price-only) | normal |
| `fixed` | fixed bonus, green-first priority, bans | normal |
| `adaptive` | adaptive bonus towards 90 %, same rules | normal |
| `pv_shortage` | adaptive | every household loses 40–60 % of its PV |

Results with the default seed 42 (100 prosumers, 24 hours):

| Scenario | P2P kWh | P2P utilisation | Regulator bonus (EUR/day) | Bans | Grid import (kWh) |
|---|---:|---:|---:|---:|---:|
| baseline | 152.5 | 85.0 % | 0.00 | 0 | 409.7 |
| fixed | 175.9 | 98.0 % | 2.20 | 16 | 409.7 |
| adaptive | 170.0 | 94.8 % | 2.00 | 16 | 409.7 |
| pv_shortage | 151.8 | 96.9 % | 1.81 | 16 | 439.7 |

Bans are issued with every seed; with seed 2026 they also change the P2P trades of the
adaptive scenario (with seed 42 they only change its local-market trades). The full regulator study over six seeds is in
`docs/member3_experiment_notes.md`; it is reproduced by `tools/member3_*.py`.

## 5. Tests and quality

```bash
python -m pytest -q
```

158 automated tests cover every module (blockchain security and tampering,
interface checks, prosumer model and decisions, P2P and local market, regulator
and metrics, report, submission ZIP) and full runs of all scenarios. GitHub
Actions runs them, plus the full demo, on every change (Linux and Windows,
Python 3.11 and 3.13).

## 6. Repository structure

```
gridshare/
  contract.py        shared data types and validation between the modules
  prosumer_model.py  Member 1 – household archetypes, load and PV profiles
  forecast.py        Member 1 – PV and price forecasts
  prosumer.py        Member 1 – self-balancing, hourly household states
  decision.py        Member 1 – side, quantity, P2P and local-market prices
  trading.py         Member 2 – P2P matching, local double auction, grid settlement
  regulator.py       Member 3 – regulator policy
  metrics.py         Member 3 – hourly KPIs and anti-gouging violations
  charts.py          Member 3 – comparison charts
  blockchain.py      Member 4 – Proof-of-Stake ledger
  simulation.py      Member 4 – hourly controller and scenarios
  report.py          Member 4 – HTML report
  fixtures.py        loaders for the example files used by the tests
  stubs/             simple reference implementations used by some tests
run_demo.py          command-line demo
docs/                regulator specification and experiment notes
tests/               automated tests
tools/               regulator experiments, example-file generator, submission ZIP builder
example_inputs/, example_outputs/   example data for the tests
```

The submission ZIP is built with
`python tools/make_submission.py --slides <deck.pdf>`: it packages the code and the
slides, then unzips the package in a temporary folder and runs the tests and the
demo there before you hand it in.

**Team:** Member 1 – prosumers, forecasts and decisions · Member 2 – P2P and local
market · Member 3 – regulator, metrics and charts · Member 4 – blockchain,
simulation, demo and integration.
