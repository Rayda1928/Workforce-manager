"""Controlled stub routing policy for supervisor MECHANISM tests only (never used by the dashboard).

PPO V3 never makes the supervisor propose the prudence rule on the demo days, so the manager-approval path is
exercised with this stub: one fixed action whenever the mask allows it, otherwise HUMAN (never masked). No model, no
checkpoint."""

from __future__ import annotations

from callverse_workforce.agent.routing_policy import MASK_VERSION_V1_1, PolicyMetadata
from callverse_workforce.agent.types import DecisionType


class FixedActionStub:
    def __init__(self, action: str = "HUMAN") -> None:
        self.action = action

    def load(self) -> None:
        pass

    def reset(self) -> None:
        pass

    def predict(self, state, observation, mask) -> str:
        return self.action if mask.valid[("AI", "HUMAN", "WAIT", "CALLBACK").index(self.action)] else "HUMAN"

    def get_policy_metadata(self) -> PolicyMetadata:
        return PolicyMetadata(f"FixedActionStub({self.action})", "V1_1", None, "V1_1_43D", (DecisionType.INITIAL,), "V1_1", MASK_VERSION_V1_1)
