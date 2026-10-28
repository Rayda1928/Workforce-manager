"""Demo API (FastAPI) over DemoSession. Demonstration only: no result or performance claim comes from it.

Run:  demo\\.venv\\Scripts\\python.exe -m uvicorn api.app:app --app-dir demo --port 8000
"""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from api.session import FAMILIES, NOTE, DemoSession, SeedRefused, comparison

app = FastAPI(title="CallVerse Workforce Manager — demo API")
SESSIONS: dict[str, DemoSession] = {}
MAX_SESSIONS = 8


class NewSession(BaseModel):
    family: str = "NORMAL"
    seed: int = 9000
    cell: int = 0
    policy: Literal["agent", "ppo", "rule"] = "agent"
    manager: Literal["simulated", "live"] = "simulated"


class ManagerAnswer(BaseModel):
    decision: Literal["approve", "refuse"]


def get(sid: str) -> DemoSession:
    if sid not in SESSIONS:
        raise HTTPException(404, f"unknown session {sid}")
    return SESSIONS[sid]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "sessions": len(SESSIONS), "families": list(FAMILIES)}


@app.post("/sessions")
def create(body: NewSession) -> dict:
    try:
        s = DemoSession(body.family, body.seed, body.cell, body.policy, body.manager)
    except SeedRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    while len(SESSIONS) >= MAX_SESSIONS:  # keep memory bounded: drop the oldest session
        SESSIONS.pop(next(iter(SESSIONS)))
    SESSIONS[s.id] = s
    return s.state()


@app.post("/sessions/{sid}/step")
def step(sid: str, minutes: float = Query(15.0, ge=0, le=780)) -> dict:
    s = get(sid)
    with s.lock:
        return s.step(minutes)


@app.get("/sessions/{sid}/state")
def state(sid: str) -> dict:
    s = get(sid)
    with s.lock:
        return s.state()


@app.get("/sessions/{sid}/decisions")
def decisions(sid: str, last: int = Query(20, ge=1, le=1000)) -> list:
    s = get(sid)
    with s.lock:
        return s.decisions(last)


@app.get("/sessions/{sid}/alerts")
def alerts(sid: str) -> list:
    s = get(sid)
    with s.lock:
        return s.alerts()


@app.get("/sessions/{sid}/series")
def series(sid: str) -> list:
    s = get(sid)
    with s.lock:
        return list(s.series)


@app.post("/sessions/{sid}/manager")
def manager(sid: str, body: ManagerAnswer) -> dict:
    s = get(sid)
    with s.lock:
        try:
            return s.respond(body.decision)
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc


@app.post("/sessions/{sid}/fail-ppo")
def fail_ppo(sid: str, minutes: float = Query(30.0, gt=0, le=240)) -> dict:
    s = get(sid)
    with s.lock:
        try:
            return s.fail_ppo(minutes)
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc


@app.get("/sessions/{sid}/comparison")
def compare(sid: str) -> dict:
    s = get(sid)
    if not s.finished:
        raise HTTPException(409, "the day is not finished yet")
    return {"this_session": s.own_row(), "reference": comparison(s.day), "note": NOTE}
