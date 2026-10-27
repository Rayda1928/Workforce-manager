"""V1.1 FINAL TEST — run ONCE on seeds 2000-2239 (docs/final_test_v1_1_prereg.md).

Stages (strict order):
    prereg   hash the pre-registration; freeze the 240-day seed registry (BEFORE any final-test simulation)
    freeze   collision audit (0 required), model / environment / baseline hashes, 29 integrity checks -> abort on failure
    run      open 2000-2239 ONCE (flag file first); 5 frozen PPO + 5 frozen baselines; statistics; post-run integrity
    report
"""

from __future__ import annotations

import argparse
import datetime as dt
import inspect
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.final_test import v1_1 as FT  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e import scenarios as SC  # noqa: E402
from callverse_workforce.phase_e1 import evaluation as E1  # noqa: E402
from callverse_workforce.seeds import FINAL_V1_1_SEEDS, PPO_E1_DEV_SEEDS, V2_RESERVED_SEEDS  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "final_test_v1_1"
PREREG = ROOT / "docs" / "final_test_v1_1_prereg.md"
REPORT = ROOT / "reports" / "final_test_v1_1_report.md"
PHASE_E = ROOT / "artifacts" / "ppo_v1_1"
E1_DIR = ROOT / "artifacts" / "ppo_v1_1_e1"
TARGETED = ROOT / "artifacts" / "targeted_initial_headroom"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
FLAG = OUT / "raw_results" / "final_test_opened.json"
PPO_LABELS = tuple(f"e1_s{s}" for s in (500, 501, 502, 503, 504))
PROMPT_TO_REGISTRY = {"Normal / off-season": "NORMAL", "Summer / high season": "SUMMER", "Ramadan": "RAMADAN",
                      "Omra / holidays": "OMRA_HOLIDAYS", "AI degradation": "AI_DEGRADATION",
                      "Human shortage": "HUMAN_SHORTAGE", "Demand shock": "DEMAND_SHOCK", "Worst Day": "WORST_DAY"}
SOURCE_GROUPS = {"twin": "twin", "reward": "reward", "observation_encoder": "encoding", "mask_logic": "routing",
                 "domain": "domain", "config_models": "config", "forecasting": "forecasting", "intake": "intake"}
STAT_FUNCTIONS = ((EV, "paired_bootstrap"), (EV, "by_day"), (EV, "ppo_mean_by_day"), (EV, "paired_diff"),
                  (EV, "verdict"), (EV, "seed_noninferiority"), (E1, "stability"), (E1, "primary_verdict"))


