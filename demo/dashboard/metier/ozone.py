"""Ozone Voyages — Centre de relation client : page métier unique (pilotage intelligent des demandes clients).

En-tête (scénario, heure simulée, statut de la simulation, politique active), puis « À surveiller » (validation demandée,
demandes en attente) toujours visible, puis un onglet par sujet : vue d'ensemble (indicateurs groupés par thème, guide de
lecture) · demandes en direct (liste + parcours d'un contact) · historique clients (par client, par contact, retours,
prise en charge par heure) · activité et qualité · superviseur. Le mode démonstration s'ouvre depuis l'en-tête (fenêtre
de dialogue). Toutes les données viennent du service
(demo/product/server.py, GET /biz/*, /live/*) : Digital Twin réel, politique PPO V3 Risk-Aware gelée (checkpoint
vérifié par SHA-256, aucune autre politique RL), superviseur Phase F gelé.

Structure Streamlit : l'en-tête et les fenêtres de dialogue sont dans l'exécution principale (elles restent ouvertes
pendant les rafraîchissements) ; les zones de données sont des fragments rafraîchis toutes les quelques secondes.
"""

from functools import partial

import altair as alt
import pandas as pd
import streamlit as st

from metier import commun as C

ss = st.session_state
VITESSES = {"Lente": 0.5, "Normale": 1.0, "Rapide": 2.0}
PHASE = {"pret": ("Prête · en attente de démarrage", "#6B7280"), "en_cours": ("En cours", "#1E8E3E"),
         "pause": ("En pause", "#E37400"), "terminee": ("Simulation clôturée", "#1565C0"),
         "echec": ("Simulation interrompue (erreur)", "#B42318")}
BADGE_AFF = {"Assistant IA": ("#E8F0FE", "#1A4FA0"), "Conseiller humain": ("#FFF1E0", "#9A4A00"),
             "En attente": ("#F1F3F5", "#4B5563"), "Rappel programmé": ("#E6F6F4", "#11645B")}
BADGE_ETAT = {"En cours": ("#E8F0FE", "#1A4FA0"), "En attente": ("#FFF4E5", "#8A4B00"),
              "Rappel en cours": ("#E6F6F4", "#11645B"), "Terminé": ("#F1F3F5", "#374151"),
              "Non terminé à la fermeture": ("#FDE8E8", "#9B1C1C")}
BADGE_TRAITE = {"Assistant IA": BADGE_AFF["Assistant IA"], "Conseiller humain": BADGE_AFF["Conseiller humain"],
                "IA puis conseiller": ("#F3E8FF", "#6B21A8"), "Aucune prise en charge": ("#F1F3F5", "#4B5563")}
TRAITE_COULEUR = {"Assistant IA": C.BLEU, "Conseiller humain": C.ORANGE, "IA puis conseiller": "#8E44AD",
                  "Aucune prise en charge": "#90A4AE"}
AFF_COULEUR = {"Assistant IA": C.BLEU, "Conseiller humain": C.ORANGE, "En attente": "#90A4AE", "Rappel programmé": "#26A69A"}
ETATS = ["Tous les statuts", "En cours", "En attente", "Rappel en cours", "Terminé", "Non terminé à la fermeture"]
AFFS = ["Tous les routages", "Assistant IA", "Conseiller humain", "En attente", "Rappel programmé"]
RESULTATS = ["Tous les résultats", "Résolu", "Abandon", "Échec", "Aucun pour l'instant"]
CANAUX = ["Tous les canaux", "Téléphone", "Chat", "WhatsApp", "Email"]
TRAITES = ["Tous les traitements", "Assistant IA", "Conseiller humain", "IA puis conseiller", "Aucune prise en charge"]
CLIENTS = ["Tous les clients", "Clients revenus"]
ETAPE = {"ARRIVAL": "📥", "AI_ATTEMPT_STARTED": "🤖", "AI_APPARENT_RESOLUTION": "✅", "HUMAN_RESOLVED": "✅",
         "CALLBACK_RESOLVED": "✅", "AI_VISIBLE_FAILURE": "⚠️", "FALSE_AI_DISCOVERED": "⚠️", "AI_ESCALATION": "↪️",
         "ABANDONMENT": "⛔", "HUMAN_QUEUE_ENTERED": "⏳", "WAIT_STARTED": "⏳", "HUMAN_SERVICE_STARTED": "🧑‍💼",
         "CALLBACK_SCHEDULED": "📅", "CALLBACK_ATTEMPT_STARTED": "📞", "CALLBACK_ATTEMPT_FAILED": "📵",
         "CALLBACK_REACHED": "📞", "CALLBACK_FAILED": "⛔", "CALLBACK_WINDOW_EXPIRED": "⛔", "CALLBACK_DROPOUT": "⛔",
         "DEADLINE_MISSED": "⛔"}
ORIENTATION = {"AI": "La demande est confiée à l'assistant IA.", "HUMAN": "La demande rejoint la file des conseillers.",
               "WAIT": "La demande est mise en attente courte, puis réévaluée.",
               "CALLBACK": "Un rappel est programmé : un conseiller rappellera le client."}
INTRO = {"📊 Vue d'ensemble": "Les chiffres clés de la journée simulée, regroupés par thème et mis à jour en continu.",
         "📋 Demandes en direct": "Toutes les demandes de la journée en cours. Cliquez sur une ligne pour suivre son parcours "
                                 "étape par étape, de l'arrivée au résultat.",
         "👥 Historique clients": "Tout ce qui s'est passé pour chaque client : ses contacts, qui les a traités et ses "
                                 "éventuels retours. Les journées terminées restent disponibles après un redémarrage.",
         "📈 Activité et qualité": "L'évolution de la journée par tranche de 15 minutes : volume, routage, charge des "
                                  "conseillers, résolutions et échecs.",
         "🛡️ Superviseur": "Le superviseur contrôle le centre toutes les 15 minutes, à la première demande reçue après chaque "
                          "échéance, et propose au responsable une restriction temporaire de l'IA si la situation se "
                          "dégrade ; rien n'est appliqué sans son approbation."}
ONGLETS = list(INTRO)  # one tab per subject; « À surveiller » stays above the tabs

C.setup()
st.markdown("""<style>
[data-testid="stElementToolbar"] {display:none;}
.stApp {background:#F6F8FC;}
.ov-head {background:linear-gradient(90deg,#FFFFFF 0%,#EEF5FF 100%); border:1px solid #E1E8F2; border-radius:16px;
          padding:.75rem 1rem;}
.ov-h1 {font-size:1.5rem; font-weight:800; color:#0B2545; line-height:1.15;}
.ov-h2 {color:#1565C0; font-size:.95rem; font-weight:600; margin:.1rem 0 .35rem 0;}
.ov-chip {display:inline-block; border-radius:999px; padding:.2rem .7rem; font-size:.82rem; font-weight:600; margin:.1rem .25rem .1rem 0;}
.ov-pill {display:inline-block; border-radius:6px; padding:.05rem .45rem; font-size:.78rem; font-weight:600; margin:.05rem .15rem .05rem 0;}
.ov-tl {border-left:2px solid #D6DEE8; margin-left:.4rem; padding-left:.8rem;}
.ov-tl div {margin:.12rem 0; font-size:.86rem;} .ov-tl b {color:#0B2545;}
.ov-empty {background:#fff; border:1px dashed #CBD5E1; border-radius:12px; padding:1.2rem; text-align:center; color:#4B5563;}
.ov-kpi .v {font-size:clamp(1.15rem, 1.9vw, 1.7rem);}
.ov-kpi.s {padding:.45rem .7rem;} .ov-kpi.s .v {font-size:1.15rem;}
.ov-meta-l {font-size:.72rem; color:#6B7280; text-transform:uppercase; letter-spacing:.3px; font-weight:600;}
.ov-meta-v {font-size:.95rem; color:#0B2545; font-weight:700;}
.ov-step {display:flex; gap:.6rem; margin:.35rem 0;}
.ov-step .n {flex:0 0 1.5rem; height:1.5rem; border-radius:999px; background:#1565C0; color:#fff; font-size:.78rem;
             font-weight:700; display:flex; align-items:center; justify-content:center;}
.ov-step .c {font-size:.87rem; color:#374151;} .ov-step .c b {color:#0B2545;}
.ov-group {font-size:.78rem; font-weight:700; color:#1565C0; text-transform:uppercase; letter-spacing:.4px;
            border-bottom:1px solid #DCE6F2; padding-bottom:.2rem; margin:.6rem 0 .45rem 0;}
.ov-intro {color:#4B5563; font-size:.9rem; margin:.2rem 0 .6rem 0;}
.ov-twin {display:inline-block; background:#F3E8FF; color:#6B21A8; border-radius:999px; padding:.05rem .55rem;
          font-size:.74rem; font-weight:600;}
</style>""", unsafe_allow_html=True)


