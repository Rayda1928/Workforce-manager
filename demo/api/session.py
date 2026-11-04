"""One steppable demo day: the exact loop of agent.evaluation.run_agent_day, advanced N simulated minutes at a time.

Same objects, same order of calls as run_agent_day (and therefore demo/run_demo.py). Two demo-only additions, both
inert unless used: a live manager (ExternalManager; the day pauses while a proposal waits for an answer) and a
simulated PPO outage (FlakyPolicy raises inside predict, so the agent's own TECHNICAL_FALLBACK path runs).
Read-only use of src/: nothing there is modified.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO.parent / "src"))
sys.path.insert(0, str(DEMO))

import run_demo as RD  # noqa: E402
from api import model_v3 as V3  # noqa: E402

from callverse_workforce.agent import evaluation as AE  # noqa: E402
from callverse_workforce.agent.actions import V1_1_REGISTRY  # noqa: E402
from callverse_workforce.agent.config import SupervisionConfig  # noqa: E402
from callverse_workforce.agent.executor import RoutingExecutor, simulation_handlers  # noqa: E402
from callverse_workforce.agent.manager import APPROVE, REJECT, ExternalManager, SimulatedManager  # noqa: E402
from callverse_workforce.agent.perception import SimulationPerception, public_context_from  # noqa: E402
from callverse_workforce.agent.routing_policy import PPOPolicy, RulePolicyAdapter  # noqa: E402
from callverse_workforce.agent.workforce_manager import WorkforceManagerAgent  # noqa: E402
from callverse_workforce.baselines.metrics import policy_day_metrics  # noqa: E402
from callverse_workforce.phase_d.grid import MIXTURE_CELLS  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e.scenarios import FAMILIES, DaySpec  # noqa: E402
from callverse_workforce.seeds import PPO_E1_DEV_SEEDS  # noqa: E402
from callverse_workforce.tracing.summary import summarize  # noqa: E402
from callverse_workforce.twin.environment import RoutingEnvironment  # noqa: E402

ALLOWED_SEEDS = frozenset(RD.DEMO_SEEDS) | frozenset(PPO_E1_DEV_SEEDS)  # demo seeds + already-opened E.1 DEV days
PROTECTED_RANGES = ((2000, 2999), (3500, 3769), (4000, 4089))  # final test / V2 reserve, Phase F TEST, V2 headroom
POLICIES = ("agent", "ppo", "rule")
MANAGER_MODES = ("simulated", "live")
SAMPLE_EVERY = 5.0  # minutes between chart samples
NOTE = ("One illustrative day. The validated evidence is the pre-registered final test V1.1 (240 days) "
        "and the Phase F and V2 verdicts.")


class SeedRefused(ValueError):
    pass


def check_seed(seed: int) -> None:
    for lo, hi in PROTECTED_RANGES:
        if lo <= seed <= hi:
            raise SeedRefused(f"seed {seed} is in the protected range {lo}-{hi}; it is never used by the demo")
    if seed not in ALLOWED_SEEDS:
        raise SeedRefused(f"seed {seed} not allowed; use 9000-9099 (demo) or 1681-1760 (already-opened E.1 DEV days)")


class FlakyPolicy:
    """Delegates to the frozen policy; raises during a demo outage so the agent's TECHNICAL_FALLBACK path runs."""

    def __init__(self, inner, clock) -> None:
        self.inner, self.clock = inner, clock
        self.fail_until = float("-inf")

    def load(self) -> None:
        self.inner.load()

    def reset(self) -> None:
        self.inner.reset()

    def get_policy_metadata(self):
        return self.inner.get_policy_metadata()

    def predict(self, state, observation, mask) -> str:
        if self.clock() < self.fail_until:
            raise RuntimeError("simulated PPO outage (demo button)")
        return self.inner.predict(state, observation, mask)


