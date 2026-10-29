"""Données métier de « Ozone Voyages — AI Workforce Manager » (PPO V3 Risk-Aware) : sources des KPI, tableau et détail
des demandes fidèles aux enregistrements, filtres, points d'accès /biz. Le rendu de la page est testé dans test_ozone.py,
l'intégration de PPO V3 et la réconciliation avec la vérité terrain dans test_v3_integration.py. Jour utilisé : le 1er
jour « Dégradation de l'assistant IA » de l'ordre fixe (9014)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from product import business as B  # noqa: E402
from product.filters import filter_rows  # noqa: E402
from product.live import LiveOperations  # noqa: E402



@pytest.fixture(scope="module")
def ops():
    o = LiveOperations()
    o.start_family("AI_DEGRADATION")  # fixed order: the 1st day of this type
    assert o.day.seed == 9014
    for _ in range(34):  # 08:00 -> 16:30
        o.tick(15)
    server.LIVE = o
    return o


def test_kpis_come_from_recorded_sources(ops):
    d = ops.day
    k = B.kpis(d)
    recs = d.agent.memory.records("DecisionRecord")
    obs = d.agent.memory.last_percept.observation
    snap = d.agent.memory.records("SupervisionSnapshot")[-1]
    evs = [e for l in d.contact_events.values() for e in l]
    assert k["contacts_recus"]["value"] == d.arrivals == sum(e["type"] == "ARRIVAL" for e in evs)
    assert k["decisions"]["value"] == len(recs)  # decisions, not contacts
    assert k["decisions_ia"]["value"] == sum(r["action"] == "AI" for r in recs) / len(recs)
    assert k["en_ligne"]["value"] == obs.human_queue_size + obs.wait_queue_size
    assert k["rappels_en_attente"]["value"] == obs.callbacks_pending  # callbacks are not counted as online waiting
    assert k["abandon"]["value"] == len(d.abandonments) / d.arrivals
    assert (k["conseillers_disponibles"]["value"], k["occupation_conseillers"]["value"]) == (obs.humans_available, obs.human_utilization)
    assert k["echec_ia"]["value"] == snap["kpis"]["ai_failure_rate_30"]
    assert k["echecs_ia"]["value"] == sum(e["type"] in ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED") for e in evs)
    fin = B._final_counts(d)
    assert k["resolution"]["value"] == sum(fin[x] for x in B.RESOLUTIONS) / sum(fin.values())
    assert k["resolution_confirmee"]["value"] == (fin["HUMAN_RESOLVED"] + fin["CALLBACK_RESOLVED"]) / sum(fin.values())
    assert k["resolutions_ia_apparentes"]["value"] == fin["AI_APPARENT_RESOLUTION"]  # never counted as confirmed
    assert k["contacts_termines"]["value"] + k["contacts_actifs"]["value"] == d.arrivals
    waits = B._service_waits(d)
    assert k["attente_p95"]["value"] == float(__import__("numpy").percentile(waits, 95))
    assert all(m["available"] and m["source"] for m in k.values())
    assert "état observé à" in k["conseillers_disponibles"]["note"]  # instantaneous values carry their timestamp


def test_ai_failure_count_rate_and_volume_share_one_snapshot(ops):
    """Taux, nombre d'échecs et traitements IA : même instant (dernier contrôle) et même fenêtre, à chaque contrôle."""
    d = ops.day
    evs = [e for l in d.contact_events.values() for e in l]
    w = d.cfg.kpi_window_minutes
    snaps = d.agent.memory.records("SupervisionSnapshot")
    assert len(snaps) > 20
    for s in snaps:
        win = [e["type"] for e in evs if s["t"] - w <= e["t"] <= s["t"]]
        done, fail = sum(x in B.AI_DONE for x in win), sum(x in B.AI_FAIL for x in win)
        assert done == s["kpis"]["n_ai_30"] and s["kpis"]["ai_failure_rate_30"] == (min(1.0, fail / done) if done else 0.0)
    c, a = B.controle_ia(d), B.alerte_ia(d)
    assert (a["echecs"], a["n"], a["controle"]) == (c["echecs"], c["traitements"], c["heure"])
    assert all(f"({c['debut']}–{c['heure']})" in x["texte"] for x in B.attention(d)["incidents"] if "Secours" not in x["texte"])


def test_unavailable_metric_is_explicit():
    o = LiveOperations()  # nothing simulated yet: no wait, no supervision snapshot
    k = B.kpis(o.day)
    for key in ("attente_moyenne", "attente_p95", "echec_ia", "abandon", "decisions_ia", "resolution", "resolution_confirmee",
                "en_ligne", "conseillers_disponibles"):
        assert k[key]["value"] is None and k[key]["available"] is False
    assert k["contacts_recus"]["value"] == 0 and k["rappels_programmes"]["value"] == 0
    g = B.charts(o.day)
    assert [x["decisions"] for x in g["routage"]] == [0, 0, 0, 0] and all(x["part"] is None for x in g["routage"])
    b = B.bilan(o.day)
    assert b["demandes_recues"] == 0 and b["non_termines"] == 0 and b["decisions_ia"] is None


