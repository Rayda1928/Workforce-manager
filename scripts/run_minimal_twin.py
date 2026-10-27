"""Run one deterministic simulated day with the DevelopmentPolicy (normal day or load check).

Usage:
    python scripts/run_minimal_twin.py [--config configs/normal_day.yaml] [--seed 42]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.config import DEFAULT_CONFIG_PATH, load_config  # noqa: E402
from callverse_workforce.routing import DevelopmentPolicy  # noqa: E402
from callverse_workforce.tracing.io import save_result  # noqa: E402
from callverse_workforce.twin import run_simulation  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--out", default=None, help="output directory (default: artifacts/results/<scenario>_seed<seed>)")
    args = parser.parse_args()

    config = load_config(args.config)
    result = run_simulation(config, DevelopmentPolicy(), seed=args.seed)
    m = result.metrics
    out_dir = Path(args.out) if args.out else ROOT / "artifacts" / "results" / f"{result.scenario_name}_seed{result.seed}"
    paths = save_result(result, out_dir)

    rb = m["reward_breakdown"]
    print(f"CallVerse minimal Digital Twin - scenario={m['scenario']} seed={m['seed']} policy=DevelopmentPolicy")
    print(f"purpose={config.scenario.purpose}  (synthetic twin, NOT calibrated to a real agency)")
    if config.scenario.purpose == "DEVELOPMENT_LOAD_CHECK_ONLY":
        print("!! DEVELOPMENT_LOAD_CHECK_ONLY: exercises stressed code paths; not a scientific scenario !!")
    print()
    rows = [
        ("generated contacts", m["generated_contacts"]),
        ("resolved contacts", m["resolved_contacts"]),
        ("human service starts (events; HIR below is per contact)", m["human_service_starts"]),
        ("AI attempts", m["ai_attempts"]),
        ("AI visible failures (escalated)", f"{m['ai_visible_failures']} ({m['ai_escalations']})"),
        (
            "false AI resolutions (found in day / settled at horizon)",
            f"{m['false_ai_resolutions']} ({m['false_ai_discovered_in_day']} / {m['false_ai_settled_at_horizon']})",
        ),
        ("WAIT decisions (re-evaluations)", f"{m['wait_decisions']} ({m['wait_reevaluations']})"),
        ("callbacks scheduled", m["callbacks_scheduled"]),
        ("abandonments", m["abandonments"]),
        ("missed deadlines", m["missed_deadlines"]),
        ("unfinished contacts", m["unfinished_contacts"]),
        ("recontacts created (not created)", f"{m['recontacts_created']} ({m['recontacts_not_created']})"),
        (
            "HIR instance-level / root-level",
            f"{m['human_intervention_rate']['instance_level']:.3f} / {m['human_intervention_rate']['root_level']:.3f}",
        ),
        ("HUMAN routing rate (decisions selecting HUMAN)", f"{m['human_routing_rate']:.3f}"),
        ("human busy minutes", f"{m['human_busy_minutes']:.1f}"),
        (
            "advisor capacity: advisors x minutes = capacity; utilization",
            f"{m['capacity']['n_advisors']} x {m['capacity']['operating_minutes']:.0f} = "
            f"{m['capacity']['capacity_minutes']:.0f}; {m['capacity']['utilization']:.3f}",
        ),
        ("online wait mean / p90 (min)", f"{m['online_wait_minutes']['mean']:.2f} / {m['online_wait_minutes']['p90']:.2f}"),
        ("decisions", m["decisions"]),
    ]
    for label, value in rows:
        print(f"  {label:<58} {value}")
    rec = m["reconciliation"]
    print(
        f"\n  reconciliation: instances={rec['instances_created']} (exogenous={rec['exogenous_instances']}, "
        f"recontacts={rec['recontact_instances']}) sum_terminal={rec['sum_terminal']} balanced={rec['balanced']}"
    )
    print(f"  outcomes: {m['outcomes']}")
    print(f"  stress indicators: {m['stress_indicators']}")
    cb = m["callback"]
    print(
        f"  callbacks ({config.callback.model}): scheduled={cb['scheduled']} dials={cb['dial_attempts']} "
        f"answer rate={cb['per_dial_answer_rate']:.3f} reasons={cb['reasons']}"
    )
    print(f"  action distribution: {m['action_distribution']}")
    mf = m["mask_freedom"]
    print(
        f"  mask freedom: mean valid={mf['mean_valid_actions']:.3f} histogram={mf['valid_action_histogram']} "
        f"forced share={mf['forced_decision_share']:.3f}"
    )
    print(f"  action valid share: { {k: round(v, 3) for k, v in mf['action_valid_share'].items()} }")
    dt = m["smdp_delta_t_minutes"]
    print(f"  SMDP delta_t: mean={dt['mean']:.3f} max={dt['max']:.3f} zero-share={dt['zero_share']:.3f}")
    print(f"\n  TOTAL REWARD: {m['total_reward']:.3f}")
    for key in (
        "resolution", "human_busy", "ai_busy", "online_waiting", "callback_pending", "abandonment",
        "missed_deadline", "false_ai", "callback_failure", "unfinished",
    ):
        print(f"    {key:<18} {rb[key]:>11.3f}")
    print(
        f"    exposures: human_busy_min={rb['human_busy_minutes']:.1f} ai_busy_min={rb['ai_busy_minutes']:.1f} "
        f"online_wait_contact_min={rb['online_waiting_contact_minutes']:.1f} "
        f"callback_pending_contact_min={rb['callback_pending_contact_minutes']:.1f}"
    )
    print(f"\n  results written to {out_dir}")
    for name, path in paths.items():
        print(f"    {name:<12} {path.name}")


if __name__ == "__main__":
    main()
