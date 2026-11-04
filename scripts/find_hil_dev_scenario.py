"""Read-only search for a natural Human-in-the-Loop proposal on demo-only seeds.

This script does not inject alerts or requests and does not change any threshold.
It runs PPO V3, the real detector, the real Digital-Twin what-if and the real
SupervisorController, then reports every recommendation criterion.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))


def run_one(job: tuple[int, str, int, bool]) -> dict:
    from callverse_workforce.config import apply_overrides
    from callverse_workforce.phase_e import evaluation as EV
    from product.live import LiveDay

    seed, family, cell, isolated_severe = job
    if isolated_severe:
        original_config = EV._config

        def isolated_config(path, spec):
            cfg = original_config(path, spec)
            return apply_overrides(cfg, {"events.ai_degradation": {
                "start_min": 60.0,
                "start_max": 60.0,
                "duration_minutes": 600.0,
                "correct_multiplier": 0.05,
                "service_time_multiplier": 1.5,
            }})

        EV._config = isolated_config
    try:
        day = LiveDay(0, seed, family, cell)
    finally:
        if isolated_severe:
            EV._config = original_config
    while not day.finished and day.pending() is None:
        day.step(60)
    recommendations = day.agent.memory.records("RecommendationRecord")
    whatifs = {r["whatif_id"]: r for r in day.agent.memory.records("WhatIfRecord")}
    return {
        "seed": seed,
        "family": family,
        "cell": cell,
        "finished": day.finished,
        "pending": day.pending() is not None,
        "emergencies": len(day.agent.memory.records("EmergencyRecord")),
        "recommendations": [
            {
                "t": r["t"],
                "kind": r["recommendation"],
                "gain": r["estimated_gain"],
                "share_positive": whatifs[r["whatif_id"]]["share_positive"],
                "criteria": r["criteria"],
            }
            for r in recommendations
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-start", type=int, default=9000)
    parser.add_argument("--seed-end", type=int, default=9009)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--scheduled", action="store_true", help="scan the exact dashboard schedule 9010-9099")
    parser.add_argument("--isolated-severe", action="store_true",
                        help="synthetic DEV-only severe AI degradation; production schedule remains unchanged")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    if not (9000 <= args.seed_start <= args.seed_end <= 9099):
        raise SystemExit("Only isolated demo seeds 9000-9099 are allowed")
    if args.scheduled:
        from product.live import SCHEDULE

        jobs = [(*job, args.isolated_severe) for job in SCHEDULE]
    else:
        jobs = [(seed, "AI_DEGRADATION", cell, args.isolated_severe)
                for seed in range(args.seed_start, args.seed_end + 1) for cell in range(4)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(run_one, jobs, chunksize=1))
    candidates = [r for r in rows if r["pending"]]
    analyzed = [x | {"seed": r["seed"], "family": r["family"], "cell": r["cell"]}
                for r in rows for x in r["recommendations"]]
    best = max(analyzed, key=lambda x: x["gain"], default=None)
    payload = {"scope": ("synthetic isolated DEV; no TEST; no injection; production thresholds unchanged"
                         if args.isolated_severe else "demo-only; no TEST; no injection"), "jobs": len(rows),
               "total_emergencies": sum(r["emergencies"] for r in rows),
               "total_recommendations": len(analyzed), "candidates": candidates, "best": best}
    if not args.summary_only:
        payload["rows"] = rows
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