def frozen_inputs() -> tuple[str, dict, SupervisionConfig]:
    """(PPO V3 checkpoint, frozen RulePolicy parameters used by the supervisor's prudence / fallback, frozen Phase F
    supervision config). V3.checkpoint() raises ModelUnavailable instead of falling back to another model."""
    return (V3.checkpoint(), RD.load(RD.V11_FROZEN)["frozen"]["RulePolicy"],
            SupervisionConfig(**RD.load(RD.SELECTION)["selected_config"]))


class DemoSession:
    def __init__(self, family: str, seed: int, cell: int = 0, policy: str = "agent", manager: str = "simulated",
                 mechanism_policy=None, prudence: str = "rule") -> None:
        """mechanism_policy: tests only, a controlled stub policy (RoutingPolicyAdapter) to exercise a supervisor path that
        PPO V3 never triggers on the demo days (manager approval); never used by the dashboard, which always runs PPO V3."""
        check_seed(seed)
        if family not in FAMILIES or policy not in POLICIES or manager not in MANAGER_MODES or not 0 <= cell < len(MIXTURE_CELLS):
            raise ValueError("invalid family / policy / manager mode / cell")
        self.id = uuid.uuid4().hex[:8]
        self.lock = threading.Lock()
        self.family, self.seed, self.cell, self.policy_kind, self.manager_mode = family, seed, cell, policy, manager
        model, self.rule_params, sel = frozen_inputs()
        self.cfg = sel if policy == "agent" else SupervisionConfig(enabled=False)
        self.day = DaySpec(family, MIXTURE_CELLS[cell], seed)
        # --- identical to run_agent_day ---
        live_cfg = EV._config(RD.BASE_PATH, self.day)
        base = AE._base(RD.BASE_PATH)
        self.env = RoutingEnvironment(live_cfg)
        self.dp = self.env.reset(seed)
        public = public_context_from(live_cfg, base)
        self.perception = SimulationPerception(self.env, public)
        self.manager = (SimulatedManager(self.cfg.manager, self.cfg.g_min, self.cfg.approval_delay_minutes)
                        if manager == "simulated" else ExternalManager())
        self.now = 0.0
        V3.model()  # loads and checks PPO V3 (SHA-256, 43-D observation, 4 actions) or raises ModelUnavailable
        inner = PPOPolicy(model, name=V3.POLICY_ID) if policy != "rule" else RulePolicyAdapter(self.rule_params)
        if mechanism_policy is not None:
            inner = mechanism_policy
        self.flaky = FlakyPolicy(inner, lambda: self.now)
        self.agent = WorkforceManagerAgent(self.flaky, RulePolicyAdapter(self.rule_params), self.cfg, public, base, self.manager,
                                           day_seed=seed, whatif_cache=None, keep_decision_records=True,
                                           prudence=prudence)
        if policy != "rule" and mechanism_policy is None and self.agent.ppo_unhealthy:  # never a silent RulePolicy day presented as PPO
            raise V3.ModelUnavailable(f"PPO V3 non chargé par l'agent : {self.agent.engine.last_error}")
        self.executor = RoutingExecutor(V1_1_REGISTRY, simulation_handlers(V1_1_REGISTRY, self.env))
        self.horizon = live_cfg.scenario.horizon_minutes
        self.actions: list[str] = []
        self.clock = 0.0
        self.finished = False
        self.metrics: dict[str, Any] | None = None
        self.result = None  # SimulationResult (ground truth) once the day is over
        self.abandonments: list[float] = []
        self.series: list[dict[str, Any]] = []
        self.next_sample = 0.0
        self.outages: list[tuple[float, float]] = []
        self.answered: set[str] = set()

    # ------------------------------------------------------------------------------------------------
    @property
    def paused_for_manager(self) -> bool:
        req = self.agent.pending_request  # stays set until the agent's next route() polls the answer
        return self.manager_mode == "live" and req is not None and req.request_id not in self.answered and not self.finished

    def _observe(self) -> None:
        events = self.perception.new_events()
        self.abandonments += [e.timestamp for e in events if e.event_type == "ABANDONMENT"]
        self.agent.observe(events)

    def step(self, minutes: float) -> dict[str, Any]:
        target = self.clock + max(0.0, float(minutes))
        while self.dp is not None:
            if self.paused_for_manager or self.dp.timestamp >= target:
                break
            self._observe()
            self.now = self.dp.timestamp
            out = self.agent.route(self.perception.percept(self.dp))
            self.actions.append(out.action)
            self.dp = self.executor.execute(out.action).next_decision
            self._sample()
        if self.dp is None and not self.finished:
            self._observe()
            result = self.env.result()
            result.metrics = summarize(result)
            self.result = result
            self.metrics = policy_day_metrics(result)
            self.finished = True
        self.clock = self.horizon if self.finished else (self.now if self.paused_for_manager else target)
        return self.state()

    def _sample(self) -> None:
        while self.now >= self.next_sample:
            obs = self.agent.memory.last_percept.observation
            n = len(self.actions)
            ab30 = sum(1 for t in self.abandonments if t >= self.now - 30.0)
            self.series.append({"t": self.next_sample, "clock": RD.clock(self.next_sample),
                                "human_queue": int(obs.human_queue_size), "oldest_human_wait": float(obs.oldest_human_wait),
                                "abandonments_30min": ab30, "abandonments_total": len(self.abandonments),
                                "ai_failure_rate": float(obs.recent_ai_failure_rate),
                                "share_ai": self.actions.count("AI") / n, "share_human": self.actions.count("HUMAN") / n,
                                "reward": self.cumulative_reward()})
            self.next_sample += SAMPLE_EVERY

    def cumulative_reward(self) -> float:
        if self.metrics is not None:
            return float(self.metrics["total_reward"])
        return float(self.env.pre_decision_reward.total + sum(t.reward for t in self.env.transitions))

    def label(self, used: str) -> str:
        return "RulePolicy" if self.policy_kind == "rule" and used == "PPO" else used

    # ------------------------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        obs = self.agent.memory.last_percept.observation if self.agent.memory.last_percept else None
        kp = (lambda f: float(getattr(obs, f)) if obs is not None else 0.0)
        req = self.agent.pending_request
        return {"session_id": self.id, "family": self.family, "seed": self.seed, "cell": self.day.cell.cell_id,
                "policy": self.policy_kind, "manager_mode": self.manager_mode,
                "t": self.clock, "clock": RD.clock(self.clock), "finished": self.finished,
                "agent_state": self.agent.mode.value, "active_policy": self.label(self.agent.status()["active_policy"]),
                "cumulative_reward": self.cumulative_reward(), "decisions": len(self.actions),
                "routed_by": {self.label(k): v for k, v in self.agent.routed_by.items()},
                "kpis": {"human_queue": int(kp("human_queue_size")), "oldest_human_wait": kp("oldest_human_wait"),
                         "human_utilization": kp("human_utilization"), "ai_failure_rate": kp("recent_ai_failure_rate"),
                         "abandonment_rate": kp("recent_abandonment_rate"), "abandonments_total": len(self.abandonments)},
                "paused_for_manager": self.paused_for_manager,
                "pending_request": None if req is None else {"request_id": req.request_id, "sent": RD.clock(req.sent_t),
                                                             "recommendation": req.recommendation,
                                                             "estimated_gain": req.estimated_gain},
                "ppo_outage_until": RD.clock(self.flaky.fail_until) if self.flaky.fail_until > self.now else None,
                "action_hash": hashlib.sha256("|".join(self.actions).encode()).hexdigest() if self.finished else None}

    def decisions(self, last: int = 20) -> list[dict[str, Any]]:
        recs = self.agent.memory.records("DecisionRecord", limit=max(1, last))
        return [{"t": r["t"], "clock": RD.clock(r["t"]), "contact_id": r["contact_id"], "decision_type": r["decision_type"],
                 "action": r["action"], "policy_used": self.label(r["policy_used"]), "mode": r["mode"], "guardrail": r["guardrail"]}
                for r in recs]

    def alerts(self) -> list[dict[str, Any]]:
        mem = self.agent.memory
        by = lambda kind, key: {r[key]: r for r in mem.records(kind)}
        wi, rec = by("WhatIfRecord", "emergency_id"), by("RecommendationRecord", "emergency_id")
        expl, req = by("ExplanationRecord", "ref"), by("ManagerRequest", "emergency_id")
        resp, canc = by("ManagerResponse", "request_id"), by("ManagerRequestCancelled", "request_id")
        out = []
        for e in mem.records("EmergencyRecord"):
            eid = e["emergency_id"]
            w, r = wi.get(eid), rec.get(eid)
            q = req.get(eid)
            status = "KEEP_PPO (no request)" if r is not None and q is None else "analysing"
            if q is not None:
                rid = q["request_id"]
                status = (f"manager {resp[rid]['decision']}" if rid in resp else "cancelled (technical fallback)" if rid in canc
                          else "waiting for manager")
            out.append({"type": "EMERGENCY", "t": e["t"], "clock": RD.clock(e["t"]), "trigger": e["trigger"],
                        "observed": e["observed"], "threshold": e["threshold"],
                        "whatif": None if w is None else {"k": w["k"], "horizon": w["horizon"], "estimated_gain": w["estimated_gain"],
                                                          "share_positive": w["share_positive"], "t80_lower": w["t80_lower"]},
                        "recommendation": None if r is None else r["recommendation"],
                        "explanation": expl[r["rec_id"]]["text"] if r is not None and r["rec_id"] in expl else None,
                        "request_id": None if q is None else q["request_id"], "status": status})
        for f in mem.records("TechnicalFallbackEvent"):
            out.append({"type": "TECHNICAL", "t": f["t"], "clock": RD.clock(f["t"]), "trigger": f"technical fallback {f['phase']}",
                        "explanation": f.get("error") or "PPO healthy again: automatic return to PPO", "status": f["phase"]})
        return sorted(out, key=lambda a: a["t"])

    def respond(self, decision: str) -> dict[str, Any]:
        if self.manager_mode != "live":
            raise PermissionError("manager answers are only accepted in live mode")
        req = self.agent.pending_request
        if req is None or req.request_id in self.answered:
            raise LookupError("no pending proposal")
        self.answered.add(req.request_id)
        self.manager.respond(req.request_id, {"approve": APPROVE, "refuse": REJECT}[decision], self.now)
        return {"request_id": req.request_id, "decision": decision, "answered_at": RD.clock(self.now)}

    def fail_ppo(self, minutes: float) -> dict[str, Any]:
        if self.policy_kind == "rule":
            raise PermissionError("the RulePolicy session has no PPO to fail")
        start = self.dp.timestamp if self.dp is not None else self.now
        self.flaky.fail_until = start + float(minutes)
        self.outages.append((start, self.flaky.fail_until))
        return {"outage_from": RD.clock(start), "outage_until": RD.clock(self.flaky.fail_until)}

    def own_row(self) -> dict[str, Any] | None:
        if self.metrics is None:
            return None
        return {k: self.metrics[k] for k in ("total_reward", "resolution_rate_instance", "abandonment_rate", "online_wait_p90")}


_COMPARISON: dict[tuple, list[dict[str, Any]]] = {}


def comparison(day: DaySpec) -> list[dict[str, Any]]:
    """Same day, same customers: the four reference runs of run_demo.py (cached per day)."""
    key = (day.family, day.cell.cell_id, day.seed)
    if key not in _COMPARISON:
        model, rule, cfg = frozen_inputs()
        rows = [("Agent (PPO + supervisor, simulated manager)", AE.run_agent_day(day, model, cfg, rule, RD.BASE_PATH)),
                ("PPO alone", AE.run_agent_day(day, model, SupervisionConfig(enabled=False), rule, RD.BASE_PATH)),
                ("RulePolicy", RD.baseline_row("RulePolicy", "rule", ("RulePolicy", rule), day)),
                ("AI-first", RD.baseline_row("AIFirst", "rule", ("AIFirstPolicy", {}), day))]
        _COMPARISON[key] = [{"policy": n} | {k: r[k] for k in ("total_reward", "resolution_rate_instance", "abandonment_rate",
                                                                "online_wait_p90")} for n, r in rows]
    return _COMPARISON[key]
