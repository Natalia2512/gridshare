"""Read-only Member 3 experiments; run from the GridShare repository root.

Uses the installed simulator and changes regulator parameters in memory only.
Compares fixed and adaptive rewards with bans disabled, plus the original combined policy.
Writes experiment summaries to results/member3_policy_comparison.csv.
"""
import csv
import statistics
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path.cwd()
if not (ROOT / 'gridshare' / 'simulation.py').is_file():
    raise SystemExit('Run this script from your cloned gridshare repository root.')
sys.path.insert(0, str(ROOT))
from gridshare import regulator
from gridshare.simulation import config_for, run_simulation, summarise

SEEDS = (42, 7, 123)
original_policy = regulator.get_policy


def experiment(study, label, seed, scale, gain, reward=True, bans=True, priority='green_first', mode='adaptive', base_bonus=0.0125):
    def policy(step, previous_metrics, config):
        p = original_policy(step, previous_metrics, config)
        return replace(p,
                       p2p_bonus_eur_per_kwh=p.p2p_bonus_eur_per_kwh if reward else 0.0,
                       priority_rule=priority,
                       banned_prosumers=p.banned_prosumers if bans else [],
                       price_cap_eur_per_kwh=p.price_cap_eur_per_kwh if bans else None,
                       max_markup=p.max_markup if bans else None)
    config = config_for('pv_shortage' if scale == 0.5 else 'adaptive', seed=seed,
                        regulator_mode=mode, pv_scale=scale)
    with patch.object(regulator, 'ADAPTIVE_GAIN', gain), patch.object(regulator, 'FIXED_BONUS', base_bonus), patch.object(regulator, 'get_policy', policy):
        result = run_simulation(config)
    summary = summarise(result)
    for key in ('chain_valid', 'all_trades_on_chain', 'energy_balance_ok'):
        if not summary[key]:
            raise RuntimeError(f'{label}, seed {seed}: {key} failed')
    sources = summary['module_sources'] if 'module_sources' in summary else result.module_sources
    for name in ('regulator', 'trading', 'metrics'):
        if not sources[name].startswith('real'):
            raise RuntimeError(f'{name} is not using the real implementation')
    active = [m for m in result.metrics if m.tradable_kwh > 1e-9]
    # Compare only adjacent tradable hours, not jumps over hours with no opportunity.
    deltas = [abs(b.p2p_potential_share - a.p2p_potential_share)
              for a, b in zip(active, active[1:]) if b.step == a.step + 1]
    return dict(study=study, experiment=label, seed=seed, pv_scale=scale, gain=gain,
                reward=reward, bans=bans, priority=priority, mode=mode, base_bonus_eur_per_kwh=base_bonus,
                p2p_utilisation_pct=round(100*summary['p2p_of_tradable'], 4),
                p2p_kwh=summary['p2p_kwh'], tradable_kwh=summary['tradable_kwh'],
                active_hours=len(active), hours_at_target=sum(m.p2p_potential_share >= .9 for m in active),
                mean_hourly_change_pp=round(100*statistics.mean(deltas), 4) if deltas else None,
                mean_active_fairness=round(statistics.mean(m.fairness_jain for m in active), 5) if active else None,
                bonus_eur=summary['regulator_bonus_eur'],
                net_aggregator_payments_eur=summary['community_cost_eur'],
                prosumer_net_cost_eur=summary['prosumer_net_cost_eur'],
                external_grid_net_cost_eur=round(config.grid_retail_price*summary['grid_import_kwh']-config.grid_feed_in_price*summary['grid_export_kwh'], 4),
                ban_occurrences=summary['n_banned_total'],
                distinct_banned_prosumers=len({pid for m in result.metrics[:-1] for pid in m.violators}) if bans and mode != 'none' else 0,
                prosumer_module=sources['prosumer'], decision_module=sources['decision'])


def main():
    rows = []
    for seed in SEEDS:
        for scale in (1.0, 0.5):
            # Green-first is held constant, except for the original price-only baseline.
            rows.append(experiment('policy', 'price_only', seed, scale, 0.0,
                                   False, False, 'price', 'none'))
            for bonus in (0.0125, 0.0175, 0.025):
                rows.append(experiment('policy', f'fixed_{bonus:.4f}', seed, scale, 0.0,
                                       True, False, 'green_first', 'fixed', bonus))
            for gain in (0.010, 0.025, 0.050):
                rows.append(experiment('policy', f'adaptive_{gain:.3f}', seed, scale, gain,
                                       True, False))
            rows.append(experiment('policy', 'original_combined', seed, scale, 0.050,
                                   True, True))
    out = ROOT / 'results' / 'member3_policy_comparison.csv'
    out.parent.mkdir(exist_ok=True)
    with out.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    print('All run checks passed. Results:', out)
    print('Prosumer / decision modules:', rows[0]['prosumer_module'], '/', rows[0]['decision_module'])
    print('\nMean results across seeds (utilisation, hourly fluctuation, bonus, bans):')
    groups = sorted({(r['study'], r['experiment'], r['pv_scale']) for r in rows})
    for study, label, scale in groups:
        group = [r for r in rows if (r['study'],r['experiment'],r['pv_scale']) == (study,label,scale)]
        def avg(key):
            vals = [r[key] for r in group if r[key] is not None]
            return f'{statistics.mean(vals):.2f}' if vals else 'N/A'
        print(f'{study:16} {label:14} PV={scale:.1f}  util={avg("p2p_utilisation_pct")}%  change={avg("mean_hourly_change_pp")} pp  bonus=EUR {avg("bonus_eur")}  bans={avg("ban_occurrences")}')


if __name__ == '__main__':
    main()