def test_routing_chart_keeps_all_four_actions(ops):
    g = B.charts(ops.day)
    recs = ops.day.agent.memory.records("DecisionRecord")
    assert [x["action"] for x in g["routage"]] == ["AI", "HUMAN", "WAIT", "CALLBACK"]  # WAIT shown even at 0
    assert [x["decisions"] for x in g["routage"]] == [sum(r["action"] == a for r in recs) for a in B.ACTIONS]
    assert sum(sum(v for k, v in row.items() if k != "heure") for row in g["qualite"]) == sum(
        e["type"] in B.QUALITE for l in ops.day.contact_events.values() for e in l)


def test_decision_origin_follows_policy_used(ops):
    from callverse_workforce.agent.workforce_manager import POLICY_BY_MODE

    assert {m.value: p for m, p in POLICY_BY_MODE.items()} == B.POLITIQUE_PAR_MODE
    assert B.DECIDEUR == {"PPO": "PPO V3 Risk-Aware", "RULE_PRUDENCE": "Règle de prudence", "RULE_TECH_FALLBACK": "Politique de secours technique"}
    d = ops.day
    for r, p in list(zip(d.agent.memory.records("DecisionRecord"), d.percepts))[:150]:
        x = next(x for x in B.contact_detail(d, p["contact_id"])["decisions"] if x["t"] == r["t"])
        assert x["politique"] == r["policy_used"] and x["decideur"] == B.DECIDEUR[r["policy_used"]]
        assert x["contraint"] == (sum(r["mask"]) == 1)


def fake_day(events: dict):
    """Journée synthétique contrôlée : seuls les événements par contact sont fournis."""
    from types import SimpleNamespace

    return SimpleNamespace(contact_events={cid: [{"t": t, "type": ty, "data": {}} for t, ty in evs] for cid, evs in events.items()})


def test_callback_outcomes_on_controlled_fixture():
    d = fake_day({
        "R": [(0, "ARRIVAL"), (0, "CALLBACK_SCHEDULED"), (30, "CALLBACK_ATTEMPT_STARTED"), (31, "CALLBACK_REACHED"), (40, "CALLBACK_RESOLVED")],
        "F": [(0, "ARRIVAL"), (0, "CALLBACK_SCHEDULED"), (5, "CALLBACK_ATTEMPT_STARTED"), (6, "CALLBACK_ATTEMPT_FAILED"),
              (36, "CALLBACK_ATTEMPT_STARTED"), (37, "CALLBACK_ATTEMPT_FAILED"), (37, "CALLBACK_FAILED")],
        "W": [(0, "ARRIVAL"), (0, "CALLBACK_SCHEDULED"), (120, "CALLBACK_WINDOW_EXPIRED")],
        "O": [(0, "ARRIVAL"), (0, "CALLBACK_SCHEDULED"), (10, "CALLBACK_ATTEMPT_STARTED"), (11, "CALLBACK_ATTEMPT_FAILED")],
        "J": [(0, "ARRIVAL"), (0, "CALLBACK_SCHEDULED"), (10, "CALLBACK_ATTEMPT_STARTED"), (11, "CALLBACK_REACHED")],  # joint, pas résolu
        "H": [(0, "ARRIVAL"), (1, "HUMAN_SERVICE_STARTED"), (9, "HUMAN_SERVICE_COMPLETED"), (9, "HUMAN_RESOLVED")]})
    assert B.rappels(d) == {"programmes": 5, "tentatives": 5, "joints": 2, "resolus": 1, "echoues": 2, "ouverts": 2,
                            "max_tentatives": 1, "expires": 1, "perdus": 0, "echeance": 0, "joints_en_cours": 1}
    # charge humaine : 8 min en ligne + 5 tentatives d'1 min (dont la tentative joignant J) + 9 min d'échange de rappel (R)
    assert B._human_minutes(d) == 8 + 5 + 9
    assert B._final_counts(d) == {"CALLBACK_RESOLVED": 1, "CALLBACK_FAILED": 1, "CALLBACK_WINDOW_EXPIRED": 1, "HUMAN_RESOLVED": 1}


def test_contact_table_matches_records(ops):
    d = ops.day
    rows = [r for r in B.contact_rows([d])]
    recs = d.agent.memory.records("DecisionRecord")
    last = {}
    for r in recs:
        last[r["contact_id"]] = r["action"]
    assert len(rows) == len(last)
    for row in rows:
        assert row["affectation"] == B.AFFECTATION[last[row["identifiant"]]]
        evs = d.contact_events.get(row["identifiant"], [])
        sig = [e["type"] for e in evs if e["type"] in B.STATUT]
        assert row["statut"] == (B.STATUT[sig[-1]] if sig else "Décision prise")
    assert any(r["affectation"] == "Assistant IA" and r["statut"] == "Résolu (conseiller)" for r in rows)  # decision != outcome


