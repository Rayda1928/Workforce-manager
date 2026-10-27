"""Phase C — robust forced-action headroom analysis (diagnostic only; no learning).

Usage (stages run in order; each reuses the persisted sampled states):
    python scripts/run_headroom.py --stage plan      # nested-load manifests, state sample, benchmark, replay plan
    python scripts/run_headroom.py --stage C1 --workers 14   # primary: MEDIUM noise, Rule continuation
    python scripts/run_headroom.py --stage C2 --workers 14   # AIFirst continuation, same states
    python scripts/run_headroom.py --stage C3 --workers 14   # LOW/HIGH score noise, linked states (subset)
    python scripts/run_headroom.py --stage posthoc           # POST_HOC_THRESHOLD_SENSITIVITY
    python scripts/run_headroom.py --stage report
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.baselines.experiments import run_policy_days  # noqa: E402
from callverse_workforce.config import load_config  # noqa: E402
from callverse_workforce.headroom import experiment as H  # noqa: E402
from callverse_workforce.headroom.loads import LOAD_LEVELS, NOISE_LABEL, headroom_config  # noqa: E402
from callverse_workforce.headroom.report import render_report  # noqa: E402
from callverse_workforce.headroom.sampling import link_states  # noqa: E402
from callverse_workforce.seeds import B2_VALIDATION_SEEDS, HEADROOM_PRIMARY_SEEDS, registry_dict, require_seeds  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "headroom"


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def dump_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(to_jsonable(r), sort_keys=True) + "\n")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def seeds_in_use() -> list[int]:
    p = OUT / "replay_plan.json"
    return read(p)["seeds"] if p.exists() else list(HEADROOM_PRIMARY_SEEDS)


def stage_plan(base, frozen, workers, seeds) -> None:
    dump(OUT / "seed_registry.json", registry_dict())
    for load in LOAD_LEVELS:
        for noise in ("LOW", "MEDIUM", "HIGH"):
            dump(OUT / "configs" / f"{load.lower()}_{noise.lower()}.json",
                 headroom_config(base, load, noise).model_dump(mode="json") | {"noise_label": NOISE_LABEL})
    dump(OUT / "nested_load_manifests.json", [H.nested_manifest(base, s) for s in seeds])
    samples = H.build_samples(base, seeds, frozen["RulePolicy"])
    for load, block in samples.items():
        dump(OUT / "sampled_states" / f"{load.lower()}.json", block)
    bench = H.benchmark(base, samples, frozen["RulePolicy"])
    dump(OUT / "benchmark.json", bench)
    plan = H.plan(samples, bench, workers) | {"seeds": list(seeds), "frozen_b2": frozen,
                                               "C3_design": "deterministic stratified subset of 10 states/day "
                                                            f"{H.SUBSET_QUOTA}, linked states per noise level"}
    dump(OUT / "replay_plan.json", plan)
    print(json.dumps({k: plan[k] for k in ("C1_branches", "C1_estimated_sequential_seconds",
                                           "C1_estimated_parallel_seconds")}, indent=1))
    for load, v in plan["per_load"].items():
        print(f"  {load}: states={v['states']} pairs={v['state_action_pairs']} branches={v['branches']} "
              f"(max {v['max_branches_if_all_valid']}) est.seq={v['estimated_sequential_seconds']:.0f}s")


def run_block(base, frozen, workers, load, states, continuation, noise, out_dir: Path) -> dict:
    cfg = headroom_config(base, load, noise)
    jobs = H.make_jobs(cfg, states, frozen["RulePolicy"], continuation)
    print(f"  {out_dir.relative_to(OUT)}: {len(states)} states, {len(jobs)} branch replays ...", flush=True)
    t0 = time.perf_counter()
    results = H.execute(jobs, workers=workers)
    elapsed = time.perf_counter() - t0
    analyses = H.analyze(states, results)
    metas = read(OUT / "sampled_states" / f"{load.lower()}.json")["meta"]
    summary = H.summarize(states, analyses, metas, results, f"{load}|{noise}|{continuation[0]}")
    summary |= {"load": load, "noise": noise, "continuation": continuation[0], "wall_seconds": elapsed,
                "workers": workers}
    dump_jsonl(out_dir / "branches.jsonl", results)
    dump(out_dir / "analysis.json", analyses)
    dump(out_dir / "summary.json", summary)
    print(f"    done in {elapsed:.0f}s; labels={summary['label_distribution']}", flush=True)
    return summary


def stage_c(base, frozen, workers, stage) -> None:
    for load in LOAD_LEVELS:
        states = read(OUT / "sampled_states" / f"{load.lower()}.json")["states"]
        if stage == "C1":
            s = run_block(base, frozen, workers, load, states, ("RulePolicy", frozen["RulePolicy"]), "MEDIUM",
                          OUT / "primary" / load.lower())
            dump(OUT / "disagreement_analysis" / f"{load.lower()}.json", s["disagreement"])
        elif stage == "C2":
            run_block(base, frozen, workers, load, states, ("AIFirstPolicy", {}), "MEDIUM",
                      OUT / "continuation_sensitivity" / load.lower())
        else:
            subset = H.subset_states(states, H.SUBSET_QUOTA)
            dump(OUT / "score_noise_sensitivity" / "medium_subset" / f"{load.lower()}.json",
                 [st["state_id"] for st in subset])
            for noise in ("LOW", "HIGH"):
                linked = link_states(subset, headroom_config(base, load, noise), noise, frozen["RulePolicy"])
                dump(OUT / "score_noise_sensitivity" / noise.lower() / load.lower() / "linked_states.json", linked)
                run_block(base, frozen, workers, load, linked, ("RulePolicy", frozen["RulePolicy"]), noise,
                          OUT / "score_noise_sensitivity" / noise.lower() / load.lower())
    if stage == "C1":
        summaries = {load: read(OUT / "primary" / load.lower() / "summary.json") for load in LOAD_LEVELS}
        ext = H.extension_needed(summaries)
        dump(OUT / "primary" / "extension_decision.json", ext)
        print(f"extension to 1311-1320 needed: {ext['extend']}")


def stage_posthoc(base, frozen, workers) -> None:
    seeds = require_seeds(B2_VALIDATION_SEEDS, B2_VALIDATION_SEEDS, "POST_HOC_THRESHOLD_SENSITIVITY")
    rows = []
    for theta in (0.0, 0.1, 0.2, 0.3):
        days = run_policy_days(base, "ThresholdPolicy", {"theta": theta}, seeds, workers)
        rewards = [d["total_reward"] for d in days]
        rows.append({"theta": theta, "mean_reward": sum(rewards) / len(rewards),
                     "std_reward": float(__import__("numpy").std(rewards, ddof=1)),
                     "per_seed_reward": {str(d["seed"]): d["total_reward"] for d in days},
                     "ai_share": sum(d["action_share"]["AI"] for d in days) / len(days),
                     "resolution_rate_root": sum(d["resolution_rate_root"] for d in days) / len(days),
                     "false_ai_rate": sum(d["false_ai_rate"] for d in days) / len(days)})
    frozen_after = H.load_frozen()["ThresholdPolicy"]["theta"]
    dump(OUT / "threshold_posthoc" / "threshold_posthoc.json", {
        "label": "POST_HOC_THRESHOLD_SENSITIVITY", "seeds": list(seeds), "rows": rows,
        "frozen_b2_theta": frozen_after,
        "note": "Diagnostic only. The frozen B2 ThresholdPolicy (theta=0.30), B2 tables and conclusions are unchanged.",
    })
    for r in rows:
        print(f"  theta={r['theta']:.1f} reward={r['mean_reward']:.1f} ± {r['std_reward']:.1f} AI%={r['ai_share']*100:.1f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["plan", "C1", "C2", "C3", "posthoc", "report"])
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    base = load_config(ROOT / "configs" / "normal_day.yaml")
    frozen = H.load_frozen()
    if args.stage == "plan":
        stage_plan(base, frozen, args.workers, HEADROOM_PRIMARY_SEEDS)
    elif args.stage in ("C1", "C2", "C3"):
        stage_c(base, frozen, args.workers, args.stage)
    elif args.stage == "posthoc":
        stage_posthoc(base, frozen, args.workers)
    else:
        (OUT / "reports").mkdir(parents=True, exist_ok=True)
        (OUT / "reports" / "headroom_report.md").write_text(render_report(OUT), encoding="utf-8")
        print(f"report: {OUT / 'reports' / 'headroom_report.md'}")


if __name__ == "__main__":
    main()