def badge(text: str, colors: dict, key: str | None = None) -> str:
    bg, fg = colors.get(key or text, ("#F1F3F5", "#374151"))
    return f"<span class='ov-pill' style='background:{bg};color:{fg}'>{text}</span>"


def badge_resultat(r: str) -> str:
    if r.startswith("Résolu"):
        return badge(r, {r: ("#E6F4EA", "#1E6B34")})
    return badge(r, {r: ("#FDE8E8", "#9B1C1C")}) if r not in ("—", "") else badge("—", {})


def carte(col, label: str, m: dict, fmt, small: bool = False, color: str | None = None) -> None:
    cls = "ov-kpi s" if small else "ov-kpi"
    top = f" style='border-top:3px solid {color}'" if color else ""
    if m["available"]:
        col.markdown(f"<div class='{cls}'{top}><div class='l'>{label}</div><div class='v'>{fmt(m['value'])}</div>"
                     f"<div class='n'>{m.get('note') or ''}</div></div>", unsafe_allow_html=True)
    else:
        col.markdown(f"<div class='{cls} na'><div class='l'>{label}</div><div class='v'>Indisponible</div>"
                     f"<div class='n'>{m.get('note') or 'aucune donnée pour l’instant'}</div></div>", unsafe_allow_html=True)


modele = C.get("/biz/model")
if not modele["ok"]:
    st.error(f"**PPO V3 Risk-Aware n'a pas pu être chargé : la démonstration est bloquée.**\n\nCause : {modele['error']}\n\n"
             "Aucune autre politique n'est utilisée à sa place. Vérifiez demo/models/ppo_v3_risk_aware/ (checkpoint et "
             "SHA-256 de model_card.json), puis relancez le service.")
    st.stop()


# ---------------------------------------------------------------------------------------------- dialogues
@st.dialog("Préparer une démonstration", width="large")
def preparer() -> None:
    sc = C.get("/biz/scenarios")
    o = C.get("/biz/overview")
    lab = {s["code"]: s for s in sc}
    code = st.radio("Scénario de la journée", list(lab), format_func=lambda c: lab[c]["libelle"], horizontal=True)
    st.markdown(f"<div class='ov-card'><div class='t'>{lab[code]['libelle']}</div><div class='m'>{lab[code]['description']}<br>"
                f"Journée sélectionnée automatiquement : <b>{lab[code]['journee']}</b> (prochaine journée de ce type dans un "
                "ordre fixé à l'avance, quel que soit son résultat)</div></div>", unsafe_allow_html=True)
    vit = st.radio("Vitesse de la démonstration", list(VITESSES), index=1, horizontal=True,
                   help="Lente : 1 h simulée ≈ 40 s · Normale ≈ 20 s · Rapide ≈ 10 s. La vitesse ne change pas les décisions.")
    busy = o["phase"] in ("en_cours", "pause")
    ok = True
    if busy:
        ok = st.checkbox(f"Interrompre la journée en cours ({o['jour']}, {o['scenario']}, {o['heure']})")
    a, b = st.columns(2)
    if a.button("▶ Démarrer", type="primary", width="stretch", disabled=not ok):
        C.post("/live/speed", params={"x": VITESSES[vit]})
        C.post("/live/start", json={"family": code})
        ss.pop("client", None)
        st.query_params.clear()
        st.rerun()
    if busy and b.button("Appliquer seulement la vitesse", width="stretch"):
        C.post("/live/speed", params={"x": VITESSES[vit]})
        st.rerun()


@st.dialog("Bilan de la journée", width="large")
def bilan() -> None:
    b = C.get("/biz/bilan")
    st.markdown(f"**{b['jour']} · {b['scenario']}** — {'simulation clôturée à ' + b['heure'] if b['terminee'] else 'en cours, à ' + b['heure']}")
    na = lambda v, f: f(v) if v is not None else "Indisponible"
    cb = b["rappels"]
    lignes = ((("Contacts reçus", C.num(b["demandes_recues"], 0)), ("Contacts résolus", C.num(b["resolues"], 0)),
               ("Contacts abandonnés", C.num(b["abandonnees"], 0)), ("Contacts non terminés", C.num(b["non_termines"], 0))),
              (("Décisions vers l'IA", na(b["decisions_ia"], C.pct)), ("Charge humaine", C.duree(b["charge_humaine"])),
               ("Attente moyenne / max.", f"{na(b['attente_moyenne'], C.duree)} / {na(b['attente_max'], C.duree)}"),
               ("Échecs IA observés", C.num(b["echecs_ia"], 0))),
              (("Rappels programmés", C.num(cb["programmes"], 0)), ("Rappels résolus", C.num(cb["resolus"], 0)),
               ("Rappels échoués", C.num(cb["echoues"], 0)), ("Alertes du superviseur", C.num(b["alertes"], 0))))
    for ligne in lignes:
        for col, (l, v) in zip(st.columns(4), ligne):
            col.markdown(f"<div class='ov-kpi s'><div class='l'>{l}</div><div class='v'>{v}</div></div>", unsafe_allow_html=True)
    st.caption(f"Résolus : dont {b['dont_ia_apparentes']} résolutions IA apparentes (fausses résolutions découvertes exclues). "
               f"Autres issues sans résolution : {b['autres_echecs']} (rappels échoués, échéances manquées, fausses résolutions "
               f"découvertes). Non terminés : contacts encore en cours à {b['heure']}. Rappels encore ouverts : {cb['ouverts']}. "
               f"{b['decisions']} décisions de routage. Calculé sur les événements de la journée simulée.")
    if b["liste_alertes"]:
        st.markdown("**Principales alertes**")
        for a in b["liste_alertes"][:5]:
            st.markdown(f"- {a['heure']} · {a['alerte']} {C.pct(a['valeur'])} (seuil {C.pct(a['seuil'])}) — {a['decision']}"
                        + (f" · {a['suite']}" if a["suite"] else ""))
    for i in b["interventions"]:
        st.markdown(f"- Proposition à {i['envoyee']} ({i['proposition'].lower()}) : **{i['reponse']}**")
    if st.button("Préparer une nouvelle démonstration", type="primary"):
        ss.ouvrir = "preparer"
        st.rerun()


# ---------------------------------------------------------------------------------------------- en-tête
h = st.columns([2.2, 3.6, 1.2], vertical_alignment="center")
h[0].markdown("<div class='ov-h1'>✈ Ozone Voyages — Centre de relation client</div>"
              "<div class='ov-h2'>Pilotage intelligent des demandes clients</div>"
              "<span class='ov-demo'>Simulation — Données synthétiques</span>", unsafe_allow_html=True)
if h[2].button("🎬 Préparer une démonstration", width="stretch"):
    preparer()
if ss.pop("ouvrir", None) == "preparer":
    preparer()
if ss.pop("ouvrir_bilan", False):
    bilan()


