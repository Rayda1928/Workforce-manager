"""Live operations engine for the product dashboard: the agent (PPO + supervisor) runs demo days one after another.

Demonstration only. Each day is a DemoSession (the loop of agent.evaluation.run_agent_day) with the human-in-the-loop
supervisor: decisions are captured for the plain-language feed and the manager is an inbox. A proposal is activated ONLY
by an explicit approval of a person on the dashboard; a proposal nobody answers within the frozen Phase F approval delay
EXPIRES (no restriction, PPO V3 continues with its usual mask). An approved intervention keeps PPO V3 routing with AI
removed from the mask for risky requests (agent/intervention.py) until it expires automatically.

The day order is FIXED IN ADVANCE (SCHEDULE below, written before any live day was run): seeds 9010, 9011, ... with
the scenario families in registry order and the cells rotating every 8 days. No day is picked or skipped for what it
shows.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from api import model_v3 as V3
from callverse_workforce.agent.guardrails import RoutingFailure
from api.session import RD, DemoSession, SeedRefused, check_seed
from callverse_workforce.encoding import ObservationEncoder
from callverse_workforce.agent.manager import APPROVE, EXPIRE, REJECT, ManagerDecision, SimulatedManager
from callverse_workforce.phase_e.scenarios import FAMILIES

log = logging.getLogger(__name__)
LIVE_SEEDS = range(9010, 9100)  # live page only (9000-9009 were used for the terminal demo and the Lab presets)
SCHEDULE: tuple[tuple[int, str, int], ...] = tuple((9010 + i, FAMILIES[i % 8], (i // 8) % 4) for i in range(90))
# Simulated calendar, fixed with the schedule: each day type has a realistic 2026 period (first date, step in days);
# the n-th day of that type in SCHEDULE gets first + n * step. All 90 dates are distinct (tested). Display only:
# the agent never sees the date or the label.
CALENDAR = {"NORMAL": (dt.date(2026, 4, 7), 7, "normal day"), "SUMMER": (dt.date(2026, 7, 1), 3, "summer high season"),
            "RAMADAN": (dt.date(2026, 2, 23), 2, "Ramadan"),
            "OMRA_HOLIDAYS": (dt.date(2026, 12, 21), 1, "school holidays · Omra season"),
            "AI_DEGRADATION": (dt.date(2026, 9, 8), 7, "AI service degraded"),
            "HUMAN_SHORTAGE": (dt.date(2026, 1, 6), 3, "staff shortage"),
            "DEMAND_SHOCK": (dt.date(2026, 3, 24), 1, "demand surge"),
            "WORST_DAY": (dt.date(2026, 8, 10), 1, "peak overload day")}
SIM_MIN_PER_SEC = 3.0  # 1 simulated hour in about 20 seconds
SIM_MIN_PER_SEC_INBOX = 1 / 3  # while a proposal waits: the 5 simulated minutes last about 15 seconds
TICK_SECONDS = 0.5
END_OF_DAY_SECONDS = 6.0
STALL_SECONDS = 15.0  # a RUNNING day whose simulated time has not moved for this long is reported as stalled
HISTORY_DAYS = 10
BUCKET = 15.0

CHANNEL = {"PHONE": "Phone", "CHAT": "Chat", "WHATSAPP": "WhatsApp", "EMAIL": "Email"}
REQUEST = {"FAQ": "Information", "BOOKING": "New booking", "CHANGE_CANCEL": "Booking change", "COMPLAINT_INCIDENT": "Complaint"}
LANGUAGE = {"FR": "French", "EN": "English", "AR_MSA": "Arabic", "AR_DIALECT": "Tunisian Arabic"}
ACTION = {"AI": "AI assistant", "HUMAN": "Human advisor", "WAIT": "Short wait", "CALLBACK": "Callback"}
DECIDED_BY = {"PPO": "AI routing", "RULE_PRUDENCE": "Cautious rule (approved)", "RULE_TECH_FALLBACK": "Safety fallback"}
PROPOSAL = "Limit AI temporarily to low-risk requests (AI score >= 80 %, low sensitivity, non-high urgency)"
STATUS = {"NORMAL_PPO": "Normal: PPO routing", "EMERGENCY_ANALYSIS": "Analysing anomaly",
          "WAITING_MANAGER_APPROVAL": "Waiting for manager", "TEMPORARY_PRUDENCE": "Temporary prudence",
          "TECHNICAL_FALLBACK": "Technical fallback"}
TRIGGER = {"AI_FAILURE_RATE": "AI failure rate", "ABANDONMENT": "Abandonment rate", "QUEUE_GROWTH": "Human queue growth"}


def day_date(index: int) -> dt.date:
    family = SCHEDULE[index % len(SCHEDULE)][1]
    n = sum(1 for _, f, _ in SCHEDULE[:index % len(SCHEDULE)] if f == family)
    first, step, _ = CALENDAR[family]
    return first + dt.timedelta(days=n * step)


def day_title(index: int) -> str:
    """Plain label for the product pages, e.g. 'Tuesday 7 April 2026 · normal day' (no seed, cell or family code)."""
    d = day_date(index)
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')} · {CALENDAR[SCHEDULE[index % len(SCHEDULE)][1]][2]}"


class ProposalNotFound(LookupError):
    """No such proposal in this simulation (unknown or not yet issued): HTTP 404."""


class ProposalConflict(LookupError):
    """The answer does not apply to the proposal as it is now (other simulation, expired, already answered, other
    version, no longer pending): HTTP 409. It is never redirected to another proposal."""


class InboxManager:
    """Human manager inbox. A proposal is answered by a person on the dashboard, or EXPIRES at its deadline (the frozen
    Phase F approval delay after it was sent): an expiry is never an approval, it activates nothing. The Phase F
    simulated manager is kept only for its delay; it never answers here."""

    def __init__(self, simulated: SimulatedManager) -> None:
        self.delay = simulated.delay
        self.requests: dict[str, Any] = {}
        self.answers: dict[str, ManagerDecision] = {}  # request_id -> final answer (by a person, or the expiry)
        self._person: list[ManagerDecision] = []

    def notify_manager(self, request) -> None:
        self.requests[request.request_id] = request

    def deadline(self, request_id: str) -> float:
        return self.requests[request_id].sent_t + self.delay

    def version(self, request_id: str) -> int:
        """Version of a proposal: 1 while it waits for an answer, 2 once answered or expired."""
        answered = request_id in self.answers or any(d.request_id == request_id for d in self._person)
        return 2 if answered else 1

    def respond(self, request_id: str, decision: str, t: float) -> None:
        if request_id not in self.requests:
            raise ProposalNotFound(f"proposition inconnue : {request_id}")
        if self.version(request_id) != 1:
            raise ProposalConflict("this proposal was already answered")
        if t >= self.deadline(request_id):
            raise ProposalConflict(f"proposition {request_id} expirée")
        self._person.append(ManagerDecision(request_id, decision, t, "manager (dashboard)"))

    def poll(self, now: float) -> ManagerDecision | None:
        if self._person:
            d = self._person.pop(0)
        else:  # the oldest unanswered proposal whose deadline has passed expires (response time = its deadline)
            due = [rid for rid in self.requests if rid not in self.answers and self.deadline(rid) <= now]
            if not due:
                return None
            d = ManagerDecision(due[0], EXPIRE, self.deadline(due[0]), "expiry (no answer)")
        self.answers[d.request_id] = d
        return d


class CapturingPerception:
    """Delegates to SimulationPerception; keeps each percept's observable fields for the plain-language feed, plus
    PPO V3's own proposal for that decision point (same 43-D vector and mask as the agent; computed whatever the
    supervisor mode, so a decision executed by the prudence rule can be shown next to what PPO V3 would have chosen)."""

    def __init__(self, inner, sink: list) -> None:
        self.inner, self.sink = inner, sink
        self.encoder = ObservationEncoder()

    def new_events(self):
        return self.inner.new_events()

    def percept(self, dp):
        p = self.inner.percept(dp)
        o = p.observation
        self.sink.append({"contact_id": p.contact_id, "t": p.timestamp, "channel": o.channel.value,
                          "request_type": o.request_type.value, "language": o.language_dialect.value,
                          "ai_confidence": float(o.ai_resolution_score), "first_contact": o.routing_attempt_count == 0,
                          "obs": o.to_dict(), "mask": list(p.action_mask.valid),
                          "mask_reasons": {k: list(v) for k, v in p.action_mask.reasons.items()},
                          "ppo": self._proposal(o, p.action_mask.valid)})
        return p

    def _proposal(self, o, mask) -> dict[str, Any] | None:
        try:
            return V3.proposal(self.encoder.encode(o), mask)
        except Exception:  # noqa: BLE001 - display only; the agent's own call decides and reports failures
            return None


def executed_decisions(day) -> list:
    """Routing decisions the simulator really executed (its own event log)."""
    return [e for e in day.env.twin.events.records if e.event_type.value == "ROUTING_DECISION"]


class LiveDay(DemoSession):
    def __init__(self, index: int, seed: int, family: str, cell: int, mechanism_policy=None) -> None:
        check_seed(seed)
        super().__init__(family, seed, cell, policy="agent", manager="simulated", mechanism_policy=mechanism_policy,
                         prudence="restricted_ppo")
        self.index, self.date, self.title = index, day_date(index), day_title(index)
        self.inbox = InboxManager(self.manager)  # wraps the Phase F simulated manager created by DemoSession
        self.agent.manager = self.manager = self.inbox  # set before any step: the agent has not used it yet
        self.manager_mode = "inbox"
        self.percepts: list[dict[str, Any]] = []
        self.failed_percepts: list[dict[str, Any]] = []  # decision points that could not be decided (RoutingFailure)
        self.perception = CapturingPerception(self.perception, self.percepts)
        self.service_waits: list[float] = []
        self.ai_failures = 0
        self.contact_events: dict[str, list[dict[str, Any]]] = defaultdict(list)  # observable events per contact
        self.arrivals = 0

    def step(self, minutes: float) -> dict[str, Any]:
        """DemoSession.step; on an error, the percept of the decision point that could not be decided is moved to
        failed_percepts, so percepts and DecisionRecords stay 1:1 (business views) and the failure stays traceable."""
        try:
            super().step(minutes)
        except Exception as exc:
            n = len(self.agent.memory.records("DecisionRecord"))
            if len(self.percepts) > n:
                self.failed_percepts += self.percepts[n:]
                del self.percepts[n:]
            elif not isinstance(exc, RoutingFailure) and n and len(executed_decisions(self)) < n:
                # decided and recorded, but the simulator failed while executing it: traced, never retried
                last = self.agent.memory.records("DecisionRecord")[-1]
                self.agent.memory.record("ExecutionFailure", self.now, decision_id=last["decision_id"],
                                         contact_id=last["contact_id"], action=last["action"],
                                         error=f"{type(exc).__name__}: {exc}", executed=False)
            raise
        if not self.finished:  # answers, proposal expiry and the end of an intervention at the clock, between decisions
            self.agent.advance_time(self.clock)
        return self.state()

    def _observe(self) -> None:  # same events, same order as DemoSession._observe; adds observable counters
        events = self.perception.new_events()
        self.abandonments += [e.timestamp for e in events if e.event_type == "ABANDONMENT"]
        self.service_waits += [float(e.data["online_wait"]) for e in events
                               if e.event_type == "HUMAN_SERVICE_STARTED" and "online_wait" in e.data]
        self.ai_failures += sum(1 for e in events if e.event_type in ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED"))
        self.arrivals += sum(1 for e in events if e.event_type == "ARRIVAL")
        for e in events:
            if e.contact_id is not None:
                self.contact_events[e.contact_id].append({"t": e.timestamp, "type": e.event_type, "data": dict(e.data)})
        self.agent.observe(events)

    def _sample(self) -> None:  # DemoSession samples plus observable staffing / callback fields (display only)
        n = len(self.series)
        super()._sample()
        obs = self.agent.memory.last_percept.observation
        for row in self.series[n:]:
            row |= {"humans_available": int(obs.humans_available), "human_utilization": float(obs.human_utilization),
                    "callbacks_pending": int(obs.callbacks_pending), "wait_queue": int(obs.wait_queue_size)}

    # ---------------------------------------------------------------------------------------------- views
    def pending(self) -> dict[str, Any] | None:
        req = self.agent.pending_request
        if req is None or req.request_id in self.inbox.answers or self.finished:
            return None
        return self.card(req.request_id)

    def card(self, rid: str) -> dict[str, Any]:
        req = self.inbox.requests[rid]
        al = next((a for a in self.alerts() if a.get("request_id") == rid), {})
        ans = self.inbox.answers.get(rid)
        w = al.get("whatif") or {}
        snap = next((s for s in self.agent.memory.records("SupervisionSnapshot") if s["t"] == req.sent_t), None)
        status = ("waiting" if ans is None else "expired" if ans.decision == EXPIRE
                  else "approved by you" if ans.decision == APPROVE else "refused by you")
        iv = next((e for e in self.agent.memory.records("InterventionEvent")
                   if e.get("request_id") == rid and e["event"] == "activated"), None)
        return {"run_id": self.id, "request_id": rid, "version": self.inbox.version(rid),
                "sent": RD.clock(req.sent_t), "expires_at": RD.clock(self.inbox.deadline(rid)),
                "headline": PROPOSAL, "restriction": req.restriction, "duration": req.duration_minutes,
                "explanation": plain_alert(al) if al else "", "gain": req.estimated_gain,
                "share_positive": w.get("share_positive"), "futures": w.get("k"), "status": status, "alert": al,
                "centre": None if snap is None else snap["kpis"],
                "criteres": {"g_min": self.cfg.g_min, "confiance": self.cfg.confidence},
                "answer": None if ans is None else {"decision": ans.decision, "by_person": ans.profile == "manager (dashboard)"},
                "answered_at": RD.clock(ans.response_t) if ans else None,
                "intervention_id": None if iv is None else iv["intervention_id"]}

    def intervention_view(self) -> dict[str, Any] | None:
        """Active human-approved intervention (None if none): what it restricts, since / until when, its effect so far."""
        iv = self.agent.status()["intervention"]
        if iv is None:
            return None
        return iv | {"run_id": self.id, "debut": RD.clock(iv["start"]), "fin": RD.clock(iv["end"]),
                     "restant": max(0.0, iv["end"] - self.clock)}

    def feed(self, last: int = 12) -> list[dict[str, Any]]:
        recs = self.agent.memory.records("DecisionRecord")[-last:]
        n = len(self.percepts)
        return [feed_row(self, r, self.percepts[n - len(recs) + i]) for i, r in enumerate(recs)]

    def full_log(self) -> list[dict[str, Any]]:
        recs = self.agent.memory.records("DecisionRecord")
        return [feed_row(self, r, p) for r, p in zip(recs, self.percepts)]

    def kpis(self) -> dict[str, Any]:
        obs = self.agent.memory.last_percept.observation if self.agent.memory.last_percept else None
        n = len(self.actions)
        waits = self.service_waits
        return {"contacts_handled": len({p["contact_id"] for p in self.percepts}),
                "automation_rate": self.actions.count("AI") / n if n else 0.0,
                "waiting_now": int(obs.human_queue_size + obs.wait_queue_size) if obs else 0,
                "avg_wait": sum(waits) / len(waits) if waits else 0.0,
                "longest_wait": max(waits, default=0.0),
                "abandonments": len(self.abandonments), "ai_failures": self.ai_failures,
                "advisors_busy": float(obs.human_utilization) if obs else 0.0}

    def charts(self) -> dict[str, Any]:
        arrivals: dict[float, Counter] = defaultdict(Counter)
        for p in self.percepts:
            if p["first_contact"]:
                arrivals[BUCKET * (p["t"] // BUCKET)][CHANNEL[p["channel"]]] += 1
        routing: dict[float, Counter] = defaultdict(Counter)
        for r in self.agent.memory.records("DecisionRecord"):
            routing[BUCKET * (r["t"] // BUCKET)][ACTION[r["action"]]] += 1
        snaps = self.agent.memory.records("SupervisionSnapshot")
        return {"arrivals": [{"time": RD.clock(b)} | dict(c) for b, c in sorted(arrivals.items())],
                "routing": [{"time": RD.clock(b)} | dict(c) for b, c in sorted(routing.items())],
                "queue": [{"time": s["clock"], "Customers waiting": s["human_queue"], "Longest wait (min)": s["oldest_human_wait"]}
                          for s in self.series],
                "ai_failure": [{"time": RD.clock(s["t"]), "AI failure rate": s["kpis"]["ai_failure_rate_30"]} for s in snaps],
                "alert_threshold": self.cfg.t_ai}

    def plain_alerts(self) -> list[dict[str, Any]]:
        out = []
        for a in self.alerts():
            if a["type"] == "TECHNICAL":
                text = ("The AI routing stopped responding: the safety rule took over automatically." if a["status"] == "start"
                        else "The AI routing is healthy again: automatic return to normal routing.")
                out.append({"time": a["clock"], "title": "Technical fallback", "text": text, "recommendation": None,
                            "outcome": a["status"]})
                continue
            rec = a.get("recommendation")
            outcome = a["status"]
            if a.get("request_id") in self.inbox.requests:
                outcome = self.card(a["request_id"])["status"]
            out.append({"time": a["clock"], "title": f"{TRIGGER.get(a['trigger'], a['trigger'])} above the alert level",
                        "text": plain_alert(a), "outcome": outcome, "raw": a,
                        "recommendation": None if rec is None else ("Keep the AI routing" if rec == "KEEP_PPO"
                                                                    else "Restrict AI to low-risk requests for 30 min")})
        return out


def plain_alert(a: dict[str, Any]) -> str:
    pct = a["trigger"] in ("AI_FAILURE_RATE", "ABANDONMENT")
    fmt = (lambda v: f"{v:.0%}") if pct else (lambda v: f"{v:.2f}")
    s = f"{TRIGGER.get(a['trigger'], a['trigger'])} reached {fmt(a['observed'])} (alert level {fmt(a['threshold'])})."
    w = a.get("whatif")
    if w:
        s += (f" The agent simulated {w['k']} possible next {w['horizon']:g} minutes: temporarily restricting AI would "
              f"change the service score by {w['estimated_gain']:+.1f} points (better in {w['share_positive']:.0%} of them).")
    return s


def feed_row(day: LiveDay, r: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    assert p["contact_id"] == r["contact_id"]
    return {"date": day.date.isoformat(), "day": day.title, "time": RD.clock(r["t"]), "t": r["t"], "contact": r["contact_id"],
            "channel": CHANNEL[p["channel"]], "request": REQUEST[p["request_type"]], "language": LANGUAGE[p["language"]],
            "ai_confidence": round(p["ai_confidence"], 2), "routed_to": ACTION[r["action"]],
            "decided_by": DECIDED_BY.get(r["policy_used"], r["policy_used"]), "agent_status": STATUS.get(r["mode"], r["mode"]),
            "text": f"{RD.clock(r['t'])} · {CHANNEL[p['channel']]} · {REQUEST[p['request_type']]} · "
                    f"AI confidence {p['ai_confidence']:.2f} → {ACTION[r['action']]}"
                    + ("" if r["policy_used"] == "PPO" else f" ({DECIDED_BY.get(r['policy_used'], r['policy_used'])})")}


class LiveOperations:
    """Runs SCHEDULE day after day. Thread-safe; the background clock is optional (tests drive tick() directly)."""

    def __init__(self, schedule=SCHEDULE, idle: bool = False) -> None:
        """idle=True (business app): nothing runs until a scenario is started; idle=False keeps the chained product mode."""
        self.schedule = tuple(schedule)
        for seed, _, _ in self.schedule:
            check_seed(seed)
            if seed not in LIVE_SEEDS:
                raise SeedRefused(f"live operations use demo seeds 9010-9099 only, not {seed}")
        self.lock = threading.RLock()
        self.index = 0
        self.history: list[LiveDay] = []
        self.day = self._start(0)
        self.paused = False
        self.finished_at: float | None = None
        self.chain = True  # False once a day type is chosen: the chosen day then stops at its end
        self.speed = 1.0
        self.used = Counter({self.schedule[0][1]: 1})  # days already started, per day type
        self.started = True
        self.on_day_finished: Callable[[LiveDay], Any] | None = None  # e.g. product.archive.sauver (set by the server)
        self.failure: dict[str, Any] | None = None  # set when the running day stopped on an error (FAILED)
        self.last_progress = time.monotonic()  # last time the simulated clock moved (watchdog)
        if idle:  # the placeholder day is never run nor counted as used
            self.started, self.paused, self.chain, self.used = False, True, False, Counter()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def _start(self, i: int) -> LiveDay:
        seed, family, cell = self.schedule[i % len(self.schedule)]
        return LiveDay(i, seed, family, cell)

    def tick(self, sim_minutes: float) -> None:
        with self.lock:
            if not self.started:  # idle business app: nothing runs before a scenario is started
                return
            if self.failure is not None:  # a failed day never resumes: no decision is replayed or executed twice
                return
            if self.day.finished:
                if not self.chain:
                    return
                self.history = (self.history + [self.day])[-HISTORY_DAYS:]
                self.index += 1
                self.day = self._start(self.index)
                self.finished_at = None
                return
            before = self.day.clock
            try:
                self.day.step(sim_minutes)
            except Exception as exc:  # noqa: BLE001 - recorded, logged and exposed (FAILED), never silent
                self._fail(exc)
                return
            if self.day.clock != before:
                self.last_progress = time.monotonic()
            if self.day.finished:
                self.finished_at = time.monotonic()
                if self.on_day_finished is not None:
                    try:
                        self.on_day_finished(self.day)
                    except Exception:  # noqa: BLE001 - display only: an archive failure never stops the simulation
                        log.exception("archive of the finished day failed")

    def _fail(self, exc: BaseException) -> None:
        """The day stops: the routing failure or simulation error is logged with its traceback and exposed by health()."""
        log.error("live day %s (seed %s) stopped at %s", self.day.id, self.day.seed, RD.clock(self.day.now), exc_info=exc)
        self.failure = {"heure": RD.clock(self.day.now), "type": "routage" if isinstance(exc, RoutingFailure) else "simulation",
                        "erreur": f"{type(exc).__name__}: {exc}"}

    def health(self) -> dict[str, Any]:
        """RUNNING / PAUSED / COMPLETED / FAILED (or IDLE before a scenario is started), plus the clock watchdog: the clock
        thread is alive, and a RUNNING day whose simulated time has not moved for STALL_SECONDS is flagged as stalled."""
        with self.lock:
            d = self.day
            if self.failure is not None:
                etat = "FAILED"
            elif not self.started:
                etat = "IDLE"
            elif d.finished:
                etat = "COMPLETED"
            elif self.paused:
                etat = "PAUSED"
            else:
                etat = "RUNNING"
            alive = self._thread is not None and self._thread.is_alive()
            sup = d.agent.status()["supervision"]
            return {"etat": etat, "erreur": self.failure["erreur"] if self.failure else None,
                    "erreur_heure": self.failure["heure"] if self.failure else None, "horloge_active": alive,
                    "progression_bloquee": etat == "RUNNING" and alive and time.monotonic() - self.last_progress > STALL_SECONDS,
                    "superviseur_degrade": sup["degraded"], "erreurs_superviseur": sup["errors"],
                    "derniere_erreur_superviseur": sup["last_error"]}

    def _family_index(self, family: str) -> int:
        idx = [i for i, (_, f, _) in enumerate(self.schedule) if f == family]
        if not idx:
            raise LookupError(f"no demo day of this type: {family}")
        return idx[self.used[family] % len(idx)]

    def next_day(self, family: str) -> dict[str, Any]:
        """The day start_family(family) would run, without starting it (automatic, fixed-order selection)."""
        i = self._family_index(family)
        return {"index": i, "date": day_date(i).isoformat(), "day_title": day_title(i)}

    def phase(self) -> str:
        if not self.started:
            return "pret"
        if self.failure is not None:
            return "echec"
        if self.day.finished:
            return "terminee"
        return "pause" if self.paused else "en_cours"

    def seeds(self, family: str) -> list[dict[str, Any]]:
        """Demo days of this type in SCHEDULE (seed, cell, date): the days a person may choose for a demonstration."""
        return [{"index": i, "seed": s, "cell": c, "date": day_date(i).isoformat()}
                for i, (s, f, c) in enumerate(self.schedule) if f == family]

    def start_family(self, family: str, seed: int | None = None) -> dict[str, Any]:
        """Start a day of this type: by default the NEXT one in the fixed SCHEDULE order; with seed, that scheduled day
        (a demo seed 9010-9099 of this type; its cell is the one fixed in SCHEDULE)."""
        with self.lock:
            if seed is None:
                i = self._family_index(family)
            else:
                match = [x["index"] for x in self.seeds(family) if x["seed"] == seed]
                if not match:
                    raise LookupError(f"seed {seed} is not a scheduled demo day of type {family}")
                i = match[0]
            self.used[family] += 1
            if self.day.actions:
                self.history = (self.history + [self.day])[-HISTORY_DAYS:]
            self.index, self.day = i, self._start(i)
            self.finished_at, self.chain, self.paused, self.started = None, False, False, True
            self.failure, self.last_progress = None, time.monotonic()  # a new day: the failed one stays in the history
            return {"day_title": self.day.title}

    def reset(self) -> dict[str, Any]:
        """Back to the idle state (no day running); the interrupted day is kept in the history."""
        with self.lock:
            if self.started and self.day.actions:
                self.history = (self.history + [self.day])[-HISTORY_DAYS:]
            self.day = self._start(0)
            self.started, self.paused, self.chain, self.finished_at = False, True, False, None
            self.failure = None
            return {"phase": self.phase()}

    def advance(self, sim_minutes: float) -> dict[str, Any]:
        """Paused day only: advance the simulated clock by sim_minutes (same step() as the running clock)."""
        with self.lock:
            if not self.started or not self.paused or self.day.finished:
                raise LookupError("advance is only possible on a paused, unfinished day")
            self.tick(sim_minutes)
            return {"clock": self.day.state()["clock"], "phase": self.phase()}

    def respond(self, run_id: str, request_id: str, decision: str, expected_version: int) -> dict[str, Any]:
        """Answer of the manager to the proposal (run_id, request_id, expected_version) shown on the screen. Checked and
        applied atomically under the clock lock; an answer that does not match the proposal as it is now is refused
        (ProposalNotFound / ProposalConflict), never redirected to the proposal currently waiting."""
        if decision not in ("approve", "refuse"):
            raise ValueError(f"décision inconnue : {decision!r}")
        with self.lock:
            d = self.day
            if run_id != d.id:
                raise ProposalConflict(f"réponse refusée : elle concerne une autre simulation ({run_id}, simulation en cours "
                                       f"{d.id})")
            if request_id not in d.inbox.requests:
                raise ProposalNotFound(f"proposition inconnue dans cette simulation : {request_id}")
            if d.clock >= d.inbox.deadline(request_id):
                raise ProposalConflict(f"proposition {request_id} expirée à {RD.clock(d.inbox.deadline(request_id))} : "
                                       "elle ne peut plus être approuvée ni refusée")
            current = d.inbox.version(request_id)
            if current != 1:
                raise ProposalConflict(f"proposition {request_id} déjà traitée")
            if expected_version != current:
                raise ProposalConflict(f"version {expected_version} de {request_id} différente de la version courante {current}")
            pending = d.agent.pending_request
            if d.finished or pending is None or pending.request_id != request_id:
                raise ProposalConflict(f"proposition {request_id} n'est plus en attente")
            d.inbox.respond(request_id, {"approve": APPROVE, "refuse": REJECT}[decision], d.clock)
            d.agent.advance_time(d.clock)  # applied now: an approved restriction starts at the time of the answer
            iv = d.intervention_view()
            return {"run_id": run_id, "request_id": request_id, "decision": decision, "version": d.inbox.version(request_id),
                    "answered_at": RD.clock(d.clock), "intervention_id": None if iv is None else iv["id"]}

    def cancel_intervention(self, run_id: str, intervention_id: str) -> dict[str, Any]:
        """The manager ends the intervention shown on the screen (run_id, intervention_id) before its scheduled end."""
        with self.lock:
            d = self.day
            if run_id != d.id:
                raise ProposalConflict(f"annulation refusée : elle concerne une autre simulation ({run_id})")
            if d.finished:
                raise ProposalConflict("la journée est terminée")
            try:
                d.agent.cancel_intervention(intervention_id, d.clock)
            except LookupError as exc:
                raise ProposalConflict(str(exc)) from exc
            return {"run_id": run_id, "intervention_id": intervention_id, "cancelled_at": RD.clock(d.clock)}

    # ---------------------------------------------------------------------------------------------- clock
    def start_clock(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="live-clock", daemon=True)
            self._thread.start()

    def stop_clock(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            try:
                if self.paused or self.failure is not None:
                    self.last_progress = time.monotonic()  # not expected to move: never reported as stalled
                    continue
                if self.day.finished and self.finished_at is not None and time.monotonic() - self.finished_at < END_OF_DAY_SECONDS:
                    continue
                if self.day.finished and not self.chain:
                    continue
                rate = SIM_MIN_PER_SEC_INBOX if self.day.pending() else SIM_MIN_PER_SEC * self.speed
                self.tick(rate * TICK_SECONDS)
            except Exception as exc:  # noqa: BLE001 - the clock thread never dies silently: the day is marked FAILED
                with self.lock:
                    self._fail(exc)

    # ---------------------------------------------------------------------------------------------- views
    def state(self) -> dict[str, Any]:
        with self.lock:
            d = self.day
            return {"agency": "Ozone Voyages Contact Centre", "date": d.date.isoformat(), "day_title": d.title,
                    "clock": d.state()["clock"], "day_number": self.index + 1, "status_code": d.agent.mode.value,
                    "status": STATUS[d.agent.mode.value], "day_closed": d.finished, "paused": self.paused,
                    "kpis": d.kpis(), "inbox": d.pending(), "speed": self.speed, "chained": self.chain,
                    "sante": self.health()}

    def days(self) -> list[LiveDay]:
        return self.history + [self.day]
