"""Human-in-the-loop re-integrated (reports/hitl_reintegration_validation.md): PPO V3 -> supervisor -> anomaly -> 16
counterfactual futures -> proposal -> human approval / refusal (run_id + request_id + decision + expected_version) ->
temporary AI restriction on the effective mask -> PPO V3 under the final mask -> automatic expiry.

Real: Digital Twin SimPy, PPO V3 (checksummed checkpoint), detector, what-if, criteria, API, Streamlit page. Proposals
are natural (see hil_days.py: isolated seed 9001 day, test-only g_min); explicit failures are the only injections.
Demo / DEV seeds only (9001 isolated, 9010)."""

from __future__ import annotations

import math
import os
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
sys.path.insert(0, str(DEMO / "tests"))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from callverse_workforce.agent.config import SupervisionConfig  # noqa: E402
from callverse_workforce.agent.emergency import EmergencyDetector  # noqa: E402
from callverse_workforce.agent.guardrails import RoutingFailure  # noqa: E402
from callverse_workforce.agent.intervention import AI_MIN_SCORE, RestrictedPPOPolicy, low_risk, restrict_for_low_risk_ai  # noqa: E402
from callverse_workforce.agent.supervisor import KEEP_PPO, RECOMMEND, SupervisorController  # noqa: E402
from callverse_workforce.domain.action_mask import ActionMask  # noqa: E402
from callverse_workforce.domain.enums import Sensitivity, Urgency  # noqa: E402
import uvicorn  # noqa: E402
from hil_days import G_MIN_TEST, WHATIF_CACHE, proposal_day  # noqa: E402
from product.hil_dev import IsolatedDevDay  # noqa: E402
from product.live import LiveDay, LiveOperations, executed_decisions  # noqa: E402

ACTIONS = ("AI", "HUMAN", "WAIT", "CALLBACK")


def obs(score=0.95, sens=Sensitivity.LOW, urg=Urgency.LOW):
    return SimpleNamespace(ai_resolution_score=score, sensitivity_pred=sens, urgency_pred=urg)


def boom(*_a, **_k):
    raise RuntimeError("panne injectée")


def body(card, decision="approve", **kw):
    return {"run_id": card["run_id"], "request_id": card["request_id"], "decision": decision,
            "expected_version": card["version"]} | kw


def ops_with(day) -> tuple[LiveOperations, TestClient]:
    ops = LiveOperations()
    ops.day, ops.paused = day, False
    server.LIVE = ops
    return ops, TestClient(server.app)


def risky(o: dict) -> bool:
    return not (o["ai_resolution_score"] >= AI_MIN_SCORE and o["sensitivity_pred"] == "LOW" and o["urgency_pred"] != "HIGH")


def run_to_end_of_intervention(ops, day) -> None:
    while day.agent.intervention is not None and not day.finished:
        ops.tick(1.0)


@pytest.fixture()
def proposal():
    day = proposal_day()
    ops, client = ops_with(day)
    return day, ops, client


@pytest.fixture()
def approved(proposal):
    day, ops, client = proposal
    card = day.pending()
    n0 = len(day.agent.memory.records("DecisionRecord"))
    r = client.post("/live/manager", json=body(card))
    assert r.status_code == 200, r.text
    return day, ops, client, card, n0, r.json()


# ================================================================================================ 1-5 detection, what-if
def test_01_no_problem_no_proposal():
    day = LiveDay(0, 9010, "NORMAL", 0)  # journée DEV : aucune alerte avant 12:00 (rejeu des 90 journées)
    day.step(240)
    m = day.agent.memory
    assert m.records("SupervisionSnapshot") and not m.records("EmergencyRecord")
    assert not m.records("WhatIfRecord") and not m.records("ManagerRequest") and day.pending() is None
    assert {r["policy_used"] for r in m.records("DecisionRecord")} == {"PPO"} and day.agent.intervention is None


