"""Monitoring views of the Ozone Voyages dashboard (PPO V3 Risk-Aware): decisions, human workforce, callbacks, closing,
retrospective ground truth, contact explorer. Display only, French labels.

Sources, in this order of precedence:
* the agent's DecisionRecords (action executed, policy actually used, supervisor mode) and, for every decision point,
  the percept captured by LiveDay (observation, mask, PPO V3's own proposal and masked probabilities);
* the observable events per contact (agent/perception.py: an AI resolution is only APPARENT until a false resolution
  is discovered);
* after closing only, the simulator's ground truth (SimulationResult) for the academic retrospective summary. The truth
  is never shown while the day runs and never reaches PPO (the agent only sees percepts).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import numpy as np

from api.session import RD
from product import business as B

BANDES = ((0.0, 0.30, "0–30 %"), (0.30, 0.50, "30–50 %"), (0.50, 0.65, "50–65 %"), (0.65, 1.01, "65–100 %"))  # V3 report bands
DISPO = ("0", "1–2", "3–5", "6+")
SEUIL_RISQUE = 0.65  # threshold of the V3 risk term (training only), used here to describe scores
VERITE = {"RESOLVED_AI": "Résolu correctement par l'IA", "RESOLVED_HUMAN": "Résolu par un conseiller",
          "RESOLVED_CALLBACK": "Résolu par rappel", "FALSE_AI_DISCOVERED": "Fausse résolution IA",
          "FALSE_AI_UNDISCOVERED": "Fausse résolution IA (non découverte)", "ABANDONED": "Abandon",
          "MISSED_DEADLINE": "Échéance manquée", "CALLBACK_FAILED": "Rappel échoué (tentatives épuisées)",
          "CALLBACK_WINDOW_EXPIRED": "Rappel échoué (fenêtre expirée)", "CALLBACK_DROPOUT": "Rappel échoué (client perdu)",
          "UNFINISHED": "Non terminé à la fermeture"}
PHASE = {"HUMAN_QUEUE_ENTERED": "file", "AI_ESCALATION": "file", "HUMAN_SERVICE_STARTED": "conseiller",
         "HUMAN_SERVICE_COMPLETED": "conseiller", "CALLBACK_SCHEDULED": "rappel_attente",
         "CALLBACK_ATTEMPT_FAILED": "rappel_attente", "CALLBACK_ATTEMPT_STARTED": "rappel_appel",
         "CALLBACK_REACHED": "rappel_echange", "AI_ATTEMPT_STARTED": "ia", "AI_VISIBLE_FAILURE": "file",
         "WAIT_STARTED": "attente", "WAIT_REEVALUATION": "attente"}
PHASE_FR = {"file": "En file conseiller", "conseiller": "En traitement par un conseiller", "rappel_attente": "Rappel programmé",
            "rappel_appel": "Tentative de rappel en cours", "rappel_echange": "Client joint par rappel (échange en cours)",
            "ia": "En traitement par l'assistant IA", "attente": "Mis en attente", "recu": "Reçu (décision en cours)"}


def _band(s: float) -> str:
    return next(lab for lo, hi, lab in BANDES if lo <= s < hi)


def _dispo(h: int) -> str:
    return "0" if h == 0 else "1–2" if h <= 2 else "3–5" if h <= 5 else "6+"


def _phase(evs: list[dict]) -> str | None:
    """Current phase of a contact without final outcome (last phase event), None once it has a final outcome."""
    if any(e["type"] in B.FINALS for e in evs):
        return None
    ph = "recu"
    for e in evs:
        ph = PHASE.get(e["type"], ph)
    return ph


# ---------------------------------------------------------------------------------------------- AI Decision Monitoring
def decisions(day) -> dict[str, Any]:
    pairs = B._routed(day)
    tot = Counter(r["action"] for r, _ in pairs)
    par_contact = Counter(p["contact_id"] for _, p in pairs)
    ppo = [(r, p) for r, p in pairs if r["policy_used"] == "PPO"]
    # PPO V3's own argmax is computed on the usual mask: a decision whose mask an approved intervention restricted is an
    # intervention (listed below), not a discrepancy
    ecarts = sum(1 for r, p in ppo if not r.get("ai_blocked_by_intervention")
                 and (p.get("ppo") is None or p["ppo"]["action"] != r["action"]))
    libres = [(r, p) for r, p in ppo if r["action"] == "HUMAN" and p["mask"][0]]
    timeline: dict[float, Counter] = defaultdict(Counter)
    for r, _ in pairs:
        timeline[B.BUCKET * (r["t"] // B.BUCKET)][B.AFFECTATION[r["action"]]] += 1
    bandes = {lab: Counter() for _, _, lab in BANDES}
    dispo = {lab: Counter() for lab in DISPO}
    probs = defaultdict(list)
    for r, p in ppo:
        bandes[_band(p["ai_confidence"])][r["action"]] += 1
        dispo[_dispo(int(p["obs"]["humans_available"]))][r["action"]] += 1
        for a, v in (p.get("ppo") or {}).get("probs", {}).items():
            probs[a].append(v)
    interv = [{"heure": RD.clock(r["t"]), "contact": r["contact_id"], "politique": B.DECIDEUR[r["policy_used"]],
               "mode": B.ETAT[r["mode"]][0],
               "proposition": B.AFFECTATION[p["ppo"]["action"]] if p.get("ppo") else "indisponible",
               "executee": B.AFFECTATION[r["action"]],
               "differente": bool(p.get("ppo")) and p["ppo"]["action"] != r["action"]}
              for r, p in pairs if r["policy_used"] != "PPO" or r.get("ai_blocked_by_intervention")]
    mem = day.agent.memory
    return {
        "decisions": len(pairs), "contacts": len(par_contact), "contacts_multi": sum(1 for v in par_contact.values() if v > 1),
        "par_action": [{"action": a, "libelle": B.AFFECTATION[a], "decisions": tot[a],
                        "part": tot[a] / len(pairs) if pairs else None} for a in B.ACTIONS],
        "par_politique": {B.DECIDEUR[k]: v for k, v in Counter(r["policy_used"] for r, _ in pairs).items()},
        "ppo": len(ppo), "ppo_ecarts": ecarts,  # 0 expected: every PPO-executed action equals PPO V3's own argmax
        "humain_ia_autorisee": len(libres), "humain_ia_autorisee_conseiller_libre":
            sum(1 for _, p in libres if p["obs"]["humans_available"] > 0),
        "contraintes": sum(1 for _, p in pairs if sum(p["mask"]) == 1),
        "evolution": [{"heure": RD.clock(b)} | dict(c) for b, c in sorted(timeline.items())],
        "bandes": [{"bande": lab, "n": sum(c.values())} | {B.AFFECTATION[a]: c[a] for a in B.ACTIONS} for lab, c in bandes.items()],
        "disponibilite": [{"conseillers": lab, "n": sum(c.values())} | {B.AFFECTATION[a]: c[a] for a in B.ACTIONS}
                          for lab, c in dispo.items()],
        "scores": [{"score": round(p["ai_confidence"], 3), "action": B.AFFECTATION[r["action"]]} for r, p in ppo],
        "probas_moyennes": {B.AFFECTATION[a]: float(np.mean(v)) for a, v in probs.items()} if probs else {},
        "interventions": interv, "interventions_n": len(interv),
        "interventions_differentes": sum(1 for x in interv if x["differente"]),
        "superviseur": {"alertes": len(mem.records("EmergencyRecord")), "simulations": len(mem.records("WhatIfRecord")),
                        "propositions": len(day.inbox.requests),
                        "periodes_prudence": sum(1 for x in mem.records("PrudencePeriod") if x["phase"] == "start"),
                        "secours_technique": sum(1 for x in mem.records("TechnicalFallbackEvent") if x["phase"] == "start")},
    }


# ---------------------------------------------------------------------------------------------- Workforce Monitoring
def effectifs(day) -> dict[str, Any]:
    lp = day.agent.memory.last_percept
    obs = lp.observation if lp else None
    phases = Counter(ph for evs in day.contact_events.values() if (ph := _phase(evs)) is not None)
    pairs = B._routed(day)
    humains = [p for r, p in pairs if r["action"] == "HUMAN"]
    durees_h, durees_ia = [], []
    for evs in day.contact_events.values():
        start_h = start_ia = None
        for e in evs:
            if e["type"] == "HUMAN_SERVICE_STARTED":
                start_h = e["t"]
            elif e["type"] == "HUMAN_SERVICE_COMPLETED" and start_h is not None:
                durees_h.append(e["t"] - start_h)
                start_h = None
            elif e["type"] == "AI_ATTEMPT_STARTED":
                start_ia = e["t"]
            elif e["type"] in ("AI_APPARENT_RESOLUTION", "AI_VISIBLE_FAILURE") and start_ia is not None:
                durees_ia.append(e["t"] - start_ia)
                start_ia = None
    cfg = day.env.config.callback
    return {
        "heure": RD.clock(lp.timestamp) if lp else None,
        "planning": int(day.agent.public.rostered_advisors),
        "disponibles": int(obs.humans_available) if obs else None,
        "occupation": float(obs.human_utilization) if obs else None,
        "file": int(obs.human_queue_size) if obs else None,
        "attente_max": float(obs.oldest_human_wait) if obs else None,
        "en_traitement": phases["conseiller"], "rappels_en_appel": phases["rappel_appel"] + phases["rappel_echange"],
        "en_file_evenements": phases["file"], "phases": {PHASE_FR[k]: v for k, v in phases.items()},
        "temps_humain": B._human_minutes(day),
        "decisions_humain": len(humains),
        "humain_conseiller_libre": sum(1 for p in humains if p["obs"]["humans_available"] > 0),
        "humain_sans_conseiller_libre": sum(1 for p in humains if p["obs"]["humans_available"] == 0),
        "duree_conseiller": float(np.mean(durees_h)) if durees_h else None, "n_conseiller": len(durees_h),
        "duree_ia": float(np.mean(durees_ia)) if durees_ia else None, "n_ia": len(durees_ia),
        "rappels": B.rappels(day),
        "parametres_rappel": {"modele": cfg.model, "probabilite_reponse": cfg.answer_probability,
                              "tentatives_max": cfg.b1_5.max_attempts if cfg.model == "b1_5" else cfg.b1.max_attempts,
                              "fenetre_min": cfg.b1_5.max_delay_minutes, "delai_relance_min": cfg.retry_delay_minutes,
                              "minutes_par_tentative": cfg.attempt_minutes, "rappels_max_en_attente": cfg.max_pending,
                              "abandon_par_heure": cfg.b1_5.dropout_probability_per_hour,
                              "priorite": "les demandes en ligne sont servies avant les rappels (ONLINE_PRIORITY < CALLBACK_PRIORITY)"},
        "serie": [{"heure": s["clock"], "Taux d'occupation": s["human_utilization"], "Conseillers disponibles": s["humans_available"],
                   "File conseiller": s["human_queue"], "Mises en attente": s["wait_queue"], "Rappels en attente": s["callbacks_pending"],
                   "Attente la plus longue (min)": s["oldest_human_wait"]} for s in day.series if "humans_available" in s],
    }


# ---------------------------------------------------------------------------------------------- closing and ground truth
def cloture(day) -> dict[str, Any]:
    """Unfinished at Closing: contacts still open when the simulation horizon (21:00) is reached. Observable: no final
    outcome recorded; checked against the simulator's UNFINISHED outcomes."""
    if not day.finished:
        return {"terminee": False, "liste": [], "n": 0}
    truth = {c.contact_id: c.outcome.value for c in day.result.contacts}
    first = {}
    for r, p in B._routed(day):
        first.setdefault(p["contact_id"], (r, p))
    last = {}
    for r, p in B._routed(day):
        last[p["contact_id"]] = r
    rows = []
    for cid, evs in day.contact_events.items():
        ph = _phase(evs)
        if ph is None:
            continue
        r0, p0 = first[cid]
        arr = next((e["t"] for e in evs if e["type"] == "ARRIVAL"), r0["t"])
        rows.append({"contact": cid, "date": day.date.isoformat(), "arrivee": RD.clock(arr), "t": arr,
                     "demande": B.DEMANDE[p0["request_type"]], "decision": B.AFFECTATION[last[cid]["action"]],
                     "etat_fermeture": PHASE_FR[ph], "verite": VERITE[truth[cid]]})
    n_truth = sum(1 for v in truth.values() if v == "UNFINISHED")
    return {"terminee": True, "n": len(rows), "n_verite": n_truth, "coherent": len(rows) == n_truth
            and all(truth[x["contact"]] == "UNFINISHED" for x in rows), "liste": sorted(rows, key=lambda x: x["t"]),
            "fermeture": RD.clock(day.horizon)}


