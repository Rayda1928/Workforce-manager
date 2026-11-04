"""Six défauts du Workforce Manager (reports/workforce_manager_bugfix_report.md) : tests de reproduction écrits AVANT les
corrections, puis gardés comme non-régression.

Réel : Digital Twin SimPy, PPO V3 réel (checkpoint vérifié), superviseur Phase F gelé, API FastAPI. Les seules
injections sont des pannes explicites (une méthode remplacée par une fonction qui lève) et la politique factice
FixedActionStub (masques). Le circuit d'approbation utilise depuis la réintégration du HITL une proposition naturelle de
PPO V3 sur la journée DEV isolée 9001 avec un seuil de gain de test (hil_days.py ; rapport
reports/hitl_reintegration_validation.md). Seeds de démonstration / DEV uniquement (9001 isolée, 9010, 9015)."""

from __future__ import annotations

import math
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.live as L  # noqa: E402
import product.server as server  # noqa: E402
from callverse_workforce.agent.config import SupervisionConfig  # noqa: E402
from callverse_workforce.agent.emergency import EmergencyDetector  # noqa: E402
from callverse_workforce.agent import guardrails as G  # noqa: E402
from callverse_workforce.domain.action_mask import ActionMask  # noqa: E402
from callverse_workforce.domain.enums import RoutingAction  # noqa: E402
from callverse_workforce.twin.digital_twin import InvalidActionError  # noqa: E402

# absente avant la correction : les tests concernés échouent alors (exception d'origine), au lieu de bloquer la collecte
RoutingFailure = getattr(G, "RoutingFailure", type("RoutingFailureAbsente", (Exception,), {}))
from product.live import LiveDay, LiveOperations  # noqa: E402
from stub_policy import FixedActionStub  # noqa: E402
from hil_days import proposal_day  # noqa: E402

ACTIONS = ("AI", "HUMAN", "WAIT", "CALLBACK")


def boom(*_a, **_k):
    raise RuntimeError("panne injectée")


def executed(day) -> list:
    """Décisions réellement exécutées par le simulateur (journal brut)."""
    return [e for e in day.env.twin.events.records if e.event_type.value == "ROUTING_DECISION"]


def assert_no_duplicate_and_consistent(day) -> None:
    ex = executed(day)
    ids = [e.decision_id for e in ex]
    assert len(ids) == len(set(ids)), "une décision a été exécutée deux fois"
    assert len(ex) == len(day.actions) == len(day.agent.memory.records("DecisionRecord"))


def assert_actions_within_masks(day) -> None:
    """Chaque action exécutée appartient au masque du simulateur ET au masque métier recalculé (masque effectif)."""
    recs = day.agent.memory.records("DecisionRecord")
    for e, p, r in zip(executed(day), day.percepts, recs):
        a = e.data["action"].value if hasattr(e.data["action"], "value") else e.data["action"]
        assert e.data["mask"][a], f"{a} interdit par le masque du simulateur"
        assert r["action"] == a and p["mask"][ACTIONS.index(a)]


def ops_with(day) -> tuple[LiveOperations, TestClient]:
    ops = LiveOperations()
    ops.day = day
    ops.paused = False
    server.LIVE = ops
    return ops, TestClient(server.app)


# ================================================================================================ BUG 1
def test_bug1_supervisor_exception_does_not_stop_routing():
    day = LiveDay(0, 9010, "NORMAL", 0)
    day.agent.tools.get_kpis = boom  # le superviseur échoue à chaque contrôle
    day.step(120)  # 08:00 -> 10:00 : 8 contrôles prévus
    assert day.clock == 120 and not day.finished
    fails = day.agent.memory.records("SupervisionFailure")
    assert len(fails) >= 7 and "panne injectée" in fails[-1]["error"]
    st = day.agent.status()
    assert st["supervision"]["degraded"] and st["supervision"]["errors"] == len(fails)
    assert {r["policy_used"] for r in day.agent.memory.records("DecisionRecord")} == {"PPO"}  # le routage continue
    assert_no_duplicate_and_consistent(day)


