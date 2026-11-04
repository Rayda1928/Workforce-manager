"""Days with a NATURAL manager proposal for the human-in-the-loop tests (real PPO V3, real detector, real what-if).

With the frozen Phase F supervisor no demo day produces a proposal any more: the what-if now evaluates the restriction
an approval would really activate (PPO V3 with AI removed for risky requests), whose best estimated gain on the 90
DEV days is +4.8 and +8.5 on the isolated seed 9001 day, below g_min = 10 (reports/hitl_reintegration_validation.md).
The approval path is therefore tested on the isolated seed 9001 day (product/hil_dev.py) with ONE test-only change:
the gain threshold g_min is lowered to G_MIN_TEST. PPO V3, the criteria logic, the 16 futures, the 60 % rule, the
masks and the protocol are unchanged, and nothing is injected. Its natural proposals: Q022 at 13:30 (+6.31, 69 %),
then, if that one is not approved, Q041 at 18:15 (+8.51, 75 %).

The what-if results are deterministic (same snapshot, plan and seeds): one cache is shared by every day built here, so
rebuilding the day costs only its routing."""

from __future__ import annotations

from product.hil_dev import IsolatedDevDay

G_MIN_TEST = 5.0
WHATIF_CACHE: dict = {}


def proposal_day(g_min: float | None = G_MIN_TEST) -> IsolatedDevDay:
    """The isolated DEV day stopped at its first natural proposal."""
    day = IsolatedDevDay(g_min=g_min, whatif_cache=WHATIF_CACHE)
    card = day.run_to_proposal()
    assert card is not None, "no natural proposal on the isolated DEV day"
    return day