def retrospective(day) -> dict[str, Any]:
    """Academic end-of-day summary with the simulator's ground truth (available only after closing). Definitions of the
    frozen protocol (baselines/metrics.py policy_day_metrics); this day ran WITH the supervisor, the DEV results without."""
    if not day.finished:
        return {"disponible": False}
    res, m = day.result, day.metrics
    oc = Counter(c.outcome.value for c in res.contacts)
    ev = Counter(e.event_type.value for e in res.events)
    waits = [c.online_wait_minutes for c in res.contacts]
    n = len(res.contacts)
    return {"disponible": True, "instances": n, "clients_racines": m["roots"],
            "resolution_correcte_racine": m["resolution_rate_root"],
            "resolution_correcte_instance": m["resolution_rate_instance"],
            "correctes": oc["RESOLVED_AI"] + oc["RESOLVED_HUMAN"] + oc["RESOLVED_CALLBACK"],
            "ia_correctes": oc["RESOLVED_AI"], "fausses_ia": ev["AI_FALSE_RESOLUTION"],
            "fausses_ia_decouvertes_journee": ev["FALSE_AI_DISCOVERED"],
            "fausses_ia_reglees_fermeture": ev["FALSE_AI_SETTLED_AT_HORIZON"],
            "abandons": oc["ABANDONED"], "taux_abandon": m["abandonment_rate"], "non_termines": oc["UNFINISHED"],
            "attente_moyenne": m["online_wait_mean"], "attente_p95": float(np.percentile(waits, 95)) if waits else None,
            "minutes_humaines": m["human_busy_minutes"], "issues": {VERITE[k]: v for k, v in oc.most_common()},
            "action_share": m["action_share"], "rappels_programmes": m["callbacks_scheduled"]}


