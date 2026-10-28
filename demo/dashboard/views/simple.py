"""Page unique de démonstration (soutenance) : choisir un type de journée, regarder l'agent travailler en direct,
répondre à ses demandes, et voir les 3 résultats prouvés. Démonstration uniquement : aucun nouveau résultat.

Les résultats affichés en bas viennent de GET /performance (artefacts gelés, voir demo/product/performance.py).
"""

import datetime as dt

import altair as alt
import pandas as pd
import streamlit as st

import ui

TYPES = {"NORMAL": "Journée normale", "SUMMER": "Haute saison d'été", "RAMADAN": "Ramadan",
         "OMRA_HOLIDAYS": "Vacances scolaires · Omra", "AI_DEGRADATION": "Panne partielle de l'IA",
         "HUMAN_SHORTAGE": "Manque de conseillers", "DEMAND_SHOCK": "Pic de demandes", "WORST_DAY": "Journée de surcharge"}
EN_LABEL = {"normal day": "NORMAL", "summer high season": "SUMMER", "Ramadan": "RAMADAN",
            "school holidays · Omra season": "OMRA_HOLIDAYS", "AI service degraded": "AI_DEGRADATION",
            "staff shortage": "HUMAN_SHORTAGE", "demand surge": "DEMAND_SHOCK", "peak overload day": "WORST_DAY"}
STATUS = {"NORMAL_PPO": ("Normal", "L'IA de routage décide pour chaque client : assistant IA ou conseiller humain."),
          "EMERGENCY_ANALYSIS": ("Anomalie détectée", "L'agent simule les 2 prochaines heures pour voir si un changement aiderait."),
          "WAITING_MANAGER_APPROVAL": ("En attente de votre décision", "L'agent propose de passer en mode prudent. À vous de décider."),
          "TEMPORARY_PRUDENCE": ("Mode prudent (30 min)", "Une règle de sécurité route les clients, puis l'IA reprend automatiquement."),
          "TECHNICAL_FALLBACK": ("Secours technique", "L'IA de routage ne répond plus : une règle fixe prend le relais.")}
CHANNEL = {"Phone": "Téléphone", "Chat": "Chat", "WhatsApp": "WhatsApp", "Email": "E-mail"}
REQUEST = {"Information": "Information", "New booking": "Nouvelle réservation", "Booking change": "Modification de réservation",
           "Complaint": "Réclamation"}