def test_02_isolated_alert_no_premature_proposal():
    det = EmergencyDetector(SupervisionConfig(**_frozen()))  # debounce 2 (configuration gelée)
    high = {"ai_failure_rate_30": 0.9, "n_ai_30": 30, "abandonment_rate_30": 0.0, "n_arrivals_30": 30, "human_queue_growth": 0.0,
            "human_queue_size": 0}
    low = high | {"ai_failure_rate_30": 0.1}
    em, hits = det.detect(high, 15.0, True)
    assert em is None and hits  # 1 contrôle au-dessus du seuil : pas d'urgence (debounce 2)
    em, _ = det.detect(low, 30.0, True)
    assert em is None
    em, _ = det.detect(high, 45.0, True)
    assert em is None  # la série a été remise à zéro : toujours pas d'urgence, donc ni what-if ni proposition


def test_03_persistent_anomaly_runs_the_16_future_counterfactual(proposal):
    day, *_ = proposal
    m = day.agent.memory
    em = m.records("EmergencyRecord")
    wi = m.records("WhatIfRecord")
    assert em and len(wi) == len(em)  # chaque urgence (debounce atteint) est évaluée
    assert all(w["k"] == 16 and len(w["diffs"]) == 16 for w in wi)
    assert all(e["debounce"] >= day.cfg.debounce for e in em)


def test_04_insufficient_gain_no_proposal():
    sup = SupervisorController(SupervisionConfig(**{**_frozen(), "g_min": 10.0}))
    em = SimpleNamespace(emergency_id="E1")
    for gain, share in ((10.0, 0.9), (9.99, 0.9), (25.0, 0.59)):  # gain strictement > 10 ET >= 60 % des futurs
        wi = SimpleNamespace(status="OK", k=16, estimated_gain=gain, share_positive=share, t80_lower=1.0, whatif_id="W1")
        assert sup.recommend(em, wi).kind == KEEP_PPO
    wi = SimpleNamespace(status="OK", k=16, estimated_gain=10.01, share_positive=0.6, t80_lower=1.0, whatif_id="W1")
    assert sup.recommend(em, wi).kind == RECOMMEND


def test_04b_frozen_threshold_gives_no_proposal_on_the_isolated_day():
    """Même journée, seuil gelé g_min = 10 : alertes et simulations, mais aucune proposition (meilleur effet +8,51)."""
    day = IsolatedDevDay(g_min=None, whatif_cache=WHATIF_CACHE)
    assert day.cfg.g_min == 10.0
    day.step(10_000)
    m = day.agent.memory
    recs = m.records("RecommendationRecord")
    assert m.records("EmergencyRecord") and recs and not m.records("ManagerRequest")
    assert {r["recommendation"] for r in recs} == {KEEP_PPO}
    assert max(r["estimated_gain"] for r in recs) < 10.0 and day.agent.intervention is None


def test_05_sufficient_gain_valid_proposal(proposal):
    day, _, client = proposal
    card = day.pending()
    assert card["run_id"] == day.id and card["version"] == 1 and card["request_id"].startswith("Q")
    assert card["gain"] > G_MIN_TEST and card["share_positive"] >= 0.6 and card["futures"] == 16
    assert card["restriction"] == "low_risk_ai_only" and card["duration"] == day.cfg.d_minutes == 30.0
    assert card["status"] == "waiting" and card["expires_at"] and card["alert"]["trigger"]
    assert {"human_queue_size", "human_utilization", "n_ai_30"} <= set(card["centre"])
    o = client.get("/biz/overview").json()
    assert o["demande"]["request_id"] == card["request_id"] and o["etat"]["code"] == "WAITING_MANAGER_APPROVAL"
    assert o["intervention"] is None  # rien n'est appliqué avant la réponse


# ================================================================================================ 6-10, 17 approval protocol
def test_06_approval_activates_exactly_the_proposed_restriction(approved):
    day, _, client, card, _, answer = approved
    iv = day.agent.status()["intervention"]
    assert answer["intervention_id"] == iv["id"] == f"I-{card['request_id']}"
    assert iv["request_id"] == card["request_id"] and iv["restriction"] == card["restriction"]
    assert iv["start"] == day.clock and iv["end"] == iv["start"] + card["duration"]  # commence à l'heure de la réponse
    assert day.agent.mode.value == "TEMPORARY_PRUDENCE" and day.agent.policy_for(day.agent.mode) == "PPO"
    o = client.get("/biz/overview").json()
    assert o["intervention"]["id"] == iv["id"] and o["intervention"]["restant"] == pytest.approx(card["duration"])
    assert o["politique"] == "PPO V3 Risk-Aware"


