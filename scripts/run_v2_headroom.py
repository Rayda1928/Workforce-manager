"""V2 headroom experiment runner (docs/v2_headroom_spec.md). EXECUTION IS GUARDED (v2_postfail/pipeline.py).

Stages (strict order, each requires artifacts/v2_headroom/dev_authorization.json naming the frozen code commit, the
spec hash and the stage; none exists unless the user explicitly authorises DEV):
    calibrate  f_ref from calibration seeds 4080-4089 only        -> dev/calibration_freeze.json (commit it)
    collect    evaluation states from seeds 4000-4079 (2-pass)    -> dev/pre_branch_freeze.json (commit it)
    branches   K=32 sets + K=64 subsample sets (frozen state list) -> dev/branches_manifest.json
    analyze    H1/H2/H3, K-stability rule, gate
Static (no simulation, no authorization needed):
    audit      formal seed-collision audit of the amended evaluation + calibration seed sets
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.seeds import (  # noqa: E402
    FINAL_V1_1_SEEDS,
    PHASE_F_DEV_SEEDS,
    PHASE_F_TEST_SEEDS,
    V2_HEADROOM_CAL_SEEDS,
    V2_HEADROOM_EVAL_SEEDS,
    V2_RESERVED_SEEDS,
)
from callverse_workforce.v2_postfail import guards as G  # noqa: E402
from callverse_workforce.v2_postfail import pipeline as PL  # noqa: E402
from callverse_workforce.v2_postfail import protocol as P  # noqa: E402

OUT = ROOT / "artifacts" / "v2_headroom"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
PROTECTED = frozenset(V2_RESERVED_SEEDS) | frozenset(PHASE_F_TEST_SEEDS)
SETS = {  # name -> (setting, comparison, world_model, a_age key, k, K=64 subsample only)
    "primary_B1": ("primary", "B1", "persistence", "primary", P.K_PRIMARY, False),
    "primary_B2": ("primary", "B2", "persistence", "primary", P.K_PRIMARY, False),
    "robust_B1": ("robustness", "B1", "persistence", "primary", P.K_PRIMARY, False),
    "robust_B2": ("robustness", "B2", "persistence", "primary", P.K_PRIMARY, False),
    "meanrev_B1": ("primary", "B1", "mean_reversion", "primary", P.K_PRIMARY, False),
    "meanrev_B2": ("primary", "B2", "mean_reversion", "primary", P.K_PRIMARY, False),
    "age3_B1": ("primary", "B1", "persistence", "sensitivity", P.K_PRIMARY, False),
    "age3_B2": ("primary", "B2", "persistence", "sensitivity", P.K_PRIMARY, False),
    "k64_B1": ("primary", "B1", "persistence", "primary", P.K_STABILITY, True),
    "k64_B2": ("primary", "B2", "persistence", "primary", P.K_STABILITY, True),
}
ProtocolGuardError = G.GuardError
# Code literals in the audited range that are NOT seed reuse, each with its exact file, values and reason
SEED_DECLARATIONS = {
    "src/callverse_workforce/seeds.py": ({4000, 4080, 4090}, "declaration of V2_HEADROOM_EVAL_SEEDS / V2_HEADROOM_CAL_SEEDS ranges"),
    "scripts/run_v2_headroom.py": ({4000, 4001, 4002, 4003, 4080, 4090},
                                   "this audit's own declaration table (SEED_DECLARATIONS lists the values classified here)"),
    "src/callverse_workforce/headroom/stats.py": ({4000}, "cluster_bootstrap_mean(b=4000): bootstrap resample count, not a seed"),
    "tests/integration/test_v2_amendment.py": ({4000, 4003, 4080, 4090},
                                              "assertions on the registered ranges; sample_indices(4003, 57) is a pure numpy "
                                              "draw (no simulation)"),
    "tests/integration/test_v2_headroom.py": ({4000, 4001, 4002}, "range assertion; synthetic collision fixture of test 43 "
                                                                  "(collision_audit({4001, 4002}, ...), no simulation)"),
}


def assert_not_protected(seeds) -> None:
    bad = sorted(set(seeds) & PROTECTED)
    if bad:
        raise G.GuardError(f"protected TEST seeds requested: {bad[:5]}")


def collision_audit(candidate: set[int], sources: dict[str, set[int]]) -> dict:
    hits = {k: sorted(v & candidate) for k, v in sources.items() if v & candidate}
    out = {"n_collisions": sum(len(v) for v in hits.values()), "collisions": hits, "sources_checked": {k: len(v) for k, v in sources.items()}}
    if out["n_collisions"]:
        raise G.GuardError(f"SEED COLLISION — ABORT: {hits}")
    return out


def known_sources() -> dict[str, set[int]]:
    from callverse_workforce.final_test.v1_1 import consumed_seed_sources

    src = {k: set(v) for k, v in consumed_seed_sources(ROOT).items()}
    src["v1_1_final_test"] = set(FINAL_V1_1_SEEDS)
    src["protected"] = set(PROTECTED)
    src["phase_f_dev"] = set(PHASE_F_DEV_SEEDS)
    return src


def rule_params() -> dict:
    return json.loads(V11_FROZEN.read_text(encoding="utf-8"))["frozen"]["RulePolicy"]


def ctx() -> PL.Ctx:
    from callverse_workforce.phase_e.evaluation import pmap

    return PL.Ctx(root=ROOT, rule_params=rule_params(), base_path=BASE_PATH, pmap=pmap)


def require_authorization(stage: str = "branches") -> dict:
    return PL.require_authorization(ctx(), stage)


def static_seed_audit(candidate: set[int], positive_control: dict[int, str]) -> dict:
    """Formal, static (no simulation) collision audit: registry + logged/regenerable sources, every seed-keyed integer in
    all artifact files, AST integer literals in src/tests/scripts (amended seed declarations classified), positive control."""
    sources = known_sources()
    reg_hits = {k: sorted(v & candidate) for k, v in sources.items() if v & candidate}
    seed_key = re.compile(r'"([A-Za-z_]*seed[A-Za-z_]*)"\s*:\s*(\[[^\]]*\]|-?\d+)')
    art_hits, control, scanned, nbytes = {}, {s: 0 for s in positive_control}, 0, 0
    for p in (ROOT / "artifacts").rglob("*"):
        if not p.is_file() or p.suffix not in (".json", ".jsonl", ".gz", ".txt", ".csv"):
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith("artifacts/v2_headroom/"):  # the audit's own records / protocol declarations, not experiment data
            continue
        t = gzip.open(p, "rt", encoding="utf-8").read() if p.suffix == ".gz" else p.read_text(encoding="utf-8", errors="ignore")
        scanned += 1
        nbytes += len(t)
        found = set()
        for _, v in seed_key.findall(t):
            for x in re.findall(r"-?\d+", v):
                x = int(x)
                if x in candidate:
                    found.add(x)
                if x in control:
                    control[x] += 1
        if found:
            art_hits[rel] = sorted(found)
    literals, declared, unexpected = {}, {}, {}
    for d in ("src", "tests", "scripts"):
        for p in (ROOT / d).rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            vals = sorted({n.value for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                           if isinstance(n, ast.Constant) and isinstance(n.value, int) and not isinstance(n.value, bool)
                           and n.value in candidate | {max(candidate) + 1}})
            if vals:
                literals[rel] = vals
                ok = SEED_DECLARATIONS.get(rel)
                if ok is not None and set(vals) <= ok[0]:
                    declared[rel] = {"values": vals, "reason": ok[1]}
                else:
                    unexpected[rel] = vals
    return {"candidate_sets": {"evaluation": [min(V2_HEADROOM_EVAL_SEEDS), max(V2_HEADROOM_EVAL_SEEDS)],
                               "calibration": [min(V2_HEADROOM_CAL_SEEDS), max(V2_HEADROOM_CAL_SEEDS)]},
            "eval_cal_overlap": sorted(set(V2_HEADROOM_EVAL_SEEDS) & set(V2_HEADROOM_CAL_SEEDS)),
            "registry_and_logged_sources": {k: len(v) for k, v in sources.items()}, "registry_collisions": reg_hits,
            "artifact_files_scanned": scanned, "artifact_bytes_scanned": nbytes, "artifact_seed_collisions": art_hits,
            "artifact_scope_note": "all artifacts/**/*.json|jsonl|gz|txt|csv except artifacts/v2_headroom/ (protocol records)",
            "code_literals_in_range": literals, "classified_as_declarations": declared, "unexpected_literals": unexpected,
            "positive_control": {"expected_used_seeds": {str(k): v for k, v in positive_control.items()},
                                 "hits": {str(k): v for k, v in control.items()}, "all_detected": all(v > 0 for v in control.values())},
            "n_collisions": sum(len(v) for v in reg_hits.values()) + sum(len(v) for v in art_hits.values()),
            "simulations_run": 0, "protected_test_data_opened": False,
            "audited_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()}


def stage_audit(_w: int) -> None:
    res = static_seed_audit(set(V2_HEADROOM_EVAL_SEEDS) | set(V2_HEADROOM_CAL_SEEDS),
                            {3080: "Phase F DEV", 1681: "E.1 dev", 2005: "V1.1 final test"})
    res["verdict"] = ("0 COLLISIONS (evaluation 4000-4079 and calibration 4080-4089)"
                      if res["n_collisions"] == 0 and not res["unexpected_literals"] and res["positive_control"]["all_detected"]
                      and not res["eval_cal_overlap"] else "AUDIT FAILED — STOP")
    (OUT / "dev_seed_audit_amended.json").write_text(json.dumps(res, indent=1, sort_keys=True), encoding="utf-8")
    print(res["verdict"])


def main() -> None:
    from callverse_workforce.v2_postfail.twin import A_AGE_PRIMARY, A_AGE_SENSITIVITY

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["audit", "calibrate", "collect", "branches", "analyze"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    if a.stage == "audit":
        return stage_audit(a.workers)
    c = ctx()
    if a.stage == "calibrate":
        PL.stage_calibrate(c, a.workers)
    elif a.stage == "collect":
        PL.stage_collect(c, a.workers)
    elif a.stage == "branches":
        PL.stage_branches(c, SETS, {"primary": A_AGE_PRIMARY, "sensitivity": A_AGE_SENSITIVITY}, a.workers)
    else:
        print(PL.stage_analyze(c, SETS)["gate"]["verdict"])


if __name__ == "__main__":
    main()
