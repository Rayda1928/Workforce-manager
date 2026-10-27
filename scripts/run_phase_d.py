"""Phase D — controlled Twin V1.1 reformulation (diagnostic; no learning).

Stages (run in order; artifacts under artifacts/v1_1/):
    rationale   freeze docs/twin_v1_1_rationale.md (hash + timestamp) BEFORE any result
    audit       D1: 32-cell operational audit (seeds 1401-1410)
    baselines   PRIMARY mixture tuning (1411-1420) + DIAGNOSTIC cell-specific tuning + evaluation (1421-1430)
    screening   D2: headroom screening map (3 days, 10 states/day, K=4) + pre-registered D3 selection
    confirm     D3: confirmatory headroom (10 days, 30 states/day, K=8) + AIFirst robustness + learnability
    report
Usage: python scripts/run_phase_d.py --stage <stage> --workers 14
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.config import load_config  # noqa: E402
from callverse_workforce.headroom import experiment as H  # noqa: E402
from callverse_workforce.headroom.sampling import QUOTA  # noqa: E402
from callverse_workforce.phase_d import experiment as D  # noqa: E402
from callverse_workforce.phase_d.grid import (  # noqa: E402
    GRID,
    MIXTURE_CELLS,
    RATIONALE_PATH,
    cell_config,
    grid_manifest,
    rationale_hash,
)
from callverse_workforce.phase_d.scenarios import SCENARIOS, scenario_config  # noqa: E402
from callverse_workforce.seeds import PHASE_D_HEADROOM_SEEDS, registry_dict  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402

OUT = ROOT / "artifacts" / "v1_1"
SCENARIO_KIND = {"SCENARIO_5": "ai_degradation", "SCENARIO_7": "demand_shock", "SCENARIO_8": "ai_degradation"}


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(data), indent=1, sort_keys=True), encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_rationale() -> None:
    meta = read(OUT / "rationale" / "rationale.json")
    if meta["sha256"] != rationale_hash():
        raise SystemExit("docs/twin_v1_1_rationale.md changed after it was frozen — refusing to continue")
    grid_path = OUT / "sweep" / "grid.json"
    if grid_path.exists() and read(grid_path) != grid_manifest():
        raise SystemExit("pre-registered grid changed — refusing to continue")


def configs(base):
    cells = {c.cell_id: cell_config(base, c) for c in GRID}
    scen = {s: scenario_config(base, s) for s in SCENARIOS}
    return cells, scen


def frozen_v1():
    return H.load_frozen()


def frozen_v11():
    return read(OUT / "baselines" / "frozen" / "frozen_v1_1_policies.json")["frozen"]


def policy_set(frozen) -> dict[str, tuple[str, dict]]:
    return {"RandomPolicy": ("RandomPolicy", {}), "AIFirstPolicy": ("AIFirstPolicy", {}),
            "ThresholdPolicy": ("ThresholdPolicy", frozen["ThresholdPolicy"]),
            "RulePolicy": ("RulePolicy", frozen["RulePolicy"]),
            "BestFixedPolicy": ("BestFixedPolicy", {"action": frozen["BestFixedPolicy"]["action"]})}


def stage_rationale() -> None:
    dest = OUT / "rationale"
    if (dest / "rationale.json").exists():
        verify_rationale()
        print("rationale already frozen; hash verified")
        return
    results = [p for p in OUT.glob("*") if p.name not in ("rationale",)]
    if results:
        raise SystemExit(f"results exist before the rationale was frozen: {results}")
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RATIONALE_PATH, dest / "twin_v1_1_rationale.md")
    dump(dest / "rationale.json", {"sha256": rationale_hash(), "frozen_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                                   "source": "docs/twin_v1_1_rationale.md", "frozen_before_results": True})
    print(f"rationale frozen: {rationale_hash()}")


def stage_audit(base, workers) -> None:
    verify_rationale()
    dump(OUT / "seed_registry.json", registry_dict())
    dump(OUT / "sweep" / "grid.json", grid_manifest())
    cells, scen = configs(base)
    for cid, cfg in cells.items():
        dump(OUT / "sweep" / "cells" / f"{cid}.json", cfg.model_dump(mode="json"))
    for s, cfg in scen.items():
        dump(OUT / "scenarios" / s.lower() / "config.json", cfg.model_dump(mode="json"))
    v1 = frozen_v1()
    pol = {"AIFirstPolicy": ("AIFirstPolicy", {}), "V1_RulePolicy": ("RulePolicy", v1["RulePolicy"])}
    t0 = time.perf_counter()
    res = D.audit(cells, pol, workers)
    dump(OUT / "audit" / "audit.json", res | {"wall_seconds": time.perf_counter() - t0})
    scen_audit = D.audit(scen, pol, workers)
    dump(OUT / "audit" / "scenario_audit.json", scen_audit)
    flagged = {c: {p: v["flags"] for p, v in e.items() if v["flags"]} for c, e in res["cells"].items()}
    print("flags:", {c: f for c, f in flagged.items() if f} or "none")


def stage_baselines(base, workers) -> None:
    verify_rationale()
    cells, scen = configs(base)
    mixture = {c.cell_id: cells[c.cell_id] for c in MIXTURE_CELLS}
    primary = D.tune(mixture, workers, label="PRIMARY_MIXTURE")
    dump(OUT / "baselines" / "validation" / "primary_mixture.json", primary)
    frozen = {name: primary["policies"][name]["selected"] for name in ("ThresholdPolicy", "RulePolicy", "BestFixedPolicy")}
    dump(OUT / "baselines" / "frozen" / "frozen_v1_1_policies.json",
         {"protocol": "PRIMARY_MIXTURE", "mixture_cells": [c.cell_id for c in MIXTURE_CELLS],
          "validation_seeds": primary["seeds"], "frozen": frozen})
    print("frozen V1.1 baselines:", frozen)
    diag = {cid: D.tune({cid: cfg}, workers, label="DIAGNOSTIC_CELL_SPECIFIC") for cid, cfg in cells.items()}
    dump(OUT / "baselines" / "validation" / "diagnostic_cell_specific.json",
         {cid: {n: v["policies"][n]["selected"] | {"mean_reward": max(c["mean_reward"] for c in v["policies"][n]["candidates"])}
                for n in v["policies"]} for cid, v in diag.items()})
    v1 = frozen_v1()
    pols = policy_set(frozen) | {"V1_AIFirstPolicy": ("AIFirstPolicy", {}), "V1_RulePolicy": ("RulePolicy", v1["RulePolicy"])}
    dump(OUT / "baselines" / "evaluation_v1_1_cells.json", D.evaluate(cells, pols, workers))
    dump(OUT / "scenarios" / "baselines_evaluation.json", D.evaluate(scen, policy_set(v1), workers))
    jobs = [(cfg, name, params, s, SCENARIO_KIND[sn]) for sn, cfg in scen.items()
            for name, params in (("AIFirstPolicy", {}), ("RulePolicy", v1["RulePolicy"]))
            for s in PHASE_D_HEADROOM_SEEDS]
    rows = D.pmap(D.period_job, jobs, workers)
    per = {}
    for (cfg, name, _, s, _k), r in zip(jobs, rows):
        per.setdefault(cfg.scenario.name, {}).setdefault(name, []).append(r)
    dump(OUT / "scenarios" / "period_behaviour.json", per)


def stage_screening(base, workers) -> None:
    verify_rationale()
    cells, _ = configs(base)
    f = frozen_v11()
    rule = {cid: f["RulePolicy"] for cid in cells}
    theta = {cid: f["ThresholdPolicy"]["theta"] for cid in cells}
    samples = D.build_states(cells, D.SCREEN_DAYS, rule, H.SUBSET_QUOTA, theta, workers)
    dump(OUT / "headroom" / "screening" / "sampled_states.json", samples)
    t0 = time.perf_counter()
    res = D.run_headroom(cells, samples, rule, {cid: ("RulePolicy", f["RulePolicy"]) for cid in cells}, D.SCREEN_K, workers)
    wall = time.perf_counter() - t0
    summaries = {cid: r["summary"] for cid, r in res.items()}
    dump(OUT / "headroom" / "screening" / "summaries.json", summaries | {"_wall_seconds": wall})
    dump(OUT / "headroom" / "screening" / "branches.json", {cid: r["results"] for cid, r in res.items()})
    selection = D.select_confirmatory(summaries)
    dump(OUT / "headroom" / "confirmatory" / "selection.json", selection)
    print({cid: s["classification"]["label"] for cid, s in summaries.items()})
    print("D3 selection:", selection["cells"])


def stage_confirm(base, workers, which: str) -> None:
    verify_rationale()
    cells, scen = configs(base)
    f, v1 = frozen_v11(), frozen_v1()
    sel = read(OUT / "headroom" / "confirmatory" / "selection.json")
    targets = {}
    if which in ("cells", "all"):
        targets |= {cid: (cells[cid], f) for cid, _ in sel["cells"]}
    if which in ("scenarios", "all"):
        targets |= {s: (cfg, v1) for s, cfg in scen.items()}
    for name, (cfg, fr) in targets.items():
        out = OUT / "headroom" / "confirmatory" / name if name in cells else OUT / "scenarios" / name.lower() / "headroom"
        if (out / "summary_rule.json").exists():
            print(f"{name}: already done")
            continue
        rule = fr["RulePolicy"]
        samples = D.build_states({name: cfg}, PHASE_D_HEADROOM_SEEDS, {name: rule}, QUOTA,
                                 {name: fr["ThresholdPolicy"]["theta"]}, workers)
        dump(out / "sampled_states.json", samples[name])
        t0 = time.perf_counter()
        res = D.run_headroom({name: cfg}, samples, {name: rule}, {name: ("RulePolicy", rule)}, D.CONFIRM_K, workers)[name]
        wall = time.perf_counter() - t0
        learn = D.learnability(samples[name]["states"], res["analyses"], name)
        dump(out / "analysis_rule.json", res["analyses"])
        dump(out / "branches_rule.json", res["results"])
        dump(out / "summary_rule.json", res["summary"] | {"wall_seconds": wall, "learnability": learn})
        subset = {name: {"states": H.subset_states(samples[name]["states"], H.SUBSET_QUOTA), "meta": samples[name]["meta"]}}
        res2 = D.run_headroom({name: cfg}, subset, {name: rule}, {name: ("AIFirstPolicy", {})}, D.CONFIRM_K, workers)[name]
        dump(out / "summary_aifirst_continuation.json", res2["summary"])
        dump(out / "analysis_aifirst_continuation.json", res2["analyses"])
        if name in scen:
            dump(out / "periods.json", D.periods_of_states(samples[name]["states"], res["analyses"], cfg, SCENARIO_KIND[name]))
        c = res["summary"]["classification"]
        print(f"{name}: {c['label']} R={c['R']:.3f} [{c['ci_lo']:.3f},{c['ci_hi']:.3f}] learn={learn.get('learnable_gain_vs_rule')} "
              f"AIF-cont={res2['summary']['classification']} ({wall:.0f}s)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", required=True, choices=["rationale", "audit", "baselines", "screening", "confirm", "report"])
    ap.add_argument("--which", default="all", choices=["cells", "scenarios", "all"])
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    base = load_config(ROOT / "configs" / "normal_day.yaml")
    if args.stage == "rationale":
        stage_rationale()
    elif args.stage == "audit":
        stage_audit(base, args.workers)
    elif args.stage == "baselines":
        stage_baselines(base, args.workers)
    elif args.stage == "screening":
        stage_screening(base, args.workers)
    elif args.stage == "confirm":
        stage_confirm(base, args.workers, args.which)
    else:
        from callverse_workforce.phase_d.report import render_report

        verify_rationale()
        (OUT / "reports").mkdir(parents=True, exist_ok=True)
        (OUT / "reports" / "phase_d_report.md").write_text(render_report(OUT), encoding="utf-8")
        print(f"report: {OUT / 'reports' / 'phase_d_report.md'}")


if __name__ == "__main__":
    main()