def test_07_refusal_applies_no_restriction(proposal):
    day, ops, client = proposal
    card = day.pending()
    assert client.post("/live/manager", json=body(card, "refuse")).status_code == 200
    n0 = len(day.agent.memory.records("DecisionRecord"))
    ops.tick(60)
    assert day.agent.mode.value == "NORMAL_PPO" and day.agent.intervention is None
    recs = day.agent.memory.records("DecisionRecord")[n0:]
    assert recs and not any("final_mask" in r for r in recs)  # masque habituel, inchangé
    assert [e["event"] for e in day.agent.memory.records("InterventionEvent")] == ["refused"]


def test_08_expired_proposal_rejected_and_nothing_applied(proposal):
    day, ops, client = proposal
    card = day.pending()
    while day.clock < day.inbox.deadline(card["request_id"]):
        ops.tick(1.0)
    r = client.post("/live/manager", json=body(card))
    assert r.status_code == 409 and "expir" in r.json()["detail"]
    assert day.agent.intervention is None and day.agent.mode.value == "NORMAL_PPO"
    assert day.card(card["request_id"])["status"] == "expired" and day.pending() is None
    assert day.agent.memory.records("InterventionEvent")[-1]["event"] == "expired_unanswered"


def test_09_17_answer_to_a_after_b_leaves_b_unchanged(proposal):
    day, ops, client = proposal
    a = day.pending()
    while day.pending() is None or day.pending()["request_id"] == a["request_id"]:  # A expire, B arrive (naturellement)
        ops.tick(5.0)
        assert not day.finished
    b = day.pending()
    assert b["request_id"] != a["request_id"] and b["version"] == 1
    assert client.post("/live/manager", json=body(a)).status_code == 409  # ancienne carte A
    assert day.pending()["request_id"] == b["request_id"] and day.inbox.version(b["request_id"]) == 1
    assert client.post("/live/manager", json=body(b)).status_code == 200
    iv = day.agent.status()["intervention"]
    assert iv["request_id"] == b["request_id"] and day.card(a["request_id"])["status"] == "expired"
    assert day.card(b["request_id"])["intervention_id"] == iv["id"] and day.card(a["request_id"])["intervention_id"] is None


def test_10_duplicate_and_mismatched_answers_rejected(proposal):
    day, _, client = proposal
    card = day.pending()
    assert client.post("/live/manager", json=body(card, run_id="autre")).status_code == 409
    assert client.post("/live/manager", json=body(card, expected_version=2)).status_code == 409
    assert client.post("/live/manager", json=body(card, request_id="Q999")).status_code == 404
    assert client.post("/live/manager", json={"decision": "approve"}).status_code == 422  # ancien protocole refusé
    assert day.agent.intervention is None and day.pending() is not None
    assert client.post("/live/manager", json=body(card)).status_code == 200
    first = dict(day.agent.intervention)
    assert client.post("/live/manager", json=body(card)).status_code == 409  # doublon
    assert client.post("/live/manager", json=body(card, "refuse")).status_code == 409
    assert day.agent.intervention["id"] == first["id"] and day.agent.intervention["end"] == first["end"]
    assert [e["event"] for e in day.agent.memory.records("InterventionEvent")] == ["activated"]


def test_10b_concurrent_approvals_activate_once(proposal):
    day, ops, _ = proposal
    card = day.pending()
    codes, barrier = [], threading.Barrier(4)

    def answer():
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
    assert [e["event"] for e in day.agent.memory.records("InterventionEvent")] == ["activated"]


