"""Phase E — MaskablePPO on the frozen V1.1 Twin.

Stages (strict order; each refuses to run out of order):
    freeze     environment definition, 8 scenario families (+ audits, leakage checks, hashes), seed registry
    plan       benchmark, mean training delta_t -> gamma_fixed, compute plan, verdict rule (BEFORE training)
    search     8 configs x 2 seeds at the reduced budget; full-validation evaluation; frozen selection
    full       5 SMDP seeds + 3 Transition-PPO + 3 Myopic at the full budget; validation-only checkpoint selection
    dev        open development evaluation (1601-1680) ONCE; paired statistics; pre-registered verdict
    report
Usage: .venv/Scripts/python scripts/run_phase_e.py --stage <stage> --workers 14
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.config import load_config  # noqa: E402
from callverse_workforce.encoding import OBSERVATION_DIM  # noqa: E402
from callverse_workforce.phase_d.grid import MIXTURE_CELLS, rationale_hash  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e import scenarios as SC  # noqa: E402
from callverse_workforce.phase_e import training as TR  # noqa: E402
from callverse_workforce.phase_e.env import REWARD_SCALE, CallVerseRoutingEnv  # noqa: E402
from callverse_workforce.phase_e.smdp import GAMMA_MINUTE  # noqa: E402
from callverse_workforce.seeds import PPO_DEV_EVAL_SEEDS, PPO_VALIDATION_SEEDS, registry_dict  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "ppo_v1_1"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
AUDIT_SEEDS = tuple(range(100_001, 100_011))  # procedural range (>= 100000), audit only
DT_SAMPLE_SEED = 424_242
SEARCH_SEEDS = (0, 1)
FULL_SEEDS = (100, 101, 102, 103, 104)
ABLATION_SEEDS = (200, 201, 202)


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(*paths: Path) -> None:
    for p in paths:
        if not p.exists():
            raise SystemExit(f"out of order: {p.relative_to(ROOT)} must exist first")


def forbid_after_dev() -> None:
    if (OUT / "development_evaluation" / "dev_opened.json").exists():
        raise SystemExit("development evaluation already opened: no further training/selection allowed")


def baselines() -> dict[str, tuple[str, object]]:
    f = read(V11_FROZEN)["frozen"]
    return {"RulePolicy": ("baseline", ("RulePolicy", f["RulePolicy"])),
            "ThresholdPolicy": ("baseline", ("ThresholdPolicy", f["ThresholdPolicy"])),
            "AIFirstPolicy": ("baseline", ("AIFirstPolicy", {})),
            "BestFixedPolicy": ("baseline", ("BestFixedPolicy", {"action": f["BestFixedPolicy"]["action"]})),
            "RandomPolicy": ("baseline", ("RandomPolicy", {}))}


# ---------------------------------------------------------------------------
def stage_freeze(workers: int) -> None:
    forbid_after_dev()
    base = load_config(BASE_PATH)
    dump(OUT / "environment_definition.json", {
        "description": "Primary Phase E environment: Phase D pre-registered 4-cell V1.1 validation mixture x 8 scenario families",
        "phase_d_rationale_sha256": rationale_hash(),
        "mixture_cells": [c.to_dict() for c in MIXTURE_CELLS], "mixture_probabilities": list(SC.MIXTURE_PROBABILITIES),
        "families": list(SC.FAMILIES), "training_only_families": list(SC.TRAINING_ONLY),
        "training_distribution": SC.TRAINING_DISTRIBUTION,
        "training_buckets": {"normal_seasonal_60pct": ["NORMAL", "SUMMER", "RAMADAN", "OMRA_HOLIDAYS"],
                             "high_load_reduced_resource_25pct": ["HIGH_LOAD", "HUMAN_SHORTAGE"],
                             "rare_incidents_15pct": ["AI_DEGRADATION", "DEMAND_SHOCK", "WORST_DAY"]},
        "observation": {"encoder": "obs_encoder_v1", "dim": OBSERVATION_DIM, "dtype": "float32"},
        "actions": ["AI", "HUMAN", "WAIT", "CALLBACK"], "masks": "minimal V1 masks (unchanged)",
        "reward_scale": f"scaled_reward = raw_reward / {REWARD_SCALE:g} (fixed; no VecNormalize)",
        "gamma_minute": GAMMA_MINUTE, "episode": "one simulated day; true termination at end of day",
    })
    registry = {}
    for fam in SC.FAMILIES + SC.TRAINING_ONLY:
        for cell in MIXTURE_CELLS:
            cfg = SC.day_config(base, fam, cell)
            registry[f"{fam}|{cell.cell_id}"] = {"family": fam, "cell": cell.cell_id, "sha256": SC.config_hash(cfg),
                                                 "overrides": SC.family_overrides(fam)}
            dump(OUT / "scenario_configs" / f"{fam.lower()}_{cell.cell_id}.json", cfg.model_dump(mode="json"))
    dump(OUT / "scenario_registry.json", {"label": "PREDEFINED_V1_SCENARIO (synthetic)", "frozen_at_utc":
                                          dt.datetime.now(dt.timezone.utc).isoformat(), "configs": registry})
    val, dev = SC.fixed_days(PPO_VALIDATION_SEEDS), SC.fixed_days(PPO_DEV_EVAL_SEEDS)
    dump(OUT / "seed_registry.json", registry_dict() | {
        "ppo_validation_map": [d.to_dict() for d in val], "ppo_dev_map": [d.to_dict() for d in dev],
        "audit_seeds": list(AUDIT_SEEDS), "ppo_seeds": {"search": SEARCH_SEEDS, "full": FULL_SEEDS, "ablation": ABLATION_SEEDS}})
    stage_audits(base, workers)


def stage_audits(base, workers: int) -> None:
    from callverse_workforce.phase_e import audit as AU

    res = AU.audit_families(base, AUDIT_SEEDS, read(V11_FROZEN)["frozen"], workers)
    dump(OUT / "scenario_audits" / "audit.json", res)
    leak = AU.leakage_checks(base, AUDIT_SEEDS[:3], read(V11_FROZEN)["frozen"]["RulePolicy"])
    dump(OUT / "environment_checks" / "leakage_checks.json", leak)
    print("audit reconciled:", all(v["reconciled_all"] for v in res["families"].values()),
          "leakage checks:", all(v["ok"] for v in leak.values()))


def stage_plan(workers: int) -> None:
    forbid_after_dev()
    require(OUT / "scenario_registry.json", OUT / "scenario_audits" / "audit.json")
    from callverse_workforce.phase_e import audit as AU

    base = load_config(BASE_PATH)
    bench = AU.benchmark(base)
    mean_dt = AU.mean_training_delta_t(base, DT_SAMPLE_SEED, n_days=200)
    gamma_fixed = GAMMA_MINUTE ** mean_dt
    runs_steps = 16 * TR.SEARCH_BUDGET + 5 * TR.FULL_BUDGET + 6 * TR.FULL_BUDGET
    seq = runs_steps / bench["ppo_train_steps_per_s"]
    plan = {
        "benchmark": bench,
        "budgets": {"search_steps_per_run": TR.SEARCH_BUDGET, "full_steps_per_run": TR.FULL_BUDGET,
                    "eval_every_steps": TR.EVAL_EVERY, "search_runs": 16, "full_runs": 5, "ablation_runs": 6},
        "estimated_training_decisions_total": runs_steps,
        "estimated_training_days_total": runs_steps / bench["decisions_per_day"],
        "estimated_sequential_training_seconds": seq,
        "estimated_parallel_training_seconds": seq / max(1, min(workers, 16)) * 1.4,
        "validation_eval_cost_seconds_per_80_days": 80 * bench["decisions_per_day"] / bench["ppo_eval_steps_per_s"],
        "workers": workers,
        "ppo_fixed_hyperparameters": TR.FIXED_PPO, "hyperparameter_grid": TR.GRID,
        "mean_training_delta_t_minutes": mean_dt, "delta_t_sample": "200 training-distribution days (seed stream 424242, "
                                                                      "uniform random VALID actions; no baseline logic)",
        "transition_ppo_gamma_fixed": gamma_fixed, "myopic_gamma": 0.0,
        "checkpoint_rule": "evaluate every 100k steps (and final) on the frozen 24-day validation subset (first 3 days of each "
                           "family); select argmax of the centred 3-point moving average; ties -> earliest",
        "selection_rule": "exclude configs with any search seed below RandomPolicy's validation mean (catastrophic); select highest "
                          "mean full-validation raw reward over both seeds (final reduced-budget checkpoint); ties -> grid order",
        "validation_subset_seeds": [d.seed for d in validation_subset()],
    }
    dump(OUT / "compute_plan.json", plan)
    dump(OUT / "verdict_rule.json", {
        "frozen_before_dev_evaluation": True, "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "primary_difference": "D_d = mean over the 5 PPO seeds of Reward(PPO_s, d) - Reward(RulePolicy, d), d = 1601..1680 (80 days)",
        "ci": "95% percentile paired bootstrap over the 80 days (B=10000, fixed RNG)",
        "noninferiority_margin": "-0.02 * mean RulePolicy dev reward",
        "SUCCESS": {"label": EV.SUCCESS, "iff": "CI_lower(D) > -0.02 * Rule_mean"},
        "PARTIAL": {"label": EV.PARTIAL, "iff": "not SUCCESS and mean(PPO_mean - Random) > 0 and mean(PPO_mean - AIFirst) > 0"},
        "FAILURE": {"label": EV.FAILURE, "iff": "otherwise"},
        "secondary": "per-seed paired CI vs Rule with the same margin; noninferior_seed_count / 5 (does not change the verdict)",
    })
    print(json.dumps({k: plan[k] for k in ("benchmark", "estimated_training_decisions_total", "estimated_sequential_training_seconds",
                                           "estimated_parallel_training_seconds", "mean_training_delta_t_minutes",
                                           "transition_ppo_gamma_fixed")}, indent=1))


def validation_subset():
    days = SC.fixed_days(PPO_VALIDATION_SEEDS)
    return [d for i, d in enumerate(days) if i % 10 < 3]


def _spec(run_id, hyper, seed, budget, mode, gamma_fixed, out_dir):
    return TR.RunSpec(run_id=run_id, hyper=hyper, ppo_seed=seed, budget=budget, discount_mode=mode, gamma_fixed=gamma_fixed,
                      out_dir=str(out_dir), eval_days=tuple((d.family, d.cell.cell_id, d.seed) for d in validation_subset()),
                      base_config_path=BASE_PATH)


def run_parallel(specs, workers):
    with ProcessPoolExecutor(max_workers=min(workers, len(specs))) as pool:
        return list(pool.map(TR.train_run, specs))


def stage_search(workers: int) -> None:
    forbid_after_dev()
    require(OUT / "compute_plan.json", OUT / "verdict_rule.json")
    specs = [_spec(f"c{i}_s{s}", h, s, TR.SEARCH_BUDGET, "smdp", None, OUT / "hyperparameter_search" / f"c{i}_s{s}")
             for i, h in enumerate(TR.GRID) for s in SEARCH_SEEDS]
    t0 = time.perf_counter()
    run_parallel(specs, workers)
    train_wall = time.perf_counter() - t0
    val = SC.fixed_days(PPO_VALIDATION_SEEDS)
    pols = {s.run_id: ("ppo", str(Path(s.out_dir) / "final.zip")) for s in specs}
    for s in specs:  # final reduced-budget checkpoint = last checkpoint of the curve
        last = read(Path(s.out_dir) / "validation_curve.json")[-1]["checkpoint"]
        pols[s.run_id] = ("ppo", last)
    res = EV.evaluate(pols | {"RandomPolicy": baselines()["RandomPolicy"]}, val, "validation", BASE_PATH, workers)
    random_mean = float(np.mean([r["total_reward"] for r in res["RandomPolicy"]]))
    cands = []
    for i, h in enumerate(TR.GRID):
        seed_means = [float(np.mean([r["total_reward"] for r in res[f"c{i}_s{s}"]])) for s in SEARCH_SEEDS]
        fam = {f: float(np.mean([r["total_reward"] for s in SEARCH_SEEDS for r in res[f"c{i}_s{s}"] if r["family"] == f]))
               for f in SC.FAMILIES}
        share = {a: float(np.mean([r["action_share"][a] for s in SEARCH_SEEDS for r in res[f"c{i}_s{s}"]]))
                 for a in ("AI", "HUMAN", "WAIT", "CALLBACK")}
        cands.append({"index": i, "hyper": h, "seed_means": seed_means, "mean_val_reward": float(np.mean(seed_means)),
                      "seed_spread": float(abs(seed_means[0] - seed_means[1])), "family_means": fam, "action_share": share,
                      "dominant_share": max(share.values())})
    sel = EV.select_config(cands, random_mean)
    dump(OUT / "hyperparameter_search" / "candidates.json", {"candidates": cands, "random_validation_mean": random_mean,
                                                             "train_wall_seconds": train_wall})
    dump(OUT / "selected_models" / "selected_config.json", sel | {"frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    for c in cands:
        print(f"c{c['index']} {c['hyper']} mean={c['mean_val_reward']:.1f} seeds={[round(x, 1) for x in c['seed_means']]} AI={c['action_share']['AI']:.2f}")
    print("selected:", sel["selected"]["hyper"], "excluded:", sel["excluded"])


def stage_full(workers: int) -> None:
    forbid_after_dev()
    require(OUT / "selected_models" / "selected_config.json")
    hyper = read(OUT / "selected_models" / "selected_config.json")["selected"]["hyper"]
    gfix = read(OUT / "compute_plan.json")["transition_ppo_gamma_fixed"]
    specs = ([_spec(f"smdp_s{s}", hyper, s, TR.FULL_BUDGET, "smdp", None, OUT / "training" / f"smdp_s{s}") for s in FULL_SEEDS]
             + [_spec(f"transition_s{s}", hyper, s, TR.FULL_BUDGET, "fixed", gfix, OUT / "ablation" / f"transition_s{s}") for s in ABLATION_SEEDS]
             + [_spec(f"myopic_s{s}", hyper, s, TR.FULL_BUDGET, "fixed", 0.0, OUT / "ablation" / f"myopic_s{s}") for s in ABLATION_SEEDS])
    t0 = time.perf_counter()
    run_parallel(specs, workers)
    sel = {}
    for s in specs:
        curve = read(Path(s.out_dir) / "validation_curve.json")
        sel[s.run_id] = TR.select_checkpoint(curve) | {"variant": s.run_id.split("_")[0], "ppo_seed": s.ppo_seed}
    dump(OUT / "selected_models" / "selected_checkpoints.json", {"rule": read(OUT / "compute_plan.json")["checkpoint_rule"],
                                                                 "runs": sel, "wall_seconds": time.perf_counter() - t0,
                                                                 "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    for k, v in sel.items():
        print(k, "selected step", v["step"], "smoothed val", round(v["smoothed"], 1))


def stage_dev(workers: int) -> None:
    require(OUT / "verdict_rule.json", OUT / "selected_models" / "selected_checkpoints.json")
    flag = OUT / "development_evaluation" / "dev_opened.json"
    if flag.exists():
        raise SystemExit("development evaluation was already opened once")
    dump(flag, {"opened_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "verdict_rule_sha256": sha(OUT / "verdict_rule.json"),
                "selected_checkpoints_sha256": sha(OUT / "selected_models" / "selected_checkpoints.json")})
    sel = read(OUT / "selected_models" / "selected_checkpoints.json")["runs"]
    pols = baselines() | {rid: ("ppo", v["checkpoint"]) for rid, v in sel.items()}
    dev = SC.fixed_days(PPO_DEV_EVAL_SEEDS)
    res = EV.evaluate(pols, dev, "dev", BASE_PATH, workers)
    dump(OUT / "development_evaluation" / "per_day.json", res)
    smdp = [res[f"smdp_s{s}"] for s in FULL_SEEDS]
    ppo_mean = EV.ppo_mean_by_day(smdp)
    v = EV.verdict(ppo_mean, EV.by_day(res["RulePolicy"]), EV.by_day(res["RandomPolicy"]), EV.by_day(res["AIFirstPolicy"]))
    v["secondary_seed_stability"] = EV.seed_noninferiority(smdp, EV.by_day(res["RulePolicy"]))
    v["other_comparisons"] = {name: EV.paired_bootstrap(EV.paired_diff(ppo_mean, EV.by_day(res[name])), key=10 + i)
                              for i, name in enumerate(("ThresholdPolicy", "BestFixedPolicy", "AIFirstPolicy", "RandomPolicy"))}
    for variant in ("transition", "myopic"):
        m = EV.ppo_mean_by_day([res[f"{variant}_s{s}"] for s in ABLATION_SEEDS])
        v[f"{variant}_vs_rule"] = EV.paired_bootstrap(EV.paired_diff(m, EV.by_day(res["RulePolicy"])), key=40)
        v[f"smdp_vs_{variant}"] = EV.paired_bootstrap(EV.paired_diff(ppo_mean, m), key=41)
    dump(OUT / "development_evaluation" / "verdict.json", v)
    print(v["verdict"], json.dumps(v["ppo_minus_rule"]), "rule mean", round(v["rule_mean_reward"], 1), "margin", round(v["margin"], 1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["freeze", "plan", "search", "full", "dev", "report"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    {"freeze": stage_freeze, "plan": stage_plan, "search": stage_search, "full": stage_full, "dev": stage_dev}.get(
        a.stage, lambda w: _report())(a.workers)


def _report() -> None:
    from callverse_workforce.phase_e.report import render_report

    (OUT / "reports").mkdir(parents=True, exist_ok=True)
    (OUT / "reports" / "phase_e_report.md").write_text(render_report(OUT), encoding="utf-8")
    print(f"report: {OUT / 'reports' / 'phase_e_report.md'}")


if __name__ == "__main__":
    main()