def test_bug1_ppo_exception_uses_the_authorised_fallback():
    day = LiveDay(0, 9010, "NORMAL", 0)
    day.step(30)
    day.flaky.fail_until = day.now + 20  # panne PPO (FlakyPolicy lève dans predict)
    day.step(40)
    used = [r["policy_used"] for r in day.agent.memory.records("DecisionRecord")]
    assert "RULE_TECH_FALLBACK" in used and used[-1] == "PPO"  # secours puis retour à PPO
    assert day.agent.memory.records("TechnicalFallbackEvent")
    assert_no_duplicate_and_consistent(day)
    assert_actions_within_masks(day)


def test_bug1_fallback_exception_is_an_explicit_routing_failure():
    day = LiveDay(0, 9010, "NORMAL", 0)
    day.step(30)
    n = len(executed(day))
    day.flaky.fail_until = day.now + 10_000  # PPO en panne
    day.agent.fallback.predict = boom  # et le secours aussi
    with pytest.raises(RoutingFailure):
        day.step(10)
    assert len(executed(day)) == n  # aucune action choisie arbitrairement, rien d'exécuté
    assert day.agent.memory.records("RoutingFailure")
    assert_no_duplicate_and_consistent(day)


def test_bug1_ppo_and_fallback_failing_mark_the_live_day_failed_without_duplicates():
    day = LiveDay(0, 9010, "NORMAL", 0)
    ops, client = ops_with(day)
    ops.tick(30)
    day.flaky.fail_until = day.now + 10_000
    day.agent.fallback.predict = boom
    ops.tick(10)  # ne lève pas : l'échec est capturé et exposé
    n = len(executed(day))
    s = client.get("/live/state").json()["sante"]
    assert s["etat"] == "FAILED" and "RoutingFailure" in s["erreur"]
    assert client.get("/biz/overview").json()["sante"]["etat"] == "FAILED"
    ops.tick(30)  # une journée en échec ne reprend pas : aucune décision rejouée ni dupliquée
    client.post("/live/resume")
    ops.tick(30)
    assert len(executed(day)) == n
    assert_no_duplicate_and_consistent(day)


def test_bug1_clock_exception_is_captured_and_exposed(monkeypatch):
    monkeypatch.setattr(L, "TICK_SECONDS", 0.01)
    day = LiveDay(0, 9010, "NORMAL", 0)
    ops, client = ops_with(day)
    day.step = boom  # l'horloge rencontre une exception
    ops.start_clock()
    try:
        deadline = time.monotonic() + 5
        while client.get("/live/state").json()["sante"]["etat"] != "FAILED" and time.monotonic() < deadline:
            time.sleep(0.02)
        s = client.get("/live/state").json()["sante"]  # l'API répond et signale l'échec
        assert s["etat"] == "FAILED" and "panne injectée" in s["erreur"] and s["horloge_active"]
        assert ops._thread.is_alive()  # le thread d'horloge n'est pas mort silencieusement
    finally:
        ops.stop_clock()


def test_bug1_stalled_clock_is_detected(monkeypatch):
    monkeypatch.setattr(L, "TICK_SECONDS", 0.01)
    monkeypatch.setattr(L, "STALL_SECONDS", 0.3)
    day = LiveDay(0, 9010, "NORMAL", 0)
    ops, client = ops_with(day)
    ops.start_clock()
    try:
        time.sleep(0.2)
        assert client.get("/live/state").json()["sante"]["progression_bloquee"] is False
        day.step = lambda minutes: day.state()  # l'horloge tourne mais la simulation n'avance plus
        time.sleep(0.8)
        s = client.get("/live/state").json()["sante"]
        assert s["etat"] == "RUNNING" and s["progression_bloquee"] is True
    finally:
        ops.stop_clock()


