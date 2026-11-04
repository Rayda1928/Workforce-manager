"""Audit des KPI du dashboard (reports/dashboard_kpi_audit.md) : chaque cas est vérifié à trois niveaux, (1) le journal
brut du simulateur (EventLog du Digital Twin, vérité comprise), (2) l'agrégation du backend (product/business.py),
(3) la valeur servie au dashboard par l'API (/biz/overview, /biz/historique/{date}).

Jours utilisés (seeds de démonstration uniquement) :
* 9010 — « Mardi 7 avril 2026 — Journée normale », la journée auditée (reproduite à l'identique de l'archive) ;
* 9015 — « Manque de conseillers » : vrais abandons et contacts encore ouverts à 21:00 ;
* journée DEV isolée 9001 (tests/hil_days.py) — circuit d'approbation du responsable sur une proposition naturelle de
  PPO V3 (seuil de gain de test : aucune journée de démonstration n'en produit avec le seuil gelé) ;
* FixedActionStub("WAIT") pour plusieurs décisions par contact.
Aucun seuil de production, aucune règle métier, aucun masque ni aucune logique de simulation n'est modifié par ces tests."""

from __future__ import annotations

import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from product import business as B  # noqa: E402
from product.live import SCHEDULE, LiveDay, LiveOperations  # noqa: E402
from stub_policy import FixedActionStub  # noqa: E402
from hil_days import proposal_day  # noqa: E402


def raw(day) -> list:
    """Journal brut du Digital Twin (tous les événements, y compris la vérité cachée au centre)."""
    return day.env.twin.events.records


def by_contact(events) -> dict[str, list]:
    out = defaultdict(list)
    for e in events:
        if e.contact_id is not None:
            out[e.contact_id].append(e)
    return out


def et(e) -> str:
    return e.event_type.value


def outcome(e) -> str | None:
    o = e.data.get("outcome")
    return getattr(o, "value", o)


def served(day) -> TestClient:
    ops = LiveOperations()
    ops.day = day
    server.LIVE = ops
    return TestClient(server.app)


def finished(index: int) -> LiveDay:
    day = LiveDay(index, *SCHEDULE[index])
    day.step(10_000)
    assert day.finished
    return day


@pytest.fixture(scope="module")
def normal():
    day = finished(0)
    assert (day.seed, day.family, day.date.isoformat()) == (9010, "NORMAL", "2026-04-07")
    return day


@pytest.fixture(scope="module")
def shortage():
    day = finished(5)
    assert (day.seed, day.family) == (9015, "HUMAN_SHORTAGE")
    return day


# ---------------------------------------------------------------------------------------------- journée auditée
def test_audited_day_reproduces_the_observed_values(normal):
    """Les valeurs relevées sur le dashboard le 7 avril 2026 (journée normale), recalculées depuis le journal brut."""
    ev = raw(normal)
    cs = normal.result.contacts
    k = {n: m["value"] for n, m in B.kpis(normal).items()}
    rows = B.contact_rows([normal])
    rt = B.retours(rows)
    # journal brut
    assert sum(et(e) == "ARRIVAL" for e in ev) == len(cs) == 852
    assert len({c.root_contact_id for c in cs}) == 825 and sum(c.recontact_depth > 0 for c in cs) == 27
    assert sum(d.action.value == "AI" for d in normal.result.decisions) == 602 and len(normal.result.decisions) == 852
    # backend == brut == valeurs observées
    assert (k["contacts_recus"], k["contacts_termines"], k["resolutions_confirmees"], k["resolutions_ia_apparentes"]) == (852, 852, 391, 423)
    assert k["resolution"] == (391 + 423) / 852 and k["abandons"] == 0 and k["abandon"] == 0.0
    assert k["decisions_ia"] == 602 / 852
    assert (k["conseillers_disponibles"], k["occupation_conseillers"], k["en_ligne"]) == (2, 0.75, 0)
    assert k["charge_humaine"] == pytest.approx(normal.result.episode_reward.human_busy_minutes, abs=1e-6)
    assert round(k["charge_humaine"] / 60, 1) == 57.6
    assert (k["rappels_programmes"], k["rappels_resolus"], k["rappels_echoues"]) == (14, 12, 2)
    assert (rt["clients"], rt["revenus"], rt["fausses_resolutions"], rt["resolus"]) == (825, 27, 35, 25)
    assert rt["part_fausses_revenues"] == 27 / 35 and round(rt["delai_moyen"]) == 34
    ctl = B.controle_ia(normal)
    assert (ctl["heure"], ctl["debut"], ctl["echecs"], ctl["traitements"]) == ("19:46", "19:16", 4, 14)