# ================================================================================================ 11-15 masks
def test_11_12_active_restriction_removes_ai_only_for_risky_requests(approved):
    day, ops, _, card, n0, _ = approved
    end = day.agent.intervention["end"]
    run_to_end_of_intervention(ops, day)
    recs = day.agent.memory.records("DecisionRecord")[n0:]
    under = [r for r in recs if "final_mask" in r]
    assert under and all(r["t"] < end and r["policy_used"] == "PPO" for r in under)
    by_id = {(p["contact_id"], p["t"]): p for p in day.percepts}
    blocked = eligible = 0
    for r in under:
        o = by_id[(r["contact_id"], r["t"])]["obs"]
        assert r["final_mask"][1:] == r["effective_mask"][1:]  # seules les autorisations IA peuvent changer
        assert r["final_mask"][ACTIONS.index(r["action"])]  # action finale dans le masque final
        if r["ai_blocked_by_intervention"]:
            blocked += 1
            assert risky(o) and r["effective_mask"][0] and not r["final_mask"][0] and r["action"] != "AI"
        elif r["effective_mask"][0]:
            eligible += 1
            assert not risky(o) and r["final_mask"][0]  # demande à faible risque : l'IA reste autorisée
    assert blocked > 0 and eligible > 0
    assert any(r["action"] == "AI" for r in under if not r["ai_blocked_by_intervention"])  # IA réellement utilisée
    # PPO V3 a réellement changé d'action : sur le masque habituel il choisissait l'IA
    assert all(by_id[(r["contact_id"], r["t"])]["ppo"]["action"] == "AI" for r in under if r["ai_blocked_by_intervention"])
    ex = {e.decision_id: e for e in executed_decisions(day)}
    for r in under:
        e = ex[r["decision_id"]]
        assert (e.data["action"].value if hasattr(e.data["action"], "value") else e.data["action"]) == r["action"]


def test_12b_restriction_function_keeps_low_risk_ai():
    m = ActionMask((True, True, True, True))
    for o in (obs(0.80), obs(0.95, urg=Urgency.MEDIUM)):
        res = restrict_for_low_risk_ai(o, m)
        assert res.mask is m and not res.changed and low_risk(o)
    for o in (obs(0.799), obs(0.95, Sensitivity.MEDIUM), obs(0.95, urg=Urgency.HIGH)):
        res = restrict_for_low_risk_ai(o, m)
        assert res.mask.valid == (False, True, True, True) and res.ai_blocked


def test_13_business_mask_forbidding_ai_is_never_reauthorised():
    for valid in ((False, True, False, False), (False, True, True, True)):
        m = ActionMask(valid, {"AI": ("human_requested",)})
        for o in (obs(0.99), obs(0.1, Sensitivity.HIGH, Urgency.HIGH)):
            res = restrict_for_low_risk_ai(o, m)
            assert res.mask.valid == valid and not res.ai_blocked  # jamais réautorisée, jamais réétiquetée
            assert all(not f or i for i, f in zip(valid, res.mask.valid))
    # et la politique du what-if (même PPO, masque restreint) ne voit jamais une action interdite
    seen = []
    inner = SimpleNamespace(load=lambda: None, reset=lambda: None, get_policy_metadata=lambda: None,
                            predict=lambda s, o, mask: seen.append(mask.valid) or "HUMAN")
    RestrictedPPOPolicy(inner).predict(None, obs(0.1), ActionMask((False, True, False, True)))
    assert seen == [(False, True, False, True)]


def test_14_empty_final_mask_is_an_explicit_failure(approved):
    with pytest.raises(RoutingFailure, match="no valid routing action"):
        restrict_for_low_risk_ai(obs(0.1), ActionMask((True, False, False, False)))
    day, ops, client, *_ = approved
    n = len(executed_decisions(day))
    # règles métier recalculées réduites à {IA} quand l'IA est autorisée : masque effectif = {IA} ; pour une demande à
    # risque, la restriction retire l'IA et il ne reste rien -> échec explicite, rien d'exécuté
    real = day.agent.tools.get_action_mask

    def ai_only(*a):
        m = real(*a)
        return ActionMask((True, False, False, False)) if m.valid[0] else m

    day.agent.tools.get_action_mask = ai_only
    ops.tick(30)
    fails = day.agent.memory.records("RoutingFailure")
    assert len(fails) == 1 and "masque final vide" in fails[0]["error"] and fails[0]["executed"] is False
    assert client.get("/live/state").json()["sante"]["etat"] == "FAILED"
    assert len(executed_decisions(day)) == len(day.agent.memory.records("DecisionRecord"))  # rien d'exécuté en plus