def test_bug1_states_running_paused_completed():
    day = LiveDay(0, 9010, "NORMAL", 0)
    ops, client = ops_with(day)
    ops.started = True
    assert client.get("/live/state").json()["sante"]["etat"] == "RUNNING"
    ops.paused = True
    assert client.get("/live/state").json()["sante"]["etat"] == "PAUSED"
    ops.paused = False
    day.step(10_000)
    assert client.get("/live/state").json()["sante"]["etat"] == "COMPLETED"


# ================================================================================================ BUG 2
@pytest.fixture()
def approval_day():
    # proposition naturelle avec PPO V3 réel (journée DEV isolée 9001, seuil de gain de test, voir hil_days.py) : depuis la
    # réintégration du HITL, le what-if évalue la restriction de l'IA et le stub n'obtient plus de proposition sur 9004
    day = proposal_day()
    ops, client = ops_with(day)
    return day, ops, client


def body(card, decision="approve", **kw):
    return {"run_id": card["run_id"], "request_id": card["request_id"], "decision": decision,
            "expected_version": card["version"]} | kw


def test_bug2_valid_approval_and_refusal(approval_day):
    day, ops, client = approval_day
    card = day.pending()
    assert card["run_id"] == day.id and card["version"] == 1
    r = client.post("/live/manager", json=body(card))
    assert r.status_code == 200 and r.json()["request_id"] == card["request_id"]
    day.step(3)
    assert day.agent.mode.value == "TEMPORARY_PRUDENCE"
    # la restriction appliquée est celle de la proposition approuvée
    start = [p for p in day.agent.memory.records("PrudencePeriod") if p["phase"] == "start"][-1]
    assert start["request_id"] == card["request_id"]


def test_bug2_valid_refusal():
    day = proposal_day()
    ops, client = ops_with(day)
    card = day.pending()
    assert client.post("/live/manager", json=body(card, "refuse")).status_code == 200
    day.step(3)
    assert day.agent.mode.value == "NORMAL_PPO"
    assert day.agent.memory.records("ManagerResponse")[-1]["request_id"] == card["request_id"]


def test_bug2_duplicate_wrong_ids_and_unknown_answers_are_rejected(approval_day):
    day, ops, client = approval_day
    card = day.pending()
    assert client.post("/live/manager", json={"decision": "approve"}).status_code == 422  # identifiants obligatoires
    assert client.post("/live/manager", json=body(card, run_id="autre-run")).status_code == 409
    assert client.post("/live/manager", json=body(card, request_id="Q999")).status_code == 404  # inconnue / future
    assert client.post("/live/manager", json=body(card, expected_version=2)).status_code == 409  # version future
    assert client.post("/live/manager", json=body(card, expected_version=0)).status_code == 409
    assert client.post("/live/manager", json=body(card, decision="peut-être")).status_code == 422
    assert day.pending() is not None  # aucune de ces réponses n'a été appliquée
    assert client.post("/live/manager", json=body(card)).status_code == 200
    assert client.post("/live/manager", json=body(card)).status_code == 409  # doublon
    assert client.post("/live/manager", json=body(card, "refuse")).status_code == 409


def test_bug2_expired_proposal_cannot_be_approved(approval_day):
    day, ops, client = approval_day
    card = day.pending()
    deadline = day.inbox.deadline(card["request_id"])
    while day.now < deadline:  # le responsable n'a pas répondu dans les 5 min : la proposition expire
        day.step(1)
    r = client.post("/live/manager", json=body(card))
    assert r.status_code == 409 and "expir" in r.json()["detail"]


def test_bug2_stale_answer_to_a_never_applies_to_b(approval_day):
    day, ops, client = approval_day
    a = day.pending()
    while day.pending() is None or day.pending()["request_id"] == a["request_id"]:  # A expire, B arrive
        day.step(5)
        assert not day.finished
    b = day.pending()
    assert b["request_id"] != a["request_id"]
    r = client.post("/live/manager", json=body(a))  # ancienne interface : réponse à A
    assert r.status_code == 409
    assert day.pending()["request_id"] == b["request_id"] and b["request_id"] not in day.inbox.answers  # B intacte
    assert client.post("/live/manager", json=body(day.pending())).status_code == 200


