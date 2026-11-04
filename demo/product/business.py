"""Vues métier (en français) pour l'application « Ozone Voyages — Workforce Manager ». Démonstration uniquement.

Tout est calculé à partir de ce que le centre de contact observe réellement pendant une journée simulée (décisions de
routage enregistrées, état observable au moment de chaque décision, événements observables par contact, instantanés
du superviseur). La vérité terrain du simulateur n'est lue qu'après la fermeture, pour le bilan rétrospectif
(product/monitoring.py). Aucune valeur n'est inventée : une métrique sans donnée est renvoyée avec available = False.
Lecture seule : rien ici ne modifie une décision.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import numpy as np

from api.session import RD
from product.filters import filter_rows  # noqa: F401 (re-exported)

CANAL = {"PHONE": "Téléphone", "CHAT": "Chat", "WHATSAPP": "WhatsApp", "EMAIL": "Email"}
DEMANDE = {"FAQ": "Information", "BOOKING": "Réservation", "CHANGE_CANCEL": "Modification / annulation",
           "COMPLAINT_INCIDENT": "Réclamation"}
LANGUE = {"FR": "Français", "EN": "Anglais", "AR_MSA": "Arabe", "AR_DIALECT": "Arabe tunisien"}
AFFECTATION = {"AI": "Assistant IA", "HUMAN": "Conseiller humain", "WAIT": "En attente", "CALLBACK": "Rappel programmé"}
ACTIONS = ("AI", "HUMAN", "WAIT", "CALLBACK")  # ordre du registre d'actions (ACTION_ORDER)
# politique réellement utilisée (champ policy_used de chaque DecisionRecord ; POLICY_BY_MODE pour la politique active)
DECIDEUR = {"PPO": "PPO V3 Risk-Aware", "RULE_PRUDENCE": "Règle de prudence", "RULE_TECH_FALLBACK": "Politique de secours technique"}
POLITIQUE_PAR_MODE = {"NORMAL_PPO": "PPO", "EMERGENCY_ANALYSIS": "PPO", "WAITING_MANAGER_APPROVAL": "PPO",
                      "TEMPORARY_PRUDENCE": "RULE_PRUDENCE", "TECHNICAL_FALLBACK": "RULE_TECH_FALLBACK"}  # = POLICY_BY_MODE
AI_DONE = ("AI_APPARENT_RESOLUTION", "AI_VISIBLE_FAILURE")  # définitions du superviseur (agent/tools.py get_kpis)
AI_FAIL = ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED")
CB_ECHECS = ("CALLBACK_FAILED", "CALLBACK_WINDOW_EXPIRED", "CALLBACK_DROPOUT", "DEADLINE_MISSED")
NIVEAU = {"LOW": "faible", "MEDIUM": "moyenne", "HIGH": "élevée"}
MOTIF = {"ai_unavailable": "assistant IA indisponible", "human_requested": "le client demande un conseiller",
         "callback_not_allowed": "rappel non autorisé pour ce client", "callback_unavailable": "capacité de rappel atteinte",
         "urgent_short_deadline": "demande urgente à échéance courte", "max_waits_reached": "nombre maximal de mises en attente atteint"}
# état opérationnel = état réel du superviseur (agent.mode), distinct du scénario de la journée
ETAT = {"NORMAL_PPO": ("Normal", "normal", "PPO V3 Risk-Aware oriente chaque demande."),
        "EMERGENCY_ANALYSIS": ("Avertissement", "warning", "Anomalie détectée : le superviseur évalue s'il faut changer de mode "
                                                           "(PPO V3 continue d'orienter les demandes)."),
        "WAITING_MANAGER_APPROVAL": ("Décision requise", "critical", "Le superviseur propose une restriction temporaire de l'IA : "
                                                                    "validation du responsable attendue (PPO V3 continue en "
                                                                    "attendant)."),
        "TEMPORARY_PRUDENCE": ("Intervention active", "warning", "Intervention approuvée par le responsable : PPO V3 continue "
                                                                 "d'orienter les demandes, l'IA est réservée aux demandes à faible "
                                                                 "risque jusqu'à l'expiration, puis retour automatique au masque "
                                                                 "habituel."),
        "TECHNICAL_FALLBACK": ("Critique", "critical", "Secours technique : une règle fixe oriente les demandes.")}
EVENEMENT = {"ARRIVAL": "Demande reçue", "AI_ATTEMPT_STARTED": "Prise en charge par l'assistant IA",
             "AI_APPARENT_RESOLUTION": "Résolue par l'assistant IA (apparente)", "AI_VISIBLE_FAILURE": "Échec visible de l'assistant IA",
             "AI_ESCALATION": "Transférée par l'assistant IA", "FALSE_AI_DISCOVERED": "Fausse résolution IA découverte",
             "HUMAN_QUEUE_ENTERED": "Entrée en file conseiller", "HUMAN_SERVICE_STARTED": "Prise en charge par un conseiller",
             "HUMAN_SERVICE_COMPLETED": "Fin de l'échange avec le conseiller", "HUMAN_RESOLVED": "Résolue par un conseiller",
             "WAIT_STARTED": "Mise en attente", "WAIT_REEVALUATION": "Réévaluation après attente",
             "CALLBACK_SCHEDULED": "Rappel programmé", "CALLBACK_ATTEMPT_STARTED": "Tentative de rappel",
             "CALLBACK_ATTEMPT_FAILED": "Tentative de rappel sans réponse", "CALLBACK_REACHED": "Client joint par rappel",
             "CALLBACK_RESOLVED": "Résolue par rappel", "CALLBACK_FAILED": "Rappel échoué",
             "CALLBACK_WINDOW_EXPIRED": "Fenêtre de rappel expirée", "CALLBACK_DROPOUT": "Client injoignable (rappel)",
             "ABANDONMENT": "Abandon du client", "DEADLINE_MISSED": "Échéance manquée"}
STATUT = {  # statut du contact = dernier événement observable significatif
    "AI_APPARENT_RESOLUTION": "Résolu par l'IA (apparent)", "HUMAN_RESOLVED": "Résolu (conseiller)", "CALLBACK_RESOLVED": "Résolu (rappel)",
    "ABANDONMENT": "Abandonné", "CALLBACK_FAILED": "Rappel échoué", "CALLBACK_WINDOW_EXPIRED": "Rappel échoué",
    "CALLBACK_DROPOUT": "Rappel échoué", "DEADLINE_MISSED": "Échéance manquée", "FALSE_AI_DISCOVERED": "Fausse résolution IA",
    "AI_VISIBLE_FAILURE": "Échec IA — réorienté", "AI_ESCALATION": "Transféré par l'IA",
    "HUMAN_SERVICE_STARTED": "En cours (conseiller)", "HUMAN_SERVICE_COMPLETED": "En cours (conseiller)",
    "HUMAN_QUEUE_ENTERED": "En file conseiller", "AI_ATTEMPT_STARTED": "En cours (assistant IA)", "WAIT_STARTED": "En attente",
    "WAIT_REEVALUATION": "En attente", "CALLBACK_SCHEDULED": "Rappel programmé", "CALLBACK_ATTEMPT_STARTED": "Rappel en cours",
    "CALLBACK_ATTEMPT_FAILED": "Rappel programmé", "CALLBACK_REACHED": "Rappel en cours", "ARRIVAL": "Reçu"}
RESOLUTIONS = ("AI_APPARENT_RESOLUTION", "HUMAN_RESOLVED", "CALLBACK_RESOLVED")
# a later FALSE_AI_DISCOVERED overrides an apparent AI resolution (the contact was not really resolved)
FINALS = RESOLUTIONS + ("ABANDONMENT", "CALLBACK_FAILED", "CALLBACK_WINDOW_EXPIRED", "CALLBACK_DROPOUT", "DEADLINE_MISSED",
                        "FALSE_AI_DISCOVERED")
RESULTATS = {"AI_APPARENT_RESOLUTION": "Résolu par l'IA (apparent)", "HUMAN_RESOLVED": "Résolu par un conseiller",
             "CALLBACK_RESOLVED": "Résolu par rappel", "ABANDONMENT": "Abandon", "AI_VISIBLE_FAILURE": "Échec IA visible"}
SCENARIO = {"normal day": "Journée normale", "summer high season": "Haute saison d'été", "Ramadan": "Ramadan",
            "school holidays · Omra season": "Vacances scolaires", "AI service degraded": "Dégradation de l'assistant IA",
            "staff shortage": "Manque de conseillers", "demand surge": "Pic de demandes", "peak overload day": "Journée de surcharge"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
BUCKET = 15.0
TRANSITION = {"emergency_AI_FAILURE_RATE": "alerte taux d'échec IA", "emergency_ABANDONMENT": "alerte taux d'abandon",
              "emergency_QUEUE_GROWTH": "alerte hausse de file", "keep_ppo": "aucun changement utile : routage maintenu",
              "recommendation_sent": "proposition envoyée au responsable", "manager_approved": "proposition approuvée",
              "manager_rejected": "proposition refusée", "prudence_expired_auto_return": "fin du mode prudent, retour automatique",
              "ppo_technical_failure": "panne technique du routage", "ppo_recovered": "routage rétabli",
              "prudence_end_ppo_unhealthy": "fin du mode prudent, routage encore indisponible", "ppo_load_failure": "routage non chargé",
              "supervision_failure": "erreur du superviseur : analyse abandonnée, routage maintenu",
              "proposal_expired": "proposition expirée sans réponse : aucune restriction",
              "intervention_cancelled": "intervention annulée par le responsable"}
INTERVENTION = {"activated": "Intervention activée", "refused": "Proposition refusée", "expired_unanswered": "Proposition expirée",
                "expired": "Intervention expirée", "cancelled": "Intervention annulée",
                "interrupted": "Intervention interrompue (secours technique)"}
RESTRICTION_FR = "IA réservée aux demandes à faible risque (score IA ≥ 80 %, sensibilité faible, urgence non élevée)"


def jour_fr(day) -> str:
    d = day.date
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


def jour_fr_index(index: int) -> str:
    from product.live import day_date

    d = day_date(index)
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


def scenario_fr(day) -> str:
    return SCENARIO[day.title.split(" · ", 1)[1]]


def metric(value, source: str, unit: str = "", note: str | None = None) -> dict[str, Any]:
    return {"value": value, "available": value is not None, "unit": unit, "source": source, "note": note}


def _routed(day) -> list[tuple[dict, dict]]:
    """(DecisionRecord, percept) pairs, 1:1 in order (one percept per route() call)."""
    recs = day.agent.memory.records("DecisionRecord")
    assert len(recs) == len(day.percepts)
    return list(zip(recs, day.percepts))


def _service_waits(day) -> list[float]:
    return [float(e["data"]["online_wait"]) for evs in day.contact_events.values() for e in evs
            if e["type"] in ("AI_ATTEMPT_STARTED", "HUMAN_SERVICE_STARTED") and "online_wait" in e["data"]]


HUMAN_SPANS = {"HUMAN_SERVICE_STARTED": ("HUMAN_SERVICE_COMPLETED",),  # début -> fins possibles d'un travail conseiller
               "CALLBACK_ATTEMPT_STARTED": ("CALLBACK_ATTEMPT_FAILED", "CALLBACK_REACHED"),
               "CALLBACK_REACHED": ("CALLBACK_RESOLVED",)}


def _human_minutes(day) -> float:
    """Temps conseiller des interactions terminées : échanges en ligne, tentatives de rappel, échanges de rappel."""
    total = 0.0
    for evs in day.contact_events.values():
        start: dict[str, float] = {}
        for e in evs:
            for s, ends in HUMAN_SPANS.items():
                if e["type"] in ends and s in start:
                    total += e["t"] - start.pop(s)
            if e["type"] in HUMAN_SPANS:
                start[e["type"]] = e["t"]
    return total


def controle_ia(day) -> dict[str, Any] | None:
    """Dernier contrôle du superviseur : taux, échecs et traitements IA au MÊME instant et sur la MÊME fenêtre.
    Recompte des événements enregistrés avec les définitions du superviseur ; le taux affiché est celui du superviseur."""
    snaps = day.agent.memory.records("SupervisionSnapshot")
    if not snaps:
        return None
    s = snaps[-1]
    t, w = s["t"], day.cfg.kpi_window_minutes
    ev = [e["type"] for evs in day.contact_events.values() for e in evs if t - w <= e["t"] <= t]
    lp = day.agent.memory.last_percept
    return {"t": t, "heure": RD.clock(t), "debut": RD.clock(t - w), "taux": s["kpis"]["ai_failure_rate_30"],
            # le superviseur ne contrôle qu'à une décision de routage : sans nouvelle demande, plus de contrôle
            "derniere_demande": RD.clock(lp.timestamp) if lp else None, "journee_terminee": day.finished,
            "traitements": s["kpis"]["n_ai_30"], "echecs": sum(x in AI_FAIL for x in ev),
            "visibles": sum(x == "AI_VISIBLE_FAILURE" for x in ev), "fausses": sum(x == "FALSE_AI_DISCOVERED" for x in ev),
            "abandon": s["kpis"]["abandonment_rate_30"], "arrivees": s["kpis"]["n_arrivals_30"],
            "abandons": sum(x == "ABANDONMENT" for x in ev),
            "file": s["kpis"]["human_queue_size"], "croissance_file": s["kpis"]["human_queue_growth"]}


def echecs_txt(ctl: dict) -> str:
    """Failures of the supervisor window, without implying they all come from the AI treatments of that window: a
    discovered false resolution belongs to an earlier treatment (agent/tools.py: rate = min(1, failures / treatments))."""
    return (f"{ctl['echecs']} échecs IA ({ctl['visibles']} visibles + {ctl['fausses']} fausses résolutions découvertes) · "
            f"{ctl['traitements']} traitements IA terminés")


def rappels(day) -> dict[str, int]:
    """Rappels par contact (un contact a au plus un parcours de rappel) : programmés, résolus, échoués, encore ouverts."""
    c = Counter()
    for evs in day.contact_events.values():
        types = [e["type"] for e in evs]
        if "CALLBACK_SCHEDULED" not in types:
            continue
        after = types[types.index("CALLBACK_SCHEDULED"):]
        c["programmes"] += 1
        c["joints"] += "CALLBACK_REACHED" in after
        c["tentatives"] += after.count("CALLBACK_ATTEMPT_STARTED")
        if "CALLBACK_RESOLVED" in after:
            c["resolus"] += 1
        elif any(x in CB_ECHECS for x in after):
            c["echoues"] += 1
            c[CB_MOTIF[next(x for x in after if x in CB_ECHECS)]] += 1
        else:
            c["ouverts"] += 1
            c["joints_en_cours"] += "CALLBACK_REACHED" in after
    return {k: c[k] for k in ("programmes", "tentatives", "joints", "resolus", "echoues", "ouverts", "max_tentatives",
                              "expires", "perdus", "echeance", "joints_en_cours")}


CB_MOTIF = {"CALLBACK_FAILED": "max_tentatives", "CALLBACK_WINDOW_EXPIRED": "expires", "CALLBACK_DROPOUT": "perdus",
            "DEADLINE_MISSED": "echeance"}


def _final_counts(day) -> Counter:
    c = Counter()
    for evs in day.contact_events.values():
        fin = [e["type"] for e in evs if e["type"] in FINALS]
        if fin:
            c[fin[-1]] += 1
    return c


CONFIRMEES = ("HUMAN_RESOLVED", "CALLBACK_RESOLVED")  # résolutions visibles et définitives (conseiller ou rappel)
AUTRES_ECHECS = ("CALLBACK_FAILED", "CALLBACK_WINDOW_EXPIRED", "CALLBACK_DROPOUT", "DEADLINE_MISSED")


def issues(day) -> dict[str, int]:
    """Issue observable de chaque contact reçu, à l'heure simulée affichée (aucune information future) :
    dernier événement final enregistré ; une fausse résolution IA découverte remplace la résolution apparente."""
    fin = _final_counts(day)
    recus = day.arrivals
    termines = sum(fin.values())
    return {"recus": recus, "termines": termines, "actifs": recus - termines,
            "confirmees": sum(fin[k] for k in CONFIRMEES), "par_conseiller": fin["HUMAN_RESOLVED"],
            "par_rappel": fin["CALLBACK_RESOLVED"], "ia_apparentes": fin["AI_APPARENT_RESOLUTION"],
            "fausses_ia": fin["FALSE_AI_DISCOVERED"], "abandons": fin["ABANDONMENT"],
            "autres_echecs": sum(fin[k] for k in AUTRES_ECHECS)}


def _p95(xs: list[float]) -> float | None:
    return float(np.percentile(np.asarray(xs, dtype=float), 95)) if xs else None


def kpis(day) -> dict[str, Any]:
    """Indicateurs de la journée en cours, à l'heure simulée affichée. Fenêtres : « depuis 08:00 » (cumul de la journée
    simulée), « état observé » (dernière observation du centre, à l'heure de la dernière décision), « dernier contrôle »
    (fenêtre du superviseur). Aucun taux n'est calculé sur un dénominateur nul : la métrique est alors indisponible.
    Une résolution IA apparente n'est jamais comptée comme confirmée : elle peut se révéler fausse plus tard."""
    lp = day.agent.memory.last_percept
    obs = lp.observation if lp else None
    # journée terminée : l'état instantané date de la dernière décision de routage, pas de l'heure de clôture
    vu = f"État observé à {RD.clock(lp.timestamp)}" if lp and day.finished else None
    pairs = _routed(day)
    n = len(pairs)
    n_ai = sum(1 for r, _ in pairs if r["action"] == "AI")
    waits = _service_waits(day)
    x = issues(day)
    arr, fin = x["recus"], x["termines"]
    ctl = controle_ia(day)
    cb = rappels(day)
    src_dec, src_obs, src_evt = "décisions de routage enregistrées", "état observable du centre (Digital Twin)", "événements observables"
    src_sup = "dernier contrôle du superviseur"
    res = x["confirmees"] + x["ia_apparentes"]
    return {
        "contacts_recus": metric(arr, src_evt, "", "contacts entrants depuis 08:00 (retours de clients inclus)"),
        "contacts_termines": metric(fin, src_evt, "", f"issue finale enregistrée · {x['actifs']} encore actif(s)"),
        "contacts_actifs": metric(x["actifs"], src_evt, "", "reçus sans issue finale (file, traitement, attente, rappel)"),
        "resolutions_confirmees": metric(x["confirmees"], src_evt, "",
                                         f"{x['par_conseiller']} par un conseiller + {x['par_rappel']} par rappel"),
        "resolutions_ia_apparentes": metric(x["ia_apparentes"], src_evt, "",
                                            "non confirmées : une erreur peut encore être découverte"),
        "fausses_resolutions": metric(x["fausses_ia"], src_evt, "", "résolutions IA apparentes remises en cause depuis 08:00"),
        "abandons": metric(x["abandons"], src_evt, "", "clients partis avant d'être servis"),
        "resolution": metric(res / fin if fin else None, src_evt, "%",
                             f"({x['confirmees']} confirmées + {x['ia_apparentes']} IA apparentes) / {fin} contacts terminés"),
        "resolution_confirmee": metric(x["confirmees"] / fin if fin else None, src_evt, "%",
                                       f"{x['confirmees']} confirmées / {fin} contacts terminés"),
        "abandon": metric(x["abandons"] / arr if arr else None, src_evt, "%", f"{x['abandons']} abandons / {arr} contacts reçus"),
        "decisions": metric(n, src_dec, "", "un contact peut recevoir plusieurs décisions (mise en attente puis réévaluation)"),
        "decisions_ia": metric(n_ai / n if n else None, src_dec, "%", f"{n_ai} décisions vers l'IA / {n} décisions"),
        "en_ligne": metric(int(obs.human_queue_size + obs.wait_queue_size) if obs else None, src_obs, "",
                           f"file conseiller {int(obs.human_queue_size)} + mises en attente {int(obs.wait_queue_size)}"
                           + (f" · {vu}" if vu else "") if obs else None),
        "rappels_en_attente": metric(int(obs.callbacks_pending) if obs else None, src_obs, "", vu),
        "attente_plus_longue": metric(float(obs.oldest_human_wait) if obs else None, src_obs, "min", vu),
        "conseillers_disponibles": metric(int(obs.humans_available) if obs else None, src_obs, "", vu),
        "occupation_conseillers": metric(float(obs.human_utilization) if obs else None, src_obs, "%", vu),
        "attente_moyenne": metric(sum(waits) / len(waits) if waits else None, src_evt, "min",
                                  f"avant prise en charge en ligne (IA ou conseiller), {len(waits)} prises en charge"),
        "attente_p95": metric(_p95(waits), src_evt, "min", f"95e centile des {len(waits)} attentes avant prise en charge"),
        "echec_ia": metric(ctl["taux"] if ctl and ctl["traitements"] else None, src_sup, "%",
                           f"{echecs_txt(ctl)}, {ctl['debut']}–{ctl['heure']}"
                           if ctl else "premier contrôle à 08:15"),
        "charge_humaine": metric(_human_minutes(day), src_evt, "min",
                                 "temps conseiller des interactions terminées (en ligne et rappels) depuis 08:00"),
        "rappels_programmes": metric(cb["programmes"], src_evt, "", "depuis 08:00"),
        "rappels_resolus": metric(cb["resolus"], src_evt, "", "client joint puis demande résolue"),
        "rappels_echoues": metric(cb["echoues"], src_evt, "", "tentatives épuisées, fenêtre expirée, client perdu ou échéance"),
        "rappels_ouverts": metric(cb["ouverts"], src_evt, "", "ni résolus ni échoués à ce stade"),
        "echecs_ia": metric(day.ai_failures, src_evt, "", "échecs visibles + fausses résolutions découvertes depuis 08:00"),
    }


QUALITE = {"AI_APPARENT_RESOLUTION": "Résolutions", "HUMAN_RESOLVED": "Résolutions", "CALLBACK_RESOLVED": "Résolutions",
           "ABANDONMENT": "Abandons", "AI_VISIBLE_FAILURE": "Échecs IA", "FALSE_AI_DISCOVERED": "Échecs IA"}


def charts(day) -> dict[str, Any]:
    """Séries par tranche de 15 min (événements et décisions enregistrés) et échantillons de l'état observé (5 min)."""
    canal = {p["contact_id"]: CANAL[p["channel"]] for _, p in reversed(_routed(day))}  # canal de la 1re décision
    arrivals: dict[float, Counter] = defaultdict(Counter)
    decisions: dict[float, Counter] = defaultdict(Counter)
    total = Counter({a: 0 for a in ACTIONS})  # les 4 actions, y compris celles à 0
    qualite: dict[float, Counter] = defaultdict(lambda: Counter({"Résolutions": 0, "Abandons": 0, "Échecs IA": 0}))
    for cid, evs in day.contact_events.items():
        for e in evs:
            b = BUCKET * (e["t"] // BUCKET)
            if e["type"] == "ARRIVAL" and cid in canal:
                arrivals[b][canal[cid]] += 1
            if e["type"] in QUALITE:
                qualite[b][QUALITE[e["type"]]] += 1
    for r, _ in _routed(day):
        decisions[BUCKET * (r["t"] // BUCKET)][AFFECTATION[r["action"]]] += 1
        total[r["action"]] += 1
    n = sum(total.values())
    outcomes: dict[float, Counter] = defaultdict(Counter)
    for evs in day.contact_events.values():
        for e in evs:
            if e["type"] in RESULTATS:
                outcomes[BUCKET * (e["t"] // BUCKET)][RESULTATS[e["type"]]] += 1
    snaps = day.agent.memory.records("SupervisionSnapshot")
    rows = lambda d: [{"heure": RD.clock(b)} | dict(c) for b, c in sorted(d.items())]
    return {"demandes": rows(arrivals), "decisions": rows(decisions), "resultats": rows(outcomes),
            "routage": [{"action": a, "libelle": AFFECTATION[a], "decisions": total[a], "part": total[a] / n if n else None}
                        for a in ACTIONS],
            "qualite": rows(qualite),
            "charge": [{"heure": s["clock"], "Conseillers disponibles": s["humans_available"],
                        "Taux d'occupation": s["human_utilization"], "Clients en attente": s["human_queue"] + s["wait_queue"],
                        "Demandes en ligne": s["human_queue"] + s["wait_queue"], "Rappels en attente": s["callbacks_pending"],
                        "Attente la plus longue (min)": s["oldest_human_wait"]} for s in day.series if "humans_available" in s],
            "fiabilite_ia": [{"heure": RD.clock(s["t"]), "Taux d'échec IA": s["kpis"]["ai_failure_rate_30"] if s["kpis"]["n_ai_30"] else None,
                              "Traitements IA": s["kpis"]["n_ai_30"]} for s in snaps],
            "seuil_alerte": day.cfg.t_ai, "seuil_source": "configuration de supervision gelée (Phase F, artifacts/phase_f/dev/selection.json)",
            "volume_min_alerte": day.cfg.n_min_ai,
            "evolution": _evolution(day)}


def _evolution(day) -> list[dict[str, Any]]:
    dec: dict[float, list[str]] = defaultdict(list)
    for r, _ in _routed(day):
        dec[BUCKET * (r["t"] // BUCKET)].append(r["action"])
    arr, ab = Counter(), Counter()
    for evs in day.contact_events.values():
        for e in evs:
            b = BUCKET * (e["t"] // BUCKET)
            arr[b] += e["type"] == "ARRIVAL"
            ab[b] += e["type"] == "ABANDONMENT"
    return [{"heure": RD.clock(b), "Décisions vers l'IA": a.count("AI") / len(a),
             "Taux d'abandon": ab[b] / arr[b] if arr[b] else None} for b, a in sorted(dec.items())]


TRAITE_IA, TRAITE_CONSEILLER, TRAITE_LES_DEUX, TRAITE_AUCUN = ("Assistant IA", "Conseiller humain", "IA puis conseiller",
                                                               "Aucune prise en charge")


def traite_par(types: list[str]) -> str:
    """Qui a réellement pris le contact en charge, d'après ses événements (une décision « conseiller » peut finir en
    abandon sans service, et une décision « IA » peut finir chez un conseiller après un échec visible)."""
    ia = "AI_ATTEMPT_STARTED" in types
    conseiller = "HUMAN_SERVICE_STARTED" in types or "CALLBACK_REACHED" in types
    return TRAITE_LES_DEUX if ia and conseiller else TRAITE_IA if ia else TRAITE_CONSEILLER if conseiller else TRAITE_AUCUN


def racine(cid: str) -> str:
    """Client d'un contact : le simulateur n'a pas d'identifiant client, seul un retour est relié à son contact d'origine
    (C00740-R1 -> C00740, twin/generator.py: recontact_id_for). Les identifiants repartent de zéro chaque journée."""
    return cid.split("-R", 1)[0]


def contact_rows(days) -> list[dict[str, Any]]:
    out = []
    for day in days:
        by: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
        for r, p in _routed(day):
            by[p["contact_id"]].append((r, p))
        for cid, items in by.items():
            evs = day.contact_events.get(cid, [])
            arrival = next((e["t"] for e in evs if e["type"] == "ARRIVAL"), items[0][1]["t"])
            wait = [float(e["data"]["online_wait"]) for e in evs
                    if e["type"] in ("AI_ATTEMPT_STARTED", "HUMAN_SERVICE_STARTED") and "online_wait" in e["data"]]
            last = next((e["type"] for e in reversed(evs) if e["type"] in STATUT), None)
            p0, r_last = items[0][1], items[-1][0]
            final, t_fin = next(((e["type"], e["t"]) for e in reversed(evs) if e["type"] in FINALS), (None, None))
            statut = STATUT.get(last, "Décision prise")
            ouvert = "Non terminé à la fermeture" if day.finished else None
            out.append({"jour": jour_fr(day), "date": day.date.isoformat(), "identifiant": cid, "t": arrival,
                        "score_ia": round(p0["ai_confidence"], 2),
                        "intervention": any(r["policy_used"] != "PPO" or r.get("ai_blocked_by_intervention") for r, _ in items),
                        "heure": RD.clock(arrival), "canal": CANAL[p0["channel"]], "type_demande": DEMANDE[p0["request_type"]],
                        "langue": LANGUE[p0["language"]], "priorite": NIVEAU[p0["obs"]["urgency_pred"]],
                        "affectation": AFFECTATION[r_last["action"]], "politique": DECIDEUR[r_last["policy_used"]],
                        "decisions": len(items), "statut": statut, "groupe": GROUPE.get(statut, "En cours"),
                        "etat": "Terminé" if final else ouvert or ETAT_CONTACT.get(GROUPE.get(statut, "En cours"), "En cours"),
                        "resultat": RESULTAT_FINAL[final] if final else "—",
                        "attente_min": round(wait[-1], 2) if wait else None, "client": racine(cid), "t_fin": t_fin,
                        "routages": [AFFECTATION[r["action"]] for r, _ in items],
                        "traite_par": traite_par([e["type"] for e in evs])})
    return out


def historique_clients(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par client et par journée, à partir des lignes de contact_rows (un client reste propre à sa journée)."""
    by: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["t"]):
        by[(r["date"], r["client"])].append(r)
    return [{"date": date, "jour": cs[0]["jour"], "client": client, "contacts": len(cs), "retours": len(cs) - 1,
             "premier": cs[0]["heure"], "dernier": cs[-1]["heure"], "t": cs[-1]["t"], "canal": cs[0]["canal"],
             "type_demande": cs[0]["type_demande"],
             "par_ia": sum(c["traite_par"] in (TRAITE_IA, TRAITE_LES_DEUX) for c in cs),
             "par_conseiller": sum(c["traite_par"] in (TRAITE_CONSEILLER, TRAITE_LES_DEUX) for c in cs),
             "etat": cs[-1]["etat"], "dernier_resultat": cs[-1]["resultat"],
             "motif_retour": cs[0]["resultat"] if len(cs) > 1 else None} for (date, client), cs in by.items()]


def retours(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Synthèse des retours d'une journée. Dans le Digital Twin, un client ne revient qu'après une fausse résolution IA
    découverte (twin/digital_twin.py: _maybe_schedule_recontact) : le motif affiché est l'issue enregistrée du contact
    d'origine, jamais supposé. Un retour peut encore arriver plus tard dans la journée."""
    by_id = {r["identifiant"]: r for r in rows}
    ret = [r for r in rows if r["identifiant"] != r["client"] and r["client"] in by_id]
    fausses = [r for r in rows if r["identifiant"] == r["client"] and r["resultat"] == RESULTAT_FINAL["FALSE_AI_DISCOVERED"]]
    # affichage seulement : toutes les fausses résolutions découvertes, retours compris (un retour ne revient jamais :
    # max_depth = 1, d'où le dénominateur limité aux premiers contacts)
    fausses_total = sum(r["resultat"] == RESULTAT_FINAL["FALSE_AI_DISCOVERED"] for r in rows)
    n_clients = len({r["client"] for r in rows})
    revenus = {r["client"] for r in ret}
    delais = [r["t"] - by_id[r["client"]]["t_fin"] for r in ret if by_id[r["client"]]["t_fin"] is not None]
    issue = Counter("Résolu" if r["resultat"].startswith("Résolu") else "En cours" if r["etat"] != "Terminé"
                    else "Sans résolution" for r in ret)
    traites = Counter(r["traite_par"] for r in ret)
    return {"clients": n_clients, "revenus": len(ret), "part_revenus": len(ret) / n_clients if n_clients else None,
            "fausses_resolutions": len(fausses), "fausses_resolutions_total": fausses_total,
            "part_fausses_revenues": sum(r["identifiant"] in revenus for r in fausses) / len(fausses) if fausses else None,
            "resolus": issue["Résolu"], "sans_resolution": issue["Sans résolution"], "en_cours": issue["En cours"],
            "resolus_ia_apparentes": sum(r["resultat"] == RESULTAT_FINAL["AI_APPARENT_RESOLUTION"] for r in ret),
            "traites": {k: traites[k] for k in (TRAITE_IA, TRAITE_CONSEILLER, TRAITE_LES_DEUX, TRAITE_AUCUN)},
            "delai_moyen": sum(delais) / len(delais) if delais else None}


ETAT_CONTACT = {"En attente": "En attente", "Rappel programmé": "Rappel en cours"}
RESULTAT_FINAL = {"AI_APPARENT_RESOLUTION": "Résolu par l'IA (apparent)", "HUMAN_RESOLVED": "Résolu par un conseiller",
                  "CALLBACK_RESOLVED": "Résolu par rappel", "ABANDONMENT": "Abandon", "CALLBACK_FAILED": "Rappel échoué",
                  "CALLBACK_WINDOW_EXPIRED": "Rappel échoué (délai)", "CALLBACK_DROPOUT": "Rappel échoué (client perdu)",
                  "DEADLINE_MISSED": "Échéance manquée", "FALSE_AI_DISCOVERED": "Fausse résolution IA découverte"}


def contact_detail(day, cid: str) -> dict[str, Any] | None:
    items = [(r, p) for r, p in _routed(day) if p["contact_id"] == cid]
    if not items:
        return None
    o0 = items[0][1]["obs"]
    info = {"Identifiant": cid, "Canal": CANAL[o0["channel"]], "Type de demande": DEMANDE[o0["request_type"]],
            "Langue": LANGUE[o0["language_dialect"]], "Urgence estimée": NIVEAU[o0["urgency_pred"]],
            "Sensibilité estimée": NIVEAU[o0["sensitivity_pred"]],
            "Échéance estimée": f"dans {o0['deadline_remaining_pred'] / 60:.1f} h".replace(".", ","),
            "Rappel accepté par le client": "oui" if o0["callback_allowed"] else "non",
            "Demande explicite d'un conseiller": "oui" if o0["human_requested"] else "non"}
    history = []
    for r, p in items:
        o = p["obs"]
        history.append({
            "heure": RD.clock(r["t"]), "t": r["t"],
            "etat": {"Conseillers disponibles": o["humans_available"], "Taux d'occupation des conseillers": o["human_utilization"],
                     "Clients en file conseiller": o["human_queue_size"], "Attente la plus longue (min)": o["oldest_human_wait"],
                     "Clients en attente": o["wait_queue_size"], "Rappels en attente": o["callbacks_pending"],
                     "Taux d'échec IA récent": o["recent_ai_failure_rate"], "Demandes prévues (30 min)": o["forecast_30min"],
                     "Attente du client jusqu'ici (min)": o["waiting_time_so_far"]},
            "confiance_ia": o["ai_resolution_score"],
            "autorisees": [{"action": AFFECTATION[a], "autorisee": ok,
                            "motif": "restriction temporaire approuvée par le responsable"
                            if a == "AI" and r.get("ai_blocked_by_intervention")
                            else ", ".join(MOTIF.get(m, m) for m in p["mask_reasons"].get(a, []))}
                           for a, ok in zip(ACTIONS, r.get("final_mask", p["mask"]))],
            "action": AFFECTATION[r["action"]], "action_code": r["action"], "politique": r["policy_used"],
            "decideur": DECIDEUR.get(r["policy_used"], r["policy_used"]),
            "intervention_id": r.get("intervention_id"), "ia_retiree": bool(r.get("ai_blocked_by_intervention")),
            "contraint": sum(r.get("final_mask", p["mask"])) == 1,  # une seule action autorisée par le masque appliqué
            "etat_systeme": ETAT[r["mode"]][0], "regle_de_securite": r["guardrail"]})
    evs = day.contact_events.get(cid, [])
    events = [{"heure": RD.clock(e["t"]), "t": e["t"], "type": e["type"], "evenement": EVENEMENT.get(e["type"], e["type"]),
               **({"tentative": e["data"]["attempt"]} if "attempt" in e["data"] else {})} for e in evs]
    first = next((e["t"] for e in evs if e["type"] == "ARRIVAL"), items[0][0]["t"])
    last = next((e["type"] for e in reversed(evs) if e["type"] in STATUT), None)
    final = next((e["type"] for e in reversed(evs) if e["type"] in FINALS), None)
    statut = STATUT.get(last, "Décision prise")
    types = [e["type"] for e in evs]
    rappel = None
    if "CALLBACK_SCHEDULED" in types:
        after = types[types.index("CALLBACK_SCHEDULED"):]
        rappel = {"tentatives": after.count("CALLBACK_ATTEMPT_STARTED"), "joint": "CALLBACK_REACHED" in after,
                  "issue": "résolu" if "CALLBACK_RESOLVED" in after else "échoué" if any(x in CB_ECHECS for x in after)
                  else "ouvert"}
    return {"jour": jour_fr(day), "client": racine(cid), "info": info, "priorite": NIVEAU[o0["urgency_pred"]],
            "decisions": history, "evenements": events,
            "arrivee": RD.clock(first), "statut": statut, "groupe": GROUPE.get(statut, "En cours"),
            "resultat": RESULTAT_FINAL[final] if final else None, "termine": final is not None, "rappel": rappel,
            "note": "Faits enregistrés uniquement : l'application n'affiche pas d'explication générée du modèle."}


def historique_client(day, client: str, rows: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Tout l'historique d'un client sur la journée : sa synthèse, puis chaque contact avec ses décisions et ses événements.
    rows : lignes contact_rows([day]) déjà calculées (archivage d'une journée entière)."""
    rows = [r for r in (contact_rows([day]) if rows is None else rows) if r["client"] == client]
    if not rows:
        return None
    appels = []
    for r in sorted(rows, key=lambda r: r["t"]):
        d = contact_detail(day, r["identifiant"])
        appels.append(r | {"info": d["info"], "decisions": d["decisions"], "evenements": d["evenements"]})
    return historique_clients(rows)[0] | {"appels": appels}


def supervision(days) -> dict[str, Any]:
    out = {"alertes": [], "transitions": [], "interventions": [], "historique": [], "secours": [], "echecs_ia_par_heure": []}
    for day in days:
        j = jour_fr(day)
        for a in day.alerts():
            if a["type"] != "EMERGENCY":
                continue
            w = a.get("whatif") or {}
            q = a.get("request_id")
            card = day.card(q) if q in day.inbox.requests else None
            out["alertes"].append({
                "jour": j, "heure": a["clock"],
                "alerte": {"AI_FAILURE_RATE": "Taux d'échec IA", "ABANDONMENT": "Taux d'abandon",
                           "QUEUE_GROWTH": "Hausse de la file"}.get(a["trigger"], a["trigger"]),
                "valeur": a["observed"], "seuil": a["threshold"],
                "effet_estime": w.get("estimated_gain"), "scenarios_favorables": w.get("share_positive"),
                "decision": "PPO V3 maintenu : la restriction de l'IA n'apportait pas d'amélioration estimée suffisante"
                if a["recommendation"] == "KEEP_PPO"
                else "Restriction temporaire de l'IA proposée au responsable" if a["recommendation"] else "Analyse en cours",
                "suite": None if card is None else _answer(card)})
        for t in day.agent.memory.records("ModeTransition"):
            out["transitions"].append({"jour": j, "heure": RD.clock(t["t"]), "de": ETAT[t["from"]][0], "vers": ETAT[t["to"]][0],
                                       "motif": TRANSITION.get(t["reason"], t["reason"])})
        for rid in day.inbox.requests:
            c = day.card(rid)
            out["interventions"].append({"jour": j, "envoyee": c["sent"], "proposition": proposition_fr(c),
                                         "effet_estime": c["gain"], "reponse": _answer(c), "a": c["answered_at"]})
            out["historique"].append({"jour": j, "t": day.inbox.requests[rid].sent_t, "heure": c["sent"],
                                      "evenement": "Proposition envoyée", "detail": f"{rid} · {proposition_fr(c)}"})
        for e in day.agent.memory.records("InterventionEvent"):
            t = e.get("actual_end", e["t"]) if e["event"] in ("expired", "cancelled", "interrupted") else e["t"]
            n = (f" · IA retirée pour {e['affected_decisions']} décision(s) sur {e['decisions']}"
                 if "affected_decisions" in e else "")
            out["historique"].append({"jour": j, "t": t, "heure": RD.clock(t), "evenement": INTERVENTION.get(e["event"], e["event"]),
                                      "detail": (e.get("intervention_id") or e.get("request_id") or "")
                                      + (f" · jusqu'à {RD.clock(e['end'])}" if e["event"] == "activated" else "") + n})
        out["historique"].sort(key=lambda x: (x["jour"], x["t"]))
        for f in day.agent.memory.records("TechnicalFallbackEvent"):
            out["secours"].append({"jour": j, "heure": RD.clock(f["t"]),
                                   "evenement": "Début du secours technique" if f["phase"] == "start" else "Fin du secours technique"})
        per_h = Counter()
        for evs in day.contact_events.values():
            for e in evs:
                if e["type"] in ("AI_VISIBLE_FAILURE", "FALSE_AI_DISCOVERED"):
                    per_h[int(e["t"] // 60)] += 1
        out["echecs_ia_par_heure"] += [{"jour": j, "heure": f"{8 + h:02d}h", "echecs": n} for h, n in sorted(per_h.items())]
    return out


def proposition_fr(card: dict) -> str:
    if card.get("restriction") is None:  # proposition de l'ancienne règle de prudence (superviseur Phase F)
        return "Mode prudent pendant 30 min"
    return f"Restriction de l'IA pendant {card['duration']:g} min"


def _answer(card: dict) -> str:
    a = card.get("answer")
    if a is None:
        return "En attente de réponse"
    if a["decision"] == "EXPIRE":
        return f"Expirée sans réponse à {card['answered_at']} : aucune restriction appliquée"
    verb = "Approuvée" if a["decision"] == "APPROVE" else "Refusée"
    return f"{verb} par le responsable" if a["by_person"] else f"{verb} automatiquement"


def day_summary(day) -> dict[str, Any]:
    k = kpis(day)
    return {"jour": jour_fr(day), "scenario": scenario_fr(day), "terminee": day.finished,
            **{key: k[key]["value"] for key in ("contacts_recus", "decisions_ia", "abandon", "resolution", "attente_moyenne",
                                                "charge_humaine", "echecs_ia")}}


# ---------------------------------------------------------------------------------------------- page unique
GROUPE = {  # statut détaillé -> filtre simple de la page
    "Résolu par l'IA (apparent)": "Résolu", "Résolu (conseiller)": "Résolu", "Résolu (rappel)": "Résolu",
    "Abandonné": "Abandonné", "Rappel programmé": "Rappel programmé", "Rappel en cours": "Rappel programmé",
    "En attente": "En attente", "En file conseiller": "En attente", "En cours (conseiller)": "En cours",
    "En cours (assistant IA)": "En cours", "Échec IA — réorienté": "En cours", "Transféré par l'IA": "En cours",
    "Reçu": "En cours", "Décision prise": "En cours", "Rappel échoué": "Échec", "Échéance manquée": "Échec",
    "Fausse résolution IA": "Échec"}
SCENARIOS = (("NORMAL", "Journée normale", "Activité habituelle hors saison."),
             ("SUMMER", "Haute saison d'été", "Environ +35 % de demandes, davantage de réservations."),
             ("RAMADAN", "Ramadan", "Matinées calmes, pic de demandes en soirée."),
             ("OMRA_HOLIDAYS", "Vacances scolaires", "Demande élevée et régulière sur la journée."),
             ("AI_DEGRADATION", "Dégradation de l'assistant IA", "L'assistant IA échoue plus souvent pendant une partie de la journée."),
             ("HUMAN_SHORTAGE", "Manque de conseillers", "Plusieurs conseillers absents pendant 4 heures."),
             ("DEMAND_SHOCK", "Pic de demandes", "Afflux soudain de demandes sur une période."),
             ("WORST_DAY", "Journée de surcharge", "Forte demande, IA dégradée et conseillers en moins."))


def attention(day) -> dict[str, Any]:
    """Demandes et situations à suivre, d'après les statuts et événements enregistrés (aucune priorité inventée)."""
    rows = contact_rows([day])
    ctl = controle_ia(day)  # même instant et même fenêtre que le taux d'échec IA affiché
    fb_active = day.agent.mode.value == "TECHNICAL_FALLBACK"
    n_ab = ctl["abandons"] if ctl else 0
    return {"en_attente": [r for r in rows if r["statut"] in ("En attente", "En file conseiller")],
            "rappels": [r for r in rows if r["statut"] in ("Rappel programmé", "Rappel en cours")],
            "validation": day.pending(),
            "incidents": [x for x in (
                {"texte": f"{echecs_txt(ctl)} ({ctl['debut']}–{ctl['heure']})",
                 "n": ctl["echecs"]} if ctl else {"n": 0},
                {"texte": f"{n_ab} abandon(s) sur {ctl['arrivees']} contacts reçus ({ctl['debut']}–{ctl['heure']})", "n": n_ab}
                if ctl else {"n": 0},
                {"texte": "Secours technique actif : une règle fixe oriente les demandes", "n": int(fb_active)}) if x["n"]]}


def alerte_ia(day) -> dict[str, Any]:
    """Pourquoi une alerte « échec IA » est (ou n'est pas) déclenchée, d'après le dernier contrôle enregistré du
    superviseur et sa configuration gelée (seuils inchangés)."""
    c = day.cfg
    regle = (f"Le superviseur contrôle toutes les {c.cadence_minutes:g} min, à la première demande reçue après chaque échéance "
             f"(sans nouvelle demande, aucun contrôle n'a lieu). Une alerte « échec IA » se déclenche si le taux "
             f"d'échec dépasse {c.t_ai:.0%} sur au moins {c.n_min_ai} traitements IA (30 dernières min), "
             f"{c.debounce} contrôles de suite ; puis pause de {c.cooldown_minutes:g} min.").replace("%", " %")
    snaps = day.agent.memory.records("SupervisionSnapshot")
    if not snaps:
        return {"taux": None, "seuil": c.t_ai, "regle": regle, "etat": "Premier contrôle à 08:15."}
    last = snaps[-1]
    k = last["kpis"]
    rate, n = k["ai_failure_rate_30"], k["n_ai_30"]
    fired = [e for e in day.agent.memory.records("EmergencyRecord") if e["t"] == last["t"]]
    ai_hit = any(h[0] == "AI_FAILURE_RATE" for h in last["triggers"])
    if fired:
        etat = f"Alerte déclenchée au contrôle de {RD.clock(last['t'])} (voir alertes récentes)."
    elif last["mode"] != "NORMAL_PPO":
        etat = "Le superviseur traite déjà une situation : pas de nouvelle alerte pendant ce temps."
    elif not last["eligible"]:
        etat = f"Pause de {c.cooldown_minutes:g} min après la dernière alerte : pas de nouvelle alerte pour l'instant."
    elif rate > c.t_ai and n < c.n_min_ai:
        etat = f"Taux au-dessus du seuil mais seulement {n} traitements IA : volume insuffisant pour alerter."
    elif ai_hit:
        etat = "Seuil dépassé à ce contrôle : une alerte se déclenchera s'il l'est encore au contrôle suivant."
    elif rate >= c.t_ai - 0.15:
        etat = "Taux élevé mais sous le seuil : aucune alerte automatique."
    else:
        etat = "Taux sous le seuil : aucune alerte."
    ctl = controle_ia(day)
    return {"taux": rate if n else None, "n": n, "echecs": ctl["echecs"], "texte_echecs": echecs_txt(ctl),
            "fenetre": f"{ctl['debut']}–{ctl['heure']}",
            "seuil": c.t_ai, "controle": RD.clock(last["t"]), "regle": regle, "etat": etat}


def bilan(day) -> dict[str, Any]:
    """Bilan métier de la journée réellement exécutée (aucune comparaison entre politiques)."""
    k = kpis(day)
    fin = _final_counts(day)
    sup = supervision([day])
    waits = _service_waits(day)
    termines = sum(fin.values())
    return {"jour": jour_fr(day), "scenario": scenario_fr(day), "terminee": day.finished, "heure": RD.clock(day.clock),
            "demandes_recues": day.arrivals, "termines": termines, "non_termines": len(day.contact_events) - termines,
            "resolues": sum(fin[x] for x in RESOLUTIONS), "dont_ia_apparentes": fin["AI_APPARENT_RESOLUTION"],
            "abandonnees": fin["ABANDONMENT"], "autres_echecs": sum(fin[x] for x in FINALS if x not in RESOLUTIONS + ("ABANDONMENT",)),
            "decisions": k["decisions"]["value"], "decisions_ia": k["decisions_ia"]["value"],
            "charge_humaine": k["charge_humaine"]["value"], "rappels": rappels(day),
            "attente_moyenne": sum(waits) / len(waits) if waits else None, "attente_max": max(waits, default=None),
            "echecs_ia": day.ai_failures, "alertes": len(sup["alertes"]), "liste_alertes": sup["alertes"],
            "interventions": sup["interventions"]}
