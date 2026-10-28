"""Launcher only (no protocol logic): calls the FROZEN pipeline.stage_branches with a subset of the FROZEN SETS.
Usage: python branches_driver.py <batch_name> <set1> [<set2> ...]"""
import datetime as dt
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))


def log(msg):
    print(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}", flush=True)


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("run_v2_headroom", ROOT / "scripts" / "run_v2_headroom.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    from callverse_workforce.v2_postfail import pipeline as PL
    from callverse_workforce.v2_postfail.twin import A_AGE_PRIMARY, A_AGE_SENSITIVITY

    batch, names = sys.argv[1], sys.argv[2:]
    sets = {n: R.SETS[n] for n in names}  # frozen definitions, unchanged
    log(f"batch {batch}: sets {names} (workers 14)")
    t0 = time.perf_counter()
    try:
        man = PL.stage_branches(R.ctx(), sets, {"primary": A_AGE_PRIMARY, "sensitivity": A_AGE_SENSITIVITY}, 14)
    except BaseException as e:  # guard failure / ReplayDivergence / bug: STOP, no retry
        log(f"STOPPED: {type(e).__name__}: {e}")
        raise
    log(f"DONE batch {batch} in {time.perf_counter() - t0:.0f}s; files {list(man['branch_files'])}")
    (ROOT / "artifacts/v2_headroom/dev/run_logs" / f"{batch}_done.json").write_text(
        json.dumps({"batch": batch, "sets": names, "wall_seconds": time.perf_counter() - t0, "manifest": man}, indent=1), encoding="utf-8")