@st.fragment(run_every=2.0)
def statut() -> None:
    o = C.get("/biz/overview")
    ph = o["phase"]
    lib, coul = PHASE[ph]
    if ph == "terminee" and o["heure"] == o["fermeture"]:  # l'heure affichée est bien l'horizon de la simulation
        lib = f"{lib} à {o['fermeture']}"
    meta = lambda l, v: f"<div><div class='ov-meta-l'>{l}</div><div class='ov-meta-v'>{v}</div></div>"
    c = st.columns([3, 1], vertical_alignment="center")
    if ph == "pret":
        c[0].markdown(f"<div style='display:flex;gap:1.1rem;justify-content:flex-end'>{meta('Simulation', lib)}</div>",
                      unsafe_allow_html=True)
        return
    e = o["etat"]
    c[0].markdown("<div style='display:flex;gap:1.1rem;justify-content:flex-end;align-items:center;flex-wrap:wrap'>"
                  f"<div><div class='ov-meta-l'>Heure simulée</div><div class='ov-clock'>{o['heure']}</div></div>"
                  + meta("Scénario", o["scenario"]) + meta("Journée", o["jour"])
                  + meta("Simulation", f"<span style='color:{coul}'>● {lib}</span>")
                  + meta("Superviseur", f"<span style='color:{C.NIVEAU_COULEUR[e['niveau']]}'>● {e['libelle']}</span>")
                  + "</div>", unsafe_allow_html=True)
    with c[1]:
        if ph == "en_cours" and st.button("⏸ Pause", width="stretch", key="pause"):
            C.post("/live/pause")
            st.rerun(scope="fragment")
        elif ph == "pause" and st.button("▶ Reprendre", width="stretch", type="primary", key="reprendre"):
            C.post("/live/resume")
            st.rerun(scope="fragment")
        elif ph == "terminee" and st.button("📋 Consulter le bilan", width="stretch", type="primary", key="bilan_h"):
            ss.ouvrir_bilan = True
            st.rerun()


with h[1]:
    statut()


# ---------------------------------------------------------------------------------------------- indicateurs
def selectionner(key: str) -> None:
    rows = ss[key].selection.rows
    if rows:
        date, cid = ss[f"{key}_ids"][rows[0]]
        ss.client = f"{date}|{cid}"
        st.query_params["client"] = ss.client


def reinitialiser() -> None:
    ss.recherche, ss.f_statut, ss.f_aff, ss.f_res = "", ETATS[0], AFFS[0], RESULTATS[0]


def groupe(titre: str) -> None:
    st.markdown(f"<div class='ov-group'>{titre}</div>", unsafe_allow_html=True)


def pas_encore(quoi: str) -> None:
    st.markdown(f"<div class='ov-empty'>{quoi} s'affichera dès le démarrage d'une démonstration.</div>", unsafe_allow_html=True)


@st.fragment(run_every=2.0)
def indicateurs() -> None:
    """Les 12 indicateurs de la journée, regroupés par thème."""
    k = C.get("/biz/overview")["kpis"]
    entier = lambda v: C.num(v, 0)
    en, cb = k["en_ligne"], k["rappels_en_attente"]
    ia = k["echec_ia"]
    lvl = C.ROUGE if ia["available"] and ia["value"] > 0.6 else C.ORANGE if ia["available"] and ia["value"] >= 0.45 else None
    a, b = st.columns([2, 1], gap="large")
    with a:
        groupe("Demandes clients")
        r = st.columns(4)
        carte(r[0], "Contacts reçus", k["contacts_recus"], entier)
        carte(r[1], "Demandes en attente", en | ({"note": f"en ligne · + {cb['value']} rappel(s) en attente"
                                                          + (f" · {cb['note']}" if cb["note"] else "")}
                                                 if en["available"] else {}), entier)
        carte(r[2], "Taux de résolution observé", k["resolution"], lambda v: C.pct(v, 1))
        carte(r[3], "Taux d'abandon", k["abandon"], lambda v: C.pct(v, 1))
    with b:
        groupe("Routage et assistant IA")
        r = st.columns(2)
        carte(r[0], "Décisions vers l'IA", k["decisions_ia"], C.pct)
        carte(r[1], "Échecs IA · dernier contrôle", ia | {"note": f"{ia['note']} · seuil 60 %"}, C.pct, color=lvl)
    a, b = st.columns(2, gap="large")
    with a:
        groupe("Conseillers")
        r = st.columns(3)
        carte(r[0], "Conseillers disponibles", k["conseillers_disponibles"], entier, small=True)
        carte(r[1], "Occupation des conseillers", k["occupation_conseillers"], C.pct, small=True)
        carte(r[2], "Charge humaine cumulée", k["charge_humaine"] | {"note": "interactions terminées depuis 08:00"}, C.duree,
              small=True)
    with b:
        groupe("Rappels")
        r = st.columns(3)
        carte(r[0], "Rappels programmés", k["rappels_programmes"] | {"note": f"dont {k['rappels_ouverts']['value']} encore ouvert(s)"},
              entier, small=True)
        carte(r[1], "Rappels résolus", k["rappels_resolus"], entier, small=True)
        carte(r[2], "Rappels échoués", k["rappels_echoues"], entier, small=True)


def guide() -> None:
    with st.expander("ℹ️ Comment lire ce tableau de bord"):
        st.markdown(
            "- **Contact** : une demande reçue (téléphone, chat, WhatsApp ou email). **Client** : un contact et son éventuel "
            "**retour** dans la même journée (ex. C00740 puis C00740-R1).\n"
            "- **Routage décidé** : où la politique de routage (PPO V3) envoie la demande : assistant IA, conseiller, courte "
            "attente ou rappel. **Traité par** : qui a réellement pris la demande en charge, d'après ce qui s'est passé.\n"
            "- **Résolution IA apparente** : l'assistant IA semble avoir résolu la demande, mais une erreur peut être découverte "
            "plus tard (**fausse résolution IA**) ; le client peut alors revenir.\n"
            "- **Rappel** : un conseiller rappellera le client plus tard ; un rappel programmé n'est pas encore une résolution.\n"
            "- **Superviseur** : contrôle le centre toutes les 15 minutes, à la première demande reçue après chaque échéance "
            "(sans nouvelle demande, pas de contrôle), et propose au responsable une **restriction temporaire de l'IA** "
            "si la situation se dégrade : pendant l'intervention approuvée, PPO V3 continue d'orienter les demandes mais "
            "l'assistant IA est réservé aux demandes à faible risque.\n"
            "- Toutes les données sont **synthétiques** : elles viennent d'une journée simulée par le Digital Twin.")


RESTRICTION = ("l'assistant IA reste autorisé uniquement pour les demandes à faible risque (score IA ≥ 80 %, sensibilité "
               "faible, urgence non élevée, et IA déjà autorisée par les règles métier)")


def valeur(trigger: str | None, v: float) -> str:
    return C.num(v, 2) if trigger == "QUEUE_GROWTH" else C.pct(v)  # hausse de file : demandes / 15 min, pas un taux


def repondre(v: dict, decision: str) -> bool:
    """Réponse à LA proposition affichée (simulation, proposition et version transmises) ; un refus du service est
    affiché tel quel : la réponse n'est jamais reportée sur une autre proposition."""
    r = C.post("/live/manager", json={"run_id": v["run_id"], "request_id": v["request_id"], "decision": decision,
                                      "expected_version": v["version"]})
    if r.status_code != 200:
        st.error(f"Réponse non appliquée : {r.json().get('detail', r.text)}")
        return False
    return True