def test_resolution_counters_against_ground_truth(normal):
    """Résolution confirmée = conseiller + rappel ; résolution IA apparente = IA non remise en cause à l'heure affichée
    (elle peut être fausse : 3 fausses résolutions ne sont réglées qu'à l'horizon) ; une fausse résolution découverte
    est retirée des apparentes et comptée à part."""
    ev = raw(normal)
    truth = Counter(c.outcome.value for c in normal.result.contacts)
    k = {n: m["value"] for n, m in B.kpis(normal).items()}
    settled = sum(et(e) == "FALSE_AI_SETTLED_AT_HORIZON" for e in ev)
    discovered = sum(et(e) == "FALSE_AI_DISCOVERED" for e in ev)
    assert k["resolutions_confirmees"] == truth["RESOLVED_HUMAN"] + truth["RESOLVED_CALLBACK"]
    assert k["resolutions_ia_apparentes"] == truth["RESOLVED_AI"] + settled  # 420 vraies + 3 fausses non découvertes
    assert k["fausses_resolutions"] == discovered == truth["FALSE_AI_DISCOVERED"] - settled
    # les 38 contacts hors du numérateur : 36 fausses résolutions découvertes + 2 rappels échoués
    issues = B.issues(normal)
    assert issues["termines"] - issues["confirmees"] - issues["ia_apparentes"] == discovered + issues["autres_echecs"] == 38


# ---------------------------------------------------------------------------------------------- cas ciblés
def test_client_with_several_contacts(normal):
    cs = normal.result.contacts
    child = next(c for c in cs if c.recontact_depth == 1)
    root = child.root_contact_id
    assert child.contact_id == f"{root}-R1" and child.parent_contact_id == root
    rows = B.contact_rows([normal])
    client = next(c for c in B.historique_clients(rows) if c["client"] == root)
    assert (client["contacts"], client["retours"]) == (2, 1)
    api = served(normal).get(f"/biz/historique/{normal.date.isoformat()}").json()
    assert next(c for c in api["clients"] if c["client"] == root)["contacts"] == 2
    assert len(api["clients"]) == len({c.root_contact_id for c in cs}) and len(api["contacts"]) == len(cs)


def test_false_ai_resolution_followed_by_a_return(normal):
    ev = raw(normal)
    disc = {e.contact_id: e.time for e in ev if et(e) == "FALSE_AI_DISCOVERED"}
    sched = {e.contact_id: e.data["arrival_time"] for e in ev if et(e) == "RECONTACT_SCHEDULED"}
    assert sched and set(sched) <= set(disc)  # un retour n'existe qu'après une fausse résolution découverte
    ret = [c for c in normal.result.contacts if c.recontact_depth == 1]
    assert {c.parent_contact_id: c.arrival_time for c in ret} == sched
    delai = sum(c.arrival_time - disc[c.parent_contact_id] for c in ret) / len(ret)
    rt = B.retours(B.contact_rows([normal]))
    assert rt["revenus"] == len(ret) and rt["delai_moyen"] == pytest.approx(delai, abs=1e-9)
    # dénominateur « suivies d'un retour » : fausses résolutions découvertes sur un PREMIER contact (max_depth = 1)
    first = [c for c in disc if "-R" not in c]
    assert rt["fausses_resolutions"] == len(first) and rt["part_fausses_revenues"] == len(ret) / len(first)
    assert served(normal).get(f"/biz/historique/{normal.date.isoformat()}").json()["retours"]["revenus"] == len(ret)


def test_false_ai_resolution_without_return_before_the_end_of_day(normal):
    ev = raw(normal)
    late = [e.contact_id for e in ev if et(e) == "RECONTACT_NOT_CREATED" and e.data["reason"] == "after_horizon"]
    assert late  # le client serait revenu après 21:00 : aucun contact créé
    rows = {r["identifiant"]: r for r in B.contact_rows([normal])}
    clients = {c["client"]: c for c in B.historique_clients(list(rows.values()))}
    for cid in late:
        assert f"{cid}-R1" not in rows and rows[cid]["resultat"] == B.RESULTAT_FINAL["FALSE_AI_DISCOVERED"]
        assert clients[cid]["contacts"] == 1


def test_callback_resolved_and_callback_failed_without_abandonment(normal):
    bc = by_contact(raw(normal))
    sched = {c: es for c, es in bc.items() if any(et(e) == "CALLBACK_SCHEDULED" for e in es)}
    resolved = [c for c, es in sched.items() if any(et(e) == "CONTACT_RESOLVED" and outcome(e) == "RESOLVED_CALLBACK" for e in es)]
    failed = [c for c, es in sched.items() if any(et(e) == "CALLBACK_FAILED" for e in es)]
    assert resolved and failed
    assert not any(et(e) == "ABANDONMENT" for c in failed for e in bc[c])  # échec de rappel ≠ abandon
    cb = B.rappels(normal)
    assert (cb["programmes"], cb["resolus"], cb["echoues"], cb["max_tentatives"]) == (len(sched), len(resolved), len(failed), len(failed))
    kp = served(normal).get("/biz/overview").json()["kpis"]
    assert (kp["rappels_resolus"]["value"], kp["rappels_echoues"]["value"], kp["abandons"]["value"]) == (len(resolved), len(failed), 0)