def dump(p: Path, data) -> None:
    p = p.resolve()
    if OUT.resolve() not in p.parents:  # final-test artifacts never overwrite E / E.1 / targeted artifacts
        raise SystemExit(f"refusing to write outside {OUT}: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def verify_prereg() -> None:
    if read(OUT / "preregistration_hash.json")["sha256"] != FT.sha_file(PREREG):
        raise SystemExit("pre-registration changed after freezing")


def frozen_baselines() -> dict:
    f = read(V11_FROZEN)["frozen"]
    return {"RulePolicy": ("baseline", ("RulePolicy", f["RulePolicy"])),
            "ThresholdPolicy": ("baseline", ("ThresholdPolicy", f["ThresholdPolicy"])),
            "AIFirstPolicy": ("baseline", ("AIFirstPolicy", {})),
            "BestFixedPolicy": ("baseline", ("BestFixedPolicy", {"action": f["BestFixedPolicy"]["action"]})),
            "RandomPolicy": ("baseline", ("RandomPolicy", {}))}


def selected() -> dict:
    return read(E1_DIR / "selected_models" / "selected_checkpoints.json")["runs"]


def trees() -> dict:
    return {"phase_e": FT.sha_tree(PHASE_E), "phase_e1": FT.sha_tree(E1_DIR), "targeted_headroom": FT.sha_tree(TARGETED)}


def source_hashes() -> dict:
    pkg = ROOT / "src" / "callverse_workforce"
    out = {}
    for name, sub in SOURCE_GROUPS.items():
        files = sorted((pkg / sub).glob("*.py"))
        out[name] = {"files": {f.name: FT.sha_file(f) for f in files},
                     "combined": FT.sha_tree_files(files, pkg / sub)}
    for f in ("phase_d/grid.py", "phase_d/scenarios.py", "phase_e/scenarios.py", "phase_e/env.py", "phase_e/smdp.py",
              "phase_e/training.py", "baselines/policies.py", "baselines/metrics.py"):
        out[f] = FT.sha_file(pkg / f)
    return out


def stat_code_hashes() -> dict:
    import hashlib

    return {f"{m.__name__}.{n}": hashlib.sha256(inspect.getsource(getattr(m, n)).encode()).hexdigest() for m, n in STAT_FUNCTIONS}


# ---------------------------------------------------------------------------
def stage_prereg(_w: int) -> None:
    if FLAG.exists() or (OUT / "raw_results" / "per_day.json").exists():
        raise SystemExit("final test already opened")
    if (OUT / "preregistration_hash.json").exists():
        verify_prereg()
        print("already frozen")
        return
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    dump(OUT / "preregistration_hash.json", {"sha256": FT.sha_file(PREREG), "file": "docs/final_test_v1_1_prereg.md",
                                             "frozen_at_utc": now, "final_test_seeds_simulated_before": 0})
    days = FT.final_days()
    dump(OUT / "seed_registry.json", {
        "frozen_at_utc": now,
        "permanent_split": {"v1_1_final_test": [2000, 2239], "v2_reserved_closed": [2240, 2999]},
        "n_final_days": len(days), "per_family": FT.PER_FAMILY, "canonical_families": list(SC.FAMILIES),
        "prompt_name_to_registry_name": PROMPT_TO_REGISTRY,
        "mapping_rule": "seed 2000+i -> FAMILIES[i // 30], MIXTURE_CELLS[(i % 30) % 4]",
        "map": [d.to_dict() for d in days],
        "v2_reserved": {"range": [2240, 2999], "n": len(V2_RESERVED_SEEDS), "status": "CLOSED - never simulated or inspected"}})
    print("pre-registration hashed; 240-day registry frozen")


def stage_freeze(_w: int) -> None:
    verify_prereg()
    if FLAG.exists():
        raise SystemExit("final test already opened: freeze artifacts are immutable")
    audit = FT.collision_audit(ROOT)
    dump(OUT / "seed_collision_audit.json", audit)
    if audit["n_collisions_final"] or audit["n_collisions_v2"]:
        raise SystemExit(f"SEED COLLISION — STOP FOR PROTOCOL REVIEW: {audit['collisions_final']} {audit['collisions_v2_reserved']}")

    sel = selected()
    cfg = read(E1_DIR / "training_config.json")
    models = {rid: {"path": v["path"], "sha256": FT.sha_file(Path(v["path"])), "training_seed": int(rid.split("_s")[1]),
                    "selected_step": v["actual_step"], "val_mean_raw_reward": v["val_mean_raw_reward"]} for rid, v in sel.items()}
    dump(OUT / "model_hashes.json", {
        "models": models, "selected_checkpoints_sha256": FT.sha_file(E1_DIR / "selected_models" / "selected_checkpoints.json"),
        "e1_dev_opened_selected_checkpoints_sha256": read(E1_DIR / "development_evaluation" / "dev_opened.json")["selected_checkpoints_sha256"],
        "architecture": {"net_arch": cfg["net_arch"], "algorithm": cfg["algorithm"], "observation_dim": 43, "actions": 4},
        "learning_configuration": cfg, "evaluation": "deterministic masked argmax (PPORoutingPolicy), identical to E.1"})

    registry = read(PHASE_E / "scenario_registry.json")["configs"]
    base = EV.load_config(BASE_PATH)
    recomputed = {}
    for key, entry in registry.items():
        cell = {c.cell_id: c for c in EV.MIXTURE_CELLS}[entry["cell"]]
        recomputed[key] = SC.config_hash(SC.day_config(base, entry["family"], cell))
    env = {"source": source_hashes(), "base_config_sha256": FT.sha_file(Path(BASE_PATH)),
           "environment_definition_sha256": FT.sha_file(PHASE_E / "environment_definition.json"),
           "scenario_registry_sha256": FT.sha_file(PHASE_E / "scenario_registry.json"),
           "e1_frozen_problem": cfg["frozen_problem"],
           "day_config_hashes_recomputed": recomputed,
           "day_config_hashes_match_phase_e_registry": all(recomputed[k] == v["sha256"] for k, v in registry.items()),
           "mixture_cells": [c.cell_id for c in EV.MIXTURE_CELLS], "mixture_probabilities": list(SC.MIXTURE_PROBABILITIES),
           "statistics_code_sha256": stat_code_hashes()}
    dump(OUT / "environment_hashes.json", env)
    dump(OUT / "baseline_hashes.json", {"frozen_file": str(V11_FROZEN.relative_to(ROOT)), "sha256": FT.sha_file(V11_FROZEN),
                                        "policies": {k: v[1] for k, v in frozen_baselines().items()},
                                        "policies_source_sha256": FT.sha_file(ROOT / "src/callverse_workforce/baselines/policies.py")})

    # behavioural reproduction on ONE already-opened E.1 development day (seed 1681): every frozen policy must
    # reproduce its stored E.1 reward bit-for-bit (twin / reward / masks / encoder / checkpoints / evaluation mode)
    stored = read(E1_DIR / "development_evaluation" / "per_day.json")
    day = EV.days_for("e1_dev", SC.fixed_days(PPO_E1_DEV_SEEDS)[:1])[0]
    pols = frozen_baselines() | {rid: ("ppo", v["path"]) for rid, v in sel.items()}
    repro = {}
    for label, (kind, ref) in pols.items():
        r = E1.eval_job((label, kind, ref, BASE_PATH, (day.family, day.cell.cell_id, day.seed)))
        old = next(x for x in stored[label] if x["seed"] == day.seed)
        repro[label] = {"stored": old["total_reward"], "now": r["total_reward"], "match": r["total_reward"] == old["total_reward"]}
    # statistics reproduction: the current code must regenerate the frozen E.1 verdict from the stored E.1 per-day results
    seeds = [stored[k] for k in PPO_LABELS]
    pm, rule = EV.ppo_mean_by_day(seeds), EV.by_day(stored["RulePolicy"])
    v_now = E1.primary_verdict(pm, rule, EV.by_day(stored["RandomPolicy"]), EV.by_day(stored["AIFirstPolicy"]))
    s_now = E1.stability(seeds, rule)
    v_old = read(E1_DIR / "development_evaluation" / "verdict.json")
    stats_ok = (v_now["ppo_minus_rule"] == v_old["ppo_minus_rule"] and v_now["margin"] == v_old["margin"]
                and v_now["verdict"] == v_old["verdict"] and s_now["status"] == v_old["stability"]["status"]
                and s_now["seed_sd"] == v_old["stability"]["seed_sd"])

    days = FT.final_days()
    fam_counts = {f: sum(d.family == f for d in days) for f in SC.FAMILIES}
    usage = [FT.code_usage(ROOT / p) for p in ("scripts/run_final_test_v1_1.py", "src/callverse_workforce/final_test/v1_1.py",
                                                 "src/callverse_workforce/final_test/report.py")]
    mods = set().union(*(u["modules"] for u in usage))
    calls = set().union(*(u["calls"] for u in usage))
    pre_tree = trees()
    checks = {
        "01_final_preregistration_exists": PREREG.exists(),
        "02_preregistration_hash_exists": (OUT / "preregistration_hash.json").exists(),
        "03_seed_collision_audit_zero": audit["n_collisions_final"] == 0,
        "04_model_hashes_recorded": len(models) == 5 and all(len(m["sha256"]) == 64 for m in models.values()),
        "05_five_ppo_checkpoints_frozen": (sorted(models) == sorted(PPO_LABELS) and FT.sha_file(E1_DIR / "selected_models" / "selected_checkpoints.json")
                                           == read(E1_DIR / "development_evaluation" / "dev_opened.json")["selected_checkpoints_sha256"]
                                           and all(repro[k]["match"] for k in PPO_LABELS)),
        "06_twin_hash_recorded": bool(env["source"]["twin"]["combined"]),
        "07_reward_hash_recorded": bool(env["source"]["reward"]["combined"]),
        "08_observation_encoder_hash_recorded": bool(env["source"]["observation_encoder"]["combined"]),
        "09_mask_logic_hash_recorded": bool(env["source"]["mask_logic"]["combined"]),
        "10_scenario_registry_hash_recorded": env["scenario_registry_sha256"] == cfg["frozen_problem"]["scenario_registry_sha256"]
                                               and env["day_config_hashes_match_phase_e_registry"],
        "11_four_cell_mixture_frozen": env["environment_definition_sha256"] == cfg["frozen_problem"]["environment_definition_sha256"]
                                       and env["mixture_cells"] == read(V11_FROZEN)["mixture_cells"],
        "12_canonical_family_names_recorded": list(SC.FAMILIES) == read(PHASE_E / "environment_definition.json")["families"],
        "13_seed_family_mapping_frozen": read(OUT / "seed_registry.json")["map"] == [d.to_dict() for d in days],
        "14_exactly_30_seeds_per_family": set(fam_counts.values()) == {30},
        "15_exactly_240_final_seeds": len(days) == 240 and len({d.seed for d in days}) == 240,
        "16_2000_2239_only_final_test": [d.seed for d in days] == list(range(2000, 2240)) and audit["n_collisions_final"] == 0,
        "17_2240_2999_closed": audit["n_collisions_v2"] == 0 and not (set(FINAL_V1_1_SEEDS) & set(V2_RESERVED_SEEDS)),
        "18_evaluation_deterministic_as_e1": all(r["match"] for r in repro.values()),
        "19_no_training_code_invoked": not (calls & {"train_seed", "build_model", "learn"})
                                       and "callverse_workforce.phase_e1.training" not in mods,
        "20_no_checkpoint_selection_on_final_results": not (calls & {"select_checkpoint", "evaluate_checkpoints", "select_config"}),
        "21_baseline_configs_frozen": all(repro[k]["match"] for k in frozen_baselines()),
        "22_paired_bootstrap_unchanged_from_e1": stats_ok,
        "23_minus_2pct_criterion_unchanged": EV.MARGIN_FRACTION == 0.02 and v_now["margin"] == v_old["margin"],
        "24_stability_rule_unchanged": E1.STABLE_MIN_SEEDS == 4 and E1.STABLE_MAX_SD == 13.5 and s_now["status"] == v_old["stability"]["status"],
        "25_aifirst_closeness_frozen": FT.AGREEMENT_THRESHOLD == 0.95 and all(t in PREREG.read_text(encoding="utf-8") for t in ("contains 0, **or**", "≥ 95 %", "`CLOSE TO AI-FIRST: YES`")),
        "26_phase_e_artifacts_unchanged": FT.sha_file(PHASE_E / "environment_definition.json") == cfg["frozen_problem"]["environment_definition_sha256"],
        "27_phase_e1_artifacts_unchanged": stats_ok and FT.sha_file(E1_DIR / "selected_models" / "selected_checkpoints.json")
                                           == read(E1_DIR / "development_evaluation" / "dev_opened.json")["selected_checkpoints_sha256"],
        "28_targeted_headroom_artifacts_unchanged": FT.sha_file(TARGETED / "preregistration.json") == read(TARGETED / "preregistration_hash.json")["sha256"]
                                                    and FT.sha_file(TARGETED / "replay_sample_amendment.json") == read(TARGETED / "replay_sample_amendment_hash.json")["sha256"],
        "29_no_v2_code_executed": not (ROOT / "src" / "callverse_workforce" / "v2").exists()
                                  and not any("v2" in m.lower() for m in mods),
    }
    dump(OUT / "integrity_checks.json", {"checks": checks, "all_passed": all(checks.values()), "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                                         "e1_dev_day_reproduction": repro, "family_counts": fam_counts, "artifact_trees_pre": pre_tree,
                                         "statistics_reproduction_e1": {"now": v_now["ppo_minus_rule"], "stored": v_old["ppo_minus_rule"]}})
    failed = [k for k, v in checks.items() if not v]
    if failed:
        raise SystemExit(f"INTEGRITY FAILURE — ABORT BEFORE OPENING TEST SEEDS: {failed}")
    print("all 29 integrity checks passed")


def stage_run(workers: int) -> None:
    verify_prereg()
    integ = read(OUT / "integrity_checks.json")
    if not integ["all_passed"]:
        raise SystemExit("integrity checks did not pass")
    if FLAG.exists():
        raise SystemExit("the V1.1 final test was already opened once — no rerun")
    sel = selected()
    mh = read(OUT / "model_hashes.json")["models"]
    if any(FT.sha_file(Path(v["path"])) != mh[rid]["sha256"] for rid, v in sel.items()):
        raise SystemExit("checkpoint changed after freezing")
    if trees() != integ["artifact_trees_pre"]:
        raise SystemExit("historical artifacts changed after freezing")
    dump(FLAG, {"opened_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "preregistration_sha256": FT.sha_file(PREREG),
                "integrity_checks_sha256": FT.sha_file(OUT / "integrity_checks.json")})
    rule_params = read(V11_FROZEN)["frozen"]["RulePolicy"]
    pols = frozen_baselines() | {rid: ("ppo", v["path"]) for rid, v in sel.items()}
    t0 = time.perf_counter()
    res = FT.evaluate(pols, BASE_PATH, rule_params, workers)
    wall = time.perf_counter() - t0
    dump(OUT / "raw_results" / "per_day.json", res)
    st = FT.statistics(res, PPO_LABELS)
    dump(OUT / "paired_statistics" / "primary.json", st | {"wall_seconds": wall})
    dump(OUT / "seed_stability" / "stability.json", st["stability"] | {"labels": list(PPO_LABELS)})
    post = trees()
    dump(OUT / "integrity_post_run.json", {"artifact_trees_post": post, "unchanged": post == integ["artifact_trees_pre"]})
    print(st["verdict"], "|", st["stability_label"], "|", st["close_to_aifirst"]["label"], "|", json.dumps(st["ppo_minus_rule"]))


def stage_report(_w: int) -> None:
    from callverse_workforce.final_test.report import render

    verify_prereg()
    if not FLAG.exists():
        raise SystemExit("run first")
    text, extra = render(OUT, PPO_LABELS)
    for sub, data in extra.items():
        dump(OUT / sub, data)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    (OUT / "reports").mkdir(parents=True, exist_ok=True)
    (OUT / "reports" / "final_test_v1_1_report.md").write_text(text, encoding="utf-8")
    print("report written")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["prereg", "freeze", "run", "report"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    {"prereg": stage_prereg, "freeze": stage_freeze, "run": stage_run, "report": stage_report}[a.stage](a.workers)


if __name__ == "__main__":
    main()
