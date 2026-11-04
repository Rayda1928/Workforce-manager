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

from api import model_v3 as V3
from api.app import app as lab_app
from api.session import RD
from product.live import LiveOperations, ProposalNotFound
from product.performance import performance, summary_lines

LIVE: LiveOperations | None = None


def live() -> LiveOperations:
    """The live operations; HTTP 503 with the exact cause if PPO V3 cannot be loaded (no silent fallback)."""
    global LIVE
    if LIVE is None:
        try:
            LIVE = LiveOperations(idle=True)  # business app: nothing runs until a scenario is started
            from product import archive

            LIVE.on_day_finished = archive.sauver  # client history kept across restarts
        except V3.ModelUnavailable as exc:
            raise HTTPException(503, f"PPO V3 indisponible : {exc}") from exc
    return LIVE


@asynccontextmanager
async def lifespan(_app):
    if os.environ.get("DEMO_LIVE_AUTOSTART", "1") != "0" and V3.status()["ok"]:
        live().start_clock()
    yield
    if LIVE is not None:
        LIVE.stop_clock()


app = FastAPI(title="Ozone Voyages Contact Centre — Workforce Manager (demo)", lifespan=lifespan)
app.include_router(lab_app.router)  # the Lab endpoints, unchanged


class Answer(BaseModel):
    """Answer to ONE proposal, identified as it was shown to the manager (all fields required)."""

    run_id: str
    request_id: str
    decision: Literal["approve", "refuse"]
    expected_version: int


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
    """404: unknown proposal in this simulation; 409: other simulation, expired, already answered, other version or no
    longer pending. The answer is never applied to another proposal."""
    try:
        return live().respond(body.run_id, body.request_id, body.decision, body.expected_version)
    except ProposalNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc


class Cancel(BaseModel):
    """Early end of THE intervention shown to the manager (both fields required)."""

    run_id: str
    intervention_id: str


@app.post("/live/intervention/cancel")
def live_cancel_intervention(body: Cancel) -> dict:
    """409: other simulation, day over, or this intervention is not the active one."""
    try:
        return live().cancel_intervention(body.run_id, body.intervention_id)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc


class DayType(BaseModel):
    family: str
    seed: int | None = None


@app.get("/live/types")
def live_types() -> list:
    from product.live import CALENDAR

    return [{"code": f, "label": lab} for f, (_, _, lab) in CALENDAR.items()]


@app.post("/live/start")
def live_start(body: DayType) -> dict:
    try:
        return live().start_family(body.family, body.seed)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/live/reset")
def live_reset() -> dict:
    return live().reset()


@app.post("/live/advance")
def live_advance(minutes: float = Query(15.0, gt=0, le=120)) -> dict:
    try:
        return live().advance(minutes)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/live/speed")
def live_speed(x: float = Query(1.0, ge=0.25, le=8.0)) -> dict:
    live().speed = x
    return {"speed": x}


@app.post("/live/pause")
def live_pause() -> dict:
    ops = live()
    if ops.phase() in ("en_cours", "terminee"):  # a finished day stays finished; nothing to pause before the start
        ops.paused = True
    return {"paused": ops.paused, "phase": ops.phase()}


@app.post("/live/resume")
def live_resume() -> dict:
    ops = live()
    if ops.started:
        ops.paused = False
    return {"paused": ops.paused, "phase": ops.phase()}


@app.get("/live/next")
def live_next(family: str) -> dict:
    try:
        return live().next_day(family)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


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


# ---------------------------------------------------------------------------------------------- vues métier (FR)
from product import archive as A  # noqa: E402
from product import business as B  # noqa: E402
from product import monitoring as M  # noqa: E402


def _day_in_memory(date: str):
    for d in reversed(live().days()):  # the most recent run of a date (a day can be replayed)
        if d.date.isoformat() == date:
            return d
    return None


def _day_by_date(date: str):
    d = _day_in_memory(date)
    if d is None:
        raise HTTPException(404, f"journée inconnue : {date}")
    return d


