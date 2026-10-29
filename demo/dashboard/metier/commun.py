"""Socle commun de l'application métier « Ozone Voyages — Workforce Manager » : style, en-tête, navigation, accès au
service (demo/product/server.py). Interface en français, sans terminologie technique."""

from __future__ import annotations

import os

import requests
import streamlit as st

API = os.environ.get("DEMO_API_URL", "http://127.0.0.1:8000")
MARINE, BLEU, VERT, ORANGE, ROUGE, GRIS = "#0B2545", "#1565C0", "#1E8E3E", "#E37400", "#C5221F", "#6B7280"
NIVEAU_COULEUR = {"normal": VERT, "warning": ORANGE, "critical": ROUGE}
CANAL_COULEUR = {"Téléphone": "#1565C0", "Chat": "#26A69A", "WhatsApp": "#66BB6A", "Email": "#90A4AE"}
ACTION_COULEUR = {"Assistant IA": "#1565C0", "Conseiller humain": "#E37400", "Mise en attente": "#90A4AE", "Rappel": "#26A69A"}
RESULTAT_COULEUR = {"Résolu par l'IA (apparent)": "#1565C0", "Résolu par un conseiller": "#E37400", "Résolu par rappel": "#26A69A",
                    "Échec IA visible": "#C5221F", "Abandon": "#6B7280"}
TRIGGER_FR = {"AI_FAILURE_RATE": "taux d'échec de l'assistant IA", "ABANDONMENT": "taux d'abandon",
              "QUEUE_GROWTH": "hausse de la file conseiller"}
PAGES = (("metier/centre.py", "Centre de contrôle"), ("metier/demandes.py", "Gestion des demandes"),
         ("metier/performance.py", "Performance & supervision"))

CSS = f"""
<style>
#MainMenu, footer, [data-testid="stSidebarCollapsedControl"], [data-testid="stToolbar"] {{visibility: hidden;}}
.block-container {{padding-top: .9rem; padding-bottom: 1.2rem; max-width: 1480px;}}
h1, h2, h3, h4, h5 {{color: {MARINE};}}
.ov-top {{display:flex; align-items:center; justify-content:space-between; gap: 1rem; flex-wrap: wrap;}}
.ov-brand {{font-size: 1.45rem; font-weight: 800; color: {MARINE};}}
.ov-sub {{color: #4B5563; font-size: .93rem;}}
.ov-demo {{display:inline-block; background:#FFF4E5; color:#8A4B00; border:1px solid #F5C37A; border-radius:999px;
          padding:.18rem .7rem; font-size:.8rem; font-weight:600;}}
.ov-state {{display:inline-flex; align-items:center; gap:.45rem; color:#fff; border-radius:10px; padding:.35rem .85rem;
           font-weight:700; font-size:1rem;}}
.ov-clock {{font-size:1.9rem; font-weight:800; color:{MARINE}; line-height:1;}}
.ov-meta {{color:#4B5563; font-size:.85rem; text-align:right;}}
.ov-kpi {{background:#fff; border:1px solid #E5E9F0; border-radius:14px; padding:.75rem .95rem; height:100%;
         box-shadow: 0 1px 2px rgba(16,24,40,.04);}}
.ov-kpi .l {{font-size:.76rem; color:#6B7280; text-transform:uppercase; letter-spacing:.35px; font-weight:600;}}
.ov-kpi .v {{font-size:1.75rem; font-weight:800; color:{MARINE}; line-height:1.2; margin-top:.15rem;}}
.ov-kpi .n {{font-size:.76rem; color:#6B7280; margin-top:.1rem;}}
.ov-kpi.na .v {{color:#9CA3AF; font-size:1.05rem; font-weight:600;}}
.ov-card {{background:#fff; border:1px solid #E5E9F0; border-left:5px solid {BLEU}; border-radius:12px; padding:.65rem .9rem;
          margin-bottom:.55rem;}}
.ov-card.warn {{border-left-color:{ORANGE};}} .ov-card.crit {{border-left-color:{ROUGE};}} .ov-card.ok {{border-left-color:{VERT};}}
.ov-card .t {{font-weight:700; color:{MARINE};}} .ov-card .m {{font-size:.88rem; color:#374151;}}
.ov-section {{font-size:1.08rem; font-weight:800; color:{MARINE}; margin:.6rem 0 .3rem 0;}}
.ov-note {{color:#6B7280; font-size:.8rem;}}
.ov-flow {{display:flex; gap:.4rem; flex-wrap:wrap; align-items:center; font-size:.9rem;}}
.ov-flow span {{background:#EEF4FC; color:{MARINE}; border-radius:8px; padding:.25rem .55rem; font-weight:600;}}
div[data-testid="stPageLink"] a {{border-radius:10px; padding:.35rem .8rem; border:1px solid #E5E9F0; background:#fff;}}
</style>
"""


def setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def get(path: str, **params):
    try:
        r = requests.get(f"{API}{path}", params=params, timeout=60)
        r.raise_for_status()
        return r.json()
    except requests.RequestException:
        st.error("Le service Workforce Manager ne répond pas. Lancez-le avec demo\\run_dashboard.ps1.")
        st.stop()


def post(path: str, **kw):
    try:
        return requests.post(f"{API}{path}", timeout=60, **kw)
    except requests.RequestException:
        st.error("Le service Workforce Manager ne répond pas.")
        st.stop()


def entete(page: str) -> None:
    """Marque, mention « données simulées », navigation par onglets, heure et état opérationnel réel."""
    st.markdown(f"<div class='ov-top'><div><div class='ov-brand'>✈ Ozone Voyages — Centre de contact</div>"
                f"<div class='ov-sub'>Workforce Manager — Supervision intelligente des demandes clients &nbsp;"
                f"<span class='ov-demo'>Mode démonstration — données simulées</span></div></div></div>",
                unsafe_allow_html=True)
    nav = st.columns([1.1, 1.2, 1.4, 3.3])
    for col, (path, label) in zip(nav, PAGES):
        col.page_link(path, label=label, disabled=path.endswith(page))
    with nav[3]:
        etat_live()


@st.fragment(run_every=3.0)
def etat_live() -> None:
    o = get("/biz/overview")
    e = o["etat"]
    pause = " · en pause" if o["pause"] else (" · journée terminée" if o["terminee"] else "")
    st.markdown(f"<div style='display:flex;justify-content:flex-end;align-items:center;gap:1rem'>"
                f"<span class='ov-state' style='background:{NIVEAU_COULEUR[e['niveau']]}'>● {e['libelle']}</span>"
                f"<div><div class='ov-clock'>{o['heure']}</div><div class='ov-meta'>{o['jour']} · scénario : "
                f"{o['scenario']}{pause}</div></div></div>", unsafe_allow_html=True)


def kpi(col, label: str, m: dict, fmt) -> None:
    if m["available"]:
        col.markdown(f"<div class='ov-kpi'><div class='l'>{label}</div><div class='v'>{fmt(m['value'])}</div>"
                     f"<div class='n'>{m['note'] or ''}</div></div>", unsafe_allow_html=True)
    else:
        col.markdown(f"<div class='ov-kpi na'><div class='l'>{label}</div><div class='v'>Indisponible</div>"
                     f"<div class='n'>{m['note'] or 'aucune donnée pour l’instant'}</div></div>", unsafe_allow_html=True)


def pct(v: float, d: int = 0) -> str:
    return f"{v * 100:.{d}f} %".replace(".", ",")


def num(v: float, d: int = 1, sign: bool = False) -> str:
    return f"{v:{'+' if sign else ''},.{d}f}".replace(",", " ").replace(".", ",")


def duree(minutes: float) -> str:
    if 0 < minutes < 1 / 60:  # une attente positive n'est jamais affichée comme nulle
        return "< 1 s"
    if minutes < 1:
        return f"{minutes * 60:.0f} s"
    if minutes < 60:
        return f"{minutes:.1f} min".replace(".", ",")
    return f"{minutes / 60:.1f} h".replace(".", ",")


def section(titre: str) -> None:
    st.markdown(f"<div class='ov-section'>{titre}</div>", unsafe_allow_html=True)


def pied() -> None:
    st.markdown("<div class='ov-note' style='margin-top:1rem'>Simulation — données synthétiques : le centre de contact, les clients, "
                "les demandes et les rappels sont simulés par le Digital Twin (aucun appel réel n'est passé) ; aucune donnée ne "
                "provient de clients réels d'Ozone Voyages. Paramètres de rappel synthétiques, non calibrés sur l'agence.</div>",
                unsafe_allow_html=True)