def test_15_expiry_restores_the_usual_mask_even_without_a_decision(approved):
    day, ops, client, card, n0, _ = approved
    end = day.agent.intervention["end"]
    run_to_end_of_intervention(ops, day)
    assert day.clock == pytest.approx(end)  # expirée à l'horloge, sans attendre la décision suivante
    ev = day.agent.memory.records("InterventionEvent")
    assert [e["event"] for e in ev] == ["activated", "expired"]
    assert ev[-1]["actual_end"] == ev[-1]["scheduled_end"] == end and ev[-1]["affected_decisions"] > 0
    assert day.agent.mode.value == "NORMAL_PPO" and day.agent.intervention is None
    ops.tick(60)
    after = [r for r in day.agent.memory.records("DecisionRecord")[n0:] if r["t"] >= end]
    assert after and not any("final_mask" in r for r in after)  # plus aucune influence sur PPO V3
    assert client.get("/biz/overview").json()["intervention"] is None
    hist = [x["evenement"] for x in client.get("/biz/supervision").json()["historique"]]
    assert {"Proposition envoyée", "Intervention activée", "Intervention expirée"} <= set(hist)


def test_15b_cancel_requires_the_displayed_intervention(approved):
    day, ops, client, *_ = approved
    iv = day.agent.intervention["id"]
    assert client.post("/live/intervention/cancel", json={"run_id": "autre", "intervention_id": iv}).status_code == 409
    assert client.post("/live/intervention/cancel", json={"run_id": day.id, "intervention_id": "I-Q999"}).status_code == 409
    assert day.agent.intervention is not None
    assert client.post("/live/intervention/cancel", json={"run_id": day.id, "intervention_id": iv}).status_code == 200
    assert day.agent.intervention is None and day.agent.mode.value == "NORMAL_PPO"
    assert client.post("/live/intervention/cancel", json={"run_id": day.id, "intervention_id": iv}).status_code == 409


# ================================================================================================ 16 robustness
def test_16_supervision_exception_during_intervention_is_not_silent(approved):
    day, ops, client, *_ = approved
    end = day.agent.intervention["end"]
    day.agent.tools.get_kpis = boom
    run_to_end_of_intervention(ops, day)
    ops.tick(30)
    assert day.agent.memory.records("SupervisionFailure")
    assert client.get("/biz/overview").json()["sante"]["superviseur_degrade"] is True
    assert day.agent.memory.records("InterventionEvent")[-1]["event"] == "expired"  # l'expiration a quand même eu lieu
    assert day.clock > end and not day.finished and ops.failure is None


def test_16b_advance_time_failure_is_recorded(approved):
    day, *_ = approved
    day.agent._check_prudence_end = boom
    day.agent.advance_time(day.clock + 1)
    assert day.agent.memory.records("SupervisionFailure")[-1]["error"].endswith("panne injectée")


def test_simulator_failure_while_executing_a_decision():
    day = LiveDay(0, 9010, "NORMAL", 0)
    ops, client = ops_with(day)
    ops.tick(30)
    n = len(executed_decisions(day))
    day.env.twin.apply_decision = boom  # le simulateur échoue pendant l'exécution
    ops.tick(10)
    s = client.get("/live/state").json()["sante"]
    assert s["etat"] == "FAILED" and "panne injectée" in s["erreur"]
    f = day.agent.memory.records("ExecutionFailure")
    assert len(f) == 1 and f[0]["executed"] is False
    assert f[0]["decision_id"] == day.agent.memory.records("DecisionRecord")[-1]["decision_id"]
    assert len(executed_decisions(day)) == n
    ops.tick(30)  # jamais réessayée ni dupliquée
    assert len(executed_decisions(day)) == n and len(day.agent.memory.records("ExecutionFailure")) == 1


# ================================================================================================ 18 Streamlit
@pytest.fixture()
def page_service():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}"
    os.environ["DEMO_API_URL"] = url
    if "metier.commun" in sys.modules:
        sys.modules["metier.commun"].API = url
    yield
    srv.should_exit = True