ACTION = {"AI assistant": "Assistant IA", "Human advisor": "Conseiller humain", "Callback": "Rappel", "Short wait": "Attente courte"}
ACTION_COLOR = {"Assistant IA": "#0B5CAD", "Conseiller humain": "#E07A1F", "Rappel": "#2A9D8F", "Attente courte": "#8D99AE"}
TRIGGER = {"AI_FAILURE_RATE": "Taux d'échec de l'IA", "ABANDONMENT": "Taux d'abandon", "QUEUE_GROWTH": "Hausse de la file d'attente"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
SPEEDS = {"Normale": 1.0, "Rapide (×2)": 2.0, "Très rapide (×4)": 4.0}


def fr(v: float, d: int = 1, sign: bool = False) -> str:
    return f"{v:{'+' if sign else ''}.{d}f}".replace(".", ",")


def pct(v: float) -> str:
    return f"{v:.0%}".replace("%", " %")


def date_fr(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


def answer_fr(card: dict) -> str:
    a = card.get("answer")
    if a is None:
        return "en attente"
    verb = "approuvée" if a["decision"] == "APPROVE" else "refusée"
    return f"{verb} par vous" if a["by_person"] else f"{verb} automatiquement (pas de réponse en 5 min, règle standard du manager)"


def alert_fr(raw: dict) -> str:
    name = TRIGGER.get(raw["trigger"], raw["trigger"])
    s = f"{name} : {pct(raw['observed'])} (seuil d'alerte {pct(raw['threshold'])})." if raw["trigger"] != "QUEUE_GROWTH" \
        else f"{name} : {fr(raw['observed'], 2)} (seuil {fr(raw['threshold'], 2)})."
    w = raw.get("whatif")
    if w:
        s += (f" L'agent a simulé {w['k']} scénarios des 2 prochaines heures : passer en mode prudent changerait le score de "
              f"{fr(w['estimated_gain'], 1, True)} points (mieux dans {pct(w['share_positive'])} des scénarios).")
    return s


ui.setup()
st.markdown(f"<div class='ov-brand'>✈ Ozone Voyages — Centre de contact</div>"
            f"<div class='ov-sub'>Agent IA « Workforce Manager » : il décide, pour chaque client, qui doit lui répondre</div>",
            unsafe_allow_html=True)

# --------------------------------------------------------------------------------------------- commandes
c = st.columns([2.2, 1.3, 1.4, 0.9, 0.9])
choice = c[0].selectbox("Type de journée", list(TYPES), format_func=TYPES.get, label_visibility="collapsed")
if c[1].button("▶ Lancer cette journée", type="primary", width="stretch"):
    ui.post("/live/start", json={"family": choice})
speed = c[2].selectbox("Vitesse", list(SPEEDS), label_visibility="collapsed")
if c[3].button("⏸ Pause", width="stretch"):
    ui.post("/live/pause")
if c[4].button("▶ Reprendre", width="stretch"):
    ui.post("/live/resume")
if st.session_state.get("speed_sent") != speed:
    ui.post("/live/speed", params={"x": SPEEDS[speed]})
    st.session_state["speed_sent"] = speed


@st.fragment(run_every=2.0)
def direct() -> None:
    s = ui.get("/live/state")
    label = TYPES[EN_LABEL[s["day_title"].split(" · ", 1)[1]]]
    title, what = STATUS[s["status_code"]]
    color = ui.STATUS_COLOR[s["status_code"]]
    h = st.columns([3, 2])
    h[0].markdown(f"<span class='ov-badge' style='background:{color};font-size:1.25rem'>● {title}</span>"
                  f"<div style='margin-top:.45rem;font-size:1.05rem'>{what}</div>", unsafe_allow_html=True)
    end = " — journée terminée" if s["day_closed"] else (" — en pause" if s["paused"] else "")
    h[1].markdown(f"<div class='ov-clock'>{s['clock']}{end}</div><div class='ov-sub' style='text-align:right'>"
                  f"{date_fr(s['date'])} · <b>{label}</b></div>", unsafe_allow_html=True)
    if s["day_closed"] and not s["chained"]:
        st.success("Journée terminée. Choisissez un type de journée et cliquez sur « Lancer cette journée ».")

    k = s["kpis"]
    t = st.columns(5)
    ui.tile(t[0], "Clients traités", f"{k['contacts_handled']:,}".replace(",", " "))
    ui.tile(t[1], "Traités par l'IA", pct(k["automation_rate"]))
    ui.tile(t[2], "En attente maintenant", f"{k['waiting_now']}")
    ui.tile(t[3], "Abandons", f"{k['abandonments']}")
    ui.tile(t[4], "Échecs de l'IA détectés", f"{k['ai_failures']}")

    inbox = ui.get("/live/inbox")
    p = inbox["pending"]
    if p:
        with st.container(border=True):
            st.markdown("### 🔔 L'agent vous demande : passer en **mode prudent** pendant 30 minutes ?")
            st.markdown(alert_fr(p["alert"]))
            st.markdown(f"Si vous ne répondez pas, la règle standard du manager décidera à **{p['auto_answer_at']}**.")
            a, b, _ = st.columns([1, 1, 4])
            if a.button("✅ Approuver", type="primary", key=f"ap{p['request_id']}", width="stretch"):
                ui.post("/live/manager", json={"decision": "approve"})
                st.rerun(scope="fragment")
            if b.button("❌ Refuser", key=f"rf{p['request_id']}", width="stretch"):
                ui.post("/live/manager", json={"decision": "refuse"})
                st.rerun(scope="fragment")
    elif inbox["history"]:
        last = inbox["history"][-1]
        st.info(f"Dernière demande de l'agent ({last['sent']}) : {answer_fr(last)}.")

    ch = ui.get("/live/charts")
    g = st.columns(2)
    if ch["routing"]:
        df = pd.DataFrame(ch["routing"]).melt("time", var_name="action", value_name="n").fillna(0)
        df["action"] = df["action"].map(ACTION)
        keys = [x for x in ACTION_COLOR if x in set(df["action"])]
        g[0].altair_chart(alt.Chart(df, title="Qui répond aux clients ? (par quart d'heure)", height=230).mark_bar()
                          .encode(x=alt.X("time:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                                  y=alt.Y("n:Q", title="clients", stack=True),
                                  color=alt.Color("action:N", title=None, legend=alt.Legend(orient="top"),
                                                  scale=alt.Scale(domain=keys, range=[ACTION_COLOR[x] for x in keys]))),
                          width="stretch")
    if ch["ai_failure"]:
        f = pd.DataFrame(ch["ai_failure"])
        line = alt.Chart(f, title="Taux d'échec de l'IA (30 dernières min) — pointillés : seuil d'alerte", height=230) \
            .mark_line(point=True, color="#0B5CAD") \
            .encode(x=alt.X("time:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                    y=alt.Y("AI failure rate:Q", title=None, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])))
        rule = alt.Chart(pd.DataFrame({"y": [ch["alert_threshold"]]})).mark_rule(color="#D1495B", strokeDash=[6, 4]).encode(y="y:Q")
        g[1].altair_chart(line + rule, width="stretch")

    left, right = st.columns([3, 2])
    with left:
        st.markdown("##### Dernières décisions de l'agent")
        rows = ui.get("/live/feed", last=8)
        lines = [f"{r['time']} · {CHANNEL[r['channel']]} · {REQUEST[r['request']]} · confiance IA {fr(r['ai_confidence'], 2)} "
                 f"→ <b>{ACTION[r['routed_to']]}</b>" + ("" if r["decided_by"] == "AI routing" else " <i>(règle de sécurité)</i>")
                 for r in reversed(rows)]
        st.markdown("<div class='ov-feed'>" + "<br>".join(lines) + "</div>", unsafe_allow_html=True)
    with right:
        st.markdown("##### Alertes de la journée")
        al = [a for a in ui.get("/live/alerts") if a.get("raw", {}).get("type") == "EMERGENCY"]
        if not al:
            st.caption("Aucune alerte pour l'instant.")
        cards = {x["request_id"]: x for x in inbox["history"]}
        for a in reversed(al[-4:]):
            raw = a["raw"]
            if raw.get("recommendation") == "KEEP_PPO":
                rec = "garder l'IA de routage (le mode prudent n'aiderait pas assez)"
            elif raw.get("request_id") in cards:
                rec = f"mode prudent proposé au manager — {answer_fr(cards[raw['request_id']])}"
            else:
                rec = "analyse en cours"
            st.markdown(f"<div class='ov-card alert'><div class='t'>{a['time']} · {TRIGGER.get(raw['trigger'], raw['trigger'])}</div>"
                        f"<div class='m'>{alert_fr(raw)}<br><b>Décision de l'agent :</b> {rec}</div></div>", unsafe_allow_html=True)


direct()

# --------------------------------------------------------------------------------------------- résultats prouvés
perf = ui.get("/performance")
r = perf["reward"]["ppo_minus_rule"]
k = {x["key"]: x for x in perf["kpis"]}
fam = {f["family"]: f for f in perf["families"]}
hm, res = k["human_minutes"], k["resolution_rate"]
st.markdown("### Ce qui est prouvé — test final sur 240 journées jamais vues")
t = st.columns(3)
ui.tile(t[0], "1 · Aussi bon que la règle experte",
        f"Non-inférieur ✔<div style='font-size:.85rem;font-weight:400'>écart {fr(r['mean'], 1, True)} point/jour, "
        f"intervalle 95 % [{fr(r['lo'], 1, True)} ; {fr(r['hi'], 1, True)}] — stable sur 5 entraînements</div>")
ui.tile(t[1], "2 · Moins d'heures de conseillers",
        f"−{fr(-hm['diff']['RulePolicy']['mean'] / 60, 1)} h / jour<div style='font-size:.85rem;font-weight:400'>"
        f"avec un peu moins de résolutions ({fr(res['mean']['PPO'] * 100)} % contre {fr(res['mean']['RulePolicy'] * 100)} %)</div>")
ui.tile(t[2], "3 · Meilleur quand c'est chargé",
        f"{fr(fam['WORST_DAY']['mean'], 1, True)} en surcharge<div style='font-size:.85rem;font-weight:400'>"
        f"{fr(fam['SUMMER']['mean'], 1, True)} en été ; mais {fr(fam['NORMAL']['mean'], 1, True)} en journée normale et "
        f"{fr(fam['RAMADAN']['mean'], 1, True)} pendant le Ramadan (points/jour)</div>")
st.caption("Une journée en direct n'est qu'une illustration : la preuve, ce sont ces 240 journées. L'IA a appris seule, sans "
           "règles écrites à la main. Le superviseur (alertes + validation du manager) fonctionne comme prévu, mais son gain "
           "n'a pas été démontré. Centre de contact simulé (jumeau numérique).")
lk = st.columns([8, 1])
lk[1].page_link("app.py", label="Admin")
