"""Phase E.1 — training-only PPO stabilisation (docs/phase_e1_stabilization_prereg.md).

Stages (strict order):
    prereg   hash the pre-registration, freeze training config + seed registry (BEFORE any training artifact)
    plan     measure 8-env throughput and checkpoint-evaluation cost; write compute_plan.json
    train    5 new seeds x 2,998,272 decisions, 8 SubprocVecEnv workers each, checkpoint every 50k
    select   evaluate EVERY checkpoint on ALL 80 validation days; pre-registered selection
    dev      open E.1 development days 1681-1760 ONCE; primary verdict + stability; diagnostics
    report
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e import scenarios as SC  # noqa: E402
from callverse_workforce.phase_e1 import evaluation as E1  # noqa: E402
from callverse_workforce.phase_e1 import training as T  # noqa: E402
from callverse_workforce.seeds import PPO_DEV_EVAL_SEEDS, PPO_E1_DEV_SEEDS, PPO_VALIDATION_SEEDS, registry_dict  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "ppo_v1_1_e1"
PHASE_E = ROOT / "artifacts" / "ppo_v1_1"
PREREG = ROOT / "docs" / "phase_e1_stabilization_prereg.md"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"


def dump(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_prereg() -> None:
    if read(OUT / "preregistration_hash.json")["sha256"] != sha(PREREG):
        raise SystemExit("pre-registration changed after freezing")


def forbid_after_dev() -> None:
    if (OUT / "development_evaluation" / "dev_opened.json").exists():
        raise SystemExit("E.1 development evaluation already opened: no further training/selection")


def stage_prereg(workers: int) -> None:
    if (OUT / "preregistration_hash.json").exists():
        verify_prereg()
        print("already frozen; hash verified")
        return
    if (OUT / "training").exists():
        raise SystemExit("training artifacts exist before the pre-registration")
    dump(OUT / "preregistration_hash.json", {"sha256": sha(PREREG), "file": "docs/phase_e1_stabilization_prereg.md",
                                             "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    dump(OUT / "training_config.json", T.TRAINING_CONFIG | {
        "frozen_problem": {"environment_definition_sha256": sha(PHASE_E / "environment_definition.json"),
                           "scenario_registry_sha256": sha(PHASE_E / "scenario_registry.json"),
                           "training_distribution": SC.TRAINING_DISTRIBUTION}})
    dump(OUT / "seed_registry.json", registry_dict() | {
        "e1_dev_map": [d.to_dict() for d in SC.fixed_days(PPO_E1_DEV_SEEDS)],
        "validation_map": [d.to_dict() for d in SC.fixed_days(PPO_VALIDATION_SEEDS)],
        "validation_reused_from_phase_e": True, "phase_e_dev_closed": list(PPO_DEV_EVAL_SEEDS[:1]) + ["...", PPO_DEV_EVAL_SEEDS[-1]],
        "e1_ppo_seeds": list(T.E1_SEEDS),
        "worker_sampler_seeds": {s: [T.worker_sampler_seed(s, w) for w in range(T.N_ENVS)] for s in T.E1_SEEDS}})
    print("pre-registration frozen:", sha(PREREG))


def stage_plan(workers: int) -> None:
    verify_prereg()
    forbid_after_dev()
    import torch
    from functools import partial
    from stable_baselines3.common.vec_env import SubprocVecEnv

    torch.set_num_threads(1)
    venv = SubprocVecEnv([partial(T.make_env, BASE_PATH, T.worker_sampler_seed(9999, w)) for w in range(T.N_ENVS)],
                         start_method="spawn")
    model = T.build_model(venv, 9999)
    model.learn(T.ROLLOUT)  # warm-up (process start-up excluded from the measurement)
    t0 = time.perf_counter()
    model.learn(4 * T.ROLLOUT, reset_num_timesteps=False)
    train_sps = 4 * T.ROLLOUT / (time.perf_counter() - t0)
    model.save(OUT / "plan_tmp" / "bench.zip")
    venv.close()
    val = SC.fixed_days(PPO_VALIDATION_SEEDS)[::10][:4]
    t0 = time.perf_counter()
    for d in val:
        E1.checkpoint_job((str(OUT / "plan_tmp" / "bench.zip"), BASE_PATH, (d.family, d.cell.cell_id, d.seed)))
    day_eval_s = (time.perf_counter() - t0) / len(val)
    n_ckpt = T.TOTAL_TIMESTEPS // T.CHECKPOINT_EVERY + 1
    plan = {"one_seed_8env_train_decisions_per_s": train_sps, "seconds_per_validation_day_eval": day_eval_s,
            "total_timesteps_per_seed": T.TOTAL_TIMESTEPS, "seeds": len(T.E1_SEEDS),
            "total_training_decisions": T.TOTAL_TIMESTEPS * len(T.E1_SEEDS),
            "estimated_training_seconds_if_seeds_parallel": T.TOTAL_TIMESTEPS / train_sps * 1.6,
            "checkpoint_every": T.CHECKPOINT_EVERY, "checkpoints_per_seed": n_ckpt,
            "checkpoint_day_evaluations": n_ckpt * len(T.E1_SEEDS) * 80,
            "estimated_checkpoint_eval_seconds_parallel": n_ckpt * len(T.E1_SEEDS) * 80 * day_eval_s / max(1, workers),
            "decision": "50k checkpoint interval kept: checkpoints are saved during training and ALL are evaluated on the "
                        "80 validation days afterwards in a parallel pool (identical selection, feasible cost)",
            "workers": workers, "rollout_day_equivalents": T.ROLLOUT / 1145.2}
    dump(OUT / "compute_plan.json", plan)
    print(json.dumps(plan, indent=1))


def stage_train(workers: int) -> None:
    verify_prereg()
    forbid_after_dev()
    if not (OUT / "compute_plan.json").exists():
        raise SystemExit("compute plan must exist first")
    specs = [T.E1RunSpec(f"e1_s{s}", s, str(OUT / "training" / f"e1_s{s}"), BASE_PATH) for s in T.E1_SEEDS]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=len(specs)) as pool:
        res = list(pool.map(T.train_seed, specs))
    dump(OUT / "training" / "summary.json", {"runs": res, "wall_seconds": time.perf_counter() - t0})
    print(res)


def stage_select(workers: int) -> None:
    verify_prereg()
    forbid_after_dev()
    val = SC.fixed_days(PPO_VALIDATION_SEEDS)
    runs = {}
    t0 = time.perf_counter()
    all_paths = []
    ckpts = {s: read(OUT / "training" / f"e1_s{s}" / "checkpoints.json") for s in T.E1_SEEDS}
    for s in T.E1_SEEDS:
        all_paths += [c["path"] for c in ckpts[s]]
    ev = E1.evaluate_checkpoints(all_paths, val, BASE_PATH, workers)
    for s in T.E1_SEEDS:
        evaluated = [c | ev[c["path"]] for c in ckpts[s]]
        dump(OUT / "validation" / f"e1_s{s}_curve.json", evaluated)
        runs[f"e1_s{s}"] = T.select_checkpoint(evaluated)
    dump(OUT / "selected_models" / "selected_checkpoints.json", {
        "rule": f"max mean raw reward over ALL 80 validation days; tie tolerance {T.TIE_TOLERANCE} -> earliest",
        "runs": runs, "eval_wall_seconds": time.perf_counter() - t0,
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    for k, v in runs.items():
        print(k, "step", v["actual_step"], "val", round(v["val_mean_raw_reward"], 1), "best", round(v["best_val_mean"], 1))


def baselines():
    f = read(V11_FROZEN)["frozen"]
    return {"RulePolicy": ("baseline", ("RulePolicy", f["RulePolicy"])),
            "ThresholdPolicy": ("baseline", ("ThresholdPolicy", f["ThresholdPolicy"])),
            "AIFirstPolicy": ("baseline", ("AIFirstPolicy", {})),
            "BestFixedPolicy": ("baseline", ("BestFixedPolicy", {"action": f["BestFixedPolicy"]["action"]})),
            "RandomPolicy": ("baseline", ("RandomPolicy", {}))}


def stage_dev(workers: int) -> None:
    verify_prereg()
    sel_path = OUT / "selected_models" / "selected_checkpoints.json"
    if not sel_path.exists():
        raise SystemExit("checkpoints must be selected first")
    flag = OUT / "development_evaluation" / "dev_opened.json"
    if flag.exists():
        raise SystemExit("E.1 development evaluation was already opened once")
    dump(flag, {"opened_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "selected_checkpoints_sha256": sha(sel_path),
                "preregistration_sha256": sha(PREREG)})
    sel = read(sel_path)["runs"]
    pols = baselines() | {rid: ("ppo", v["path"]) for rid, v in sel.items()}
    dev = SC.fixed_days(PPO_E1_DEV_SEEDS)
    res = E1.evaluate(pols, dev, "e1_dev", BASE_PATH, workers)
    dump(OUT / "development_evaluation" / "per_day.json", res)
    seeds = [res[f"e1_s{s}"] for s in T.E1_SEEDS]
    ppo_mean = EV.ppo_mean_by_day(seeds)
    rule = EV.by_day(res["RulePolicy"])
    v = E1.primary_verdict(ppo_mean, rule, EV.by_day(res["RandomPolicy"]), EV.by_day(res["AIFirstPolicy"]))
    v["stability"] = E1.stability(seeds, rule)
    v["other_comparisons"] = {n: EV.paired_bootstrap(EV.paired_diff(ppo_mean, EV.by_day(res[n])), key=10 + i)
                              for i, n in enumerate(("ThresholdPolicy", "BestFixedPolicy", "AIFirstPolicy", "RandomPolicy"))}
    v["interpretation"] = E1.interpretation(v["verdict"], v["stability"]["status"])
    dump(OUT / "development_evaluation" / "verdict.json", v)
    # Diagnostics only: Phase E's frozen models re-run on Phase E's OWN (already opened) dev days, for the
    # WAIT / false-AI comparison. This does not touch the Phase E verdict or any E.1 decision.
    e_sel = read(PHASE_E / "selected_models" / "selected_checkpoints.json")["runs"]
    e_pols = {rid: ("ppo", v_["checkpoint"]) for rid, v_ in e_sel.items() if rid.startswith("smdp")}
    e_diag = E1.evaluate(e_pols | {"RulePolicy": baselines()["RulePolicy"], "AIFirstPolicy": baselines()["AIFirstPolicy"]},
                         SC.fixed_days(PPO_DEV_EVAL_SEEDS), "dev", BASE_PATH, workers)
    dump(OUT / "scenario_diagnostics" / "phase_e_models_on_phase_e_dev.json",
         {k: [{kk: r[kk] for kk in ("seed", "family", "decision_diagnostics", "total_reward", "action_share")} for r in rows]
          for k, rows in e_diag.items()})
    print(v["verdict"], "|", v["stability"]["status"], "|", json.dumps(v["ppo_minus_rule"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["prereg", "plan", "train", "select", "dev", "report"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    if a.stage == "report":
        from callverse_workforce.phase_e1.report import render_report

        (OUT / "reports").mkdir(parents=True, exist_ok=True)
        (OUT / "reports" / "phase_e1_report.md").write_text(render_report(OUT, PHASE_E), encoding="utf-8")
        print("report written")
        return
    {"prereg": stage_prereg, "plan": stage_plan, "train": stage_train, "select": stage_select, "dev": stage_dev}[a.stage](a.workers)


if __name__ == "__main__":
    main()
