"""Executable V2 headroom protocol (docs/v2_headroom_spec.md). Defines constants and harness functions only;
running them on DEV 4000-4079 requires a separate explicit authorization (scripts/run_v2_headroom.py guard)."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from callverse_workforce.agent.perception import public_context_from, to_observable
from callverse_workforce.agent.types import DecisionType
from callverse_workforce.phase_d.grid import MIXTURE_CELLS
from callverse_workforce.phase_e import evaluation as EV
from callverse_workforce.phase_e.scenarios import FAMILIES, DaySpec
from callverse_workforce.v2_postfail.policies import ContinuationPolicy
from callverse_workforce.v2_postfail.snapshot import take_snapshot
from callverse_workforce.v2_postfail.twin import A_AGE_PRIMARY, A_AGE_SENSITIVITY, V2Environment, V2Twin
from callverse_workforce.v2_postfail.world import branch_seed, run_branch

K_PRIMARY = 32
K_STABILITY = 64
STABILITY_SUBSAMPLE = 0.25
STABILITY_SEED = 20261027
STATES_PER_DAY = 20
STATE_SAMPLE_SEED = 20261028
DEV_SEEDS = tuple(range(4000, 4080))
PER_FAMILY = 10
GAMMA_PER_MINUTE = 0.995
F_REF_MIN_AI = 10
ROWS = {  # spec §7.1a: (setting, comparison) -> (INITIAL policy, POST policy)
    ("primary", "B1"): ("RulePolicy", "B1"), ("primary", "B2"): ("RulePolicy", "B2"),
    ("robustness", "B1"): ("AIFirstPolicy", "B1"), ("robustness", "B2"): ("AIFirstPolicy", "B2"),
}


def dev_days() -> list[DaySpec]:
    return [DaySpec(FAMILIES[i // PER_FAMILY], MIXTURE_CELLS[(i % PER_FAMILY) % 4], s) for i, s in enumerate(DEV_SEEDS)]


def live_b1_day(day: DaySpec, base_path: str, rule_params: dict[str, Any], a_age: float = A_AGE_PRIMARY, capture: set[int] | None = None,
                f_ref_trace: bool = False) -> dict[str, Any]:
    """Run a day live under B1 (INITIAL Rule, POST HUMAN_NORMAL); capture observable snapshots of selected POST states."""
    cfg = EV._config(base_path, day)
    base = EV.load_config(base_path)
    public = public_context_from(cfg, base)
    env = V2Environment(V2Twin(cfg, day.seed, a_age=a_age))
    pol = ContinuationPolicy("RulePolicy", "B1", rule_params)
    dp = env.next_decision()
    n_post, snaps, trace, next_t = 0, [], [], 15.0
    while dp is not None:
        if f_ref_trace and dp.timestamp >= next_t:
            ev = [e for e in (to_observable(r) for r in env.twin.events.records) if e is not None and e.timestamp >= dp.timestamp - 30]
            done = sum(1 for e in ev if e.event_type in ("AI_APPARENT_RESOLUTION", "AI_VISIBLE_FAILURE"))
            fail = sum(1 for e in ev if e.event_type in ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED"))
            trace.append((dp.timestamp, min(1.0, fail / done) if done else 0.0, done))
            while next_t <= dp.timestamp:
                next_t += 15.0
        if dp.decision_type is DecisionType.POST_AI_FAILURE and dp.observation.wait_count == 0:
            if capture is not None and n_post in capture:
                b2_action = ContinuationPolicy("RulePolicy", "B2", rule_params).act(dp)
                snaps.append({"state_index": n_post, "snapshot": take_snapshot(env.twin, dp.contact_id, public),
                              "valid": list(dp.mask.valid_actions), "b2_action": b2_action,
                              "urgency": dp.observation.base.urgency_pred.value})
            n_post += 1
        dp = env.step(pol.act(dp))
    return {"n_post": n_post, "snapshots": snaps, "f_ref_trace": trace}


def sample_indices(day_seed: int, n_post: int) -> list[int]:
    """Outcome-blind fixed-seed sample of STATES_PER_DAY first POST decisions (all if fewer)."""
    if n_post <= STATES_PER_DAY:
        return list(range(n_post))
    rng = np.random.default_rng(np.random.SeedSequence(STATE_SAMPLE_SEED, spawn_key=(day_seed,)))
    return sorted(rng.choice(n_post, STATES_PER_DAY, replace=False).tolist())


def f_ref_from_traces(normal_traces: Sequence[Sequence[tuple[float, float, int]]]) -> float:
    """A1 (spec §7.1c): median observable 30-min AI failure rate (n >= 10) at 15-min boundaries of the B1 live
    NORMAL DEV days, computed during state collection, before any branch is run."""
    vals = [r for tr in normal_traces for (_, r, n) in tr if n >= F_REF_MIN_AI]
    return float(np.median(vals))


def stability_subsample(state_ids: Sequence[str]) -> list[str]:
    ids = sorted(state_ids)
    rng = np.random.default_rng(STABILITY_SEED)
    k = max(1, int(round(STABILITY_SUBSAMPLE * len(ids))))
    return sorted(rng.choice(ids, k, replace=False).tolist())


def state_returns(snap_rec: dict[str, Any], day: DaySpec, base, row: tuple[str, str], rule_params, k: int, world_model: str,
                  a_age: float, f_ref: float) -> dict[str, Any]:
    """All valid actions x K futures for one state under ONE continuation row (identical continuation and futures)."""
    cont = ContinuationPolicy(*row, rule_params)
    cache: dict = {}
    snap = snap_rec["snapshot"]
    returns, extra = {}, {"aging_violations": 0, "aging_overrides": 0, "classes": []}
    for a in snap_rec["valid"]:
        rs = [run_branch(snap, base, a, branch_seed(day.seed, snap_rec["state_index"], j), cont, world_model, a_age, f_ref, cache)
              for j in range(k)]
        if any(r["status"] != "OK" for r in rs):
            return {"status": "BRANCH_FAILED", "action": a}
        returns[a] = [r["discounted_return"] for r in rs]
        extra["aging_violations"] += sum(r["aging_violations"] for r in rs)
        extra["aging_overrides"] += sum(r["aging_overrides"] for r in rs)
        extra["classes"].append({a: [r["classes"] for r in rs]})
    baseline_action = "HUMAN_NORMAL" if row[1] == "B1" else snap_rec["b2_action"]
    return {"status": "OK", "state_id": f"{day.seed}:{snap_rec['state_index']}", "day": day.seed, "family": day.family,
            "urgency": snap_rec["urgency"], "baseline_action": baseline_action, "returns": returns,
            "continuation": list(cont.spec), "k": k, "world_model": world_model, "a_age": a_age} | extra
