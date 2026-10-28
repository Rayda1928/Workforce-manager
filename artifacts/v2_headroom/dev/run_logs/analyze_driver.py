"""Launcher only: calls the FROZEN pipeline.stage_analyze on the batch-1 subset of the FROZEN SETS."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))
if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("run_v2_headroom", ROOT / "scripts" / "run_v2_headroom.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    from callverse_workforce.v2_postfail import pipeline as PL

    sets = {n: R.SETS[n] for n in ("primary_B1", "primary_B2", "k64_B1", "k64_B2")}
    out = PL.stage_analyze(R.ctx(), sets)
    print(out["gate"]["verdict"])