@st.fragment(run_every=2.0)
def a_surveiller() -> None:
    """Ce qui demande une action ou de l'attention, visible quel que soit l'onglet ouvert."""
    o = C.get("/biz/overview")
    if o["phase"] == "pret":
        st.markdown("<div class='ov-empty' style='margin-top:.8rem'><b>Aucune journée en cours.</b><br>Cliquez sur « Préparer une "
                    "démonstration » pour choisir un scénario : les contacts arriveront progressivement et la politique de "
                    "routage les orientera en direct.</div>", unsafe_allow_html=True)
        return
    s = o.get("sante") or {}
    if o["phase"] == "echec":
        st.error(f"**Simulation interrompue à {s.get('erreur_heure')}** : {s.get('erreur')}. Aucune action n'a été choisie à la "
                 "place de la décision impossible ; préparez une nouvelle démonstration (en haut à droite).")
    elif s.get("progression_bloquee"):
        st.warning("La simulation ne progresse plus alors qu'elle est en cours : l'horloge est bloquée.")
    if s.get("superviseur_degrade"):
        st.warning(f"Superviseur en erreur ({s.get('derniere_erreur_superviseur')}) : le contrôle n'a pas pu être fait, le "
                   "routage continue normalement.")
    if o["phase"] == "terminee":
        st.success(f"Simulation clôturée à {o['fermeture']}. Consultez le bilan ou préparez une nouvelle démonstration "
                   "(en haut à droite).")

    att = C.get("/biz/attention")
    v = att["validation"]
    if v:
        with st.container(border=True):
            a = v.get("alert") or {}
            w = a.get("whatif") or {}
            st.markdown(f"#### 🔔 Validation demandée · {v['sent']} · proposition {v['request_id']}")
            st.markdown(f"**Situation détectée :** {C.TRIGGER_FR.get(a.get('trigger'), 'indicateur')} de "
                        f"**{valeur(a.get('trigger'), a.get('observed', 0))}** (seuil "
                        f"{valeur(a.get('trigger'), a.get('threshold', 0))}).  \n**Proposition du superviseur :** pendant "
                        f"{v['duration']:g} minutes, {RESTRICTION}. PPO V3 continue d'orienter les demandes ; retour automatique "
                        "au fonctionnement habituel à la fin.")
            if w:
                st.markdown(f"**Estimation du superviseur :** sur {w['k']} évolutions simulées des 2 prochaines heures, cette "
                            f"restriction fait mieux dans {C.pct(w['share_positive'])} des cas (effet estimé "
                            f"{C.num(w['estimated_gain'], 1, True)} points sur l'indicateur de service du simulateur).")
            st.caption(f"Sans réponse avant {v['expires_at']}, la proposition expire : aucune restriction n'est appliquée.")
            b1, b2, _ = st.columns([1, 1, 4])
            if b1.button("✅ Approuver", type="primary", key=f"ok{v['run_id']}{v['request_id']}", width="stretch"):
                if repondre(v, "approve"):
                    st.toast(f"Proposition approuvée : restriction de l'IA pendant {v['duration']:g} minutes.")
                    st.rerun(scope="fragment")
            if b2.button("❌ Refuser", key=f"no{v['run_id']}{v['request_id']}", width="stretch"):
                if repondre(v, "refuse"):
                    st.toast("Proposition refusée : PPO V3 continue avec le masque habituel.")
                    st.rerun(scope="fragment")
    chips = []
    if att["en_attente"]:
        chips.append((f"⏳ {len(att['en_attente'])} demande(s) en attente en ligne", "#FFF4E5", "#8A4B00"))
    if att["rappels"]:
        chips.append((f"📞 {len(att['rappels'])} rappel(s) en cours", "#E6F6F4", "#11645B"))
    for i in att["incidents"]:
        chips.append(("⚠️ " + i["texte"], "#FDE8E8", "#9B1C1C"))
    html = "".join(f"<span class='ov-chip' style='background:{bg};color:{fg}'>{t}</span>" for t, bg, fg in chips)
    st.markdown("<div style='margin:.45rem 0 .1rem 0'><b style='color:#0B2545'>À surveiller :</b> "
                + (html or "<span class='ov-note'>Aucune demande nécessitant une intervention actuellement.</span>") + "</div>",
                unsafe_allow_html=True)


# ---------------------------------------------------------------------------------------------- suivi des demandes
def groupe_resultat(r: str) -> str:
    return "Aucun pour l'instant" if r == "—" else "Résolu" if r.startswith("Résolu") else "Abandon" if r == "Abandon" else "Échec"


def col_badge(colors: dict):
    return lambda c: [f"background-color:{colors.get(v, ('#fff', '#111'))[0]};color:{colors.get(v, ('#fff', '#111'))[1]};"
                      "font-weight:600" for v in c]


def col_resultat(c) -> list[str]:
    return ["color:#1E6B34;font-weight:600" if v.startswith("Résolu") else
            "color:#6B7280" if v == "—" else "color:#9B1C1C;font-weight:600" for v in c]


@st.fragment(run_every=3.0)
def suivi() -> None:
    o = C.get("/biz/overview")
    if o["phase"] == "pret":
        pas_encore("La liste des demandes")
        return
    C.section("Suivi des demandes clients")
    rows = C.get("/biz/contacts", jour_courant=True)
    f = st.columns([1.5, 1, 1, 1, 0.75])
    q = f[0].text_input("Rechercher un contact", key="recherche", placeholder="Identifiant, ex. C00123",
                        label_visibility="collapsed")
    g = f[1].selectbox("Statut", ETATS, key="f_statut", label_visibility="collapsed")
    a = f[2].selectbox("Routage", AFFS, key="f_aff", label_visibility="collapsed")
    res = f[3].selectbox("Résultat", RESULTATS, key="f_res", label_visibility="collapsed")
    f[4].button("Réinitialiser", on_click=reinitialiser, width="stretch")
    vis = [r for r in rows if (not q or q.strip().upper() in r["identifiant"]) and (g == ETATS[0] or r["etat"] == g)
           and (a == AFFS[0] or r["affectation"] == a) and (res == RESULTATS[0] or groupe_resultat(r["resultat"]) == res)]
    vis = sorted(vis, key=lambda r: r["t"], reverse=True)
    left, right = st.columns([1.35, 1])
    with left:
        n_dec = sum(r["decisions"] for r in rows)
        st.caption(f"{len(vis)} contact(s) affiché(s) sur {len(rows)} · {n_dec} décisions de routage (un contact peut en "
                   "recevoir plusieurs). Priorité = urgence estimée à l'accueil. Cliquez sur une ligne pour suivre son parcours.")
        if not vis:
            st.markdown("<div class='ov-empty'>Aucun contact ne correspond à la recherche.</div>", unsafe_allow_html=True)
        else:
            shown = vis[:250]
            df = pd.DataFrame([{"Contact": r["identifiant"], "Heure": r["heure"], "Demande": r["type_demande"],
                                "Canal": r["canal"], "Priorité": r["priorite"], "Routage": r["affectation"],
                                "Statut": r["etat"], "Résultat observé": r["resultat"],
                                "Attente": C.duree(r["attente_min"]) if r["attente_min"] is not None else "—"} for r in shown])
            sty = (df.style.apply(col_badge(BADGE_AFF), subset=["Routage"]).apply(col_badge(BADGE_ETAT), subset=["Statut"])
                   .apply(col_resultat, subset=["Résultat observé"]))
            key = f"tbl_{len(rows)}_{g}_{a}_{res}_{q}"  # re-keyed when the data changes: the followed contact is kept by id
            ss[f"{key}_ids"] = [(r["date"], r["identifiant"]) for r in shown]
            st.dataframe(sty, hide_index=True, width="stretch", height=430, on_select=partial(selectionner, key),
                         selection_mode="single-row", key=key)
            if len(vis) > 250:
                st.caption("Les 250 contacts les plus récents sont affichés ; utilisez la recherche pour un contact plus ancien.")
    with right:
        parcours()


def etape(n: int, titre: str, corps: str) -> str:
    return f"<div class='ov-step'><div class='n'>{n}</div><div class='c'><b>{titre}</b><br>{corps}</div></div>"


