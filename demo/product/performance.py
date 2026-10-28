"""Numbers for the Performance page. Every value is READ from, or computed only from, the frozen, already-reported
evaluation artifacts named in SOURCES. Nothing is simulated here and nothing is estimated when an artifact lacks it.

What the final test validated is the PPO ROUTING CORE: the pre-registered estimand is the day-level mean of the 5
trained PPO models (e1_s500..e1_s504), without the supervision layer. The supervision layer was evaluated separately
in Phase F. The page says so.

Business-KPI intervals are descriptive. They are computed for this page from the frozen per-day outputs with the
frozen percentile day-bootstrap (phase_e.evaluation.paired_bootstrap, B = 10,000) and are not part of the
pre-registration. The reward interval is the pre-registered one, read from primary.json; a test recomputes it from
per_day.json with the same function and key and checks that it is identical.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "primary": "artifacts/final_test_v1_1/paired_statistics/primary.json",  # pre-registered PPO-Rule test, verdicts
    "per_day": "artifacts/final_test_v1_1/raw_results/per_day.json",  # 240 days x every policy (frozen outputs)
    "overall_kpi": "artifacts/final_test_v1_1/scenario_results/overall_kpi.json",  # reported overall KPI means
    "by_family": "artifacts/final_test_v1_1/scenario_results/by_family.json",  # reported per-day-type differences
    "stability": "artifacts/final_test_v1_1/seed_stability/stability.json",  # 5 trainings
    "final_report": "reports/final_test_v1_1_report.md",
    "phase_f": "reports/phase_f_dev_closure_report.md",  # supervision layer verdicts
    "v2": "artifacts/v2_headroom/dev/headroom_results.json",  # V2 headroom (primary analysis, frozen)
}
PPO_LABELS = ("e1_s500", "e1_s501", "e1_s502", "e1_s503", "e1_s504")
BASELINES = ("RulePolicy", "AIFirstPolicy")
KPIS = (  # key, label, per-day extractor, unit, better direction (+1 higher is better, -1 lower, 0 neutral)
    ("automation_rate", "Automation rate (contacts sent to the AI assistant)", lambda r: r["action_share"]["AI"], "pct", 0),
    ("human_minutes", "Human advisor minutes used per day", lambda r: r["human_busy_minutes"], "min", 0),
    ("abandonment_rate", "Abandonment rate", lambda r: r["abandonment_rate"], "pct", -1),
    ("ai_failures", "AI failures detected per day", lambda r: r["visible_ai_failures"], "n", -1),
    ("resolution_rate", "Resolution rate", lambda r: r["resolution_rate_instance"], "pct", +1),
)
OVERALL_KEY = {"automation_rate": ("action_share", "AI"), "human_minutes": ("human_busy_minutes",),
               "abandonment_rate": ("abandonment_rate",), "ai_failures": ("visible_ai_failures",),
               "resolution_rate": ("resolution_rate_instance",)}
FAMILY_LABEL = {"NORMAL": "Normal / off-season", "SUMMER": "Summer / high season", "RAMADAN": "Ramadan",
                "OMRA_HOLIDAYS": "Omra / holidays", "AI_DEGRADATION": "AI degradation", "HUMAN_SHORTAGE": "Staff shortage",
                "DEMAND_SHOCK": "Demand shock", "WORST_DAY": "Worst day (overload)"}
KPI_KEY_BASE = 200  # bootstrap streams for the descriptive KPI intervals (distinct from the frozen keys 0-12)


def read(name: str):
    p = ROOT / SOURCES[name]
    return json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" else p.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def per_day_values() -> dict[str, dict[str, dict[int, float]]]:
    """{kpi: {policy: {seed: value}}}, PPO = day-level mean of the 5 models (the pre-registered estimand)."""
    raw = read("per_day")
    out: dict[str, dict[str, dict[int, float]]] = {}
    for key, _, f, _, _ in KPIS + (("total_reward", "", lambda r: r["total_reward"], "", 0),):
        models = [{r["seed"]: float(f(r)) for r in raw[m]} for m in PPO_LABELS]
        days = sorted(models[0])
        out[key] = {"PPO": {d: float(np.mean([m[d] for m in models])) for d in days}}
        for b in BASELINES:
            out[key][b] = {r["seed"]: float(f(r)) for r in raw[b]}
    return out


@lru_cache(maxsize=1)
def performance() -> dict[str, Any]:
    from callverse_workforce.phase_e import evaluation as EV  # frozen bootstrap implementation

    prim, stab, fam, v2 = read("primary"), read("stability"), read("by_family"), read("v2")
    vals = per_day_values()
    kpis = []
    for i, (key, label, _, unit, better) in enumerate(KPIS):
        v = vals[key]
        row = {"key": key, "label": label, "unit": unit, "better": better,
               "mean": {p: float(np.mean(list(v[p].values()))) for p in ("PPO",) + BASELINES}, "diff": {},
               "source": f"{SOURCES['per_day']} (means also in {SOURCES['overall_kpi']})"}
        for j, b in enumerate(BASELINES):
            row["diff"][b] = EV.paired_bootstrap(EV.paired_diff(v["PPO"], v[b]), key=KPI_KEY_BASE + 10 * i + j)
        kpis.append(row)
    pr = prim["ppo_minus_rule"]
    phase_f = re.findall(r"^- `(PHASE F [^`]+)`", read("phase_f"), flags=re.M)
    return {
        "n_days": prim["n_days"],
        "reward": {"ppo_mean": prim["ppo_mean_reward"], "rule_mean": prim["rule_mean_reward"],
                   "ppo_minus_rule": {k: pr[k] for k in ("mean", "lo", "hi")}, "margin": prim["margin"],
                   "verdict": prim["verdict"], "ppo_minus_aifirst": {k: prim["ppo_minus_aifirst"][k] for k in ("mean", "lo", "hi")},
                   "source": SOURCES["primary"]},
        "stability": {"label": prim["stability_label"], "noninferior": stab["noninferior_seed_count"], "n": stab["n_seeds"],
                      "seed_sd": stab["seed_sd"], "operational_model": {k: stab["per_seed"][0][k] for k in ("mean", "lo", "hi")},
                      "source": SOURCES["stability"]},
        "aifirst_agreement": prim["aifirst_agreement_mean"], "close_to_aifirst": prim["close_to_aifirst"]["label"],
        "kpis": kpis,
        "families": [{"family": f, "label": FAMILY_LABEL[f], **{k: fam[f]["ppo_minus_rule"][k] for k in ("mean", "lo", "hi")},
                      "n_days": fam[f]["ppo_minus_rule"]["n_days"]}
                     for f in ("WORST_DAY", "SUMMER", "HUMAN_SHORTAGE", "OMRA_HOLIDAYS", "DEMAND_SHOCK", "NORMAL",
                               "AI_DEGRADATION", "RAMADAN")],
        "families_source": SOURCES["by_family"],
        "phase_f": {"labels": phase_f, "source": SOURCES["phase_f"]},
        "v2": {"gate": v2["gate"]["verdict"], "source": SOURCES["v2"],
               "h1_share": {c: v2["sets"][f"primary_{c}"]["h1_share"] for c in ("B1", "B2")},
               "labels": {c: v2["sets"][f"primary_{c}"]["classification"]["label"] for c in ("B1", "B2")},
               "stability": {c: v2["mc_stability"][c]["status"] for c in ("B1", "B2")}},
    }


def summary_lines(p: dict[str, Any]) -> list[str]:
    """The honest summary box; every number is taken from performance()."""
    r, s = p["reward"], p["stability"]
    k = {x["key"]: x for x in p["kpis"]}
    hm, res = k["human_minutes"], k["resolution_rate"]
    best = [f["label"] for f in p["families"] if f["lo"] > 0]
    worse = [f["label"] for f in p["families"] if f["hi"] < 0]
    return [
        f"**As good as the expert rule overall**: non-inferior on {p['n_days']} unseen days "
        f"({r['ppo_minus_rule']['mean']:+.2f} points per day, 95% CI [{r['ppo_minus_rule']['lo']:+.2f} ; "
        f"{r['ppo_minus_rule']['hi']:+.2f}], margin {r['margin']:.1f}), stable over {s['n']} independent trainings "
        f"({s['noninferior']}/{s['n']} non-inferior).",
        "**Learned automatically** from a reward signal in the Digital Twin, without hand-written routing rules.",
        f"**Uses fewer advisor hours**: {-hm['diff']['RulePolicy']['mean']:.0f} fewer human minutes per day than the rule, "
        f"with a slightly lower resolution rate ({res['mean']['PPO']:.1%} vs {res['mean']['RulePolicy']:.1%}).",
        f"**By type of day (descriptive)**: better than the rule on {', '.join(best)}; weaker on {', '.join(worse)}.",
        f"**It routes much like 'AI-first'** ({p['aifirst_agreement']:.0%} identical decisions): the simulated centre "
        "leaves little room above simple strategies (consistent with the V2 headroom analysis of post-failure "
        "decisions).",
        "**The supervision layer** (alerts, what-if, manager approval) works as designed; its effect on results "
        "was not supported in the Phase F development tests.",
    ]