# ---------------------------------------------------------------------------------------------- explanations
def interpretation(action: str, p: dict) -> str:
    """Plain reading of the OBSERVABLE context of one PPO V3 decision. States facts only; never claims to know the
    network's internal reasoning."""
    o, s = p["obs"], p["ai_confidence"]
    h, q = int(o["humans_available"]), int(o["human_queue_size"])
    ia_ok = p["mask"][0]
    if sum(p["mask"]) == 1:
        return f"Une seule action était autorisée par les règles du centre : {B.AFFECTATION[action].lower()}."
    pct = round(s * 100)  # the level follows the displayed value
    niveau = "faible" if pct < 50 else "modéré" if pct < SEUIL_RISQUE * 100 else "élevé"
    score = f"Le score de réussite IA estimé est {niveau} ({pct} %)"
    cons = (f"{h} conseiller(s) disponible(s)" if h else "aucun conseiller immédiatement disponible") + \
        (f", {q} client(s) en file" if q else "")
    if not ia_ok and action != "HUMAN":
        motif = ", ".join(B.MOTIF.get(m, m) for m in p["mask_reasons"].get("AI", [])) or "masque d'actions"
        cons = f"l'assistant IA n'était pas autorisé ({motif}) ; {cons}"
    if action == "HUMAN" and ia_ok:
        txt = f"{score} et {cons}. PPO V3 a sélectionné un traitement humain"
        txt += "." if h else " : la demande rejoint la file des conseillers."
        if s >= SEUIL_RISQUE:
            txt += " Le score IA était pourtant élevé : le score n'est pas la seule variable observée par la politique."
        return txt
    if action == "HUMAN":
        motif = ", ".join(B.MOTIF.get(m, m) for m in p["mask_reasons"].get("AI", [])) or "masque d'actions"
        return f"L'assistant IA n'était pas autorisé pour cette demande ({motif}) ; {cons}. PPO V3 a sélectionné un traitement humain."
    if action == "AI":
        txt = f"{score} ; {cons}. PPO V3 a confié la demande à l'assistant IA."
        if pct < SEUIL_RISQUE * 100:
            txt += " Le score étant inférieur à 65 %, le risque d'échec ou de fausse résolution est plus élevé."
        return txt
    if action == "WAIT":
        return f"{score} ; {cons}. PPO V3 a choisi une mise en attente courte, suivie d'une nouvelle décision."
    return (f"{score} ; {cons} ; le client accepte d'être rappelé. PPO V3 a programmé un rappel "
            "(traité par un conseiller, après les demandes en ligne).")


