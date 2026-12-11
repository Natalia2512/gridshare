# Member 3 — regulator evaluation

**Status (9 December 2026):** The Member 3 regulator, metrics and charts are merged into `main`. Integration with the real trading engine on `member_2` (commit `7656bf6f3a299617e9fd1b0616a878e4c5701ca1`) passed 111 tests and all four standard scenarios in the local run. The prosumer and decision modules still used stubs, so all numerical findings below are preliminary, not final results.

## Experiments

The first two studies contain 39 and 48 runs respectively (87 runs before matched-base validation), with seeds 7, 42 and 123, 100 prosumers and 24 hourly steps. The weather comparisons use PV scaling factors of 1.0 and 0.3. All values in this section are means across the three seeds.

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

## Matched-base validation on new seeds

The third study contains 48 additional runs (135 total across the three study scripts, including repeated control configurations). It uses seeds 17, 81 and 2026, the real trading engine, and stub prosumer and decision modules. All candidate fixed/adaptive matched-base comparisons use green-first priority and no bans; the original combined policy uses bans, so comparisons against it do not isolate feedback alone.

| Strategy | Mean utilisation, normal PV | Mean utilisation, PV shortage | Mean subsidy, normal PV (EUR/day) | Mean adjacent-tradable-hour change, normal PV (pp) |
|---|---:|---:|---:|---:|
| Price-only | 53.14% | 47.81% | 0.000 | 8.83 |
| Original adaptive + bans | 77.49% | 72.27% | 1.717 | 34.06 |
| Fixed 0.0175 EUR/kWh | 86.00% | 80.40% | 1.705 | 9.44 |
| Adaptive base 0.0175, gain 0.010 | 86.76% | 81.80% | 1.721 | 10.88 |
| Adaptive base 0.0175, gain 0.025 | 86.26% | 81.03% | 1.736 | 13.05 |
| Fixed 0.0250 EUR/kWh | 91.74% | 90.16% | 2.599 | 6.86 |
| Adaptive base 0.0250, gain 0.010 | 91.73% | 90.01% | 2.551 | 6.86 |
| Adaptive base 0.0250, gain 0.025 | 91.72% | 89.73% | 2.477 | 6.87 |

The fixed 0.0250 policy and adaptive base 0.0250, gain 0.010 policy have nearly identical utilisation. The latter uses slightly less subsidy (about EUR 0.048 per normal-PV simulated day), which is too small to claim a robust advantage from these three seeds. Neither guarantees the 90% target in every run: the adaptive candidate spans 88.35–94.46% across the six seed/weather combinations; the fixed policy spans 88.64–94.49%.

Shortlist both policies for final integration, plus the original combined policy and price-only control. A candidate adaptive configuration is base bonus 0.025 EUR/kWh, gain 0.010, target 0.90, maximum bonus 0.06 EUR/kWh, green-first priority and bans disabled. This is not a production change or a confirmed optimum. The matched-base test controls initial bonus, priority and ban setting, but not realised subsidy expenditure. A fixed policy remains a valid choice if feedback gives no meaningful benefit.

**Decision:** stop preliminary tuning. Preserve the existing merged regulator and repeat the comparisons when the real prosumer and decision modules are active. Report the actual results, even if a fixed policy wins. Use fresh seeds for any further validation following retuning.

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


## Final integrated evaluation — 11 December 2026

All six real modules are active. The integrated model was
evaluated through 135 additional comparative simulations,
followed by 36 production-policy validation runs.

The final adaptive gain is 0.010, reduced from 0.050.
The base reward remains 0.0125 EUR/kWh. Green-first
priority and anti-gouging safeguards are retained.

### Final acceptance results

Six seeds: 7, 42, 123, 17, 81 and 2026.
PV scales: 1.0 and 0.5.
Each simulation uses 100 prosumers and 24 hourly steps.

| Policy | Normal PV | PV shortage | Mean subsidy normal | Mean subsidy shortage |
|---|---:|---:|---:|---:|
| Baseline | 91.21% | 83.68% | EUR 0 | EUR 0 |
| Fixed | 95.38% | 95.70% | EUR 2.020 | EUR 1.732 |
| Adaptive | 94.94% | 95.70% | EUR 1.891 | EUR 1.649 |

Values are arithmetic means across six seeds.

- All 157 automated tests passed after implementation changes.
- All four standard simulation scenarios passed.
- All 36 acceptance runs passed blockchain and energy checks.
- Adaptive utilisation exceeded 90% in all 12 tested cases.
- Adaptive utilisation ranged from 92.30% to 97.22%.
- Adaptive subsidies were lower in all 12 matched comparisons.
- Mean subsidy expenditure was 5.66% lower than fixed,
  with a utilisation difference of -0.22 percentage points.
- The adaptive policy recorded 60 cumulative hourly bans.

### Final decision

Retain the adaptive policy with gain 0.010 and base
bonus 0.0125 EUR/kWh. This provides a useful trade-off
between P2P utilisation and subsidy expenditure.

The fixed policy remains a strong alternative and achieves
slightly higher utilisation under normal PV conditions.

The final experiments reuse the six study seeds, so the
results establish performance in tested conditions rather
than a guarantee for every possible community.

The previous sections contain historical stub-based
results using PV scale 0.3 and must not be interpreted
as the final integrated results.

Current experiment scripts use PV scale 0.5, consistent
with the integrated household model.