def chronologie(d: dict) -> str:
    """Décisions et événements enregistrés d'un contact, dans l'ordre du temps."""
    steps = [(x["t"], 1, f"{x['heure']} — <b>Décision : {x['action']}</b> <span class='ov-note'>({x['decideur']})</span>")
             for x in d["decisions"]]
    steps += [(x["t"], 0 if x["type"] == "ARRIVAL" else 2, f"{x['heure']} — {ETAPE.get(x['type'], '•')} {x['evenement']}"
               + (f" <span class='ov-note'>(tentative {x['tentative']})</span>" if "tentative" in x else ""))
              for x in d["evenements"]]
    return "<div class='ov-tl'>" + "".join(f"<div>{t}</div>" for _, _, t in sorted(steps)) + "</div>"


def parcours() -> None:
    sel = ss.get("client") or st.query_params.get("client")
    if not sel:
        st.markdown("<div class='ov-empty'><b>Parcours d'un contact</b><br>Sélectionnez une ligne de la liste pour suivre une "
                    "demande : arrivée → analyse → charge du centre → décision de routage → orientation → traitement simulé → "
                    "résultat.</div>", unsafe_allow_html=True)
        return
    date, cid = sel.split("|", 1)
    try:
        r = C.requests.get(f"{C.API}/biz/contact/{date}/{cid}", timeout=30)
    except C.requests.RequestException:
        st.error("Le service ne répond pas : parcours indisponible.")
        return
    if r.status_code != 200:  # e.g. a contact of a day that is no longer kept
        ss.pop("client", None)
        st.query_params.clear()
        st.markdown("<div class='ov-empty'>Ce contact ne fait plus partie des journées consultées.</div>", unsafe_allow_html=True)
        return
    d = r.json()
    i = d["info"]
    dec = d["decisions"][-1]
    e = dec["etat"]
    with st.container(border=True):
        top = st.columns([3, 1])
        etat = "Terminé" if d["termine"] else "Non terminé à la fermeture" if d["non_termine_fermeture"] else (
            "Rappel en cours" if d["groupe"] == "Rappel programmé" else "En attente" if d["groupe"] == "En attente" else "En cours")
        top[0].markdown(f"<div class='ov-section' style='margin:0'>Demande : {i['Type de demande'].lower()}</div>"
                        f"<span class='ov-note'>Contact {cid}</span> {badge(etat, BADGE_ETAT)} "
                        f"{badge_resultat(d['resultat'] or '—')}", unsafe_allow_html=True)
        if top[1].button("✕ Fermer", key="fermer"):
            ss.pop("client", None)
            st.query_params.clear()
            st.rerun(scope="fragment")
        if top[1].button("🕘 Historique du client", key="voir_hist", on_click=voir_historique, args=(date, d["client"]),
                         help="Ouvre l'onglet « Historique clients » sur tous les contacts de ce client."):
            st.rerun()  # the history is in another tab: rerun the page so it opens on this client
        conseiller = i["Demande explicite d'un conseiller"]
        occ, fail = e["Taux d'occupation des conseillers"], e["Taux d'échec IA récent"]
        s = etape(1, f"Demande reçue · {d['arrivee']}", f"{i['Canal']} · {i['Langue']} · priorité {d['priorite']}")
        s += etape(2, "Analyse de la demande",
                   f"Urgence estimée : {i['Urgence estimée']} · sensibilité : {i['Sensibilité estimée']} · échéance "
                   f"{i['Échéance estimée']}<br>Score de résolution IA estimé : <b>{C.pct(dec['confiance_ia'])}</b> · "
                   f"demande un conseiller : {conseiller} · rappel accepté : {i['Rappel accepté par le client']}")
        s += etape(3, f"Charge du centre · {dec['heure']}",
                   f"{e['Conseillers disponibles']} conseiller(s) disponible(s) · occupation {C.pct(occ)} · "
                   f"{e['Clients en file conseiller']} en file · attente max {C.duree(e['Attente la plus longue (min)'])} · "
                   f"{e['Rappels en attente']} rappel(s) en attente · échec IA récent {C.pct(fail)}")
        allowed = " ".join(badge(("✓ " if x["autorisee"] else "✗ ") + x["action"], {}, None) if x["autorisee"] else
                           f"<span class='ov-pill' style='background:#F3F4F6;color:#9CA3AF' title='{x['motif']}'>✗ {x['action']}"
                           "</span>" for x in dec["autorisees"])
        notes = []
        if dec["contraint"]:
            notes.append("choix contraint : c'était la seule action autorisée")
        if dec.get("ia_retiree"):
            notes.append(f"intervention {dec['intervention_id']} approuvée par le responsable : assistant IA retiré pour cette "
                         f"demande, PPO V3 a choisi parmi les actions restantes (sur le masque habituel : "
                         f"« {dec['proposition'] or 'indisponible'} »)")
        elif dec["intervention"]:
            notes.append(f"intervention du superviseur : PPO V3 proposait « {dec['proposition'] or 'indisponible'} », "
                         f"action exécutée par la {dec['decideur'].lower()}")
        if dec["regle_de_securite"]:
            notes.append(f"action ajustée par un garde-fou ({dec['regle_de_securite']})")
        if len(d["decisions"]) > 1:
            notes.append(f"{len(d['decisions'])} décisions pour ce contact (voir le parcours)")
        bloque = [f"{x['action']} : {x['motif']}" for x in dec["autorisees"] if not x["autorisee"]]
        s += etape(4, "Décision de routage",
                   f"{badge(dec['action'], BADGE_AFF)} · politique utilisée : <b>{dec['decideur']}</b> · superviseur : "
                   f"{dec['etat_systeme']}<br><span class='ov-note'>Actions autorisées : {allowed}"
                   + (f"<br>Non autorisées — {' ; '.join(bloque)}" if bloque else "")
                   + (f"<br>{' · '.join(notes)}" if notes else "") + "</span>")
        s += etape(5, "Orientation", ORIENTATION[dec["action_code"]])
        s += etape(6, "Traitement simulé <span class='ov-twin'>Parcours simulé par le Digital Twin</span>", chronologie(d))
        fin = d["resultat"] or ("Non terminé à la fermeture : contact encore en cours lorsque l'horizon de simulation (21:00) "
                                "a été atteint, ni résolu ni abandonné" if d["non_termine_fermeture"]
                                else "aucun résultat final enregistré pour l'instant (contact en cours)")
        extra = ""
        if d["resultat"] and d["resultat"].startswith("Résolu par l'IA"):
            extra = "<br><span class='ov-note'>Résolution IA apparente : elle peut être remise en cause si une erreur est découverte.</span>"
        cb = d["rappel"]
        if cb:
            extra += ("<br><span class='ov-note'>Rappel simulé : aucun appel réel n'est passé. Un rappel programmé n'est pas une "
                      "résolution ; " + {"ouvert": "ce rappel est encore ouvert (ni résolu, ni échoué).",
                                         "résolu": "client joint, puis demande résolue.",
                                         "échoué": "le rappel s'est terminé sans résolution."}[cb["issue"]]
                      + f" Tentatives : {cb['tentatives']}.</span>")
        s += etape(7, "Résultat enregistré", f"<b>{fin}</b>{extra}")
        st.markdown("<div><b>Parcours enregistré</b>" + s + "</div>", unsafe_allow_html=True)
        st.caption(d["note"])


# ---------------------------------------------------------------------------------------------- historique
def choisir_client(key: str) -> None:
    rows = ss[key].selection.rows
    if rows:
        ss.hist_client = ss[f"{key}_ids"][rows[0]][:2]


def cle_table(base: str, ids: list) -> str:
    """Clé d'un tableau sélectionnable : inchangée tant que des lignes s'ajoutent à la fin (la coche et les clics en cours
    restent valables), nouvelle seulement si des lignes existantes changent de place (la coche désignerait une autre ligne)."""
    avant = ss.get(f"{base}_vus", [])
    if ids[:len(avant)] != avant:
        ss[f"{base}_gen"] = ss.get(f"{base}_gen", 0) + 1
    ss[f"{base}_vus"] = ids
    key = f"{base}_{ss.get(f'{base}_gen', 0)}"
    ss[f"{key}_ids"] = ids
    return key


