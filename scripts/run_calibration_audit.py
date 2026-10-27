"""Generate the multi-seed calibration audit and the paired B1 vs B1.5 comparison.

Usage:
    python scripts/run_calibration_audit.py [--config configs/normal_day.yaml]

Writes to artifacts/calibration/:
    current_assumption_audit.{json,md}   current (B1.5) model, 10 NORMAL seeds
    b1_vs_b1_5.{json,md}                 paired comparison on the SAME 10 seeds
Changes no parameter.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from callverse_workforce.calibration import (  # noqa: E402
    CALIBRATION_SEEDS,
    build_assumption_audit,
    build_paired_comparison,
    render_markdown,
    render_paired_markdown,
)
from callverse_workforce.config import DEFAULT_CONFIG_PATH, load_config  # noqa: E402
from callverse_workforce.utils.serialization import to_jsonable  # noqa: E402


def _write(out: Path, stem: str, data: dict, markdown: str) -> None:
    (out / f"{stem}.json").write_text(json.dumps(to_jsonable(data), indent=2, sort_keys=True), encoding="utf-8")
    (out / f"{stem}.md").write_text(markdown, encoding="utf-8")
    print(f"written: {out / stem}.json / .md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--load-check", default=str(ROOT / "configs" / "load_check.yaml"))
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "calibration"))
    args = parser.parse_args()

    config, load_check = load_config(args.config), load_config(args.load_check)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = CALIBRATION_SEEDS
    print(f"seeds: {list(seeds)}")

    audit = build_assumption_audit(config, seeds, load_check_config=load_check)
    _write(out, "current_assumption_audit", audit, render_markdown(audit))
    paired = build_paired_comparison(config, seeds, load_check_config=load_check)
    _write(out, "b1_vs_b1_5", paired, render_paired_markdown(paired))


if __name__ == "__main__":
    main()
