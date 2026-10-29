"""Portabilité : le checkpoint gelé est retrouvé dans un autre clone du dépôt (chemin absolu enregistré sur une autre
machine), et seul le fichier au SHA-256 gelé est accepté. Tous les artefacts lus par la démo sont présents."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))

import run_demo as RD  # noqa: E402

NEEDED = ("final_test_v1_1/model_hashes.json", "final_test_v1_1/paired_statistics/primary.json",
          "final_test_v1_1/raw_results/per_day.json", "final_test_v1_1/scenario_results/by_family.json",
          "final_test_v1_1/scenario_results/overall_kpi.json", "final_test_v1_1/seed_stability/stability.json",
          "phase_f/dev/selection.json", "ppo_v1_1_e1/training/e1_s500/checkpoints/step_1700000.zip",
          "v1_1/baselines/frozen/frozen_v1_1_policies.json", "v2_headroom/dev/headroom_results.json")


def test_artifacts_needed_by_the_demo_exist():
    assert [p for p in NEEDED if not (RD.ROOT / "artifacts" / p).is_file()] == []


def test_model_path_is_rerooted_on_another_machine(monkeypatch):
    real = RD.load(RD.FINAL_MODELS)
    rec = dict(real["models"]["e1_s500"])
    rec["path"] = r"D:\Autre\PC\callverse-workforce-rl\artifacts\ppo_v1_1_e1\training\e1_s500\checkpoints\step_1700000.zip"
    monkeypatch.setattr(RD, "load", lambda p: {"models": {"e1_s500": rec}} if p == RD.FINAL_MODELS else real)
    p = Path(RD.model_path())
    assert p == RD.ROOT / "artifacts" / "ppo_v1_1_e1" / "training" / "e1_s500" / "checkpoints" / "step_1700000.zip"
    rec["sha256"] = "0" * 64
    with pytest.raises(SystemExit):
        RD.model_path()