def reinitialiser_historique() -> None:
    ss.h_recherche, ss.h_canal, ss.h_traite, ss.h_clients = "", CANAUX[0], TRAITES[0], CLIENTS[0]


def voir_historique(date: str, client: str) -> None:
    """Depuis le parcours d'un contact : ouvre l'onglet historique sur la fiche de son client, limité à ce client."""
    reinitialiser_historique()
    ss.h_jour, ss.h_recherche, ss.hist_client, ss.onglet = date, client, (date, client), ONGLETS[2]


def exporter(df: pd.DataFrame, nom: str, key: str) -> None:
    """CSV lisible directement par Excel en français (séparateur « ; », UTF-8 avec BOM pour les accents)."""
    st.download_button("⬇ Exporter (CSV)", df.to_csv(index=False, sep=";").encode("utf-8-sig"), nom, "text/csv",
                       key=key, on_click="ignore")


def lignes_fiche(h: dict) -> pd.DataFrame:
    """Décisions et événements de tous les contacts du client, dans l'ordre de la fiche (même tri que chronologie)."""
    out = []
    for a in h["appels"]:
        steps = [(x["t"], 1, "Décision", f"{x['action']} ({x['decideur']})", x["heure"]) for x in a["decisions"]]
        steps += [(x["t"], 0 if x["type"] == "ARRIVAL" else 2, "Événement",
                   x["evenement"] + (f" (tentative {x['tentative']})" if "tentative" in x else ""), x["heure"])
                  for x in a["evenements"]]
        out += [{"Client": h["client"], "Contact": a["identifiant"], "Heure": heure, "Type": typ, "Détail": txt}
                for _, _, typ, txt, heure in sorted(steps)]
    return pd.DataFrame(out)


def fiche_client(date: str) -> None:
    """Tout l'historique du client coché, sous les onglets : une carte par contact, du plus ancien au plus récent."""
    h = C.get(f"/biz/historique/{date}/{ss.hist_client[1]}")
    with st.container(border=True):
        top = st.columns([5, 1])
        top[0].markdown(f"<div class='ov-section' style='margin:0'>Historique du client {h['client']}</div>"
                        f"<span class='ov-note'>{h['contacts']} contact(s), dont {h['retours']} retour(s) · {h['par_ia']} traité(s) "
                        f"par l'IA · {h['par_conseiller']} traité(s) par un conseiller</span>", unsafe_allow_html=True)
        top[1].button("✕ Fermer", key="h_fermer", width="stretch", on_click=lambda: ss.pop("hist_client", None))
        with top[1]:
            exporter(lignes_fiche(h), f"historique_client_{h['client']}_{date}.csv", "h_csv_fiche")
        for n, a in enumerate(h["appels"], 1):
            retour = f" · retour du client après : {h['motif_retour']}" if n > 1 else ""
            attente = C.duree(a["attente_min"]) if a["attente_min"] is not None else "—"
            st.markdown(f"<div class='ov-card'><div class='t'>Contact {n} · {a['identifiant']} · {a['heure']}{retour}</div>"
                        f"<div class='m'>{a['canal']} · {a['type_demande']} · {a['langue']} · priorité {a['priorite']} · score IA "
                        f"{C.pct(a['score_ia'])} · attente {attente}<br>Routage décidé : <b>{' → '.join(a['routages'])}</b> · "
                        f"{badge(a['traite_par'], BADGE_TRAITE)} {badge_resultat(a['resultat'])} {badge(a['etat'], BADGE_ETAT)}"
                        f"{chronologie(a)}</div></div>", unsafe_allow_html=True)


def table_contacts(rows: list[dict], base: str, date: str, hauteur: int) -> pd.DataFrame:
    key = cle_table(base, [(date, r["client"], r["identifiant"]) for r in rows])
    df = pd.DataFrame([{"Contact": r["identifiant"], "Heure": r["heure"], "Canal": r["canal"], "Demande": r["type_demande"],
                        "Priorité": r["priorite"], "Score IA": C.pct(r["score_ia"]),
                        "Attente": C.duree(r["attente_min"]) if r["attente_min"] is not None else "—",
                        "Routage décidé": " → ".join(r["routages"]), "Traité par": r["traite_par"],
                        "Résultat": r["resultat"], "Statut": r["etat"]} for r in rows])
    st.dataframe(df.style.apply(col_badge(BADGE_TRAITE), subset=["Traité par"]).apply(col_resultat, subset=["Résultat"]),
                 hide_index=True, width="stretch", height=hauteur, on_select=partial(choisir_client, key),
                 selection_mode="single-row", key=key)
    return df


def indicateurs_retours(rt: dict) -> None:
    """Ce que deviennent les clients revenus, sur toute la journée (les filtres de la liste ne s'appliquent pas)."""
    m = lambda v, note, vide=None: {"value": v, "available": v is not None, "note": note if v is not None else vide}
    entier = lambda v: C.num(v, 0)
    k = st.columns(4)
    carte(k[0], "Clients revenus", m(rt["revenus"], f"{C.pct(rt['part_revenus'], 1)} des {rt['clients']} clients"
                                     if rt["part_revenus"] is not None else "aucun client"), entier, small=True)
    sur_retour = rt["fausses_resolutions_total"] - rt["fausses_resolutions"]
    carte(k[1], "Fausses résolutions IA suivies d'un retour",
          m(rt["part_fausses_revenues"], f"{rt['revenus']} retour(s) sur {rt['fausses_resolutions']} fausse(s) résolution(s) IA "
            "découverte(s) sur un premier contact"
            + (f" · {rt['fausses_resolutions_total']} découvertes au total, dont {sur_retour} sur un contact de retour"
               if sur_retour else ""),
            "aucune fausse résolution IA découverte"), C.pct, small=True, color=C.ROUGE if rt["revenus"] else None)
    carte(k[2], "Retours résolus (observés)",
          m(rt["resolus"], f"dont {rt['resolus_ia_apparentes']} par l'IA, apparentes (non confirmées) · "
            f"{rt['sans_resolution']} sans résolution · {rt['en_cours']} en cours"), entier, small=True)
    carte(k[3], "Délai moyen avant retour", m(rt["delai_moyen"], "après la découverte de la fausse résolution",
                                              "aucun retour pour l'instant"), C.duree, small=True)
    t = rt["traites"]
    st.caption(f"Retours pris en charge par : assistant IA {t['Assistant IA']} · conseiller {t['Conseiller humain']} · IA puis "
               f"conseiller {t['IA puis conseiller']} · aucune prise en charge {t['Aucune prise en charge']}. Dans la "
               "simulation, un client ne revient qu'après une fausse résolution IA découverte ; un retour peut encore arriver "
               "plus tard dans la journée. Indicateurs calculés sur toute la journée.")


def prise_en_charge(rows: list[dict]) -> list[dict]:
    """Contacts par heure d'arrivée et par « Traité par » (les quatre catégories, y compris à 0)."""
    par_h: dict[str, dict[str, int]] = {}
    for r in rows:
        h = par_h.setdefault(f"{r['heure'][:2]}h", dict.fromkeys(TRAITE_COULEUR, 0))
        h[r["traite_par"]] += 1
    return [{"heure": h} | n for h, n in sorted(par_h.items())]


