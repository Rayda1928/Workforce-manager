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
    assert k["conseillers_disponibles"]["note"] is None  # during the simulation: no "État observé à HH:MM" subtitle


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


def test_traite_par_comes_from_events_not_from_the_decision():
    assert B.traite_par(["ARRIVAL", "AI_ATTEMPT_STARTED", "AI_APPARENT_RESOLUTION"]) == "Assistant IA"
    assert B.traite_par(["ARRIVAL", "HUMAN_QUEUE_ENTERED", "HUMAN_SERVICE_STARTED"]) == "Conseiller humain"
    assert B.traite_par(["ARRIVAL", "CALLBACK_SCHEDULED", "CALLBACK_REACHED"]) == "Conseiller humain"
    assert B.traite_par(["ARRIVAL", "AI_ATTEMPT_STARTED", "AI_VISIBLE_FAILURE", "HUMAN_SERVICE_STARTED"]) == "IA puis conseiller"
    assert B.traite_par(["ARRIVAL", "HUMAN_QUEUE_ENTERED", "ABANDONMENT"]) == "Aucune prise en charge"  # routed, never served
    assert B.traite_par(["ARRIVAL", "CALLBACK_SCHEDULED", "CALLBACK_ATTEMPT_STARTED"]) == "Aucune prise en charge"  # unanswered dial


def test_contact_history_matches_records(ops):
    d = ops.day
    rows = B.contact_rows([d])
    recs = d.agent.memory.records("DecisionRecord")
    for row in rows:
        assert row["routages"] == [B.AFFECTATION[r["action"]] for r in recs if r["contact_id"] == row["identifiant"]]
        assert row["routages"][-1] == row["affectation"]
        assert row["traite_par"] == B.traite_par([e["type"] for e in d.contact_events[row["identifiant"]]])
    assert any(r["traite_par"] == "IA puis conseiller" and r["affectation"] == "Assistant IA" for r in rows)  # what the column adds


def test_client_history_groups_a_contact_with_its_return(ops):
    rows = B.contact_rows([ops.day])
    clients = B.historique_clients(rows)
    assert sum(c["contacts"] for c in clients) == len(rows)  # every contact in exactly one client
    assert len({c["client"] for c in clients}) == len(clients) == len({r["client"] for r in rows})
    revenu = next(c for c in clients if c["retours"])  # a real recontact of this day, not an invented link
    mine = sorted((r for r in rows if r["client"] == revenu["client"]), key=lambda r: r["t"])
    assert [r["identifiant"] for r in mine] == [revenu["client"], f"{revenu['client']}-R1"] and revenu["contacts"] == 2
    assert (revenu["premier"], revenu["dernier"]) == (mine[0]["heure"], mine[-1]["heure"])
    assert revenu["dernier_resultat"] == mine[-1]["resultat"]
    assert revenu["par_ia"] == sum(r["traite_par"] in ("Assistant IA", "IA puis conseiller") for r in mine)
    assert revenu["par_conseiller"] == sum(r["traite_par"] in ("Conseiller humain", "IA puis conseiller") for r in mine)


def test_client_history_keeps_the_same_identifier_separate_across_days():
    a = {"jour": "J1", "date": "2026-01-01", "client": "C00001", "t": 1.0, "heure": "08:01", "canal": "Chat", "type_demande": "Information",
         "traite_par": "Assistant IA", "etat": "Terminé", "resultat": "Abandon"}
    clients = B.historique_clients([a, a | {"jour": "J2", "date": "2026-01-02"}])
    assert [(c["date"], c["contacts"]) for c in clients] == [("2026-01-01", 1), ("2026-01-02", 1)]


def test_return_summary_comes_from_the_recorded_contacts(ops):
    rows = B.contact_rows([ops.day])
    clients = B.historique_clients(rows)
    rt = B.retours(rows)
    by_id = {r["identifiant"]: r for r in rows}
    ret = [r for r in rows if r["identifiant"] != r["client"]]
    assert rt["revenus"] == len(ret) == sum(c["retours"] for c in clients) > 0 and rt["clients"] == len(clients)
    # the Digital Twin only creates a return after a discovered false AI resolution: the recorded origin says so
    assert {by_id[r["client"]]["resultat"] for r in ret} == {"Fausse résolution IA découverte"}
    assert {c["motif_retour"] for c in clients if c["retours"]} == {"Fausse résolution IA découverte"}
    assert {c["motif_retour"] for c in clients if not c["retours"]} == {None}
    assert rt["resolus"] + rt["sans_resolution"] + rt["en_cours"] == len(ret) == sum(rt["traites"].values())
    assert rt["fausses_resolutions"] >= len(ret) and 0 < rt["part_fausses_revenues"] <= 1
    assert rt["delai_moyen"] > 0  # a return arrives after the discovery that caused it


