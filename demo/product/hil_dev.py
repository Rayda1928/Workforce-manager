"""Isolated DEV day for the human-in-the-loop chain (restored from the HITL work of 2026-11-04, stash@{0}).

One explicitly synthetic severe AI-degradation day (demo seed 9001, cell 1): only its exogenous incident is made more
severe (DEV_EVENT, a config override of this day only; the scheduled demo days and the scenario registry are
unchanged). PPO V3, the detector, the Digital-Twin what-if, the masks and the approval protocol are the real ones. No
alert, recommendation or ManagerRequest is ever injected.

With the frozen Phase F supervisor (g_min = 10) this day raises 12 alerts and NO proposal: the best estimated gain of the
AI restriction is +8.51 (18:15). The proposal the stash obtained here (Q041 at 18:16, +13.85) came from the stale
observation of bug 3 (reproduced exactly by restoring only that defect). ``g_min`` lets a TEST or a clearly labelled
mechanism demonstration lower the gain threshold of THIS day's supervisor; it is never the production configuration.
"""

from __future__ import annotations

from dataclasses import replace

from api import session as S
from callverse_workforce.config import apply_overrides
from callverse_workforce.phase_e import evaluation as EV
from product.live import LiveDay

DEV_SEED = 9001
DEV_CELL = 1
DEV_FAMILY = "AI_DEGRADATION"
DEV_EVENT = {
    "start_min": 60.0,
    "start_max": 60.0,
    "duration_minutes": 600.0,
    "correct_multiplier": 0.05,
    "service_time_multiplier": 1.5,
}


class IsolatedDevDay(LiveDay):
    """Real LiveDay (PPO V3, supervisor, human-in-the-loop) with only its exogenous DEV incident made more severe."""

    def __init__(self, index: int = 4, *, g_min: float | None = None, whatif_cache: dict | None = None) -> None:
        original_config, original_inputs = EV._config, S.frozen_inputs

        def isolated_config(path, spec):
            return apply_overrides(original_config(path, spec), {"events.ai_degradation": DEV_EVENT})

        def inputs():
            model, rule, cfg = original_inputs()
            return model, rule, replace(cfg, g_min=g_min)

        EV._config = isolated_config
        if g_min is not None:
            S.frozen_inputs = inputs
        try:
            super().__init__(index, DEV_SEED, DEV_FAMILY, DEV_CELL)
        finally:
            EV._config, S.frozen_inputs = original_config, original_inputs
        self.g_min_override = g_min
        if whatif_cache is not None:  # deterministic what-ifs (same snapshot, plan, seeds): reused, never altered
            self.agent.whatif_cache = whatif_cache

    def run_to_proposal(self, step: float = 1.0) -> dict | None:
        while not self.finished and self.pending() is None:
            self.step(step)
        return self.pending()