@st.fragment(run_every=5.0)
def historique() -> None:
    jours = C.get("/biz/historique/jours")
    if not jours:
        pas_encore("L'historique des clients")
        return
    C.section("Historique des clients et des contacts")
    lib = {j["date"]: f"{j['jour']} · {j['scenario']}" + (" · archivée" if j["archivee"] else "") for j in jours}
    f = st.columns([1.7, 1.2, 1, 1, 1, 0.75])
    dates = list(reversed(lib))
    date = f[0].selectbox("Journée", dates, format_func=lib.get, key="h_jour", label_visibility="collapsed")
    q = f[1].text_input("Rechercher un client", key="h_recherche", placeholder="Client ou contact, ex. C00123",
                        label_visibility="collapsed")
    canal = f[2].selectbox("Canal", CANAUX, key="h_canal", label_visibility="collapsed")
    traite = f[3].selectbox("Traité par", TRAITES, key="h_traite", label_visibility="collapsed")
    retours = f[4].selectbox("Clients", CLIENTS, key="h_clients", label_visibility="collapsed") == CLIENTS[1]
    f[5].button("Réinitialiser", on_click=reinitialiser_historique, width="stretch", key="h_reset")
    h = C.get(f"/biz/historique/{date}")
    revenus = {c["client"] for c in h["clients"] if c["retours"]}
    vis = sorted((r for r in h["contacts"] if (not q or q.strip().upper() in r["identifiant"])
                  and (canal == CANAUX[0] or r["canal"] == canal) and (traite == TRAITES[0] or r["traite_par"] == traite)
                  and (not retours or r["client"] in revenus)), key=lambda r: r["t"])
    trouves = {r["client"] for r in vis}
    clients = [c for c in h["clients"] if c["client"] in trouves]  # dans l'ordre de leur premier contact
    st.caption(f"{len(clients)} client(s) · {len(vis)} contact(s) affiché(s) sur {len(h['contacts'])}, du plus ancien au plus "
               "récent. Cochez une ligne pour ouvrir l'historique complet du client. Un client regroupe un contact et son "
               "éventuel retour, dans la même journée (le simulateur ne suit pas les clients d'un jour à l'autre).")
    par_client, tous, revenus_tab, heures = st.tabs(["Par client", "Tous les contacts", "Retours de clients",
                                                     "Prise en charge par heure"])
    with revenus_tab:
        indicateurs_retours(h["retours"])
    with par_client:
        if not clients:
            st.markdown("<div class='ov-empty'>Aucun client ne correspond à la recherche.</div>", unsafe_allow_html=True)
        else:
            df = pd.DataFrame([{"Client": c["client"], "Premier contact": c["premier"], "Dernier contact": c["dernier"],
                                "Contacts": c["contacts"], "Retours": c["retours"], "Motif du retour": c["motif_retour"] or "—",
                                "Demande": c["type_demande"], "Canal": c["canal"],
                                "Traités par l'IA": c["par_ia"], "Traités par un conseiller": c["par_conseiller"],
                                "Dernier résultat": c["dernier_resultat"], "Statut": c["etat"]} for c in clients])
            key = cle_table(f"hist_clients_{date}_{canal}_{traite}_{retours}_{q}", [(date, c["client"]) for c in clients])
            st.dataframe(df.style.apply(col_resultat, subset=["Dernier résultat"]), hide_index=True, width="stretch", height=280,
                         on_select=partial(choisir_client, key), selection_mode="single-row", key=key)
            exporter(df, f"historique_clients_{date}.csv", "h_csv_clients")
    with tous:
        if not vis:
            st.markdown("<div class='ov-empty'>Aucun contact ne correspond à la recherche.</div>", unsafe_allow_html=True)
        else:
            df = table_contacts(vis, f"hist_contacts_{date}_{canal}_{traite}_{retours}_{q}", date, 400)
            exporter(df, f"historique_contacts_{date}.csv", "h_csv_contacts")
    with heures:
        if vis:
            st.altair_chart(barres(prise_en_charge(vis), TRAITE_COULEUR, "Qui a pris en charge les contacts, par heure d'arrivée",
                                   "contacts"), width="stretch")
            st.caption("« IA puis conseiller » : l'assistant IA a commencé, puis un conseiller a pris le relais (échec visible "
                       "ou transfert). « Aucune prise en charge » : contact parti ou encore en attente sans avoir été servi. "
                       "Calculé sur les contacts affichés (filtres appliqués).")
        else:
            st.markdown("<div class='ov-empty'>Aucun contact ne correspond à la recherche.</div>", unsafe_allow_html=True)
    choix = ss.get("hist_client")
    if choix and choix[0] == date and any(c["client"] == choix[1] for c in h["clients"]):
        fiche_client(date)
    else:
        st.caption("Cochez un client ou un contact dans la liste pour afficher tout l'historique de ce client.")