def test_bug2_concurrent_approvals_only_one_applies(approval_day):
    day, ops, client = approval_day
    card = day.pending()
    codes: list[str] = []
    barrier = threading.Barrier(4)

    def answer():  # appel direct du backend depuis 4 threads (validation + modification sous le même verrou)
        barrier.wait()
        try:
            ops.respond(card["run_id"], card["request_id"], "approve", card["version"])
            codes.append("ok")
        except LookupError:
            codes.append("refus")

    threads = [threading.Thread(target=answer) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == ["ok", "refus", "refus", "refus"]
    # la réponse valide est appliquée immédiatement (file _person -> answers) : une seule réponse, une seule activation
    assert not day.inbox._person and day.inbox.answers[card["request_id"]].profile == "manager (dashboard)"
    assert len(day.agent.memory.records("ManagerResponse")) == 1
    assert [e["event"] for e in day.agent.memory.records("InterventionEvent")] == ["activated"]


def test_bug2_agent_core_ignores_a_response_for_another_proposal():
    day = proposal_day()
    pending = day.agent.pending_request
    from callverse_workforce.agent.manager import ManagerDecision

    day.inbox._person.append(ManagerDecision("Q000", "APPROVE", day.now, "manager (dashboard)"))  # réponse étrangère
    day.step(2)  # avant l'échéance de la proposition (5 min) : aucune autre réponse possible
    assert day.agent.pending_request is pending and day.agent.mode.value == "WAITING_MANAGER_APPROVAL"
    assert day.agent.memory.records("ManagerResponseRejected")[-1]["request_id"] == "Q000"


# ================================================================================================ BUG 3
def test_bug3_supervisor_reads_the_current_observation():
    day = LiveDay(5, 9015, "HUMAN_SHORTAGE", 0)  # files et effectifs qui varient brutalement
    seen = []
    real = day.agent.tools.get_kpis

    def spy(now):
        k = real(now)
        seen.append((now, day.agent.memory.last_percept.timestamp, k["human_queue_size"], k["human_utilization"]))
        return k

    day.agent.tools.get_kpis = spy
    day.step(600)
    by_t = {p["t"]: p["obs"] for p in day.percepts}
    assert seen
    for now, obs_t, queue, util in seen:
        assert obs_t == now  # observation de l'instant du contrôle, pas la précédente
        assert queue == by_t[now]["human_queue_size"] and util == by_t[now]["human_utilization"]
    snaps = day.agent.memory.records("SupervisionSnapshot")
    assert all(s["observation_t"] == s["t"] for s in snaps)


def test_bug3_previous_observation_differs_from_current():
    """Garde-fou du test précédent : il existe bien des contrôles où l'observation précédente différait."""
    day = LiveDay(5, 9015, "HUMAN_SHORTAGE", 0)
    day.step(600)
    ts = [p["t"] for p in day.percepts]
    diff = 0
    for s in day.agent.memory.records("SupervisionSnapshot"):
        i = ts.index(s["t"])
        if i and day.percepts[i - 1]["obs"]["human_queue_size"] != day.percepts[i]["obs"]["human_queue_size"]:
            diff += 1
    assert diff > 0


# ================================================================================================ BUG 4
def forbid(day, *actions):
    """Masque métier recalculé qui interdit ces actions (le masque du simulateur, lui, peut les autoriser)."""
    real = day.agent.tools.get_action_mask

    def get(policy_version, decision_type, observation):
        m = real(policy_version, decision_type, observation)
        # SimpleNamespace : un masque recalculé peut aussi être vide (ActionMask refuserait de le construire)
        return SimpleNamespace(valid=tuple(ok and a not in actions for a, ok in zip(ACTIONS, m.valid)), reasons=dict(m.reasons))

    day.agent.tools.get_action_mask = get


def test_bug4_ai_allowed_by_one_mask_forbidden_by_the_other_is_never_executed():
    day = LiveDay(0, 9010, "NORMAL", 0, mechanism_policy=FixedActionStub("AI"))
    forbid(day, "AI")
    day.step(60)
    acts = [r["action"] for r in day.agent.memory.records("DecisionRecord")]
    assert acts and "AI" not in acts
    assert day.agent.memory.records("MaskMismatch")  # incident tracé
    assert_no_duplicate_and_consistent(day)


def test_bug4_single_allowed_action():
    day = LiveDay(0, 9010, "NORMAL", 0)  # PPO V3 réel
    forbid(day, "AI", "WAIT", "CALLBACK")
    day.step(30)
    assert {r["action"] for r in day.agent.memory.records("DecisionRecord")} == {"HUMAN"}


def test_bug4_empty_effective_mask_is_an_explicit_failure():
    day = LiveDay(0, 9010, "NORMAL", 0)
    forbid(day, *ACTIONS)  # plus aucune action autorisée
    n = len(executed(day))
    with pytest.raises(RoutingFailure):
        day.step(5)
    assert len(executed(day)) == n
    rec = day.agent.memory.records("RoutingFailure")[-1]
    assert "masque effectif vide" in rec["error"]


def test_bug4_fallback_respects_the_restrictive_mask():
    day = LiveDay(0, 9010, "NORMAL", 0)
    day.flaky.fail_until = day.now + 10_000  # PPO en panne : secours technique (RulePolicy)
    forbid(day, "AI")
    day.step(60)
    recs = day.agent.memory.records("DecisionRecord")
    assert {r["policy_used"] for r in recs} == {"RULE_TECH_FALLBACK"} and "AI" not in {r["action"] for r in recs}


def test_bug4_prudence_period_respects_the_restrictive_mask(approval_day):
    day, ops, client = approval_day
    assert client.post("/live/manager", json=body(day.pending())).status_code == 200
    forbid(day, "AI")
    day.step(30)
    prud = [r for r in day.agent.memory.records("DecisionRecord") if "final_mask" in r]  # sous l'intervention approuvée
    assert prud and "AI" not in {r["action"] for r in prud}
    assert not any(r["final_mask"][0] for r in prud)  # la restriction ne réautorise jamais l'IA interdite


def test_bug4_simulator_refuses_a_masked_action_at_execution():
    """Changement de masque entre observation et exécution : le simulateur revérifie l'action contre le masque du point
    de décision et la refuse (dernière barrière, inchangée)."""
    day = LiveDay(0, 9010, "NORMAL", 0)
    dp = day.dp
    masked = next((a for a in RoutingAction if not dp.action_mask.is_valid(a)), None)
    if masked is None:
        tight = ActionMask((False, True, False, False))
        with pytest.raises(InvalidActionError):
            day.env.twin.apply_decision(dp.decision_id, RoutingAction.AI, tight)
    else:
        with pytest.raises(InvalidActionError):
            day.env.twin.apply_decision(dp.decision_id, masked, dp.action_mask)


# ================================================================================================ BUG 5
def kpis(ai=0.0, ab=0.0, q=0.0):
    return {"n_ai_30": 50, "ai_failure_rate_30": ai, "n_arrivals_30": 50, "abandonment_rate_30": ab,
            "human_queue_size": 10, "human_queue_growth": q}


CFG = SupervisionConfig(t_ai=0.6, t_ab=0.15, t_q=0.5, debounce=2, confidence="share60", g_min=10.0)
HI_AI, HI_AB = 0.9, 0.5


def run(seq, eligible=None):
    det = EmergencyDetector(CFG)
    out = []
    for i, k in enumerate(seq):
        em, _ = det.detect(k, 15.0 * (i + 1), True if eligible is None else eligible[i])
        out.append(em and em.trigger)
    return out


def test_bug5_two_consecutive_ai_alerts_fire():
    assert run([kpis(ai=HI_AI), kpis(ai=HI_AI)]) == [None, "AI_FAILURE_RATE"]


def test_bug5_ai_then_abandonment_does_not_fire():
    assert run([kpis(ai=HI_AI), kpis(ab=HI_AB)]) == [None, None]


def test_bug5_abandonment_then_ai_does_not_fire():
    assert run([kpis(ab=HI_AB), kpis(ai=HI_AI)]) == [None, None]


def test_bug5_simultaneous_alerts_fire_on_the_indicator_that_held_twice():
    assert run([kpis(ai=HI_AI, ab=HI_AB), kpis(ai=HI_AI, ab=HI_AB)]) == [None, "AI_FAILURE_RATE"]  # ordre de priorité
    assert run([kpis(ab=HI_AB), kpis(ai=HI_AI, ab=HI_AB)]) == [None, "ABANDONMENT"]


def test_bug5_disappearance_resets_the_indicator():
    assert run([kpis(ai=HI_AI), kpis(), kpis(ai=HI_AI), kpis(ai=HI_AI)]) == [None, None, None, "AI_FAILURE_RATE"]
    assert run([kpis(ai=HI_AI), kpis(ab=HI_AB), kpis(ai=HI_AI)]) == [None, None, None]


def test_bug5_cooldown_blocks_and_resets():
    seq = [kpis(ai=HI_AI)] * 4
    assert run(seq, eligible=[True, False, True, True]) == [None, None, None, "AI_FAILURE_RATE"]


def test_bug5_no_premature_firing_with_debounce_one():
    det = EmergencyDetector(CFG.with_(debounce=1))
    em, _ = det.detect(kpis(ab=HI_AB), 15.0, True)
    assert em is not None and em.trigger == "ABANDONMENT"
    em, _ = det.detect(kpis(), 30.0, True)
    assert em is None


# ================================================================================================ BUG 6
@pytest.mark.parametrize("kw", [
    {"cadence_minutes": 0}, {"cadence_minutes": -15}, {"cadence_minutes": math.nan}, {"cadence_minutes": math.inf},
    {"kpi_window_minutes": 0}, {"horizon_minutes": 0}, {"horizon_minutes": math.nan}, {"horizon_minutes": 20.0},
    {"t_ai": 1.5}, {"t_ai": -0.1}, {"t_ab": math.nan}, {"t_q": -1.0}, {"cooldown_minutes": -1.0},
    {"approval_delay_minutes": -5.0}, {"g_min": math.inf}, {"kpi_window_minutes": 10.0}, {"f_ref": 1.0},
    {"m_lo": 0.0}, {"mean_reversion_minutes": 0.0}, {"n_min_ai": -1},
])
def test_bug6_invalid_configuration_is_refused(kw):
    base = dict(t_ai=0.6, t_ab=0.15, t_q=0.5, debounce=2, confidence="share60", g_min=10.0, f_ref=0.36)
    with pytest.raises(ValueError):
        SupervisionConfig(**(base | kw))


def test_bug6_current_frozen_configuration_is_valid():
    import json

    sel = json.loads((DEMO.parent / "artifacts/phase_f/dev/selection.json").read_text(encoding="utf-8"))["selected_config"]
    assert SupervisionConfig(**sel).cadence_minutes == 15.0
    SupervisionConfig()  # valeurs par défaut
    SupervisionConfig(enabled=False)


def test_bug6_invalid_configuration_is_refused_before_the_simulation_starts(monkeypatch):
    from api import session as S

    real = S.frozen_inputs

    def bad():
        model, rule, cfg = real()
        return model, rule, cfg.__class__(**(cfg.to_dict() | {"cadence_minutes": 0}))

    monkeypatch.setattr(S, "frozen_inputs", bad)
    with pytest.raises(ValueError):
        LiveDay(0, 9010, "NORMAL", 0)