def explorer(day, cid: str) -> dict[str, Any] | None:
    d = B.contact_detail(day, cid)
    if d is None:
        return None
    items = [(r, p) for r, p in B._routed(day) if p["contact_id"] == cid]
    o0 = items[0][1]["obs"]
    d["info"] |= {"Valeur estimée de la demande": f"{o0['request_value']:.2f} (échelle 0–1)".replace(".", ","),
                  "Score IA estimé": f"{items[0][1]['ai_confidence'] * 100:.0f} %"}
    for h, (r, p) in zip(d["decisions"], items):
        pr = p.get("ppo")
        h["proposition"] = B.AFFECTATION[pr["action"]] if pr else None
        h["proposition_code"] = pr["action"] if pr else None
        h["probas"] = {B.AFFECTATION[a]: v for a, v in pr["probs"].items()} if pr else None
        h["intervention"] = r["policy_used"] != "PPO" or bool(r.get("ai_blocked_by_intervention"))
        h["ia_retiree"] = bool(r.get("ai_blocked_by_intervention"))
        h["explication"] = (
            f"L'intervention {r['intervention_id']} approuvée par le responsable a retiré l'assistant IA pour cette demande ; "
            f"PPO V3 a choisi {B.AFFECTATION[r['action']].lower()} parmi les actions restantes"
            + (f" (sur le masque habituel, il proposait : {B.AFFECTATION[pr['action']].lower()})." if pr else ".")
        ) if h["ia_retiree"] else interpretation(r["action"], p) if r["policy_used"] == "PPO" else (
            f"Décision exécutée par la {B.DECIDEUR[r['policy_used']].lower()} (état du superviseur : {B.ETAT[r['mode']][0]}) ; "
            + (f"PPO V3 aurait proposé : {B.AFFECTATION[pr['action']].lower()}." if pr else "proposition PPO V3 indisponible."))
    evs = day.contact_events.get(cid, [])
    waits = [float(e["data"]["online_wait"]) for e in evs if "online_wait" in e["data"]]
    durees = []
    start = None
    for e in evs:
        if e["type"] in ("HUMAN_SERVICE_STARTED", "AI_ATTEMPT_STARTED"):
            start = e["t"]
        elif e["type"] in ("HUMAN_SERVICE_COMPLETED", "AI_APPARENT_RESOLUTION", "AI_VISIBLE_FAILURE") and start is not None:
            durees.append(e["t"] - start)
            start = None
    # timeline: events and decisions, in time order
    tl = []
    for x in d["evenements"]:
        tl.append((x["t"], 0 if x["type"] == "ARRIVAL" else 2, x["heure"], x["evenement"]
                   + (f" (tentative {x['tentative']})" if "tentative" in x else ""), x["type"]))
    for x in d["decisions"]:
        tl.append((x["t"], 1, x["heure"], f"Score IA estimé : {x['confiance_ia'] * 100:.0f} %", "SCORE"))
        if x.get("ia_retiree"):
            tl.append((x["t"], 1.1, x["heure"], f"Assistant IA retiré par l'intervention {x['intervention_id']}", "SUPERVISEUR"))
            tl.append((x["t"], 1.2, x["heure"], f"Décision PPO V3 (masque restreint) : {x['action']}", "PPO"))
        elif x["intervention"]:
            tl.append((x["t"], 1.1, x["heure"], f"Proposition PPO V3 : {x['proposition'] or 'indisponible'}", "PPO"))
            tl.append((x["t"], 1.2, x["heure"], f"Action exécutée : {x['action']} ({x['decideur']})", "SUPERVISEUR"))
        else:
            tl.append((x["t"], 1.1, x["heure"], f"Décision PPO V3 : {x['action']}", "PPO"))
    d["timeline"] = [{"heure": h, "texte": t, "type": k} for _, _, h, t, k in sorted(tl, key=lambda z: (z[0], z[1]))]
    d["attente_totale"] = sum(waits) if waits else None
    d["duree_traitement"] = sum(durees) if durees else None
    ph = _phase(evs)
    d["etat_actuel"] = (B.RESULTAT_FINAL.get(next((e["type"] for e in reversed(evs) if e["type"] in B.FINALS), ""), None)
                        if ph is None else ("Non terminé à la fermeture — " + PHASE_FR[ph] if day.finished else PHASE_FR[ph]))
    d["non_termine_fermeture"] = day.finished and ph is not None
    d["apparente"] = d["resultat"] == B.RESULTAT_FINAL["AI_APPARENT_RESOLUTION"]
    d["verite"] = None
    if day.finished:
        c = next(c for c in day.result.contacts if c.contact_id == cid)
        d["verite"] = VERITE[c.outcome.value]
    return d


def demo_days(ops, family: str) -> list[dict[str, Any]]:
    return [x | {"jour": B.jour_fr_index(x["index"])} for x in ops.seeds(family)]