def test_return_summary_on_controlled_rows():
    base = {"jour": "J1", "date": "2026-01-01", "heure": "08:00", "canal": "Chat", "type_demande": "Information"}
    fausse = "Fausse résolution IA découverte"
    rows = [base | {"identifiant": "C1", "client": "C1", "t": 0, "t_fin": 30, "resultat": fausse, "etat": "Terminé",
                    "traite_par": "Assistant IA"},
            base | {"identifiant": "C1-R1", "client": "C1", "t": 50, "t_fin": 60, "resultat": "Résolu par un conseiller",
                    "etat": "Terminé", "traite_par": "Conseiller humain"},
            base | {"identifiant": "C2", "client": "C2", "t": 5, "t_fin": 40, "resultat": fausse, "etat": "Terminé",
                    "traite_par": "Assistant IA"},  # discovered, no return (yet)
            base | {"identifiant": "C3", "client": "C3", "t": 6, "t_fin": None, "resultat": "—", "etat": "En cours",
                    "traite_par": "Aucune prise en charge"}]
    rt = B.retours(rows)
    assert (rt["clients"], rt["revenus"], rt["part_revenus"]) == (3, 1, 1 / 3)
    assert (rt["fausses_resolutions"], rt["part_fausses_revenues"]) == (2, 0.5)
    assert (rt["resolus"], rt["sans_resolution"], rt["en_cours"], rt["delai_moyen"]) == (1, 0, 0, 20)
    assert rt["traites"] == {"Assistant IA": 0, "Conseiller humain": 1, "IA puis conseiller": 0, "Aucune prise en charge": 0}
    vide = B.retours([])
    assert (vide["part_revenus"], vide["part_fausses_revenues"], vide["delai_moyen"]) == (None, None, None)


def test_finished_days_are_archived_and_served_after_a_restart(ops, tmp_path, monkeypatch):
    from product import archive as A

    monkeypatch.setenv("DEMO_ARCHIVE_DIR", str(tmp_path))
    date = ops.day.date.isoformat()
    c = TestClient(server.app)
    en_direct = c.get(f"/biz/historique/{date}").json()
    revenu = next(x for x in en_direct["clients"] if x["retours"])
    fiche = c.get(f"/biz/historique/{date}/{revenu['client']}").json()
    A.sauver(ops.day)
    monkeypatch.setattr(server, "LIVE", LiveOperations(idle=True))  # service restarted: nothing in memory
    assert c.get("/biz/historique/jours").json() == [{"date": date, "jour": B.jour_fr(ops.day), "scenario": B.scenario_fr(ops.day),
                                                      "archivee": True}]
    assert c.get(f"/biz/historique/{date}").json() == en_direct  # same facts as the live view, nothing recomputed
    assert c.get(f"/biz/historique/{date}/{revenu['client']}").json() == fiche
    assert c.get(f"/biz/historique/{date}/INCONNU").status_code == 404
    assert c.get("/biz/historique/1999-01-01").status_code == 404


def test_archive_keeps_the_most_recent_days(tmp_path, monkeypatch):
    import datetime as dt
    from types import SimpleNamespace

    from product import archive as A

    monkeypatch.setenv("DEMO_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(A, "ARCHIVE_MAX", 2)
    monkeypatch.setattr(B, "contact_rows", lambda days: [])
    jour = lambda d: SimpleNamespace(date=dt.date.fromisoformat(d), title="x · normal day")
    for d in ("2026-01-01", "2026-01-02", "2026-01-03"):
        A.sauver(jour(d))
    assert [j["date"] for j in A.jours()] == ["2026-01-02", "2026-01-03"]
    assert sorted(p.name for p in tmp_path.glob("2026-*")) == ["2026-01-02.json", "2026-01-03.json"]
    A.sauver(jour("2026-01-02"))  # a replayed date becomes the most recent one
    assert [j["date"] for j in A.jours()] == ["2026-01-03", "2026-01-02"]
    (tmp_path / "2026-01-03.json").write_text("{illisible", encoding="utf-8")
    assert A.charger("2026-01-03") is None and A.charger("2026-01-02")["scenario"] == "Journée normale"


def test_history_endpoints(ops):
    c = TestClient(server.app)
    jours = c.get("/biz/historique/jours").json()
    assert jours[-1]["date"] == ops.day.date.isoformat() and jours[-1]["scenario"] == "Dégradation de l'assistant IA"
    h = c.get(f"/biz/historique/{jours[-1]['date']}").json()
    assert len(h["contacts"]) == len(B.contact_rows([ops.day])) and h["clients"]
    assert h["retours"] == B.retours(B.contact_rows([ops.day])) and jours[-1]["archivee"] is False
    assert c.get("/biz/historique/1999-01-01").status_code == 404
    revenu = next(x for x in h["clients"] if x["retours"])
    fiche = c.get(f"/biz/historique/{revenu['date']}/{revenu['client']}").json()
    assert [a["identifiant"] for a in fiche["appels"]] == [revenu["client"], f"{revenu['client']}-R1"]
    assert fiche["contacts"] == 2 and all(a["decisions"] and a["evenements"] for a in fiche["appels"])
    assert fiche["appels"][0]["t"] < fiche["appels"][1]["t"]
    assert c.get(f"/biz/historique/{revenu['date']}/INCONNU").status_code == 404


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