@app.get("/biz/overview")
def biz_overview() -> dict:
    ops = live()
    with ops.lock:
        d = ops.day
        label, level, text = B.ETAT[d.agent.mode.value]
        return {"jour": B.jour_fr(d), "date": d.date.isoformat(), "scenario": B.scenario_fr(d), "heure": d.state()["clock"],
                "etat": {"code": d.agent.mode.value, "libelle": label, "niveau": level, "texte": text},
                "terminee": d.finished, "pause": ops.paused, "vitesse": ops.speed, "kpis": B.kpis(d), "demande": d.pending(),
                "phase": ops.phase(), "demandes_recues": d.arrivals,
                "politique": B.DECIDEUR[d.agent.policy_for(d.agent.mode)], "controle": B.controle_ia(d),
                "intervention": d.intervention_view(),
                "seed": d.seed, "fermeture": RD.clock(d.horizon), "sante": ops.health()}


@app.get("/biz/model")
def biz_model() -> dict:
    return V3.status()


@app.get("/biz/decisions")
def biz_decisions() -> dict:
    ops = live()
    with ops.lock:
        return M.decisions(ops.day)


@app.get("/biz/effectifs")
def biz_effectifs() -> dict:
    ops = live()
    with ops.lock:
        return M.effectifs(ops.day)


@app.get("/biz/cloture")
def biz_cloture() -> dict:
    ops = live()
    with ops.lock:
        return M.cloture(ops.day)


@app.get("/biz/retro")
def biz_retro() -> dict:
    ops = live()
    with ops.lock:
        return M.retrospective(ops.day)


@app.get("/biz/experimental")
def biz_experimental() -> dict:
    try:
        return V3.experimental()
    except V3.ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/biz/jours")
def biz_jours(family: str) -> list:
    return M.demo_days(live(), family)


@app.get("/biz/charts")
def biz_charts() -> dict:
    ops = live()
    with ops.lock:
        return B.charts(ops.day)


@app.get("/biz/contacts")
def biz_contacts(jour_courant: bool = False) -> list:
    ops = live()
    with ops.lock:
        return B.contact_rows([ops.day] if jour_courant else ops.days())


@app.get("/biz/contact/{date}/{cid}")
def biz_contact(date: str, cid: str) -> dict:
    ops = live()
    with ops.lock:
        det = M.explorer(_day_by_date(date), cid)
    if det is None:
        raise HTTPException(404, f"contact inconnu : {cid}")
    return det


@app.get("/biz/historique/jours")
def biz_historique_jours() -> list:
    """Days kept in memory (most recent last), preceded by the archived days that are no longer in memory."""
    ops = live()
    with ops.lock:
        memoire = [{"date": d.date.isoformat(), "jour": B.jour_fr(d), "scenario": B.scenario_fr(d), "archivee": False}
                   for d in ops.days() if d.contact_events]
    dates = {j["date"] for j in memoire}
    return [j | {"archivee": True} for j in A.jours() if j["date"] not in dates] + memoire


@app.get("/biz/historique/{date}")
def biz_historique(date: str) -> dict:
    ops = live()
    with ops.lock:
        d = _day_in_memory(date)
        rows = None if d is None else B.contact_rows([d])
    if rows is None:
        a = A.charger(date)
        if a is None:
            raise HTTPException(404, f"journée inconnue : {date}")
        rows = a["contacts"]
    return {"contacts": rows, "clients": B.historique_clients(rows), "retours": B.retours(rows)}


@app.get("/biz/historique/{date}/{client}")
def biz_historique_client(date: str, client: str) -> dict:
    ops = live()
    with ops.lock:
        d = _day_in_memory(date)
        h = None if d is None else B.historique_client(d, client)
    if d is None:
        a = A.charger(date)
        if a is None:
            raise HTTPException(404, f"journée inconnue : {date}")
        h = a["fiches"].get(client)
    if h is None:
        raise HTTPException(404, f"client inconnu : {client}")
    return h


@app.get("/biz/supervision")
def biz_supervision() -> dict:
    ops = live()
    with ops.lock:
        return B.supervision(ops.days()) | {"journees": [B.day_summary(d) for d in ops.days()]}


@app.get("/biz/scenarios")
def biz_scenarios() -> list:
    ops = live()
    return [{"code": c, "libelle": lab, "description": desc, "journee": B.jour_fr_index(ops.next_day(c)["index"])}
            for c, lab, desc in B.SCENARIOS]


@app.get("/biz/attention")
def biz_attention() -> dict:
    ops = live()
    with ops.lock:
        return B.attention(ops.day)


@app.get("/biz/alerte-ia")
def biz_alerte_ia() -> dict:
    ops = live()
    with ops.lock:
        return B.alerte_ia(ops.day)


@app.get("/biz/bilan")
def biz_bilan() -> dict:
    ops = live()
    with ops.lock:
        return B.bilan(ops.day)
