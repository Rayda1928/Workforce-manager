"""Targeted initial-routing headroom audit for WAIT / CALLBACK (diagnostic; no training, no model change).

Stages:
    prereg    freeze pre-registration (+hash), observable-field mapping, seed-collision audit and seed block
    collect   RulePolicy days on the dedicated seed block; stop when BOTH subsets >= 300 or 100k initial states
    replay    K=16 paired futures, every valid action; Rule continuation (primary) + AIFirst continuation
    report
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.config import load_config  # noqa: E402
from callverse_workforce.headroom import experiment as H  # noqa: E402
from callverse_workforce.targeted import audit as TA  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "targeted_initial_headroom"
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"


def dump(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rule() -> dict:
    return read(V11_FROZEN)["frozen"]["RulePolicy"]


def verify() -> dict:
    pre = read(OUT / "preregistration.json")
    if read(OUT / "preregistration_hash.json")["sha256"] != sha(OUT / "preregistration.json"):
        raise SystemExit("pre-registration changed after freezing")
    return pre


def stage_prereg(_w: int) -> None:
    if (OUT / "preregistration.json").exists():
        verify()
        print("already frozen")
        return
    if (OUT / "state_collection.json").exists():
        raise SystemExit("collection exists before pre-registration")
    sources = TA.known_seed_sources(ROOT)
    block = TA.choose_block(sources)
    dump(OUT / "seed_audit.json", block | {"policy": "first 10,000-wide block >= 300000 with zero collision against "
                                                    "every registered set, every logged/regenerable training-day stream, "
                                                    "audit days, PPO init seeds and the reserved final test 2000-2999"})
    dump(OUT / "observable_field_mapping.json", {"mapping": TA.OBSERVABLE_FIELD_MAPPING, "unavailable_fields": TA.UNAVAILABLE_FIELDS,
                                                 "forbidden": ["true remaining patience", "true service completion time",
                                                               "future human availability", "future arrivals", "callback outcome",
                                                               "future AI outcome", "hidden scenario state"]})
    pre = {
        "purpose": "Do WAIT or CALLBACK have a genuine useful niche at the INITIAL routing decision, even in observably "
                   "favourable states? Diagnostic only; Twin, reward, observation, masks, PPO and baselines frozen.",
        "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "state_generation_policy": "RulePolicy", "state_generation_policy_params": rule(),
        "environment": "Phase E frozen V1.1 4-cell mixture x natural training scenario distribution (per-day draw keyed by seed)",
        "seed_block": block["seed_block"], "initial_state_definition": TA.OBSERVABLE_FIELD_MAPPING["INITIAL routing decision"],
        "wait_filter": "WAIT valid; humans_available == 0; human_queue_size <= 2; urgency_pred != HIGH; deadline_remaining_pred >= 60; "
                       "waiting_time_so_far <= 5; ai_resolution_score <= 0.50; oldest_human_wait <= 5",
        "callback_filter": "CALLBACK valid; callback_allowed; no callback_unavailable mask reason; humans_available == 0; "
                           "human_queue_size >= 5; urgency_pred != HIGH; deadline_remaining_pred >= 120; ai_resolution_score <= 0.50; "
                           "callbacks_pending <= 5; oldest_callback_age <= 30",
        "stopping_rule": "stop when BOTH subsets >= 300 states OR 100,000 initial-routing states inspected",
        "low_sample_rule": "< 100 qualifying states after 100,000 inspected -> TOO RARE TO MATTER AT INITIAL ROUTING; "
                           "100-299 -> analysis labelled LIMITED STATISTICAL POWER",
        "K": TA.K_FUTURES, "primary_continuation": "RulePolicy", "robustness_continuation": "AIFirstPolicy",
        "statistics": "Phase C: headroom.stats.analyze_state (paired Student-t TIE logic, df=K-1), paired_interval, "
                      "cluster_bootstrap_mean (resamples DAYS); cross-fitted target advantage with the Phase C 2-fold split/swap",
        "meaningful_niche": "clearly-best share >= 10% AND mean cross-fitted advantage > +0.5 AND day-clustered 95% CI lower > 0",
        "weak_niche": "clearly-best share >= 5% (or positive gain without share) when meaningful fails",
        "no_niche": "clearly-best share < 5% and no demonstrated positive meaningful gain",
        "decision": "Case A/B/C/D exactly as specified; TOO RARE counts as not meaningful",
        "no_training": True, "no_new_features": True, "no_v2": True,
    }
    dump(OUT / "preregistration.json", pre)
    dump(OUT / "preregistration_hash.json", {"sha256": sha(OUT / "preregistration.json"), "frozen_at_utc": pre["frozen_at_utc"]})
    print("seed block:", block["seed_block"], "| blocks tried:", len(block["tried"]))


def stage_collect(_w: int) -> None:
    pre = verify()
    lo, hi = pre["seed_block"]
    t0 = time.perf_counter()
    col = TA.collect(load_config(ROOT / "configs" / "normal_day.yaml"), rule(), range(lo, hi + 1))
    col["wall_seconds"] = time.perf_counter() - t0
    dump(OUT / "state_collection.json", {k: v for k, v in col.items() if k not in ("wait", "callback")})
    dump(OUT / "wait_subset" / "states.json", col["wait"])
    dump(OUT / "callback_subset" / "states.json", col["callback"])
    dump(OUT / "prevalence.json", TA.prevalence(col))
    print(f"inspected {col['initial_states_inspected']} initial states over {len(col['days'])} days; "
          f"WAIT {len(col['wait'])}, CALLBACK {len(col['callback'])}; {col['stopped_because']}")


REPLAY_SAMPLE_SEED = 20251026


def replay_states(subset: str) -> list:
    """WAIT over-collected (stopping rule waits for CALLBACK): outcome-blind fixed-seed sample of 300 for replay."""
    states = read(OUT / f"{subset}_subset" / "states.json")
    if subset == "wait" and len(states) > TA.TARGET_N:
        import numpy as np

        idx = sorted(np.random.default_rng(REPLAY_SAMPLE_SEED).choice(len(states), TA.TARGET_N, replace=False).tolist())
        return [states[i] for i in idx]
    return states


def write_amendment() -> None:
    path = OUT / "replay_sample_amendment.json"
    if path.exists():
        return
    if (OUT / "paired_replays").exists():
        raise SystemExit("amendment must precede any replay")
    w = replay_states("wait")
    dump(path, {"written_before_any_replay": True, "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "reason": "the stopping rule requires BOTH subsets >= 300; WAIT reached 6,354 states while CALLBACK reached 300. "
                          "Replaying all WAIT states at K=16 (~360k branches) is computationally unreasonable. A fixed-seed "
                          "uniform random sample of 300 WAIT states (seed 20251026) is replayed; all 300 CALLBACK states are "
                          "replayed. Prevalence uses all collected states. No action value was observed before this choice.",
                "wait_replay_state_ids": [x["state_id"] for x in w], "callback_replay": "all states"})
    dump(OUT / "wait_subset" / "replay_states.json", w)
    dump(OUT / "replay_sample_amendment_hash.json", {"sha256": sha(path)})


def stage_replay(workers: int) -> None:
    verify()
    write_amendment()
    base = load_config(ROOT / "configs" / "normal_day.yaml")
    r = rule()
    for subset in ("wait", "callback"):
        states = replay_states(subset)
        if len(states) < TA.LOW_SAMPLE:
            print(f"{subset}: {len(states)} states (< 100) — replayed descriptively")
        for cont_name, cont in (("rule", ("RulePolicy", r)), ("aifirst", ("AIFirstPolicy", {}))):
            path = OUT / "paired_replays" / f"{subset}_{cont_name}.jsonl"
            if path.exists():
                continue
            jobs = TA.jobs_for(base, states, r, cont)
            t0 = time.perf_counter()
            res = H.execute(jobs, workers=workers)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                for row in res:
                    fh.write(json.dumps(to_jsonable(row), sort_keys=True) + "\n")
            print(f"{subset}/{cont_name}: {len(jobs)} branches in {time.perf_counter() - t0:.0f}s; "
                  f"status {dict((s, sum(x['status'] == s for x in res)) for s in {x['status'] for x in res})}", flush=True)


def stage_report(_w: int) -> None:
    from callverse_workforce.targeted.report import render

    verify()
    out = {}
    for subset, target in (("wait", "WAIT"), ("callback", "CALLBACK")):
        states = replay_states(subset)
        for cont in ("rule", "aifirst"):
            path = OUT / "paired_replays" / f"{subset}_{cont}.jsonl"
            results = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
            s = TA.analyze_subset(states, results, target, f"{subset}|{cont}")
            out[f"{subset}_{cont}"] = s
            dump(OUT / ("crossfit" if cont == "rule" else "robustness") / f"{subset}_{cont}_summary.json", s)
    dec = TA.final_decision(out["wait_rule"]["classification"]["label"], out["callback_rule"]["classification"]["label"])
    rob = TA.final_decision(out["wait_aifirst"]["classification"]["label"], out["callback_aifirst"]["classification"]["label"])
    dump(OUT / "reports" / "decision.json", {"primary_rule_continuation": dec, "robustness_aifirst_continuation": rob,
                                              "labels": {k: v["classification"] for k, v in out.items()}})
    (OUT / "reports" / "targeted_headroom_report.md").write_text(render(OUT, out, dec, rob), encoding="utf-8")
    print(dec["verdict"], "| robustness:", rob["verdict"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["prereg", "collect", "replay", "report"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    {"prereg": stage_prereg, "collect": stage_collect, "replay": stage_replay, "report": stage_report}[a.stage](a.workers)


if __name__ == "__main__":
    main()
