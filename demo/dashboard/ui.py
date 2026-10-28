"""Shared look and API access for the product pages."""

from __future__ import annotations

import os

import requests
import streamlit as st

API = os.environ.get("DEMO_API_URL", "http://127.0.0.1:8000")
AGENCY = "Ozone Voyages Contact Centre"
STATUS_COLOR = {"NORMAL_PPO": "#1A7F37", "EMERGENCY_ANALYSIS": "#B7791F", "WAITING_MANAGER_APPROVAL": "#D1495B",
                "TEMPORARY_PRUDENCE": "#6F42C1", "TECHNICAL_FALLBACK": "#A4161A"}
ACTION_COLOR = {"AI assistant": "#0B5CAD", "Human advisor": "#E07A1F", "Callback": "#2A9D8F", "Short wait": "#8D99AE"}
CHANNEL_COLOR = {"Phone": "#0B5CAD", "Chat": "#2A9D8F", "WhatsApp": "#52B788", "Email": "#8D99AE"}

CSS = """
<style>
#MainMenu, footer, [data-testid="stSidebarCollapsedControl"] {visibility: hidden;}
.block-container {padding-top: 1.2rem; padding-bottom: 1rem; max-width: 1500px;}
.ov-brand {font-size: 1.35rem; font-weight: 750; color: #0B2545; letter-spacing: .2px;}
.ov-sub {color: #5A6475; font-size: .92rem;}
.ov-badge {display:inline-block; padding: .38rem .95rem; border-radius: 999px; color: #fff; font-weight: 700;
           font-size: 1.05rem; letter-spacing: .2px;}
.ov-clock {font-size: 2.0rem; font-weight: 750; color: #0B2545; line-height: 1.1; text-align: right;}
.ov-tile {background:#fff; border:1px solid #E3E8EF; border-radius: 12px; padding: .7rem .9rem; height: 100%;}
.ov-tile .v {font-size: 1.75rem; font-weight: 750; color: #0B2545; line-height: 1.15;}
.ov-tile .l {font-size: .8rem; color: #5A6475; text-transform: uppercase; letter-spacing: .4px;}
.ov-feed {font-family: ui-monospace, Consolas, monospace; font-size: .86rem; line-height: 1.55; color:#1B2330;}
.ov-card {background:#fff; border:1px solid #E3E8EF; border-left: 5px solid #0B5CAD; border-radius: 10px;
          padding: .6rem .8rem; margin-bottom: .5rem;}
.ov-card.alert {border-left-color: #B7791F;} .ov-card.req {border-left-color: #D1495B;}
.ov-card .t {font-weight: 700; color:#0B2545;} .ov-card .m {font-size:.86rem; color:#3B4556;}
.ov-foot {color:#8A94A6; font-size:.78rem;}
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
        st.error("The workforce manager service is not reachable. Start it with demo\\run_dashboard.ps1.")
        st.stop()


def post(path: str, **kw):
    try:
        return requests.post(f"{API}{path}", timeout=60, **kw)
    except requests.RequestException:
        st.error("The workforce manager service is not reachable.")
        st.stop()


def nav(current: str) -> None:
    left, *links = st.columns([2.2, 1, 1, 1.2])
    left.markdown(f"<div class='ov-brand'>✈ {AGENCY}</div><div class='ov-sub'>Workforce Manager</div>", unsafe_allow_html=True)
    for col, (page, label) in zip(links, (("views/live.py", "Live operations"), ("views/performance.py", "Performance"),
                                          ("views/audit.py", "Supervision & audit"))):
        col.page_link(page, label=label, disabled=page.endswith(current))


def tile(col, label: str, value: str) -> None:
    col.markdown(f"<div class='ov-tile'><div class='l'>{label}</div><div class='v'>{value}</div></div>", unsafe_allow_html=True)


def footer() -> None:
    a, b = st.columns([6, 1])
    a.markdown("<div class='ov-foot'>Simulated contact centre (Digital Twin) — demonstration environment.</div>",
               unsafe_allow_html=True)
    b.page_link("app.py", label="Admin")


def minutes(v: float) -> str:
    return f"{v * 60:.0f} s" if v < 1 else f"{v:.1f} min"
