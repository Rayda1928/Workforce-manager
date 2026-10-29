"""CallVerse Workforce Manager — live demo of ONE simulated day (illustration only, not an experimental result).

Runs the frozen WorkforceManagerAgent (PPO e1_s500 + supervision loop, Phase F selected configuration) on one
Digital Twin day, then narrates the day: routing decisions, KPIs, emergency alerts, Twin what-if, recommendation,
manager approval, temporary prudence and the automatic return to PPO. Ends with a same-day comparison against
PPO alone, RulePolicy and AI-first.

Read-only use of the project code: nothing in src/, artifacts/ or the protocols is modified.
Demo seeds are outside every registered seed range (see src/callverse_workforce/seeds.py); they are NOT evaluation data.

Usage:
    python demo/run_demo.py                       # AI_DEGRADATION day 9004 / cell 2: alert -> what-if -> approval -> prudence
    python demo/run_demo.py --seed 9001 --cell 0  # alerts where the what-if says KEEP_PPO (no manager request)
    python demo/run_demo.py --family NORMAL --seed 9002 --pace 0.05
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.agent import evaluation as AE  # noqa: E402
from callverse_workforce.agent.config import SupervisionConfig  # noqa: E402
from callverse_workforce.phase_d.grid import MIXTURE_CELLS  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e.scenarios import FAMILIES, DaySpec  # noqa: E402
from callverse_workforce.seeds import (  # noqa: E402
    FINAL_TEST_RESERVED, PHASE_F_DEV_SEEDS, PHASE_F_TEST_SEEDS, V2_HEADROOM_CAL_SEEDS, V2_HEADROOM_EVAL_SEEDS,
)

BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
FINAL_MODELS = ROOT / "artifacts" / "final_test_v1_1" / "model_hashes.json"
SELECTION = ROOT / "artifacts" / "phase_f" / "dev" / "selection.json"
DEMO_SEEDS = range(9000, 9100)  # demo only; no registered range uses 9000-9099
assert not set(DEMO_SEEDS) & (set(FINAL_TEST_RESERVED) | set(PHASE_F_DEV_SEEDS) | set(PHASE_F_TEST_SEEDS)
                              | set(V2_HEADROOM_EVAL_SEEDS) | set(V2_HEADROOM_CAL_SEEDS))
START_HOUR = 8

B, DIM, RED, GRN, YEL, CYN, MAG, RST = ("\033[1m", "\033[2m", "\033[31m", "\033[32m", "\033[33m", "\033[36m", "\033[35m", "\033[0m")


def clock(t: float) -> str:
    m = int(round(t))
    return f"{START_HOUR + m // 60:02d}:{m % 60:02d}"


def say(t: float, color: str, tag: str, text: str, pace: float) -> None:
    print(f"{DIM}[{clock(t)}]{RST} {color}{B}{tag:<11}{RST} {text}", flush=True)
    time.sleep(pace)


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def model_path(name: str = "e1_s500") -> str:
    """Frozen checkpoint of model_hashes.json, portable: the recorded absolute path is re-rooted on this clone of the
    repository (from its artifacts/ part) and the file must match the recorded SHA-256 (same frozen model)."""
    rec = load(FINAL_MODELS)["models"][name]
    p = Path(rec["path"])
    if not p.exists():
        parts = Path(rec["path"].replace("\\", "/")).parts  # a Windows path recorded on another machine
        p = ROOT.joinpath(*parts[[x.lower() for x in parts].index("artifacts"):])
    if hashlib.sha256(p.read_bytes()).hexdigest() != rec["sha256"]:
        raise SystemExit(f"checkpoint {p} does not match the frozen SHA-256 of {name}")
    return str(p)


def narrate(agent, pace: float, every: int) -> None:
    n_dec, last_policy = 0, None
    for r in agent.memory.records():
        k, t = r["kind"], r["t"]
        if k == "DecisionRecord":
            n_dec += 1
            changed, last_policy = r["policy_used"] != last_policy, r["policy_used"]
            if changed or n_dec % every == 1 or (r["policy_used"] != "PPO" and n_dec % 8 == 1):
                col = GRN if r["policy_used"] == "PPO" else YEL
                g = f"  guardrail={r['guardrail']}" if r["guardrail"] else ""
                say(t, col, "ROUTE", f"contact {r['contact_id']} ({r['decision_type']}) -> {B}{r['action']}{RST}"
                                     f"  by {r['policy_used']}{g}", pace / 4)
        elif k == "SupervisionSnapshot" and r["cycle"] % 4 == 0:
            q = r["kpis"]
            say(t, CYN, "KPIs", f"AI failure 30' {q['ai_failure_rate_30']:.0%} (n={q['n_ai_30']})  abandon 30' "
                                f"{q['abandonment_rate_30']:.0%}  human queue {q['human_queue_size']}  "
                                f"utilisation {q['human_utilization']:.0%}  mode {r['mode']}", pace)
        elif k == "EmergencyRecord":
            say(t, RED, "ALERT", f"emergency {r['trigger']}: observed {r['observed']:.2f} > threshold {r['threshold']:.2f}", pace * 3)
        elif k == "WhatIfRecord":
            say(t, MAG, "WHAT-IF", f"Digital Twin, {r['k']} hypothetical futures over {r['horizon']:g} min: estimated gain of "
                                   f"prudence {r['estimated_gain']:+.1f} reward (positive in {r['share_positive']:.0%} of futures)", pace * 3)
        elif k == "ExplanationRecord":
            say(t, MAG, "EXPLAIN", r["text"], pace * 3)
        elif k == "ManagerRequest":
            say(t, YEL, "MANAGER?", f"request {r['request_id']} sent to the manager (approval by exception)", pace * 2)
        elif k == "ManagerResponse":
            say(t, YEL, "MANAGER", f"{r['decision']} ({r['profile']} manager, answered at {clock(r['response_t'])})", pace * 2)
        elif k == "PrudencePeriod":
            if r["phase"] == "start":
                say(t, YEL, "PRUDENCE", f"RulePolicy takes over until {clock(r['scheduled_end'])}", pace * 2)
            else:
                say(t, GRN, "BACK", "prudence period over -> automatic return to PPO", pace * 2)
        elif k == "ModeTransition":
            say(t, DIM, "MODE", f"{r['from']} -> {r['to']}  ({r['reason']})", pace / 2)
        elif k == "TechnicalFallbackEvent":
            say(t, RED, "TECH", f"technical fallback {r['phase']}", pace * 2)


def baseline_row(label: str, kind: str, ref, day: DaySpec) -> dict:
    return EV.eval_job((label, kind, ref, BASE_PATH, (day.family, day.cell.cell_id, day.seed)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--family", default="AI_DEGRADATION", choices=FAMILIES)
    ap.add_argument("--seed", type=int, default=9004)
    ap.add_argument("--cell", type=int, default=2, choices=range(len(MIXTURE_CELLS)))
    ap.add_argument("--pace", type=float, default=0.15, help="seconds between narrated lines (0 = instant)")
    ap.add_argument("--every", type=int, default=40, help="show one routine PPO routing decision out of N")
    ap.add_argument("--no-compare", action="store_true", help="skip the same-day baseline comparison")
    a = ap.parse_args()
    if a.seed not in DEMO_SEEDS:
        raise SystemExit(f"demo seeds must be in {DEMO_SEEDS.start}-{DEMO_SEEDS.stop - 1} (registered ranges stay untouched)")

    model = model_path()
    rule = load(V11_FROZEN)["frozen"]["RulePolicy"]
    cfg = SupervisionConfig(**load(SELECTION)["selected_config"])
    day = DaySpec(a.family, MIXTURE_CELLS[a.cell], a.seed)

    print(f"\n{B}CallVerse Workforce Manager — one simulated day{RST}")
    print(f"scenario {B}{day.family}{RST}  cell {day.cell.cell_id}  seed {day.seed}  (demo seed, not evaluation data)")
    print(f"routing core: frozen PPO e1_s500   supervision: {cfg.config_id()}")
    print(f"{DIM}The agent sees only observable data; the scenario family is hidden from it.{RST}\n")

    t0 = time.perf_counter()
    row = AE.run_agent_day(day, model, cfg, rule, BASE_PATH, keep_audit=True)
    agent = row["_agent"]
    print(f"{DIM}(day simulated in {time.perf_counter() - t0:.1f}s — replaying the agent's log){RST}\n")
    narrate(agent, a.pace, a.every)

    s = row["agent"]
    routed = Counter({k: v for k, v in s["routed_by"].items()})
    print(f"\n{B}End of day{RST}")
    print(f"  contacts routed by: {dict(routed)}")
    print(f"  emergencies {len(s['emergencies'])}  what-ifs {len(s['whatifs'])}  manager requests {len(s['requests'])}  "
          f"approvals {s['approvals']}  rejections {s['rejections']}  prudence {s['prudence_minutes']:.0f} min")
    print(f"  actions: " + "  ".join(f"{k} {v:.0%}" for k, v in row["action_share"].items()))

    if a.no_compare:
        return
    print(f"\n{B}Same day, same customers — comparison{RST}")
    rows = [("Agent (PPO + supervision)", row)]
    rows.append(("PPO alone", AE.run_agent_day(day, model, SupervisionConfig(enabled=False), rule, BASE_PATH)))
    rows.append(("RulePolicy", baseline_row("RulePolicy", "rule", ("RulePolicy", rule), day)))
    rows.append(("AI-first", baseline_row("AIFirst", "rule", ("AIFirstPolicy", {}), day)))
    print(f"  {'policy':<28}{'reward':>9}{'resolved':>10}{'abandon':>9}{'wait p90':>10}")
    for name, r in rows:
        print(f"  {name:<28}{r['total_reward']:>9.1f}{r['resolution_rate_instance']:>10.1%}{r['abandonment_rate']:>9.1%}"
              f"{r['online_wait_p90']:>9.1f}m")
    print(f"\n{DIM}One day is an illustration. The validated results are the pre-registered tests "
          f"(reports/final_test_v1_1_report.md, reports/phase_f_dev_closure_report.md).{RST}\n")


if __name__ == "__main__":
    main()