def page():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DEMO / "dashboard" / "main.py"), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def page_text(at) -> str:
    return " ".join([m.value for m in at.markdown if "<style>" not in m.value] + [c.value for c in at.caption]
                    + [b.label for b in at.button] + [e.label for e in at.expander])


def test_18_streamlit_refresh_never_approves(page_service):
    day = proposal_day()
    ops = LiveOperations()
    ops.day, ops.started, ops.paused = day, True, True  # horloge arrêtée : seul le test agit
    server.LIVE = ops
    card = day.pending()
    for _ in range(3):  # rafraîchissements successifs, aucun clic
        at = page()
        assert {"✅ Approuver", "❌ Refuser"} <= {b.label for b in at.button}
        t = page_text(at)
        assert f"proposition {card['request_id']}" in t and "Intervention du responsable" in t
        assert "faible risque" in t and f"expire à <b>{card['expires_at']}</b>" in t
    assert day.inbox.version(card["request_id"]) == 1 and not day.inbox._person and day.agent.intervention is None
    next(b for b in at.button if b.label == "✅ Approuver").click().run()
    assert day.agent.intervention is not None and day.agent.intervention["request_id"] == card["request_id"]
    for _ in range(2):  # rafraîchir après l'approbation ne la rejoue pas
        at = page()
        assert "✅ Approuver" not in {b.label for b in at.button}  # plus de proposition en attente
        assert "Intervention active" in page_text(at)
    assert [e["event"] for e in day.agent.memory.records("InterventionEvent")] == ["activated"]
    assert len([d for d in day.inbox.answers.values() if d.request_id == card["request_id"]]) == 1


def test_end_to_end_isolated_dev_day_in_streamlit(page_service):
    """Proposition naturelle (journée DEV isolée, seuil de test), approbation dans la page, restriction réelle de PPO V3,
    intervention visible, expiration automatique et historique dans l'onglet Superviseur."""
    day = proposal_day()
    ops = LiveOperations()
    ops.day, ops.started, ops.paused = day, True, True
    server.LIVE = ops
    at = page()
    n0 = len(day.agent.memory.records("DecisionRecord"))
    next(b for b in at.button if b.label == "✅ Approuver").click().run()
    # AppTest reruns the whole script, not the fragment: the page's st.rerun(scope="fragment") after the answer then raises
    # (a browser click runs inside the fragment). The answer itself was sent before; nothing else may fail.
    assert all("scope=\"fragment\"" in e.value for e in at.exception), at.exception
    iv = day.agent.intervention
    assert iv is not None
    ops.paused = False
    ops.tick(10)
    t = page_text(page())
    assert f"Intervention active · {iv['id']}" in t and "temps simulé restant" in t
    run_to_end_of_intervention(ops, day)
    recs = [r for r in day.agent.memory.records("DecisionRecord")[n0:] if "final_mask" in r]
    blocked = [r for r in recs if r["ai_blocked_by_intervention"]]
    assert blocked and all(r["policy_used"] == "PPO" and r["action"] != "AI" for r in blocked)
    at = page()
    t = page_text(at)
    assert "Intervention active" not in t and any("Historique des interventions" in e.label for e in at.expander)
    frames = " ".join((df.value.data if hasattr(df.value, "data") else df.value).to_csv() for df in at.dataframe)
    assert "Intervention expirée" in frames and "Intervention activée" in frames


def _frozen() -> dict:
    from api.session import frozen_inputs

    return frozen_inputs()[2].to_dict()


def test_frozen_supervisor_unchanged():
    c = _frozen()
    assert (c["g_min"], c["t_ai"], c["t_ab"], c["t_q"], c["debounce"], c["k_futures"], c["confidence"], c["d_minutes"],
            c["cooldown_minutes"], c["approval_delay_minutes"], c["cadence_minutes"], c["kpi_window_minutes"]) == \
        (10.0, 0.6, 0.15, 0.5, 2, 16, "share60", 30.0, 30.0, 5.0, 15.0, 30.0)
    assert not math.isnan(AI_MIN_SCORE) and AI_MIN_SCORE == 0.80
