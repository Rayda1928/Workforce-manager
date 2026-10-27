"""EmergencyDetector: deterministic, observable-only triggers with debounce (thresholds chosen on DEV, frozen)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from callverse_workforce.agent.config import SupervisionConfig

TRIGGER_ORDER = ("AI_FAILURE_RATE", "ABANDONMENT", "QUEUE_GROWTH")


@dataclass(frozen=True)
class Emergency:
    emergency_id: str
    t: float
    trigger: str
    observed: float
    threshold: float
    all_triggers: tuple[tuple[str, float, float], ...]
    debounce_count: int


def evaluate_triggers(kpis: dict[str, Any], cfg: SupervisionConfig) -> list[tuple[str, float, float]]:
    """Pure function of observable KPIs. Never reads a scenario label, a hidden window or the reward."""
    hits = []
    if cfg.t_ai is not None and kpis["n_ai_30"] >= cfg.n_min_ai and kpis["ai_failure_rate_30"] > cfg.t_ai:
        hits.append(("AI_FAILURE_RATE", kpis["ai_failure_rate_30"], cfg.t_ai))
    if cfg.t_ab is not None and kpis["n_arrivals_30"] >= cfg.n_min_arr and kpis["abandonment_rate_30"] > cfg.t_ab:
        hits.append(("ABANDONMENT", kpis["abandonment_rate_30"], cfg.t_ab))
    if cfg.t_q is not None and kpis["human_queue_size"] >= cfg.q_min and kpis["human_queue_growth"] > cfg.t_q:
        hits.append(("QUEUE_GROWTH", kpis["human_queue_growth"], cfg.t_q))
    return hits


class EmergencyDetector:
    def __init__(self, cfg: SupervisionConfig) -> None:
        self.cfg = cfg
        self.streak = 0
        self.n = 0

    def detect(self, kpis: dict[str, Any], now: float, eligible: bool) -> tuple[Emergency | None, list]:
        hits = evaluate_triggers(kpis, self.cfg)
        if not eligible:
            self.streak = 0
            return None, hits
        self.streak = self.streak + 1 if hits else 0
        if hits and self.streak >= self.cfg.debounce:
            self.n += 1
            self.streak = 0
            trig = hits[0]
            return Emergency(f"E{self.n:03d}", now, trig[0], trig[1], trig[2], tuple(hits), self.cfg.debounce), hits
        return None, hits
