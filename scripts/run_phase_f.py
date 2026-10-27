"""Phase F — Workforce Manager agentic runtime (docs/phase_f_spec.md). Stage 2 stages only; TEST stays closed.

Stages:
    audit_dev   formal seed-collision audit of DEV 3000-3159 (+ pre-check that TEST 3500-3769 is free; TEST not opened)
    leakage     leakage invariance hard gate (DEV seeds only)
    protocol    write + hash the DEV protocol (grid, screening, selection, tie rule) BEFORE any grid result
    dev_base    PPO_ALONE (monitor-only) + RULE_ALONE on 160 DEV days; f_ref and q-thresholds from NORMAL
    dev_d1      detector screening on PPO_ALONE KPI traces
    dev_d2      full agent grid on the shortlisted detectors
    select      frozen selection rule (or PHASE F DEV — NO QUALIFYING CONFIGURATION)
    confirm     K=32 confirmation + DEV-only sensitivities (mean reversion, slow / conservative manager)
    prereg      write + hash docs/phase_f_preregistration.md and frozen configs
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import itertools
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from callverse_workforce.agent import evaluation as AE  # noqa: E402
from callverse_workforce.agent.config import SupervisionConfig  # noqa: E402
from callverse_workforce.final_test.v1_1 import consumed_seed_sources, sha_file, sha_tree  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e.scenarios import FAMILIES  # noqa: E402
from callverse_workforce.seeds import FINAL_V1_1_SEEDS, PHASE_F_DEV_SEEDS, PHASE_F_TEST_SEEDS, V2_RESERVED_SEEDS  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "phase_f"
DEV = OUT / "dev"
BASE_PATH = str(ROOT / "configs" / "normal_day.yaml")
V11_FROZEN = ROOT / "artifacts" / "v1_1" / "baselines" / "frozen" / "frozen_v1_1_policies.json"
FINAL_MODELS = ROOT / "artifacts" / "final_test_v1_1" / "model_hashes.json"
PROTOCOL = ROOT / "docs" / "phase_f_dev_protocol.md"
PREREG = ROOT / "docs" / "phase_f_preregistration.md"
OPERATIONAL = "e1_s500"
FROZEN_TREES = {"phase_e": ROOT / "artifacts" / "ppo_v1_1", "phase_e1": ROOT / "artifacts" / "ppo_v1_1_e1",
                "targeted": ROOT / "artifacts" / "targeted_initial_headroom", "final_v1_1": ROOT / "artifacts" / "final_test_v1_1"}
SOURCE_DIRS = ("twin", "reward", "encoding", "routing", "domain")


def dump(p: Path, data) -> None:
    p = p.resolve()
    if OUT.resolve() not in p.parents and p != OUT.resolve():
        raise SystemExit(f"refusing to write outside {OUT}: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True, default=str), encoding="utf-8")


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def model_path() -> str:
    return read(FINAL_MODELS)["models"][OPERATIONAL]["path"]


def rule_params() -> dict:
    return read(V11_FROZEN)["frozen"]["RulePolicy"]


def dev_days():
    return EV.days_for("phase_f_dev", AE.phase_f_days(PHASE_F_DEV_SEEDS, 20))


def frozen_state() -> dict:
    pkg = ROOT / "src" / "callverse_workforce"
    return {"trees": {k: sha_tree(v) for k, v in FROZEN_TREES.items()},
            "sources": {d: sha_tree(pkg / d) for d in SOURCE_DIRS}}


def guard_test_closed() -> None:
    if (OUT / "test").exists() and any((OUT / "test").iterdir()):
        raise SystemExit("Phase F TEST artifacts exist — Stage 2 must not run after TEST")


# ---------------------------------------------------------------------------------------------------------
def collision_audit(candidate: set[int], label: str) -> dict:
    src = {k: set(v) for k, v in consumed_seed_sources(ROOT).items()}
    src["v1_1_final_test"] = set(FINAL_V1_1_SEEDS)
    src["v2_reserved_closed"] = set(V2_RESERVED_SEEDS)
    hits = {k: sorted(v & candidate) for k, v in src.items() if v & candidate}
    return {"label": label, "range": [min(candidate), max(candidate)], "n": len(candidate),
            "sources_checked": {k: len(v) for k, v in src.items()}, "collisions": hits,
            "n_collisions": sum(len(v) for v in hits.values()), "dev_test_overlap": sorted(set(PHASE_F_DEV_SEEDS) & set(PHASE_F_TEST_SEEDS)),
            "whatif_seed_space": ">= 2**40 (all day seeds < 2**31)", "audited_at_utc": now_utc()}


def stage_audit_dev(_w: int) -> None:
    guard_test_closed()
    a = collision_audit(set(PHASE_F_DEV_SEEDS), "phase_f_dev")
    pre_test = collision_audit(set(PHASE_F_TEST_SEEDS), "phase_f_test_precheck_no_simulation")
    dump(OUT / "dev_seed_audit.json", a | {"test_range_precheck": {"n_collisions": pre_test["n_collisions"],
                                                                     "collisions": pre_test["collisions"]}})
    dump(OUT / "frozen_state_pre_dev.json", frozen_state())
    if a["n_collisions"] or a["dev_test_overlap"] or pre_test["n_collisions"]:
        raise SystemExit(f"SEED COLLISION — STOP: {a['collisions']} {pre_test['collisions']}")
    print("DEV audit: 0 collisions; TEST range pre-check: 0 collisions (not opened)")




# ---------------------------------------------------------------------------------------------------------
def leakage_audit(k: int = 4) -> dict:
    """Hard gate (spec §8.6). Same ObservableSnapshot + same what-if seeds => identical output, whatever the hidden source."""
    import ast
    import dataclasses

    from callverse_workforce.agent.routing_policy import PPOPolicy, RulePolicyAdapter
    from callverse_workforce.agent.whatif import WhatIfPlan, build_world, hypothetical_config, run_twin_whatif, whatif_seed, world_parameters
    from callverse_workforce.phase_d.grid import MIXTURE_CELLS

    days = {d.seed: d for d in dev_days()}
    day_a, day_b = days[3000], days[3083]  # hidden NORMAL h0_m1_p0 vs hidden AI_DEGRADATION h4_m0.4_p0.05
    assert day_a.family == "NORMAL" and day_b.family == "AI_DEGRADATION" and day_b.cell.cell_id == "h4_m0.4_p0.05"
    mon = SupervisionConfig(t_ai=None, t_ab=None, t_q=None)
    ag_a, env_a, per_a, ex_a, dp_a = AE.partial_day(day_a, model_path(), mon, rule_params(), BASE_PATH, 360.0)
    now = ag_a.memory.last_percept.timestamp
    snap_a = ag_a.tools.observable_snapshot(now, ag_a.tools.get_kpis(now))
    ppo, rule = PPOPolicy(model_path()), RulePolicyAdapter(rule_params())
    ppo.load()
    rule.load()
    plan = WhatIfPlan(5.0, 30.0)
    seeds = [whatif_seed(3000, 24, j) for j in range(k)]
    base = AE._base(BASE_PATH)
    run = lambda s: run_twin_whatif(s, base, ppo, rule, plan, seeds).to_dict()
    r1 = run(snap_a)
    # (1) hidden source B: a different live day (hidden AI degradation, worst cell) is simulated in this process; its
    #     snapshot is overwritten with day A's observable content -> must equal r1
    ag_b, env_b, *_ = AE.partial_day(day_b, model_path(), mon, rule_params(), BASE_PATH, 360.0)
    snap_b = ag_b.tools.observable_snapshot(ag_b.memory.last_percept.timestamp, ag_b.tools.get_kpis(ag_b.memory.last_percept.timestamp))
    snap_b_obs_a = dataclasses.replace(snap_b, **{f.name: getattr(snap_a, f.name) for f in dataclasses.fields(snap_a)})
    r2 = run(snap_b_obs_a)
    # (2) mutate every hidden field of BOTH live twins -> must not change the output
    for env in (env_a, env_b):
        tw = env.twin
        for rt in tw.contacts.values():
            object.__setattr__(rt.truth, "patience_minutes", rt.truth.patience_minutes * 7.0 + 1.0)
            object.__setattr__(rt.truth, "ai_correct_prob", 0.01)
        tw.degradation_window = (0.0, 1e9)
        tw.shortage_window = (0.0, 1e9)
        tw._arrival_queue.clear()
    r3 = run(snap_a)
    # (3) hypothetical arrivals are NEW: exact-time overlap with the live future must be zero
    params = world_parameters(snap_a, base, plan)
    live_future = sorted(c.arrival_time for c in env_a.twin.truth if c.arrival_time > now)
    overlap = 0
    for s in seeds:
        cfg = hypothetical_config(snap_a, base, params, MIXTURE_CELLS[0])
        contacts, _, _ = build_world(snap_a, cfg, params, s)
        overlap += len({round(c.arrival_time, 9) for c in contacts if c.arrival_time > now} & {round(t, 9) for t in live_future})
    # (4) live RNG untouched: a fresh live day with a mid-day what-if then continuing equals PPO_ALONE
    ag_c, env_c, per_c, ex_c, dp_c = AE.partial_day(day_a, model_path(), mon, rule_params(), BASE_PATH, 360.0)
    _ = run(ag_c.tools.observable_snapshot(ag_c.memory.last_percept.timestamp, ag_c.tools.get_kpis(ag_c.memory.last_percept.timestamp)))
    acts = [r["action"] for r in ag_c.memory.decisions]
    while dp_c is not None:
        ag_c.observe(per_c.new_events())
        o = ag_c.route(per_c.percept(dp_c))
        acts.append(o.action)
        dp_c = ex_c.execute(o.action).next_decision
    alone = AE.run_agent_day(day_a, model_path(), SupervisionConfig(enabled=False), rule_params(), BASE_PATH)
    live_untouched = env_c.result().episode_reward.total == alone["total_reward"]
    # (5) static: the planner never references hidden live attributes
    src = (ROOT / "src/callverse_workforce/agent/whatif.py").read_text(encoding="utf-8")
    names = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
    forbidden = sorted(names & {"degradation_window", "shortage_window", "shock_window", "truth", "family", "_arrival_queue"})
    checks = {"identical_hidden_source_swap": r1 == r2, "identical_after_hidden_mutation": r1 == r3,
              "zero_live_future_arrival_overlap": overlap == 0, "live_rng_untouched": live_untouched,
              "seeds_ge_2_40": all(s >= 2**40 for s in seeds), "no_forbidden_attributes_in_planner": not forbidden,
              "planner_signature_snapshot_only": "def run_twin_whatif(snapshot: ObservableSnapshot" in src}
    return {"checks": checks, "passed": all(checks.values()), "label": "LEAKAGE TEST PASSED" if all(checks.values()) else "LEAKAGE TEST FAILED",
            "hidden_sources": [day_a.__repr__(), day_b.__repr__()], "snapshot_sha256": snap_a.sha256(), "seeds": seeds,
            "estimated_gain": r1["estimated_gain"], "live_future_arrivals_checked": len(live_future), "forbidden_found": forbidden,
            "audited_at_utc": now_utc()}


def stage_leakage(_w: int) -> None:
    guard_test_closed()
    res = leakage_audit()
    dump(OUT / "leakage_audit.json", res)
    print(res["label"], res["checks"])
    if not res["passed"]:
        raise SystemExit("LEAKAGE TEST FAILED — STOP")


# ---------------------------------------------------------------------------------------------------------
D1_GRID = {"t_ai": (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60), "t_ab": (0.06, 0.08, 0.10, 0.12, 0.15, None),
           "t_q": (0.5, 1.0, 2.0, 3.0, None), "debounce": (1, 2)}
D2_GRID = {"d_minutes": (30.0, 60.0), "g_min": (0.0, 5.0, 10.0), "k_futures": (8, 16), "confidence": ("t80", "share60")}
TOP_DETECTORS = 6
TIE = 2.0
NON_AI = tuple(f for f in FAMILIES if f != "AI_DEGRADATION")


def protocol_hash() -> str:
    return hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()


def verify_protocol() -> None:
    if read(OUT / "dev_protocol_hash.json")["sha256"] != protocol_hash():
        raise SystemExit("DEV protocol changed after hashing")


def stage_protocol(_w: int) -> None:
    guard_test_closed()
    if not read(OUT / "leakage_audit.json")["passed"]:
        raise SystemExit("leakage gate not passed")
    if (DEV / "grid_results.jsonl").exists() or (DEV / "d1_screening.json").exists():
        raise SystemExit("grid results exist: protocol must precede them")
    if (OUT / "dev_protocol_hash.json").exists():
        verify_protocol()
        print("protocol already hashed")
        return
    dump(OUT / "dev_protocol_hash.json", {"sha256": protocol_hash(), "file": "docs/phase_f_dev_protocol.md", "frozen_at_utc": now_utc(),
                                          "d1_grid": D1_GRID, "d2_grid": D2_GRID, "top_detectors": TOP_DETECTORS, "tie": TIE})
    print("DEV protocol hashed", protocol_hash())


def stage_dev_base(workers: int) -> None:
    guard_test_closed()
    verify_protocol()
    days = dev_days()
    t0 = time.perf_counter()
    rows = EV.pmap(AE.base_job, [((d.family, d.cell.cell_id, d.seed), model_path(), rule_params(), BASE_PATH) for d in days],
                   workers, chunksize=1)
    if not all(r["A"]["bit_identical_to_disabled"] for r in rows):
        raise SystemExit("monitor-only A is not bit-identical to PPO_ALONE")
    dump(DEV / "base_results.json", {"rows": rows, "wall_seconds": time.perf_counter() - t0})
    normal = [r for r in rows if r["A"]["family"] == "NORMAL"]
    rates = [x[1] for r in normal for x in r["A"]["agent"]["kpi_trace"] if x[2] >= 10]
    ref = {"f_ref": float(np.median(rates)), "f_ref_n_snapshots": len(rates)} | AE.thresholds_from_normal([r["windows"] for r in normal])
    dump(DEV / "dev_reference.json", ref | {"computed_at_utc": now_utc(), "rule": "protocol section 2"})
    print("base done", round(time.perf_counter() - t0), "s;", ref)


def base_rows():
    return read(DEV / "base_results.json")["rows"]


def detector_id(t_ai, t_ab, t_q, db) -> str:
    f = lambda v: "off" if v is None else f"{v:g}"
    return f"ai{f(t_ai)}_ab{f(t_ab)}_q{f(t_q)}_db{db}"


def stage_dev_d1(_w: int) -> None:
    verify_protocol()
    rows, ref = base_rows(), read(DEV / "dev_reference.json")
    eps = {r["A"]["seed"]: AE.episodes(r["windows"], ref) for r in rows}
    fam = {r["A"]["seed"]: r["A"]["family"] for r in rows}
    out = []
    for t_ai, t_ab, t_q, db in itertools.product(*D1_GRID.values()):
        cfg = SupervisionConfig(t_ai=t_ai, t_ab=t_ab, t_q=t_q, debounce=db)
        normal_alerts, det, n_eps, delays = [], 0, 0, []
        for r in rows:
            s = r["A"]["seed"]
            alerts = AE.replay_detector(r["A"]["agent"]["kpi_trace"], cfg)
            if fam[s] == "NORMAL":
                normal_alerts.append(len(alerts))
            if fam[s] == "AI_DEGRADATION":
                q = AE.alert_quality(alerts, eps[s])
                det += q["detected"]
                n_eps += q["episodes"]
                delays += q["delays"]
        out.append({"detector_id": detector_id(t_ai, t_ab, t_q, db), "t_ai": t_ai, "t_ab": t_ab, "t_q": t_q, "debounce": db,
                    "normal_alerts_per_day": float(np.mean(normal_alerts)), "ai_recall": det / n_eps if n_eps else 0.0,
                    "ai_episodes": n_eps, "ai_mean_delay": float(np.mean(delays)) if delays else None})
    passing = [x for x in out if x["normal_alerts_per_day"] <= 0.5]
    ranked = sorted(passing, key=lambda x: (-x["ai_recall"], x["normal_alerts_per_day"],
                                            x["ai_mean_delay"] if x["ai_mean_delay"] is not None else 1e9, x["detector_id"]))
    top = ranked[:TOP_DETECTORS]
    dump(DEV / "d1_screening.json", {"all": out, "n_passing": len(passing), "shortlist": top})
    print(f"D1: {len(out)} detectors, {len(passing)} pass NORMAL<=0.5; shortlist:", [t["detector_id"] for t in top])


def d2_configs() -> list[dict]:
    ref = read(DEV / "dev_reference.json")
    out = []
    for det in read(DEV / "d1_screening.json")["shortlist"]:
        for d, g, k, conf in itertools.product(*D2_GRID.values()):
            out.append(SupervisionConfig(t_ai=det["t_ai"], t_ab=det["t_ab"], t_q=det["t_q"], debounce=det["debounce"], d_minutes=d,
                                         g_min=g, k_futures=k, confidence=conf, f_ref=ref["f_ref"]).to_dict())
    return out


def run_configs(cfgs: list[dict], path: Path, workers: int) -> list[dict]:
    """Group configs by (detector, D, K, ...) so G_min / confidence variants share a what-if cache within a day."""
    groups = defaultdict(list)
    for c in cfgs:
        groups[(c["t_ai"], c["t_ab"], c["t_q"], c["debounce"], c["d_minutes"], c["k_futures"], c["world_model"],
                c["manager"], c["approval_delay_minutes"])].append(c)
    jobs = [((d.family, d.cell.cell_id, d.seed), model_path(), rule_params(), BASE_PATH, g) for g in groups.values() for d in dev_days()]
    t0 = time.perf_counter()
    rows = [r for chunk in EV.pmap(AE.grid_job, jobs, workers, chunksize=1) for r in chunk]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(to_jsonable(r), sort_keys=True, default=str) + "\n")
    print(f"{len(cfgs)} configs x {len(dev_days())} days in {time.perf_counter() - t0:.0f}s -> {path.name}", flush=True)
    return rows


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def stage_dev_d2(workers: int) -> None:
    guard_test_closed()
    verify_protocol()
    if (DEV / "grid_results.jsonl").exists():
        raise SystemExit("D2 already run")
    run_configs(d2_configs(), DEV / "grid_results.jsonl", workers)


def summarize_config(rows: list[dict], a_rows: list[dict]) -> dict:
    nr = [len(r["agent"]["requests"]) for r in rows if r["family"] == "NORMAL"]
    ai_d, ai_a = AE.mean_diff(a_rows, rows, ("AI_DEGRADATION",))
    ot_d, ot_a = AE.mean_diff(a_rows, rows, NON_AI)
    per = lambda key, f: float(np.mean([key(r) for r in rows if r["family"] == f]))
    routed = [r["agent"]["routed_by"] for r in rows]
    return {"normal_requests_per_day": float(np.mean(nr)), "ai_deg_mean_diff": ai_d, "ai_deg_mean_A": ai_a,
            "non_ai_mean_diff": ot_d, "non_ai_mean_A": ot_a, "non_ai_margin": -0.01 * ot_a,
            "by_family_mean_diff": {f: AE.mean_diff(a_rows, rows, (f,))[0] for f in FAMILIES},
            "alerts_per_day": {f: per(lambda r: len(r["agent"]["emergencies"]), f) for f in FAMILIES},
            "requests_per_day": {f: per(lambda r: len(r["agent"]["requests"]), f) for f in FAMILIES},
            "approvals_per_day": {f: per(lambda r: r["agent"]["approvals"], f) for f in FAMILIES},
            "prudence_minutes_per_day": {f: per(lambda r: r["agent"]["prudence_minutes"], f) for f in FAMILIES},
            "technical_fallbacks": sum(r["agent"]["technical_fallbacks"] for r in rows),
            "share_contacts_ppo": sum(x["PPO"] for x in routed) / sum(sum(x.values()) for x in routed),
            "mean_B": float(np.mean([r["total_reward"] for r in rows]))}


def qualification(s: dict) -> dict:
    a = s["normal_requests_per_day"] <= 0.5
    b = s["non_ai_mean_diff"] >= s["non_ai_margin"]
    return {"dev_A_normal_requests": a, "dev_B_no_harm": b, "qualifies": a and b}


def stage_select(_w: int) -> None:
    verify_protocol()
    a_rows = [r["A"] for r in base_rows()]
    by = defaultdict(list)
    for r in load_rows(DEV / "grid_results.jsonl"):
        by[r["config_id"]].append(r)
    cfg_by_id = {SupervisionConfig(**c).config_id(): c for c in d2_configs()}
    table = []
    for cid, rs in sorted(by.items()):
        s = summarize_config(rs, a_rows)
        table.append({"config_id": cid, "config": cfg_by_id[cid]} | s | qualification(s))
    q = [t for t in table if t["qualifies"]]
    res = {"n_configs": len(table), "n_qualifying": len(q), "table": table}
    if not q:
        best_failed = max(table, key=lambda t: t["ai_deg_mean_diff"])
        res |= {"verdict": "PHASE F DEV — NO QUALIFYING CONFIGURATION", "best_failed_ai_deg": best_failed["config_id"],
                "best_failed_ai_deg_mean_diff": best_failed["ai_deg_mean_diff"]}
        dump(DEV / "selection.json", res)
        print(res["verdict"])
        return
    best = max(t["ai_deg_mean_diff"] for t in q)
    tied = [t for t in q if t["ai_deg_mean_diff"] >= best - TIE]
    sel = sorted(tied, key=lambda t: (t["normal_requests_per_day"], -t["config"]["g_min"], t["config"]["d_minutes"], t["config_id"]))[0]
    res |= {"verdict": "QUALIFYING CONFIGURATION FOUND", "best_ai_deg_mean_diff": best, "tied": [t["config_id"] for t in tied],
            "tie_break_used": len(tied) > 1, "selected": sel["config_id"], "selected_config": sel["config"]}
    dump(DEV / "selection.json", res)
    print(res["verdict"], sel["config_id"], round(sel["ai_deg_mean_diff"], 2), "tied:", len(tied))


def stage_confirm(workers: int) -> None:
    guard_test_closed()
    verify_protocol()
    sel = read(DEV / "selection.json")
    if "selected_config" not in sel:
        raise SystemExit("no selected configuration")
    a_rows = [r["A"] for r in base_rows()]
    base_cfg = sel["selected_config"]
    variants = {"K32": base_cfg | {"k_futures": 32}, "mean_reversion": base_cfg | {"world_model": "mean_reversion"},
                "slow_manager": base_cfg | {"manager": "slow", "approval_delay_minutes": 30.0},
                "conservative_manager": base_cfg | {"manager": "conservative"}}
    for cid in sel["tied"]:
        if cid != sel["selected"]:
            cfg = next(t["config"] for t in sel["table"] if t["config_id"] == cid)
            variants[f"K32_tied_{cid}"] = cfg | {"k_futures": 32}
    out = {}
    for name, cfg in variants.items():
        path = DEV / "confirm" / f"{name}.jsonl"
        rows = load_rows(path) if path.exists() else run_configs([cfg], path, workers)
        s = summarize_config(rows, a_rows)
        out[name] = {"config": cfg} | s | qualification(s)
    ref = next(t for t in sel["table"] if t["config_id"] == sel["selected"])["ai_deg_mean_diff"]
    k32 = out["K32"]
    unstable = (not k32["qualifies"]) or (np.sign(k32["ai_deg_mean_diff"]) != np.sign(ref)) or (ref > 0 and k32["ai_deg_mean_diff"] < 0.5 * ref)
    dump(DEV / "confirmation.json", {"variants": out, "selected": sel["selected"], "selected_ai_deg_mean_diff": ref,
                                      "k32_material_instability": bool(unstable)})
    print("K32 instability:", bool(unstable), {k: round(v["ai_deg_mean_diff"], 2) for k, v in out.items()})


# ---------------------------------------------------------------------------------------------------------
def fmt(v) -> str:
    return "off" if v is None else f"{v:g}"


def seed_ranges(seeds) -> str:
    seeds = sorted(seeds)
    out, start = [], seeds[0]
    for a, b in zip(seeds, seeds[1:] + [None]):
        if b != a + 1:
            out.append(f"{start}–{a}")
            start = b
    return " and ".join(out)


def test_map() -> list[dict]:
    return [d.to_dict() for d in AE.test_days(range(3500, 3740), range(3740, 3770))]


def stage_dev_report(_w: int) -> None:
    """Markdown DEV report (descriptive) — artifacts/phase_f/reports/phase_f_dev_report.md."""
    verify_protocol()
    base, ref, d1, sel = base_rows(), read(DEV / "dev_reference.json"), read(DEV / "d1_screening.json"), read(DEV / "selection.json")
    conf = read(DEV / "confirmation.json") if (DEV / "confirmation.json").exists() else None
    leak, audit = read(OUT / "leakage_audit.json"), read(OUT / "dev_seed_audit.json")
    a_rows, c_rows = [r["A"] for r in base], [r["C"] for r in base]
    fam_mean = lambda rows, f: float(np.mean([r["total_reward"] for r in rows if r["family"] == f]))
    L = ["# Phase F — Stage 2 DEV report (e1_s500 only; TEST closed)", "",
         f"- DEV seeds 3000–3159 (160 days, 8 × 20); collision audit {audit['n_collisions']} collisions; TEST 3500–3769 pre-check "
         f"{audit['test_range_precheck']['n_collisions']} collisions (not opened).",
         f"- Leakage gate: **{leak['label']}** — " + ", ".join(f"{k}={v}" for k, v in leak["checks"].items()),
         f"- DEV protocol SHA-256 `{read(OUT / 'dev_protocol_hash.json')['sha256']}` (hashed before any grid result).",
         f"- A (PPO_ALONE, monitor-only) bit-identical to supervision-disabled on all 160 days: "
         f"{all(r['A']['bit_identical_to_disabled'] for r in base)}.",
         f"- References from NORMAL A: f_ref = {ref['f_ref']:.4f} ({ref['f_ref_n_snapshots']} snapshots); q_ai_fail = {ref['q_ai_fail']:.3f}, "
         f"q_abandon = {ref['q_abandon']:.4f}, q_queue = {ref['q_queue']:.3f}.", "",
         "## Baselines on DEV (mean reward/day)", "", "| family | A = PPO_ALONE (e1_s500) | C = RULE_ALONE | C − A |", "|---|---:|---:|---:|"]
    for f in FAMILIES:
        L.append(f"| {f} | {fam_mean(a_rows, f):.1f} | {fam_mean(c_rows, f):.1f} | {fam_mean(c_rows, f) - fam_mean(a_rows, f):+.1f} |")
    L += ["", f"## D1 screening ({len(d1['all'])} detectors; {d1['n_passing']} pass NORMAL alerts/day ≤ 0.5)", "",
          "| detector | NORMAL alerts/day | AI_DEG recall | AI_DEG mean delay (min) |", "|---|---:|---:|---:|"]
    for x in sorted(d1["all"], key=lambda x: (x["normal_alerts_per_day"] > 0.5, -x["ai_recall"], x["normal_alerts_per_day"]))[:16]:
        mark = " **(shortlist)**" if x["detector_id"] in {t["detector_id"] for t in d1["shortlist"]} else ""
        L.append(f"| {x['detector_id']}{mark} | {x['normal_alerts_per_day']:.2f} | {x['ai_recall']:.3f} | "
                 f"{'–' if x['ai_mean_delay'] is None else round(x['ai_mean_delay'], 1)} |")
    L += ["", "(16 best shown; all 420 in `artifacts/phase_f/dev/d1_screening.json`.)", "",
          f"## D2 grid ({sel['n_configs']} configurations, {sel['n_qualifying']} qualify)", "",
          "| config | NORMAL req/day | AI_DEG B−A | non-AI B−A (margin) | qualifies |", "|---|---:|---:|---:|---|"]
    for t in sorted(sel["table"], key=lambda t: -t["ai_deg_mean_diff"]):
        L.append(f"| {t['config_id']} | {t['normal_requests_per_day']:.2f} | {t['ai_deg_mean_diff']:+.2f} | "
                 f"{t['non_ai_mean_diff']:+.2f} ({t['non_ai_margin']:.2f}) | "
                 f"{'yes' if t['qualifies'] else 'no: ' + ', '.join(k for k in ('dev_A_normal_requests', 'dev_B_no_harm') if not t[k])} |")
    L += ["", f"**{sel['verdict']}**", ""]
    if "selected" in sel:
        s = next(t for t in sel["table"] if t["config_id"] == sel["selected"])
        L += [f"Selected: `{sel['selected']}` (best qualifying AI_DEG B−A {sel['best_ai_deg_mean_diff']:+.2f}; tied within 2.0: "
              f"{len(sel['tied'])}; tie-break used: {sel['tie_break_used']}).", "",
              "| family | B − A | alerts/day | requests/day | approvals/day | prudence min/day |", "|---|---:|---:|---:|---:|---:|"]
        for f in FAMILIES:
            L.append(f"| {f} | {s['by_family_mean_diff'][f]:+.2f} | {s['alerts_per_day'][f]:.2f} | {s['requests_per_day'][f]:.2f} | "
                     f"{s['approvals_per_day'][f]:.2f} | {s['prudence_minutes_per_day'][f]:.1f} |")
        L += ["", f"Share of contacts routed by PPO: {100 * s['share_contacts_ppo']:.2f}%; technical fallbacks: {s['technical_fallbacks']}.", ""]
    if conf:
        L += ["## K = 32 confirmation and DEV-only sensitivities", "", "| variant | AI_DEG B−A | non-AI B−A | NORMAL req/day | qualifies |",
              "|---|---:|---:|---:|---|"]
        for k, v in conf["variants"].items():
            L.append(f"| {k} | {v['ai_deg_mean_diff']:+.2f} | {v['non_ai_mean_diff']:+.2f} | {v['normal_requests_per_day']:.2f} | {v['qualifies']} |")
        L += ["", f"K = 32 material instability: **{conf['k32_material_instability']}**", ""]
    (OUT / "reports").mkdir(parents=True, exist_ok=True)
    (OUT / "reports" / "phase_f_dev_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("DEV report written")


def stage_prereg(_w: int) -> None:
    guard_test_closed()
    verify_protocol()
    sel, conf = read(DEV / "selection.json"), read(DEV / "confirmation.json")
    if "selected_config" not in sel:
        raise SystemExit("PHASE F DEV — NO QUALIFYING CONFIGURATION: nothing is frozen")
    if conf["k32_material_instability"]:
        raise SystemExit("K=32 material instability: documented, STOP before freezing")
    if PREREG.exists() and (OUT / "preregistration_hash.json").exists():
        raise SystemExit("preregistration already frozen")
    c, ref, leak = sel["selected_config"], read(DEV / "dev_reference.json"), read(OUT / "leakage_audit.json")
    models = read(FINAL_MODELS)["models"]
    tmap = test_map()
    dump(OUT / "ppo_hashes.json", {"operational": OPERATIONAL, "operational_sha256": models[OPERATIONAL]["sha256"],
                                   "operational_path": models[OPERATIONAL]["path"],
                                   "robustness_models": {k: v["sha256"] for k, v in models.items()}})
    dump(OUT / "emergency_thresholds.json", {k: c[k] for k in ("t_ai", "t_ab", "t_q", "debounce", "cooldown_minutes", "n_min_ai",
                                                                 "n_min_arr", "q_min", "kpi_window_minutes", "cadence_minutes")})
    dump(OUT / "whatif_config.json", {k: c[k] for k in ("g_min", "d_minutes", "k_futures", "confidence", "horizon_minutes",
                                                          "world_model", "mean_reversion_minutes", "f_ref", "m_lo")}
         | {"seed_rule": "whatif_seed(day_seed, cycle, k) = 2**40 + crc32('day|cycle') * 64 + k"})
    dump(OUT / "manager_config.json", {"primary": {"profile": "primary", "approval_delay_minutes": 5.0,
                                                   "rule": "APPROVE iff valid emergency AND valid what-if AND gain > G_min AND confidence"},
                                       "slow": {"approval_delay_minutes": 30.0}, "conservative": {"rule": "gain > 2 x G_min"}})
    dump(OUT / "runtime_config.json", {"supervision_config": c, "config_id": SupervisionConfig(**c).config_id(),
                                       "config_sha256": SupervisionConfig(**c).sha256()})
    dump(OUT / "test_seed_map.json", {"seeds": [3500, 3769], "n_days": len(tmap), "map": tmap,
                                      "per_family": {f: sum(d["family"] == f for d in tmap) for f in FAMILIES}})
    rows_map = "\n".join(f"| {f} | {seed_ranges([d['seed'] for d in tmap if d['family'] == f])} | "
                         f"{sum(d['family'] == f for d in tmap)} |" for f in FAMILIES)
    text = PREREG_TEMPLATE.format(
        sha=models[OPERATIONAL]["sha256"], cid=SupervisionConfig(**c).config_id(), csha=SupervisionConfig(**c).sha256(),
        t_ai=fmt(c["t_ai"]), t_ab=fmt(c["t_ab"]), t_q=fmt(c["t_q"]), debounce=c["debounce"], cooldown=fmt(c["cooldown_minutes"]),
        g_min=fmt(c["g_min"]), d=fmt(c["d_minutes"]), k=c["k_futures"], conf=c["confidence"], f_ref=c["f_ref"],
        q_ai=ref["q_ai_fail"], q_ab=ref["q_abandon"], q_q=ref["q_queue"], leak=leak["label"], rows_map=rows_map,
        protocol=read(OUT / "dev_protocol_hash.json")["sha256"])
    PREREG.write_text(text, encoding="utf-8")
    dump(OUT / "preregistration_hash.json", {"sha256": hashlib.sha256(PREREG.read_bytes()).hexdigest(), "file": "docs/phase_f_preregistration.md",
                                             "frozen_at_utc": now_utc(), "test_days_simulated_before": 0,
                                             "frozen_configs": {p: sha_file(OUT / p) for p in ("runtime_config.json", "emergency_thresholds.json",
                                                                                               "whatif_config.json", "manager_config.json",
                                                                                               "ppo_hashes.json", "test_seed_map.json")}})
    print("preregistration frozen", read(OUT / "preregistration_hash.json")["sha256"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    globals()[f"stage_{a.stage}"](a.workers)


if __name__ == "__main__":
    main()