def test_true_abandonment(shortage):
    ev = raw(shortage)
    n = sum(et(e) == "ABANDONMENT" for e in ev)
    arrivals = sum(et(e) == "ARRIVAL" for e in ev)
    truth = sum(c.outcome.value == "ABANDONED" for c in shortage.result.contacts)
    assert n == truth > 0
    k = B.kpis(shortage)
    assert k["abandons"]["value"] == n and k["abandon"]["value"] == n / arrivals  # dénominateur : contacts reçus
    kp = served(shortage).get("/biz/overview").json()["kpis"]
    assert kp["abandons"]["value"] == n and kp["abandon"]["value"] == pytest.approx(n / arrivals)


def test_contact_still_open_at_the_horizon(shortage):
    ev = raw(shortage)
    unfinished = {e.contact_id for e in ev if et(e) == "UNFINISHED_AT_HORIZON"}
    assert unfinished == {c.contact_id for c in shortage.result.contacts if c.outcome.value == "UNFINISHED"} != set()
    rows = B.contact_rows([shortage])
    assert {r["identifiant"] for r in rows if r["etat"] == "Non terminé à la fermeture"} == unfinished
    k = B.kpis(shortage)
    assert k["contacts_actifs"]["value"] == len(unfinished)
    assert k["contacts_termines"]["value"] == k["contacts_recus"]["value"] - len(unfinished)
    # le taux de résolution observé est rapporté aux contacts TERMINÉS (note explicite), pas aux contacts reçus
    i = B.issues(shortage)
    assert k["resolution"]["value"] == (i["confirmees"] + i["ia_apparentes"]) / i["termines"]


def test_several_decisions_for_one_contact():
    day = LiveDay(0, 9010, "NORMAL", 0, mechanism_policy=FixedActionStub("WAIT"))  # mécanisme : mise en attente puis réévaluation
    day.step(120)
    per_contact = Counter(e.contact_id for e in raw(day) if et(e) == "ROUTING_DECISION")
    assert max(per_contact.values()) > 1
    recs = day.agent.memory.records("DecisionRecord")
    assert len(recs) == sum(per_contact.values()) > len(per_contact)
    k = B.kpis(day)
    assert k["decisions"]["value"] == len(recs)  # le KPI compte des décisions, pas des contacts
    assert k["decisions_ia"]["value"] == sum(r["action"] == "AI" for r in recs) / len(recs)
    rows = {r["identifiant"]: r for r in B.contact_rows([day])}
    assert all(rows[c]["decisions"] == n for c, n in per_contact.items())
    assert served(day).get("/biz/overview").json()["kpis"]["decisions"]["value"] == len(recs)


def test_human_in_the_loop_intervention_is_counted_and_flagged():
    day = proposal_day()  # proposition naturelle (PPO V3 réel, journée DEV isolée)
    client = served(day)
    c = day.pending()
    assert client.post("/live/manager", json={"run_id": c["run_id"], "request_id": c["request_id"], "decision": "approve",
                                              "expected_version": c["version"]}).status_code == 200
    day.step(45)  # 30 min de restriction de l'IA (PPO V3 décide sur le masque restreint), puis retour automatique
    recs = day.agent.memory.records("DecisionRecord")
    prud = [r for r in recs if r.get("ai_blocked_by_intervention")]  # décisions où l'intervention a retiré l'IA
    assert prud and {r["policy_used"] for r in prud} == {"PPO"} and "AI" not in {r["action"] for r in prud}
    assert len(recs) == sum(et(e) == "ROUTING_DECISION" for e in raw(day))  # chaque décision a été exécutée
    k = B.kpis(day)
    assert k["decisions"]["value"] == len(recs)  # décisions totales, intervention comprise
    rows = {r["identifiant"]: r for r in B.contact_rows([day])}
    assert all(rows[r["contact_id"]]["intervention"] for r in prud)
    sup = client.get("/biz/supervision").json()
    assert sup["interventions"] and sup["interventions"][-1]["reponse"] == "Approuvée par le responsable"