# ---------------------------------------------------------------------------------------------- graphiques
AXE_X = alt.X("heure:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True))


def barres(rows, couleurs, titre, ytitre, empile=True):
    df = pd.DataFrame(rows).melt("heure", var_name="serie", value_name="n").fillna(0)
    keys = [k for k in couleurs if k in set(df["serie"])]
    extra = {} if empile else {"xOffset": alt.XOffset("serie:N", sort=keys)}
    return (alt.Chart(df, title=titre, height=210).mark_bar()
            .encode(x=AXE_X, y=alt.Y("n:Q", title=ytitre, stack=True if empile else None), **extra,
                    color=alt.Color("serie:N", title=None, legend=alt.Legend(orient="top"),
                                    scale=alt.Scale(domain=keys, range=[couleurs[k] for k in keys])),
                    tooltip=[alt.Tooltip("heure:O", title="Heure"), alt.Tooltip("serie:N", title="Série"),
                             alt.Tooltip("n:Q", title="Nombre")]))


def lignes(rows, series, couleurs, titre, ytitre, fmt=None):
    df = pd.DataFrame(rows).melt("heure", series, "serie", "n")
    y = alt.Y("n:Q", title=ytitre, axis=alt.Axis(format=fmt) if fmt else alt.Axis())
    return (alt.Chart(df, title=titre, height=200).mark_line(interpolate="step-after", strokeWidth=2)
            .encode(x=AXE_X, y=y, color=alt.Color("serie:N", title=None, legend=alt.Legend(orient="top"),
                                                  scale=alt.Scale(domain=series, range=couleurs)),
                    tooltip=[alt.Tooltip("heure:O", title="Heure"), alt.Tooltip("serie:N", title="Série"),
                             alt.Tooltip("n:Q", title="Valeur", format=fmt or ",.0f")]))


@st.fragment(run_every=4.0)
def activite() -> None:
    o = C.get("/biz/overview")
    if o["phase"] == "pret":
        pas_encore("L'activité de la journée")
        return
    g = C.get("/biz/charts")
    with st.container():
        C.section("Activité, routage et qualité de service")
        a, b = st.columns(2)
        if g["demandes"]:
            a.altair_chart(barres(g["demandes"], C.CANAL_COULEUR, "Activité — contacts reçus / 15 min", "contacts"),
                           width="stretch")
        rt = pd.DataFrame(g["routage"])
        rt["texte"] = [f"{n} ({C.pct(p)})" if p is not None else str(n) for n, p in zip(rt["decisions"], rt["part"])]
        base = alt.Chart(rt, title="Routage — décisions depuis 08:00", height=210).encode(
            y=alt.Y("libelle:N", title=None, sort=list(rt["libelle"])), x=alt.X("decisions:Q", title="décisions"))
        b.altair_chart(base.mark_bar().encode(color=alt.Color("libelle:N", legend=None, scale=alt.Scale(
            domain=list(AFF_COULEUR), range=list(AFF_COULEUR.values()))), tooltip=[alt.Tooltip("libelle:N", title="Action"),
                                                                                    alt.Tooltip("decisions:Q", title="Décisions")])
                       + base.mark_text(align="left", dx=4, color="#374151").encode(text="texte:N"), width="stretch")
        if g["charge"]:
            a, b = st.columns(2)
            a.altair_chart(lignes(g["charge"], ["Taux d'occupation"], [C.ORANGE], "Ressources — occupation des conseillers",
                                  "occupation", fmt="%"), width="stretch")
            b.altair_chart(lignes(g["charge"], ["Demandes en ligne", "Rappels en attente"], [C.ROUGE, "#26A69A"],
                                  "Attente — demandes en attente", "demandes"), width="stretch")
        if g["qualite"]:
            st.altair_chart(barres(g["qualite"], {"Résolutions": C.VERT, "Abandons": "#6B7280", "Échecs IA": C.ROUGE},
                                   "Qualité de service — événements / 15 min", "événements", empile=False), width="stretch")
        st.caption("Contacts reçus et qualité : événements enregistrés par tranche de 15 min (résolutions IA apparentes incluses, "
                   "échecs IA = échecs visibles + fausses résolutions découvertes). Routage : toutes les décisions, y compris "
                   "les actions à 0. Ressources et attente : état observé du centre toutes les 5 min.")


@st.fragment(run_every=4.0)
def superviseur() -> None:
    o = C.get("/biz/overview")
    if o["phase"] == "pret":
        pas_encore("Le suivi du superviseur")
        return
    C.section("Superviseur")
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        groupe("État du centre et dernier contrôle")
        e = o["etat"]
        lvl = {"normal": "ok", "warning": "warn", "critical": "crit"}[e["niveau"]]
        st.markdown(f"<div class='ov-card {lvl}'><div class='t'>État du centre : {e['libelle']}</div>"
                    f"<div class='m'>{e['texte']}<br>Politique active : <b>{o['politique']}</b></div></div>", unsafe_allow_html=True)
        ia = C.get("/biz/alerte-ia")
        ctl = o["controle"]
        if ctl:
            taux = "—" if ia["taux"] is None else C.pct(ia["taux"])
            st.markdown(f"<div class='ov-card {'crit' if ia['taux'] and ia['taux'] > ia['seuil'] else 'ok'}'>"
                        f"<div class='t'>Dernier contrôle · {ctl['heure']} (fenêtre {ctl['debut']}–{ctl['heure']})</div>"
                        f"<div class='m'>"
                        + (f"<b>Dernier contrôle de la journée</b> : aucune demande après {ctl['derniere_demande']}, donc aucun "
                           "contrôle ensuite.<br>" if ctl["journee_terminee"] else "")
                        + f"Échecs IA : <b>{taux}</b> (seuil {C.pct(ia['seuil'])}) — {ia['texte_echecs']}<br>"
                        f"Abandons : <b>{C.pct(ctl['abandon'], 1) if ctl['arrivees'] else '—'}</b> — {ctl['abandons']} / "
                        f"{ctl['arrivees']} contacts reçus<br>File conseiller : {ctl['file']} demande(s)<br>"
                        f"<span style='color:#0B2545'>{ia['etat']}</span><br><span class='ov-note'>{ia['regle']}</span></div></div>",
                        unsafe_allow_html=True)
        else:
            st.markdown("<div class='ov-card'><div class='t'>Dernier contrôle</div><div class='m'>Premier contrôle à 08:15.</div>"
                        "</div>", unsafe_allow_html=True)
        intervention_responsable(o)
    with droite:
        groupe("Alertes détectées et recommandations")
        sup = C.get("/biz/supervision")
        al = [x for x in sup["alertes"] if x["jour"] == o["jour"]]
        if not al:
            st.caption("Aucune alerte du superviseur aujourd'hui.")
        for x in reversed(al[-3:]):
            suite = f" · {x['suite']}" if x["suite"] else ""
            st.markdown(f"<div class='ov-card warn'><div class='t'>{x['heure']} · {x['alerte']} {C.pct(x['valeur'])} "
                        f"(seuil {C.pct(x['seuil'])})</div><div class='m'>{x['decision']}{suite}</div></div>",
                        unsafe_allow_html=True)
        hist = [x for x in sup["historique"] if x["jour"] == o["jour"]]
        if hist:
            with st.expander(f"Historique des interventions ({len(hist)} événement(s))"):
                st.dataframe(pd.DataFrame(hist).rename(columns={"heure": "Heure", "evenement": "Événement", "detail": "Détail"})
                             .drop(columns=["jour", "t"]).iloc[::-1], hide_index=True, width="stretch")
        tr = [x for x in sup["transitions"] if x["jour"] == o["jour"]]
        sc = [x for x in sup["secours"] if x["jour"] == o["jour"]]
        if tr or sc:
            with st.expander(f"Journal du superviseur ({len(tr)} changement(s) d'état)"):
                if tr:
                    st.dataframe(pd.DataFrame(tr).rename(columns={"heure": "Heure", "de": "De", "vers": "Vers", "motif": "Motif"})
                                 .drop(columns=["jour"]).iloc[::-1], hide_index=True, width="stretch")
                for x in sc:
                    st.markdown(f"- {x['heure']} : {x['evenement']}")
    st.caption("Le superviseur applique des règles fixes (seuils, contrôle toutes les 15 min à la première demande reçue après "
               "chaque échéance) ; il ne prend pas de décision de "
               "routage et ne restreint PPO V3 qu'après validation du responsable, sauf secours technique.")


def intervention_responsable(o: dict) -> None:
    """Proposition en attente (résultats contrefactuels, statut), restriction active (durée restante, expiration)."""
    groupe("Intervention du responsable")
    v, iv = o.get("demande"), o.get("intervention")
    if v:
        w = (v.get("alert") or {}).get("whatif") or {}
        ce = v.get("centre") or {}
        st.markdown(f"<div class='ov-card crit'><div class='t'>Proposition {v['request_id']} en attente · envoyée à {v['sent']}"
                    f"</div><div class='m'>Restriction proposée : {RESTRICTION}, pendant <b>{v['duration']:g} min</b>.<br>"
                    f"État du centre au contrôle : file conseiller {ce.get('human_queue_size', '—')} · occupation "
                    f"{C.pct(ce['human_utilization']) if 'human_utilization' in ce else '—'} · {ce.get('n_ai_30', '—')} "
                    f"traitements IA (30 min)<br>Simulation contrefactuelle : {w.get('k', '—')} futurs, effet estimé "
                    f"<b>{C.num(v['gain'], 1, True)}</b> points, favorable dans <b>{C.pct(v['share_positive'] or 0)}</b> des cas "
                    f"(critères : effet &gt; {v['criteres']['g_min']:g} et ≥ 60 % des futurs)<br>Statut : en attente de votre réponse "
                    f"(boutons en haut de page) · expire à <b>{v['expires_at']}</b> sans restriction</div></div>",
                    unsafe_allow_html=True)
    if iv:
        st.markdown(f"<div class='ov-card warn'><div class='t'>Intervention active · {iv['id']} (proposition {iv['request_id']})"
                    f"</div><div class='m'>{RESTRICTION[0].upper() + RESTRICTION[1:]}.<br>Début : <b>{iv['debut']}</b> · "
                    f"expiration automatique : <b>{iv['fin']}</b> · temps simulé restant : <b>{iv['restant']:.0f} min</b><br>"
                    f"Décisions prises sous l'intervention : {iv['decisions']}, dont <b>{iv['affected_decisions']}</b> où "
                    "l'assistant IA a été retiré</div></div>", unsafe_allow_html=True)
        if st.button("Mettre fin à l'intervention", key=f"fin{iv['run_id']}{iv['id']}"):
            r = C.post("/live/intervention/cancel", json={"run_id": iv["run_id"], "intervention_id": iv["id"]})
            if r.status_code == 200:
                st.toast("Intervention terminée : PPO V3 reprend le masque habituel.")
                st.rerun(scope="fragment")
            else:
                st.error(f"Annulation non appliquée : {r.json().get('detail', r.text)}")
    if not v and not iv:
        st.caption("Aucune proposition en attente ni intervention active.")


# ---------------------------------------------------------------------------------------------- mise en page
a_surveiller()  # visible quel que soit l'onglet : validation demandée, demandes à surveiller
# keyed tabs: the "Historique du client" link of a contact's path selects the history tab (voir_historique)
onglets = st.tabs(ONGLETS, key="onglet", default=ONGLETS[0], on_change="rerun")
for label, tab, contenu in zip(ONGLETS, onglets, (indicateurs, suivi, historique, activite, superviseur)):
    with tab:
        st.markdown(f"<div class='ov-intro'>{INTRO[label]}</div>", unsafe_allow_html=True)
        contenu()
        if contenu is indicateurs:
            guide()
C.pied()
