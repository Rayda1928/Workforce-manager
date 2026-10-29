"""PPO V3 Risk-Aware: the single routing policy of the dashboard (frozen checkpoint, read-only).

The checkpoint lives in demo/models/ppo_v3_risk_aware/ (copied from the V3 worktree, SHA-256 checked at every load), so
the dashboard runs from its own directory. Nothing falls back silently: a missing file, a wrong SHA-256, a load error or
an incompatible observation / action space raises ModelUnavailable, and the service refuses to start a day.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

DEMO = Path(__file__).resolve().parents[1]
MODEL_DIR = DEMO / "models" / "ppo_v3_risk_aware"
CARD = MODEL_DIR / "model_card.json"
NAME = "PPO V3 Risk-Aware"
POLICY_ID = "ppo_v3_risk_aware"
ACTIONS = ("AI", "HUMAN", "WAIT", "CALLBACK")  # V1_1_REGISTRY ppo_index order


class ModelUnavailable(RuntimeError):
    pass


def card() -> dict[str, Any]:
    return json.loads(CARD.read_text(encoding="utf-8"))


def checkpoint() -> str:
    """Path of the V3 checkpoint, after checking it exists and matches the frozen SHA-256."""
    try:
        c = card()
    except (OSError, ValueError) as exc:
        raise ModelUnavailable(f"fiche du modèle illisible ({CARD}) : {exc}") from exc
    p = MODEL_DIR / c["checkpoint"]
    if not p.is_file():
        raise ModelUnavailable(f"checkpoint PPO V3 introuvable : {p}")
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    if sha != c["sha256"].lower():
        raise ModelUnavailable(f"checkpoint PPO V3 altéré : SHA-256 {sha} au lieu de {c['sha256'].lower()}")
    return str(p)


@lru_cache(maxsize=1)
def model():
    """The loaded MaskablePPO model (shared with the agent's PPOPolicy cache: same object, same weights)."""
    path = checkpoint()
    try:
        from callverse_workforce.agent import routing_policy as RP
        from callverse_workforce.encoding import ObservationEncoder

        pol = RP.PPOPolicy(path, name=POLICY_ID)
        pol.load()
        m = pol.model
    except Exception as exc:  # noqa: BLE001 - any load failure blocks the demo
        raise ModelUnavailable(f"chargement de PPO V3 impossible : {type(exc).__name__}: {exc}") from exc
    dim = card()["observation"]["dim"]
    if tuple(m.observation_space.shape) != (dim,) or ObservationEncoder.dim != dim:
        raise ModelUnavailable(f"observation incompatible : modèle {m.observation_space.shape}, encodeur {ObservationEncoder.dim}")
    if int(m.action_space.n) != len(ACTIONS):
        raise ModelUnavailable(f"espace d'actions incompatible : {m.action_space}")
    return m


def status() -> dict[str, Any]:
    try:
        m = model()
        c = card()
        return {"ok": True, "name": NAME, "checkpoint": Path(checkpoint()).relative_to(DEMO.parent).as_posix(), "sha256": c["sha256"],
                "transitions": c["transitions"], "observation_dim": int(m.observation_space.shape[0]),
                "ai_score_index": c["observation"]["ai_resolution_score_index"], "error": None}
    except ModelUnavailable as exc:
        return {"ok": False, "name": NAME, "error": str(exc)}


def proposal(vector: np.ndarray, mask) -> dict[str, Any]:
    """PPO V3's own choice for one decision point: deterministic masked argmax (= MaskablePPO.predict) and the masked
    action probabilities of the same forward pass. Pure: no RNG, no state, nothing executed."""
    import torch

    m = model()
    valid = np.asarray(mask, dtype=bool)
    tensor, _ = m.policy.obs_to_tensor(vector[None, :])
    with torch.no_grad():
        dist = m.policy.get_distribution(tensor, action_masks=valid[None, :])
    probs = dist.distribution.probs.detach().cpu().numpy()[0]
    action, _ = m.predict(vector, action_masks=valid, deterministic=True)
    return {"action": ACTIONS[int(action)], "probs": {a: float(p) for a, p in zip(ACTIONS, probs)}}


def experimental() -> dict[str, Any]:
    """PPO V3 results of the frozen DEV evaluation (40 days, supervisor disabled), read from the copied evidence file.
    Only the V3 column is returned (no comparison with other policies)."""
    p = MODEL_DIR / "evidence" / "dev_evaluation_summary.json"
    raw = p.read_bytes()
    want = card()["evidence_sha256"]["dev_evaluation_summary.json"]
    if hashlib.sha256(raw).hexdigest() != want:
        raise ModelUnavailable("résultats expérimentaux V3 altérés (SHA-256)")
    d = json.loads(raw)
    s = d["summary"]["PPO V3"]
    keys = ("n_days", "correct_resolution_rate", "false_ai_count_per_day", "abandonment_rate", "human_minutes_per_day",
            "wait_mean", "wait_p95", "unfinished_per_day", "free_human", "free_ai_human")
    return {k: s[k] for k in keys} | {"action_share": s["action_share"], "callbacks": s.get("callbacks"),
                                       "criteria": d["criteria"], "limitations": d["limitations"],
                                       "source": "demo/models/ppo_v3_risk_aware/evidence/dev_evaluation_summary.json"}
