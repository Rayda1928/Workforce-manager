"""Page métier unique « Ozone Voyages — Workforce Manager » : états de la démonstration (prêt, en cours, pause, terminée),
sélection automatique des journées, KPI, liste des demandes, filtres, parcours d'un client, alertes, validation,
bilan, et rendu réel de la page (AppTest contre un service lancé dans le test, horloge arrêtée).

Politique de routage : PPO V3 Risk-Aware uniquement (aucune référence à PPO V1 dans la page, testé).
Jours utilisés : l'ordre fixe 9010-9099 (1er jour de chaque type) ; la carte de validation utilise la proposition naturelle
de PPO V3 sur la journée DEV isolée 9001 avec un seuil de gain de test (tests/hil_days.py), aucune journée de
démonstration n'en produisant avec le seuil gelé.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
sys.path.insert(0, str(DEMO / "tests"))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from product import business as B  # noqa: E402
from product.live import LiveDay, LiveOperations, day_date  # noqa: E402
from hil_days import proposal_day  # noqa: E402

BANNED = ("PPO V1", "e1_s500", "PPO V2", "seed", "Seed", "reward", "Reward", "RulePolicy", "AI-first", "désaccord", "tick", "checkpoint", "récompense",
          "240 journées", "intervalle de confiance", "Headroom", "artifacts/", "Choose options", "Select all", "NORMAL_PPO",
          "AI_DEGRADATION", "Lab")
MAIN = str(DEMO / "dashboard" / "main.py")


@pytest.fixture(scope="module")
def service():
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


def render(**query):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(MAIN, default_timeout=120)
    for k, v in query.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


def text(at) -> str:
    parts = [m.value for m in at.markdown if "<style>" not in m.value] + [c.value for c in at.caption]
    parts += [b.label for b in at.button] + [e.label for e in at.expander] + [x.value for x in at.success]
    parts += [x.label for x in at.text_input] + [x.label for x in at.selectbox] + [str(o) for x in at.selectbox for o in x.options]
    parts += [x.placeholder for x in at.text_input if x.placeholder]
    for df in at.dataframe:
        v = df.value
        parts.append((v.data if hasattr(v, "data") else v).to_csv())
    return " ".join(parts)


def no_technical_terms(t: str) -> None:
    assert [w for w in BANNED if w in t] == []


def table(at):
    v = next(d for d in at.dataframe if (d.key or "").startswith("tbl_")).value  # the requests list (not « À surveiller »)
    return v.data if hasattr(v, "data") else v


# ---------------------------------------------------------------------------------------------- démonstration
def test_idle_until_started_then_pause_resume_and_automatic_day_selection():
    ops = LiveOperations(idle=True)
    server.LIVE = ops
    c = TestClient(server.app)
    assert c.get("/biz/overview").json()["phase"] == "pret"
    ops.tick(30)
    assert ops.day.actions == []  # nothing runs before Démarrer
    assert c.post("/live/pause").json()["phase"] == "pret" and c.post("/live/resume").json()["phase"] == "pret"
    sc = c.get("/biz/scenarios").json()
    assert [x["code"] for x in sc] == [code for code, _, _ in B.SCENARIOS]
    assert next(x for x in sc if x["code"] == "NORMAL")["journee"] == "Mardi 7 avril 2026"  # 1st normal day (9010)
    assert c.get("/live/next", params={"family": "NORMAL"}).json()["date"] == day_date(0).isoformat()
    c.post("/live/start", json={"family": "NORMAL"})
    assert (ops.day.seed, c.get("/biz/overview").json()["phase"]) == (9010, "en_cours")
    assert c.get("/live/next", params={"family": "NORMAL"}).json()["date"] == day_date(8).isoformat()  # next: 9018
    assert c.post("/live/pause").json()["phase"] == "pause"
    n = len(ops.day.actions)
    assert n == len(ops.day.actions)
    assert c.post("/live/resume").json()["phase"] == "en_cours"
    assert c.get("/live/next", params={"family": "NOPE"}).status_code == 404


def test_speed_does_not_change_decisions():
    slow, fast = LiveDay(0, 9010, "NORMAL", 0), LiveDay(0, 9010, "NORMAL", 0)
    while slow.clock < 240:
        slow.step(0.75)  # « Lente » tick
    while fast.clock < 240:
        fast.step(3.0)  # « Rapide » tick
    assert slow.actions == fast.actions and slow.cumulative_reward() == fast.cumulative_reward()


# ---------------------------------------------------------------------------------------------- page
def test_page_before_start(service):
    server.LIVE = LiveOperations(idle=True)
    at = render()
    t = text(at)
    assert "Ozone Voyages — Centre de relation client" in t and "Pilotage intelligent des demandes clients" in t
    assert "Simulation — Données synthétiques" in t
    assert "Aucune journée en cours" in t and "🎬 Préparer une démonstration" in [b.label for b in at.button]
    assert not any(b.label in ("⏸ Pause", "▶ Reprendre") for b in at.button)
    no_technical_terms(t)


@pytest.fixture(scope="module")
def running(service):
    ops = LiveOperations(idle=True)
    ops.start_family("AI_DEGRADATION")  # 1st day of this type in the fixed order
    assert ops.day.seed == 9014
    for _ in range(34):  # 08:00 -> 16:30
        ops.tick(15)
    server.LIVE = ops
    return ops


def test_page_running(running):
    at = render()
    t = text(at)
    for label in ("Contacts reçus", "Décisions vers l'IA", "Taux de résolution observé", "Taux d'abandon",
                  "Demandes en attente", "Conseillers disponibles", "Occupation des conseillers", "Échecs IA · dernier contrôle",
                  "Charge humaine cumulée", "Rappels programmés", "Rappels résolus", "Rappels échoués",
                  "Suivi des demandes clients", "Activité, routage et qualité de service", "Superviseur", "À surveiller",
                  "Heure simulée", "Politique active", "Dernier contrôle", "Demandes clients", "Routage et assistant IA",
                  "Conseillers", "Rappels", "Comment lire ce tableau de bord"):
        assert label in t, label
    assert {"📊 Vue d'ensemble", "📋 Demandes en direct", "👥 Historique clients", "📈 Activité et qualité",
            "🛡️ Superviseur"} <= {x.label for x in at.tabs}
    active = B.DECIDEUR[B.POLITIQUE_PAR_MODE[running.day.agent.mode.value]]
    assert "Dégradation de l'assistant IA" in t and f">{active}<" in t and "Indisponible" not in t
    assert "Taux d'automatisation" not in t
    labels = [b.label for b in at.button]
    assert "⏸ Pause" in labels and "▶ Reprendre" not in labels
    df = table(at)
    assert list(df.columns) == ["Contact", "Heure", "Demande", "Canal", "Priorité", "Routage", "Statut", "Résultat observé", "Attente"]
    assert list(df["Heure"]) == sorted(df["Heure"], reverse=True)  # most recent first
    assert set(df["Routage"]) <= {"Assistant IA", "Conseiller humain", "En attente", "Rappel programmé"}
    assert set(df["Statut"]) <= {"En cours", "En attente", "Rappel en cours", "Terminé"}
    assert all((s == "Terminé") == (r != "—") for s, r in zip(df["Statut"], df["Résultat observé"]))
    assert f"{running.day.arrivals}" in t  # Contacts reçus = observed arrivals
    c = B.controle_ia(running.day)
    assert f"{B.echecs_txt(c)}, {c['debut']}–{c['heure']}" in t
    assert "PPO V3 Risk-Aware" in t  # politique active
    from product import monitoring as M

    d = M.decisions(running.day)
    assert d["ppo"] == len(running.day.actions) and d["ppo_ecarts"] == 0  # every decision shown is PPO V3's own
    no_technical_terms(t)


def test_filters_search_and_reset(running):
    at = render()
    cid = table(at)["Contact"].iloc[5]
    at.text_input(key="recherche").input(cid).run()
    assert list(table(at)["Contact"]) == [cid]
    at.text_input(key="recherche").input("").run()
    at.selectbox(key="f_res").select("Résolu").run()
    assert all(r.startswith("Résolu") for r in table(at)["Résultat observé"])
    at.selectbox(key="f_aff").select("Conseiller humain").run()
    assert set(table(at)["Routage"]) == {"Conseiller humain"}
    next(b for b in at.button if b.label == "Réinitialiser").click().run()
    assert (at.selectbox(key="f_statut").value, at.selectbox(key="f_aff").value, at.selectbox(key="f_res").value) == (
        "Tous les statuts", "Tous les routages", "Tous les résultats")
    assert len(table(at)) == min(250, len(B.contact_rows([running.day])))


def tables_avec(at, colonne):
    vals = [d.value.data if hasattr(d.value, "data") else d.value for d in at.dataframe]
    return [v for v in vals if colonne in v.columns]


def test_history_by_client_and_by_contact(running):
    rows = B.contact_rows([running.day])
    clients = B.historique_clients(rows)
    at = render()
    t = text(at)
    assert "Historique des clients et des contacts" in t
    assert list(tables_avec(at, "Traités par l'IA")[0]["Client"]) == [c["client"] for c in clients]  # every client, oldest first
    tous = tables_avec(at, "Traité par")[-1]
    assert list(tous["Contact"]) == [r["identifiant"] for r in sorted(rows, key=lambda r: r["t"])]  # new rows go at the end
    assert set(tous["Traité par"]) <= {"Assistant IA", "Conseiller humain", "IA puis conseiller", "Aucune prise en charge"}
    r = next(x for x in rows if x["traite_par"] == "IA puis conseiller")
    at.text_input(key="h_recherche").input(r["identifiant"]).run()
    ligne = tables_avec(at, "Traité par")[-1].iloc[0]
    assert (ligne["Contact"], ligne["Traité par"], ligne["Routage décidé"]) == (r["identifiant"], r["traite_par"], " → ".join(r["routages"]))
    at.text_input(key="h_recherche").input("").run()
    at.selectbox(key="h_traite").select("Conseiller humain").run()
    assert set(tables_avec(at, "Traité par")[-1]["Traité par"]) == {"Conseiller humain"}
    at.selectbox(key="h_traite").select("Tous les traitements").run()
    at.selectbox(key="h_clients").select("Clients revenus").run()
    revenus = [c for c in clients if c["retours"]]
    table_clients = tables_avec(at, "Traités par l'IA")[0]
    assert len(table_clients) == len(revenus) > 0 and all(table_clients["Retours"] > 0)
    no_technical_terms(text(at))


def telechargements(at) -> list[str]:
    return [b.proto.label for b in at.get("download_button")]


def test_history_returns_exports_and_hourly_chart(running):
    rows = B.contact_rows([running.day])
    rt = B.retours(rows)
    at = render()
    t = text(at)
    for label in ("Clients revenus", "Fausses résolutions IA suivies d'un retour", "Retours résolus", "Délai moyen avant retour"):
        assert label in t, label
    assert f"{rt['part_revenus'] * 100:.1f} % des {rt['clients']} clients".replace(".", ",") in t
    assert (f"{rt['revenus']} retour(s) sur {rt['fausses_resolutions']} fausse(s) résolution(s) IA découverte(s) sur un "
            "premier contact") in t
    assert "Retours résolus (observés)" in t and f"dont {rt['resolus_ia_apparentes']} par l'IA, apparentes (non confirmées)" in t
    assert f"Retours pris en charge par : assistant IA {rt['traites']['Assistant IA']}" in t
    clients = tables_avec(at, "Motif du retour")[0]
    assert set(clients.loc[clients["Retours"] > 0, "Motif du retour"]) == {"Fausse résolution IA découverte"}
    assert set(clients.loc[clients["Retours"] == 0, "Motif du retour"]) == {"—"}
    assert telechargements(at) == ["⬇ Exporter (CSV)"] * 2  # clients and contacts (the client sheet is closed)
    assert "Prise en charge par heure" in [x.label for x in at.tabs]
    assert any("Qui a pris en charge les contacts" in c.proto.spec for c in at.get("vega_lite_chart"))
    no_technical_terms(text(at))


def test_contact_path_opens_its_client_history(running):
    rows = B.contact_rows([running.day])
    r = next(x for x in rows if x["identifiant"] != x["client"])  # a return: its client is the original contact
    at = render(client=f"{r['date']}|{r['identifiant']}")
    assert at.session_state["onglet"] == "📊 Vue d'ensemble"  # the page opens on the overview
    next(b for b in at.button if b.label == "🕘 Historique du client").click().run()
    assert not at.exception, at.exception
    assert at.session_state["onglet"] == "👥 Historique clients"  # the link opens the history tab
    assert tuple(at.session_state["hist_client"]) == (r["date"], r["client"]) and at.session_state["h_recherche"] == r["client"]
    assert f"Historique du client {r['client']}" in text(at)
    assert list(tables_avec(at, "Traités par l'IA")[0]["Client"]) == [r["client"]]


def test_archived_days_are_shown_after_a_restart(running, tmp_path, monkeypatch):
    from product import archive as A

    monkeypatch.setenv("DEMO_ARCHIVE_DIR", str(tmp_path))
    A.sauver(running.day)
    monkeypatch.setattr(server, "LIVE", LiveOperations(idle=True))  # service restarted: no day in memory
    at = render()
    t = text(at)
    assert "Aucune journée en cours" in t and "Historique des clients et des contacts" in t and "· archivée" in t
    assert len(tables_avec(at, "Traités par l'IA")[0]) == len(B.historique_clients(B.contact_rows([running.day])))
    no_technical_terms(t)


def test_client_sheet_lists_all_the_contacts_of_the_selected_client(running):
    rows = B.contact_rows([running.day])
    c = next(x for x in B.historique_clients(rows) if x["retours"])
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(MAIN, default_timeout=120)
    at.session_state["hist_client"] = (c["date"], c["client"])
    at.run()
    assert not at.exception, at.exception
    t = text(at)
    assert f"Historique du client {c['client']}" in t and "retour du client après : Fausse résolution IA découverte" in t
    assert len(telechargements(at)) == 3  # clients, contacts and this client's sheet
    for x in B.historique_client(running.day, c["client"])["appels"]:
        assert f"{x['identifiant']} · {x['heure']}" in t
        for e in x["evenements"]:
            assert B.EVENEMENT[e["type"]] in t  # every recorded event of every contact of this client
    next(b for b in at.button if b.label == "✕ Fermer").click().run()
    assert "hist_client" not in at.session_state and f"Historique du client {c['client']}" not in text(at)


def test_callback_journey_is_shown_as_simulated(running):
    d = running.day
    rows = B.contact_rows([d])
    r = next(x for x in rows if x["affectation"] == "Rappel programmé")
    at = render(client=f"{r['date']}|{r['identifiant']}")
    t = text(at)
    tl = next(m.value for m in at.markdown if "Parcours enregistré" in m.value)
    assert "Parcours simulé par le Digital Twin" in tl and "aucun appel réel" in tl and "Rappel programmé" in tl
    for e in d.contact_events[r["identifiant"]]:
        assert B.EVENEMENT[e["type"]] in tl  # only recorded events, all of them
    det = B.contact_detail(d, r["identifiant"])
    assert det["rappel"]["issue"] in ("résolu", "échoué", "ouvert")
    if det["rappel"]["issue"] == "ouvert":
        assert "encore ouvert" in tl and det["resultat"] is None
    no_technical_terms(t)


def test_api_unavailable_shows_a_french_message(service, monkeypatch):
    monkeypatch.setenv("DEMO_API_URL", "http://127.0.0.1:9")
    if "metier.commun" in sys.modules:
        monkeypatch.setattr(sys.modules["metier.commun"], "API", "http://127.0.0.1:9")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(MAIN, default_timeout=120)
    at.run()
    assert any("ne répond pas" in e.value for e in at.error)


def test_scenario_change_starts_a_clean_day(service):
    ops = LiveOperations(idle=True)
    ops.start_family("NORMAL")
    for _ in range(8):
        ops.tick(15)
    first = ops.day
    ops.start_family("DEMAND_SHOCK")
    assert ops.day is not first and ops.day.family == "DEMAND_SHOCK" and ops.day.actions == [] and ops.day.arrivals == 0
    k = B.kpis(ops.day)
    assert k["contacts_recus"]["value"] == 0 and k["decisions"]["value"] == 0 and B.contact_rows([ops.day]) == []
    assert first in ops.history and B.kpis(first)["contacts_recus"]["value"] == first.arrivals > 0


def test_client_journey_shows_recorded_reassignment(running):
    d = running.day
    rows = B.contact_rows([d])
    r = next(x for x in rows if x["affectation"] == "Assistant IA" and x["statut"] == "Résolu (conseiller)"
             and any(e["type"] == "AI_VISIBLE_FAILURE" for e in d.contact_events[x["identifiant"]]))
    at = render(client=f"{r['date']}|{r['identifiant']}")
    t = text(at)
    assert f"Contact {r['identifiant']}" in t and "Décision : Assistant IA" in t and "Actions autorisées" in t
    order = [w for w in ("Demande reçue", "Décision : Assistant IA", "Échec visible de l'assistant IA",
                         "Prise en charge par un conseiller", "Résolue par un conseiller") if w in t]
    tl = next(m.value for m in at.markdown if "Parcours enregistré" in m.value)
    assert [tl.index(w) for w in order] == sorted(tl.index(w) for w in order) and len(order) == 5
    assert "Faits enregistrés uniquement" in t
    no_technical_terms(t)
    at = render(client=f"{r['date']}|INCONNU")
    assert "ne fait plus partie des journées consultées" in text(at)


def test_alert_explanation_is_factual(running):
    a = B.alerte_ia(running.day)
    assert a["seuil"] == 0.6 and "2 contrôles de suite" in a["regle"] and "au moins 10 traitements IA" in a["regle"]
    assert a["etat"]
    fresh = LiveDay(0, 9010, "NORMAL", 0)
    assert B.alerte_ia(fresh)["etat"] == "Premier contrôle à 08:15."


def test_pause_and_resume_buttons(running):
    at = render()
    next(b for b in at.button if b.label == "⏸ Pause").click().run()
    assert running.paused and running.phase() == "pause"
    at = render()
    labels = [b.label for b in at.button]
    assert "▶ Reprendre" in labels and "⏸ Pause" not in labels
    next(b for b in at.button if b.label == "▶ Reprendre").click().run()
    assert running.phase() == "en_cours"


def test_validation_card_approve(service):
    ops = LiveOperations(idle=True)
    ops.start_family("NORMAL")
    ops.day = proposal_day()  # natural proposal of PPO V3 (isolated DEV day, test gain threshold: tests/hil_days.py)
    server.LIVE = ops
    at = render()
    t = text(at)
    assert "Validation demandée" in t and "Proposition du superviseur" in t and "faible risque" in t
    next(b for b in at.button if b.label == "✅ Approuver").click().run()
    ops.day.step(2)
    assert ops.day.agent.mode.value == "TEMPORARY_PRUDENCE" and ops.day.agent.intervention is not None
    assert B.supervision([ops.day])["interventions"][-1]["reponse"] == "Approuvée par le responsable"


def test_end_of_day_summary(service):
    ops = LiveOperations(idle=True)
    ops.start_family("NORMAL")
    archivees = []
    ops.on_day_finished = archivees.append
    while not ops.day.finished:
        ops.tick(60)
    ops.tick(60)  # the finished day is not archived a second time
    assert archivees == [ops.day]
    server.LIVE = ops
    d = ops.day
    b = B.bilan(d)
    fin = B._final_counts(d)
    assert b["terminee"] and b["demandes_recues"] == d.arrivals and b["abandonnees"] == len(d.abandonments) == fin["ABANDONMENT"]
    assert b["resolues"] == sum(fin[x] for x in B.RESOLUTIONS) and b["echecs_ia"] == d.ai_failures
    at = render()
    t = text(at)
    assert "Journée terminée" not in t and "📋 Consulter le bilan" in [x.label for x in at.button]
    # présentation de fin de journée (1er jour NORMAL = 9010, journée de l'audit reports/dashboard_kpi_audit.md)
    assert d.seed == 9010 and "Simulation clôturée à 21:00" in t
    assert "État observé à 19:57" in t  # état instantané : dernière décision, jamais présenté comme mesuré à 21:00
    assert "Dernier contrôle de la journée</b> : aucune demande après 19:57" in t or \
        "Dernier contrôle de la journée : aucune demande après 19:57" in t
    assert "36 découvertes au total, dont 1 sur un contact de retour" in t
    assert "dont 10 par l'IA, apparentes (non confirmées)" in t
    next(x for x in at.button if x.label == "📋 Consulter le bilan").click().run()
    assert not at.exception
    t = text(at)
    assert all(x in t for x in ("Contacts reçus", "Contacts résolus", "Contacts non terminés", "Charge humaine", "Rappels échoués"))
    no_technical_terms(t)


def test_prepare_dialog_starts_a_scenario_and_asks_confirmation_when_running(service):
    ops = LiveOperations(idle=True)
    server.LIVE = ops
    at = render()
    next(b for b in at.button if b.label == "🎬 Préparer une démonstration").click().run()
    assert not at.exception, at.exception
    radio = at.radio[0]
    assert radio.label == "Scénario de la journée" and len(radio.options) == len(B.SCENARIOS)
    assert "Journée sélectionnée automatiquement" in text(at) and not at.checkbox  # nothing running: no confirmation
    # AppTest reruns the whole script on each run() (a browser reruns only the dialog), so the dialog is reopened with
    # the page's own mechanism and the choices + click are applied in a single run
    radio.set_value("HUMAN_SHORTAGE")
    next(r for r in at.radio if r.label == "Vitesse de la démonstration").set_value("Rapide")
    next(b for b in at.button if b.label == "▶ Démarrer").click()
    at.session_state["ouvrir"] = "preparer"
    at.run()
    assert (ops.phase(), ops.day.family, ops.speed) == ("en_cours", "HUMAN_SHORTAGE", 2.0)
    ops.tick(30)
    at = render()
    next(b for b in at.button if b.label == "🎬 Préparer une démonstration").click().run()
    assert at.checkbox and at.checkbox[0].label.startswith("Interrompre la journée en cours")
    assert next(b for b in at.button if b.label == "▶ Démarrer").disabled  # reset of a running day needs confirmation
    no_technical_terms(text(at))


def test_model_unavailable_blocks_the_page(service, monkeypatch):
    from api import model_v3 as V3

    real = V3.card()
    monkeypatch.setattr(V3, "card", lambda: real | {"sha256": "0" * 64})
    at = render()
    assert any("PPO V3 Risk-Aware n'a pas pu être chargé" in e.value and "SHA-256" in e.value for e in at.error)
    assert "Préparer une démonstration" not in " ".join(b.label for b in at.button)  # nothing else: no misleading demo


def test_supervisor_intervention_shows_the_ppo_v3_proposal(service):
    """During an approved intervention PPO V3 decides on the restricted mask; the journey of a contact whose AI option
    was removed says so, with what PPO V3 chose on the usual mask (natural proposal, tests/hil_days.py)."""
    ops = LiveOperations(idle=True)
    ops.start_family("NORMAL")
    ops.day = proposal_day()
    server.LIVE = ops
    c = ops.day.pending()
    ops.respond(c["run_id"], c["request_id"], "approve", c["version"])
    while not any(r.get("ai_blocked_by_intervention") for r in ops.day.agent.memory.records("DecisionRecord")):
        ops.day.step(1)
    r, p = next((r, p) for r, p in zip(ops.day.agent.memory.records("DecisionRecord"), ops.day.percepts)
                if r.get("ai_blocked_by_intervention"))
    at = render(client=f"{ops.day.date.isoformat()}|{p['contact_id']}")
    t = text(at)
    assert f"intervention {r['intervention_id']} approuvée par le responsable" in t and "assistant IA retiré" in t
    assert f"« {B.AFFECTATION[p['ppo']['action']]} »" in t and r["action"] != "AI"


def test_unfinished_at_closing_is_a_status(service):
    ops = LiveOperations(idle=True)
    ops.start_family("RAMADAN")  # 9012: one contact still in service at 21:00
    while not ops.day.finished:
        ops.tick(60)
    server.LIVE = ops
    at = render()
    at.selectbox(key="f_statut").select("Non terminé à la fermeture").run()
    df = table(at)
    assert len(df) == B.bilan(ops.day)["non_termines"] >= 1 and set(df["Statut"]) == {"Non terminé à la fermeture"}