def test_contact_detail_matches_recorded_decision(ops):
    d = ops.day
    pairs = list(zip(d.agent.memory.records("DecisionRecord"), d.percepts))
    r, p = next((r, p) for r, p in pairs if not all(p["mask"]))  # a decision with a masked action
    det = B.contact_detail(d, p["contact_id"])
    mine = [x for x in pairs if x[1]["contact_id"] == p["contact_id"]]
    assert len(det["decisions"]) == len(mine)
    for (rr, pp), dec in zip(mine, det["decisions"]):
        assert dec["action"] == B.AFFECTATION[rr["action"]] and dec["confiance_ia"] == pp["obs"]["ai_resolution_score"]
        assert [a["autorisee"] for a in dec["autorisees"]] == pp["mask"] == rr["mask"]
        assert dec["etat"]["Conseillers disponibles"] == pp["obs"]["humans_available"]
        assert all(a["motif"] for a in dec["autorisees"] if not a["autorisee"])
    assert [e["evenement"] for e in det["evenements"]] == [B.EVENEMENT.get(e["type"], e["type"])
                                                           for e in d.contact_events[p["contact_id"]]]
    assert B.contact_detail(d, "INCONNU") is None


def test_filters():
    rows = [{"canal": "Chat", "type_demande": "Réservation", "affectation": "Assistant IA", "statut": "Abandonné", "jour": "J1", "t": 30},
            {"canal": "Email", "type_demande": "Information", "affectation": "Rappel", "statut": "Résolu (rappel)", "jour": "J1", "t": 600},
            {"canal": "Chat", "type_demande": "Information", "affectation": "Conseiller humain", "statut": "Abandonné", "jour": "J2", "t": 90}]
    assert len(filter_rows(rows)) == 3
    assert [r["t"] for r in filter_rows(rows, canal=["Chat"])] == [30, 90]
    assert [r["t"] for r in filter_rows(rows, canal=["Chat"], statut=["Abandonné"], jour=["J2"])] == [90]
    assert [r["t"] for r in filter_rows(rows, periode=(8.0, 9.0))] == [30]  # 08:30 only (09:30 and 18:00 excluded)
    assert filter_rows(rows, affectation=["Mise en attente"]) == []


def test_business_endpoints(ops):
    c = TestClient(server.app)
    o = c.get("/biz/overview").json()
    assert o["scenario"] == "Dégradation de l'assistant IA" and o["etat"]["libelle"] in {v[0] for v in B.ETAT.values()}
    rows = c.get("/biz/contacts").json()
    det = c.get(f"/biz/contact/{rows[0]['date']}/{rows[0]['identifiant']}").json()
    assert det["info"]["Identifiant"] == rows[0]["identifiant"]
    assert c.get("/biz/contact/2026-09-08/NOPE").status_code == 404 and c.get("/biz/contact/1999-01-01/C00000").status_code == 404
    s = c.get("/biz/supervision").json()
    assert s["alertes"] and s["transitions"] and s["journees"][-1]["scenario"] == "Dégradation de l'assistant IA"
    g = c.get("/biz/charts").json()
    assert g["seuil_alerte"] == 0.6 and g["demandes"] and g["decisions"] and g["resultats"] and g["charge"] and g["fiabilite_ia"]
    assert c.post("/live/pause").json()["paused"] and not c.post("/live/resume").json()["paused"]
    assert c.get("/biz/validation").status_code == 404  # the V1.1 policy comparison is not part of the product
    m = c.get("/biz/model").json()
    assert m["ok"] and m["name"] == "PPO V3 Risk-Aware"
    dm = c.get("/biz/decisions").json()
    assert dm["decisions"] == len(ops.day.actions) and dm["ppo_ecarts"] == 0 and dm["interventions_n"] == 0
    w = c.get("/biz/effectifs").json()
    assert w["planning"] == 8 and w["serie"]
    assert c.get("/biz/retro").json() == {"disponible": False} and c.get("/biz/cloture").json()["terminee"] is False
    x = c.get("/biz/experimental").json()
    assert x["n_days"] == 40 and round(x["correct_resolution_rate"], 5) == 0.94040 and round(x["false_ai_count_per_day"], 2) == 55.35
    assert set(x) >= {"criteria", "limitations", "source"} and "PPO V1" not in str(x)
    assert [j["seed"] for j in c.get("/biz/jours", params={"family": "NORMAL"}).json()][:2] == [9010, 9018]
