"""Member 4 - results page of a demo run.

`run_demo.py` calls build_report() at the end of every run. The result is ONE
small file (results/report.html) that looks like the terminal output and shows
only what matters: the scenario numbers, one day hour by hour, the last blocks
and the checks. It needs no internet, so it is also the backup of the live demo.
Everything else (all hours, all trades, the full chain, the charts) stays in the
CSV, JSON and PNG files of the same folder. Only the standard library is used.
"""
from __future__ import annotations

import html
import os
from typing import Dict, List, Sequence, Tuple

from .contract import SimulationResult

BAR = 40          # characters of the longest bar
LAST_BLOCKS = 4

CSS = """
body { margin:0; background:#0c0c0c; color:#cccccc; }
pre { margin:0; padding:28px 36px; font:19px/1.45 "Cascadia Mono", Consolas, Menlo, monospace; }
b { color:#f2f2f2; font-weight:normal; }
.ok { color:#16c60c; }
.bad { color:#ff5f56; }
.hi { color:#f9a03f; }
.dim { color:#8a8a8a; }
"""


def _e(x) -> str:
    return html.escape(str(x), quote=True)


def _c(cls: str, text) -> str:
    return f'<span class="{cls}">{_e(text)}</span>'


def _checks(entry: Dict) -> List[Tuple[str, bool, str]]:
    res: SimulationResult = entry["result"]
    ok_t, errs_t, what_t = entry["tamper"]
    s = entry["summary"]
    return [
        ("at least 24 hours and 10 validators", s["steps"] >= 24 and s["validators"] >= 10,
         f"{s['steps']} hours, {s['validators']} validators"),
        ("blockchain valid", res.chain_valid, "; ".join(res.chain_errors[:3])),
        ("every trade is on the blockchain", res.all_trades_on_chain,
         f"{s['n_transactions_on_chain']} transactions on chain"),
        ("a modified trade is detected", (not ok_t) or not res.ledger.chain, what_t),
        ("energy balance: PV + import - export = demand", res.energy_balance_ok, "broken in at least one hour"),
    ]


def _scenarios(summaries: Sequence[Dict]) -> List[str]:
    out = [f"<b>{'scenario':<13}{'P2P kWh':>9}   {'P2P use':>7}{'bans':>8}{'bonus EUR':>11}{'import kWh':>12}</b>"]
    for s in summaries:
        use = s["p2p_of_tradable"]
        out.append(f"{_e(s['scenario']):<13}{s['p2p_kwh']:>9.1f}   {_c('hi', format(use, '>7.1%'))}"
                   f"{s['n_banned_total']:>8}{s['regulator_bonus_eur']:>11.2f}{s['grid_import_kwh']:>12.1f}")
    out.append(_c("dim", "P2P use = energy traded between neighbours / energy they could have traded"))
    return out


def _day(res: SimulationResult) -> List[str]:
    top = max((m.p2p_kwh for m in res.metrics[:24]), default=0.0)
    out = [f"<b>{'hour':<6}{'PV kWh':>8}{'demand':>9}{'P2P kWh':>10}</b>"]
    for m in res.metrics[:24]:
        n = round(m.p2p_kwh / top * BAR) if top > 0 else 0
        line = f"{m.step:02d}    {m.total_pv_kwh:>8.1f}{m.total_demand_kwh:>9.1f}{m.p2p_kwh:>10.1f}   "
        out.append(line + _c("hi", "#" * n) if n else _c("dim", line.rstrip()))
    return out


def _chain(entry: Dict) -> List[str]:
    chain = entry["result"].ledger
    ok_t, errs_t, what_t = entry["tamper"]
    out = [f"<b>{'block':<7}{'hash':<15}{'previous':<15}{'written by':<13}{'signed':<9}{'trades':>6}</b>"]
    for b in chain.chain[-LAST_BLOCKS:]:
        signed = f"{len(b.signatures)}/{len(chain.validators)}"
        out.append(f"#{b.index:<6}{_e(b.block_hash[:12]):<15}{_e(b.prev_hash[:12]):<15}{_e(b.proposer_id):<13}"
                   f"{signed:<9}{len(b.transactions):>6}")
    if chain.chain:
        out += ["", f"test: {_e(what_t)}",
                "      " + (_c("bad", "not detected") if ok_t else _c("ok", "detected: ") + _e(errs_t[0]))]
    return out


def build_report(entries: Sequence[Dict], out_path: str, command: str = "", all_passed: bool = True) -> str:
    """entries: one dict per scenario with keys 'summary', 'result', 'tamper' (ok, errors, description)."""
    if not entries:
        raise ValueError("no scenario results to report")
    cfg = entries[0]["result"].config
    # the day and the blocks shown are those of the adaptive scenario, if it was run
    main = next((e for e in entries if e["summary"]["scenario"] == "adaptive"), entries[0])
    per = [_checks(e) for e in entries]
    all_passed = all_passed and all(ok for checks in per for _, ok, _ in checks)

    out: List[str] = []
    if command:
        out += [_c("dim", "> ") + f"<b>{_e(command)}</b>", ""]
    out += [f"GridShare 100   {cfg.n_prosumers} homes, {cfg.n_steps} hours, {cfg.n_validators} validators, seed {cfg.seed}", ""]
    stubs = [k for k, v in entries[0]["result"].module_sources.items() if v.startswith("stub")]
    if stubs:
        out += [_c("bad", f"Placeholder modules in use: {', '.join(stubs)}"), ""]
    out += _scenarios([e["summary"] for e in entries])
    out += ["", "", _c("ok", f"one day, hour by hour ({main['summary']['scenario']})")] + _day(main["result"])
    out += ["", "", _c("ok", f"last blocks of the chain ({main['summary']['scenario']})")] + _chain(main)
    out += ["", "", _c("ok", "checks")]
    for i, (check, _, _) in enumerate(per[0]):
        failed = [(e["summary"]["scenario"], p[i][2]) for e, p in zip(entries, per) if not p[i][1]]
        out.append((_c("bad", "FAILED") if failed else _c("ok", "ok    ")) + f"  {_e(check)}")
        out += [" " * 8 + _c("bad", f"{scen}: {detail}") for scen, detail in failed]
    out += ["", _c("ok", "ALL CHECKS PASSED") if all_passed else _c("bad", "SOME CHECKS FAILED")]

    doc = ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width, initial-scale=1'>"
           f"<title>GridShare 100</title><style>{CSS}</style></head>"
           f"<body><pre>{chr(10).join(out)}</pre></body></html>")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return out_path