def test_ai_failure_discovered_after_its_treatment_window(normal):
    """C00782 : fausse résolution à 19:06 (hors de la fenêtre 19:16–19:46), découverte à 19:43 (dans la fenêtre). Définition
    gelée du superviseur : l'échec est compté au contrôle qui l'observe, son traitement ne l'est pas ; chaque découverte
    compte une fois par contrôle (les fenêtres de 30 min se chevauchent, contrôle toutes les 15 min)."""
    ctl = B.controle_ia(normal)
    t, w = ctl["t"], normal.cfg.kpi_window_minutes
    es = by_contact(raw(normal))["C00782"]
    false_t = next(e.time for e in es if et(e) == "AI_FALSE_RESOLUTION")
    disc_t = next(e.time for e in es if et(e) == "FALSE_AI_DISCOVERED")
    assert false_t < t - w <= disc_t <= t
    win = [e for e in raw(normal) if t - w <= e.time <= t]
    done = sum(et(e) in ("AI_RESOLVED", "AI_FALSE_RESOLUTION", "AI_VISIBLE_FAILURE") for e in win)
    fails = sum(et(e) in ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED") for e in win)
    assert (ctl["traitements"], ctl["echecs"], ctl["fausses"]) == (done, fails, 1)
    snap = normal.agent.memory.records("SupervisionSnapshot")[-1]["kpis"]
    assert snap["ai_failure_rate_30"] == min(1.0, fails / done) == ctl["taux"]
    kp = served(normal).get("/biz/overview").json()["kpis"]
    assert kp["echec_ia"]["value"] == pytest.approx(fails / done)


def test_end_of_day_presentation_labels(normal):
    """Clarifications de présentation (aucune formule changée) : heure d'observation de l'état instantané, dernier
    contrôle de la journée, fausses résolutions sur un premier contact / au total, retours résolus observés vs apparents."""
    k = B.kpis(normal)
    for name in ("conseillers_disponibles", "occupation_conseillers", "rappels_en_attente"):
        assert k[name]["note"] == "État observé à 19:57"
    assert k["en_ligne"]["note"].endswith(" · État observé à 19:57")
    ctl = B.controle_ia(normal)
    assert (ctl["heure"], ctl["derniere_demande"], ctl["journee_terminee"]) == ("19:46", "19:57", True)
    assert "à la première demande reçue après chaque échéance" in B.alerte_ia(normal)["regle"]
    rt = B.retours(B.contact_rows([normal]))
    assert (rt["fausses_resolutions"], rt["fausses_resolutions_total"], rt["resolus"], rt["resolus_ia_apparentes"]) == (35, 36, 25, 10)
    assert rt["part_fausses_revenues"] == 27 / 35  # dénominateur inchangé
    api = served(normal)
    o = api.get("/biz/overview").json()
    assert (o["heure"], o["fermeture"], o["terminee"]) == ("21:00", "21:00", True)
    assert o["kpis"]["conseillers_disponibles"]["note"] == "État observé à 19:57"
    assert api.get(f"/biz/historique/{normal.date.isoformat()}").json()["retours"]["resolus_ia_apparentes"] == 10


def test_supervisor_controls_once_per_quarter_hour_at_a_routing_decision(normal):
    """Cadence annoncée (15 min) vs comportement réel : un contrôle à la première décision de routage après chaque échéance,
    aucun contrôle sans nouvelle demande (comportement gelé de l'agent, non modifié)."""
    snaps = normal.agent.memory.records("SupervisionSnapshot")
    decisions = [r["t"] for r in normal.agent.memory.records("DecisionRecord")]
    cad = normal.cfg.cadence_minutes
    assert all(s["t"] in decisions for s in snaps)  # chaque contrôle a lieu à une décision
    assert len(snaps) == int(decisions[-1] // cad)  # une échéance de 15 min par contrôle jusqu'à la dernière demande
    assert all(0 <= s["cadence_lag"] < cad for s in snaps)
    assert not any(s["t"] > decisions[-1] for s in snaps)


def test_instant_of_reference_of_end_of_day_values(normal):
    """Fin de journée : les cumuls vont jusqu'à 21:00, l'état instantané est celui de la dernière décision (19:57) et le
    dernier contrôle du superviseur date de 19:46 (le superviseur ne contrôle qu'à une décision de routage)."""
    last = normal.agent.memory.records("DecisionRecord")[-1]["t"]
    obs = normal.agent.memory.last_percept.observation
    k = B.kpis(normal)
    assert normal.clock == normal.result.horizon_minutes == 780
    assert (k["conseillers_disponibles"]["value"], k["occupation_conseillers"]["value"]) == (obs.humans_available, obs.human_utilization)
    assert normal.agent.memory.last_percept.timestamp == last < 780
    assert B.controle_ia(normal)["t"] <= last
    assert any(e.time > last for e in raw(normal))  # des événements ont encore lieu après la dernière décision
