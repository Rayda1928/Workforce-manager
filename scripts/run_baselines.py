"""Phase B2: tune on validation seeds, freeze, then evaluate the five baselines on paired days.

Usage:
    python scripts/run_baselines.py [--workers N]

Writes artifacts/baselines/:
    seed_registry.json
    validation.{json,md}           threshold / rule / best-fixed candidate tables (seeds 1011-1020)
    frozen_policies.json           parameters frozen before evaluation
    eval_normal.{json,md}          seeds 1101-1120
    eval_load_check.{json,md}      seeds 1201-1220 (DEVELOPMENT_LOAD_CHECK_ONLY)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.baselines.experiments import evaluate_frozen, validate_and_freeze  # noqa: E402
from callverse_workforce.baselines.report import render_evaluation, render_validation  # noqa: E402
from callverse_workforce.config import load_config  # noqa: E402
from callverse_workforce.seeds import (  # noqa: E402
    B2_LOAD_CHECK_EVAL_SEEDS,
    B2_NORMAL_EVAL_SEEDS,
    B2_VALIDATION_SEEDS,
    registry_dict,
)
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402


def _dump(path: Path, data) -> None:
    path.write_text(json.dumps(to_jsonable(data), indent=2, sort_keys=True), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "baselines"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    normal = load_config(ROOT / "configs" / "normal_day.yaml")
    load_check = load_config(ROOT / "configs" / "load_check.yaml")
    _dump(out / "seed_registry.json", registry_dict())

    print(f"validation on NORMAL seeds {B2_VALIDATION_SEEDS[0]}-{B2_VALIDATION_SEEDS[-1]} ...")
    val = validate_and_freeze(normal, B2_VALIDATION_SEEDS, workers=args.workers)
    _dump(out / "validation.json", val)
    (out / "validation.md").write_text(render_validation(val), encoding="utf-8")
    frozen = val["frozen"]
    _dump(out / "frozen_policies.json", {"validation_seeds": val["validation_seeds"], "frozen": frozen})
    print(f"frozen: {frozen}")

    # Evaluation reads ONLY the frozen file, never re-tunes.
    frozen = json.loads((out / "frozen_policies.json").read_text(encoding="utf-8"))["frozen"]
    for label, cfg, seeds, stem in (("NORMAL", normal, B2_NORMAL_EVAL_SEEDS, "eval_normal"),
                                    ("LOAD_CHECK", load_check, B2_LOAD_CHECK_EVAL_SEEDS, "eval_load_check")):
        print(f"evaluating {label} on seeds {seeds[0]}-{seeds[-1]} ...")
        ev = evaluate_frozen(cfg, frozen, seeds, label, workers=args.workers)
        _dump(out / f"{stem}.json", ev)
        (out / f"{stem}.md").write_text(render_evaluation(ev), encoding="utf-8")
        print(f"  best by mean reward: {ev['paired']['best_by_mean_reward']}")


if __name__ == "__main__":
    main()
