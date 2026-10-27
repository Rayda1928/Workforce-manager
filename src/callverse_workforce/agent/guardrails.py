"""GuardrailManager: action validity, mask consistency, safe default."""

from __future__ import annotations

from callverse_workforce.agent.actions import ActionRegistry
from callverse_workforce.agent.ppo_engine import TechnicalFailure
from callverse_workforce.agent.types import Percept
from callverse_workforce.domain.action_mask import ActionMask
from callverse_workforce.domain.enums import RoutingAction

SAFE_DEFAULT = RoutingAction.HUMAN.value  # HUMAN is never masked in V1.1


class GuardrailManager:
    def __init__(self, registry: ActionRegistry) -> None:
        self.registry = registry
        self.mask_mismatches = 0
        self.violations = 0

    def validate(self, action_id: object, percept: Percept) -> str:
        """Raise TechnicalFailure on an invalid policy output (unregistered, wrong decision type, masked)."""
        if not isinstance(action_id, str) or action_id not in self.registry:
            self.violations += 1
            raise TechnicalFailure(f"invalid policy output {action_id!r}")
        spec = self.registry.get(action_id)
        if percept.decision_type not in spec.valid_decision_types or not percept.action_mask.valid[spec.ppo_index]:
            self.violations += 1
            raise TechnicalFailure(f"policy output {action_id} is masked / not allowed")
        return action_id

    def check_mask(self, percept: Percept, recomputed: ActionMask) -> bool:
        ok = tuple(recomputed.valid) == tuple(percept.action_mask.valid)
        if not ok:
            self.mask_mismatches += 1
        return ok

    def safe_action(self, action_id: str, percept: Percept) -> str:
        """For non-PPO policies: keep the action if valid, else the never-masked safe default."""
        try:
            return self.validate(action_id, percept)
        except TechnicalFailure:
            return SAFE_DEFAULT
