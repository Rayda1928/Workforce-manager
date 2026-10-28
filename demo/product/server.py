"""Product API: the live operations of the contact centre (/live/...) plus the Lab API (/sessions/..., unchanged).

Run:  demo\\.venv\\Scripts\\python.exe -m uvicorn product.server:app --app-dir demo --port 8000
The live clock starts with the server (set DEMO_LIVE_AUTOSTART=0 to keep it stopped).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from api.app import app as lab_app
from product.live import LiveOperations
from product.performance import performance, summary_lines

LIVE: LiveOperations | None = None


def live() -> LiveOperations:
    global LIVE
    if LIVE is None:
        LIVE = LiveOperations()
    return LIVE


@asynccontextmanager
async def lifespan(_app):
    if os.environ.get("DEMO_LIVE_AUTOSTART", "1") != "0":
        live().start_clock()
    yield
    if LIVE is not None:
        LIVE.stop_clock()


app = FastAPI(title="Ozone Voyages Contact Centre — Workforce Manager (demo)", lifespan=lifespan)
app.include_router(lab_app.router)  # the Lab endpoints, unchanged


class Answer(BaseModel):
    decision: Literal["approve", "refuse"]


@app.get("/live/state")
def live_state() -> dict:
    return live().state()


@app.get("/live/charts")
def live_charts() -> dict:
    ops = live()
    with ops.lock:
        return ops.day.charts()


@app.get("/live/feed")
def live_feed(last: int = Query(12, ge=1, le=200)) -> list:
    ops = live()
    with ops.lock:
        return ops.day.feed(last)


@app.get("/live/alerts")
def live_alerts() -> list:
    ops = live()
    with ops.lock:
        return ops.day.plain_alerts()


@app.get("/live/inbox")
def live_inbox() -> dict:
    ops = live()
    with ops.lock:
        d = ops.day
        return {"pending": d.pending(), "history": [d.card(r) for r in d.inbox.requests]}


@app.post("/live/manager")
def live_manager(body: Answer) -> dict:
    try:
        return live().respond(body.decision)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc


class DayType(BaseModel):
    family: str


@app.get("/live/types")
def live_types() -> list:
    from product.live import CALENDAR

    return [{"code": f, "label": lab} for f, (_, _, lab) in CALENDAR.items()]


@app.post("/live/start")
def live_start(body: DayType) -> dict:
    try:
        return live().start_family(body.family)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/live/speed")
def live_speed(x: float = Query(1.0, ge=0.25, le=8.0)) -> dict:
    live().speed = x
    return {"speed": x}


@app.post("/live/pause")
def live_pause() -> dict:
    live().paused = True
    return {"paused": True}


@app.post("/live/resume")
def live_resume() -> dict:
    live().paused = False
    return {"paused": False}


@app.get("/live/audit")
def live_audit() -> dict:
    """Current and previous demo days: full decision log, alerts, manager decisions, technical fallbacks."""
    ops = live()
    with ops.lock:
        days = ops.days()
        return {"decisions": [row for d in days for row in d.full_log()],
                "alerts": [{"date": d.date.isoformat(), "day": d.title} | a for d in days for a in d.plain_alerts()],
                "manager": [{"date": d.date.isoformat(), "day": d.title} | d.card(r) for d in days for r in d.inbox.requests],
                "fallbacks": [{"date": d.date.isoformat(), "day": d.title} | a for d in days for a in d.plain_alerts()
                              if a["title"] == "Technical fallback"]}


@app.get("/performance")
def perf() -> dict:
    p = performance()
    return p | {"summary": summary_lines(p)}
