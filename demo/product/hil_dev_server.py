"""Isolated DEV launcher for the real Human-in-the-Loop chain (see product/hil_dev.py for the day itself).

It does not change the production schedule, PPO V3, the reward, the masks or the approval endpoints. The day is run up
to its first NATURAL proposal, if any. With the frozen supervisor (g_min = 10) there is none on this day: the service
then starts anyway and says so (/dev-validation/info, natural_proposal = false). DEMO_HIL_DEV_G_MIN=<value> lowers the
gain threshold of this isolated day only (mechanism demonstration, shown as such on the page and in /dev-validation/info).
"""

from __future__ import annotations

import os
from collections import Counter

from product import server
from product.hil_dev import DEV_CELL, DEV_FAMILY, DEV_SEED, IsolatedDevDay
from product.live import LiveOperations

G_MIN = float(os.environ["DEMO_HIL_DEV_G_MIN"]) if os.environ.get("DEMO_HIL_DEV_G_MIN") else None


class IsolatedDevOperations(LiveOperations):
    def _start(self, i: int) -> IsolatedDevDay:
        return IsolatedDevDay(4, g_min=G_MIN)

    def __init__(self) -> None:
        # the superclass validates its (live) schedule; the isolated day replaces it
        super().__init__(schedule=((9010, DEV_FAMILY, DEV_CELL),), idle=True)
        self.schedule = ((DEV_SEED, DEV_FAMILY, DEV_CELL),)
        self.day = self._start(0)
        self.index = 0
        self.history = []
        self.used = Counter({DEV_FAMILY: 1})
        self.started, self.paused, self.chain = True, True, False
        # simulation fast-forward up to the first natural proposal (nothing injected); paused there for the manager
        self.day.run_to_proposal()
        self.speed = 0.25  # slow enough after an approval to watch affected decisions and the expiry


DEV_OPERATIONS = IsolatedDevOperations()
server.LIVE = DEV_OPERATIONS
app = server.app


@app.get("/dev-validation/info")
def dev_validation_info() -> dict:
    request = DEV_OPERATIONS.day.pending()
    cfg = DEV_OPERATIONS.day.cfg
    return {
        "mode": "isolated-synthetic-dev",
        "natural_proposal": request is not None,
        "seed": DEV_SEED,
        "cell": DEV_CELL,
        "production_logic_changed": False,
        "g_min_overridden": G_MIN is not None,
        "supervisor": {"g_min": cfg.g_min, "confidence": cfg.confidence, "k_futures": cfg.k_futures},
        "request": None if request is None else {
            "id": request["request_id"], "gain": request["gain"],
            "share_positive": request["share_positive"], "sent": request["sent"]},
    }
