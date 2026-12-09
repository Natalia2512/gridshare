# Member 3 — regulator evaluation (preliminary)

**Status (9 December 2026):** The Member 3 regulator, metrics and charts are merged into `main`. Integration with the real trading engine on `member_2` (commit `7656bf6f3a299617e9fd1b0616a878e4c5701ca1`) passed 111 tests and all four standard scenarios in the local run. The prosumer and decision modules still used stubs, so all numerical findings below are preliminary, not final results.

## Experiments

The first two studies contain 39 and 48 runs respectively (87 total), with seeds 7, 42 and 123, 100 prosumers and 24 hourly steps. The weather comparisons use PV scaling factors of 1.0 and 0.3. All values in this section are means across the three seeds.

| Strategy | P2P utilisation, normal PV | P2P utilisation, PV shortage | Subsidy, normal PV (EUR/day) |
|---|---:|---:|---:|
| Price-only | 50.67% | 46.49% | 0.00 |
| Fixed bonus 0.0125 EUR/kWh | 71.83% | 65.42% | 0.91 |
| Fixed bonus 0.0175 EUR/kWh | 85.75% | 83.01% | 1.52 |
| Fixed bonus 0.0250 EUR/kWh | 93.02% | 91.03% | 2.36 |
| Original adaptive policy | 77.94% | 76.07% | 1.59 |

- Sensitivity: lowering the feedback gain from 0.050 to 0.025 reduced mean subsidy spending from EUR 1.588 to EUR 1.239 and mean adjacent-tradable-hour utilisation changes from 34.123 to 27.312 percentage points, with utilisation decreasing from 77.943% to 77.093%.
- Ablation: enabling bans gave no measurable P2P utilisation improvement in the tested cases. Retain the mechanism as a candidate; do not conclude that bans are ineffective for all future inputs.
- Fixed versus adaptive: the strongest tested fixed bonus reached the target on average, while the original adaptive policy did not. The different base reward sizes make this comparison insufficient to isolate the benefit of feedback. The matched-base experiment controls for that difference, but does not impose equal realised subsidy budgets.

## Reproduction

Run from the repository root with the virtual environment activated and the real trading module available. The scripts use temporary in-memory parameter overrides, not persistent source changes, and write CSV files under `results/`.

```bash
python3 tools/member3_experiments.py
python3 tools/member3_policy_comparison.py
python3 tools/member3_matched_base.py
```

The matched-base study uses seeds 17, 81 and 2026 by default. Once all real modules are integrated:

```bash
python3 -m pytest -q
python3 run_demo.py --scenario all --quiet --no-open
python3 tools/member3_matched_base.py --require-real
```

The `--require-real` flag must reject runs with placeholder modules. Re-run the other studies as needed on the final integrated system and preserve the source commit, seed, scenario and module identities alongside the outputs. Do not select final regulator parameters solely from the stub-based results.

## Remaining reporting improvements

- Distinguish net prosumer payments to the aggregator from actual net external-grid expenditure (grid import multiplied by the retail tariff minus grid export multiplied by the feed-in tariff).
- Clarify that cumulative bans are hourly ban occurrences, not counts of distinct prosumers.
- Display undefined hourly P2P utilisation as unavailable when no energy can be traded. Keep the aggregate utilisation defined as total P2P energy divided by total tradable energy.
- Verify the fixed/adaptive trade-off after real prosumer and decision integration. No production regulator parameter change is proposed yet.
