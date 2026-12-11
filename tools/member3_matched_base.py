"""Matched-base regulator comparison, without modifying source files.

Run from the GridShare root. By default uses new seed values (not the three
used for preliminary tuning). Use --require-real for the final integration
experiment. Compares fixed and adaptive rewards with the same base amount,
priority, ban setting and input traces. Outputs an exploratory comparison,
not a claim of equal subsidy budgets or global optimality.
"""
import argparse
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
from gridshare.simulation import config_for, load_modules, run_simulation, summarise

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
                prosumer_module=sources['prosumer'], decision_module=sources['decision'], trading_module=sources['trading'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', type=int, nargs='+', default=[17, 81, 2026],
                        help='Seed values for paired experiments')
    parser.add_argument('--require-real', action='store_true',
                        help='Stop unless all six modules are real')
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error('Seeds must be distinct')
    _, _, sources = load_modules(False)
    required = ('regulator', 'trading', 'metrics')
    if args.require_real:
        required = ('prosumer', 'decision', 'regulator', 'trading', 'metrics', 'charts')
    missing = [name for name in required if not sources[name].startswith('real')]
    if missing:
        raise SystemExit('Required real modules not active: ' + ', '.join(missing))
    print('Module sources:', sources, flush=True)
    fully_integrated = all(sources[name].startswith('real') for name in ('prosumer', 'decision', 'regulator', 'trading', 'metrics', 'charts'))
    if not fully_integrated:
        print('PRELIMINARY: some modules are stubs.', flush=True)
    rows = []
    for seed in args.seeds:
        for scale in (1.0, 0.5):
            rows.append(experiment('matched_base', 'price_only', seed, scale, 0.0,
                                   False, False, 'price', 'none'))
            rows.append(experiment('matched_base', 'original_combined', seed, scale, 0.05,
                                   True, True, 'green_first', 'adaptive', 0.0125))
            for base in (0.0175, 0.025):
                rows.append(experiment('matched_base', f'fixed_{base:.4f}', seed, scale, 0.0,
                                       True, False, 'green_first', 'fixed', base))
                for gain in (0.010, 0.025):
                    rows.append(experiment('matched_base', f'adaptive_b{base:.4f}_k{gain:.3f}', seed, scale, gain,
                                           True, False, 'green_first', 'adaptive', base))
            print(f'Completed paired runs: seed={seed}, PV scale={scale}', flush=True)
    label = 'full' if fully_integrated else 'preliminary'
    seed_tag = '_'.join(map(str, args.seeds))
    out = ROOT / 'results' / f'member3_matched_base_{label}_{seed_tag}.csv'
    out.parent.mkdir(exist_ok=True)
    with out.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'All checks passed for {len(rows)} runs. Results: {out}')
    for scale, name in sorted({(r['pv_scale'], r['experiment']) for r in rows}):
        group = [r for r in rows if r['pv_scale'] == scale and r['experiment'] == name]
        def avg(key):
            vals = [r[key] for r in group if r[key] is not None]
            return f'{statistics.mean(vals):.3f}' if vals else 'N/A'
        print(f'PV={scale:.1f} {name:28} utilisation={avg("p2p_utilisation_pct")}% '
              f'fluctuation={avg("mean_hourly_change_pp")} pp '
              f'bonus=EUR {avg("bonus_eur")} fairness={avg("mean_active_fairness")}')


if __name__ == '__main__':
    main()
