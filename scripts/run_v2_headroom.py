"""V2 headroom experiment runner (docs/v2_headroom_spec.md). EXECUTION IS GUARDED.

Every experimental stage refuses to run unless
  * artifacts/v2_headroom/protocol_freeze.json exists and the current spec / code match the frozen hashes, and
  * artifacts/v2_headroom/dev_authorization.json exists (created only after the user's explicit DEV approval).
Stages (strict order): audit -> collect (B1 live states + A1 f_ref) -> branches -> analyze.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.seeds import FINAL_V1_1_SEEDS, PHASE_F_TEST_SEEDS, V2_RESERVED_SEEDS  # noqa: E402
from callverse_workforce.v2_postfail import protocol as P  # noqa: E402

OUT = ROOT / "artifacts" / "v2_headroom"
SPEC = ROOT / "docs" / "v2_headroom_spec.md"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
PROTECTED = frozenset(V2_RESERVED_SEEDS) | frozenset(PHASE_F_TEST_SEEDS)
# branch sets: name -> (setting, comparison, world_model, a_age, k, subsample_only)
SETS = {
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


class ProtocolGuardError(SystemExit):
    pass


def assert_not_protected(seeds) -> None:
    bad = sorted(set(seeds) & PROTECTED)
    if bad:
        raise ProtocolGuardError(f"protected TEST seeds requested: {bad[:5]}")


def collision_audit(candidate: set[int], sources: dict[str, set[int]]) -> dict:
    hits = {k: sorted(v & candidate) for k, v in sources.items() if v & candidate}
    out = {"n_collisions": sum(len(v) for v in hits.values()), "collisions": hits, "sources_checked": {k: len(v) for k, v in sources.items()}}
    if out["n_collisions"]:
        raise ProtocolGuardError(f"SEED COLLISION — ABORT: {hits}")
    return out


def known_sources() -> dict[str, set[int]]:
    from callverse_workforce.final_test.v1_1 import consumed_seed_sources

    src = {k: set(v) for k, v in consumed_seed_sources(ROOT).items()}
    src["v1_1_final_test"] = set(FINAL_V1_1_SEEDS)
    src["protected"] = set(PROTECTED)
    src["phase_f_dev"] = set(range(3000, 3160))
    return src


def verify_freeze() -> dict:
    f = OUT / "protocol_freeze.json"
    if not f.exists():
        raise ProtocolGuardError("protocol not frozen")
    freeze = json.loads(f.read_text(encoding="utf-8"))
    if hashlib.sha256(SPEC.read_bytes()).hexdigest() != freeze["spec_sha256"]:
        raise ProtocolGuardError("specification changed after the freeze")
    if freeze.get("git_commit"):
        diff = subprocess.run(["git", "diff", "--quiet", freeze["git_commit"], "--", "src", "tests", "scripts", "configs", "docs"],
                              cwd=ROOT).returncode
        if diff != 0:
            raise ProtocolGuardError("frozen code changed after the freeze")
    return freeze


def require_authorization() -> None:
    verify_freeze()
    if not (OUT / "dev_authorization.json").exists():
        raise ProtocolGuardError("DEV headroom run NOT authorised (artifacts/v2_headroom/dev_authorization.json missing)")
    assert_not_protected(P.DEV_SEEDS)


def rule_params() -> dict:
    return json.loads(V11_FROZEN.read_text(encoding="utf-8"))["frozen"]["RulePolicy"]


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True, default=str), encoding="utf-8")


# ------------------------------------------------------------------------------------------------- stages
def stage_audit(_w: int) -> None:
    require_authorization()
    dump(OUT / "dev" / "pre_run_seed_audit.json", collision_audit(set(P.DEV_SEEDS), known_sources()))


def _collect_day(args):
    day_t, rule = args
    from callverse_workforce.phase_d.grid import MIXTURE_CELLS
    from callverse_workforce.phase_e.scenarios import DaySpec

    day = DaySpec(day_t[0], {c.cell_id: c for c in MIXTURE_CELLS}[day_t[1]], day_t[2])
    first = P.live_b1_day(day, BASE_PATH, rule, f_ref_trace=(day.family == "NORMAL"))
    idx = P.sample_indices(day.seed, first["n_post"])
    second = P.live_b1_day(day, BASE_PATH, rule, capture=set(idx))
    return day_t, first["n_post"], idx, second["snapshots"], first["f_ref_trace"]


def stage_collect(workers: int) -> None:
    require_authorization()
    from callverse_workforce.phase_e.evaluation import pmap

    if (OUT / "dev" / "f_ref.json").exists():
        raise ProtocolGuardError("states already collected")
    rule = rule_params()
    res = pmap(_collect_day, [((d.family, d.cell.cell_id, d.seed), rule) for d in P.dev_days()], workers, chunksize=1)
    states = {r[0][2]: {"day": r[0], "n_post": r[1], "indices": r[2], "snapshots": r[3]} for r in res}
    (OUT / "dev").mkdir(parents=True, exist_ok=True)
    with open(OUT / "dev" / "states.pkl", "wb") as fh:
        pickle.dump(states, fh)
    f_ref = P.f_ref_from_traces([r[4] for r in res if r[0][0] == "NORMAL"])
    dump(OUT / "dev" / "f_ref.json", {"f_ref": f_ref, "rule": "A1 (spec §7.0a)", "computed_before_any_branch": True})
    dump(OUT / "dev" / "collection_summary.json", {str(k): {"n_post": v["n_post"], "n_sampled": len(v["indices"])} for k, v in states.items()})


def _branch_job(args):
    snap_rec, day_t, row, rule, k, world, a_age, f_ref = args
    from callverse_workforce.config import load_config
    from callverse_workforce.phase_d.grid import MIXTURE_CELLS
    from callverse_workforce.phase_e.scenarios import DaySpec

    day = DaySpec(day_t[0], {c.cell_id: c for c in MIXTURE_CELLS}[day_t[1]], day_t[2])
    return P.state_returns(snap_rec, day, load_config(BASE_PATH), row, rule, k, world, a_age, f_ref)


def stage_branches(workers: int) -> None:
    require_authorization()
    from callverse_workforce.phase_e.evaluation import pmap
    from callverse_workforce.v2_postfail.twin import A_AGE_PRIMARY, A_AGE_SENSITIVITY

    f_ref = json.loads((OUT / "dev" / "f_ref.json").read_text(encoding="utf-8"))["f_ref"]
    with open(OUT / "dev" / "states.pkl", "rb") as fh:
        states = pickle.load(fh)
    all_ids = [f"{seed}:{s['state_index']}" for seed, v in states.items() for s in v["snapshots"]]
    sub = set(P.stability_subsample(all_ids))
    rule = rule_params()
    for name, (setting, comp, world, age, k, sub_only) in SETS.items():
        path = OUT / "dev" / "branches" / f"{name}.jsonl"
        if path.exists():
            continue
        row = P.ROWS[(setting, comp)]
        a_age = A_AGE_PRIMARY if age == "primary" else A_AGE_SENSITIVITY
        jobs = [(s, v["day"], row, rule, k, world, a_age, f_ref) for seed, v in states.items() for s in v["snapshots"]
                if not sub_only or f"{seed}:{s['state_index']}" in sub]
        rows = pmap(_branch_job, jobs, workers, chunksize=1)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps({k_: v_ for k_, v_ in r.items() if k_ != "classes"}, sort_keys=True) + "\n")
        print(name, len(rows), flush=True)


def stage_analyze(_w: int) -> None:
    require_authorization()
    from callverse_workforce.v2_postfail import stats as S

    load = lambda n: [json.loads(l) for l in (OUT / "dev" / "branches" / f"{n}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    res = {}
    for name in SETS:
        rows = [r for r in load(name) if r["status"] == "OK"]
        res[name] = S.analyze(rows, name) | {"aging_violations": sum(r["aging_violations"] for r in rows),
                                             "n_failed": sum(1 for r in load(name) if r["status"] != "OK")}
    mc = {c: S.mc_stability(res[f"primary_{c}"]["rows"], res[f"k64_{c}"]["rows"], f"mc_{c}") for c in ("B1", "B2")}
    gate = S.decision_gate(res["primary_B1"]["classification"], res["primary_B2"]["classification"], mc["B1"], mc["B2"],
                           sum(v["aging_violations"] for v in res.values()))
    dump(OUT / "dev" / "headroom_results.json", {"sets": {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in res.items()},
                                                 "mc_stability": mc, "gate": gate})
    print(gate["verdict"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["audit", "collect", "branches", "analyze"])
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    {"audit": stage_audit, "collect": stage_collect, "branches": stage_branches, "analyze": stage_analyze}[a.stage](a.workers)


if __name__ == "__main__":
    main()
