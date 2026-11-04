"""Clearly-labelled Streamlit entry point for the isolated HITL DEV validation."""

from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Validation DEV HITL — Ozone Voyages", page_icon="🧪", layout="wide",
                   initial_sidebar_state="collapsed")
st.warning(
    "🧪 VALIDATION DEV ISOLÉE — scénario synthétique de dégradation IA sévère. "
    "PPO V3, les seuils du superviseur, le Digital Twin, les masques et les endpoints d’approbation sont inchangés. "
    "Ce mode ne constitue pas une mesure de performance de production."
)
import os

if os.environ.get("DEMO_HIL_DEV_G_MIN"):
    st.warning(f"🧪 DÉMONSTRATION DU MÉCANISME — seuil de gain du superviseur abaissé à {os.environ['DEMO_HIL_DEV_G_MIN']} pour "
               "cette journée isolée (valeur gelée : 10). Avec le seuil gelé, cette journée ne produit aucune proposition.")
page = Path(__file__).with_name("metier") / "ozone.py"
exec(compile(page.read_bytes(), str(page), "exec"), {"__name__": "__main__", "__file__": str(page)})

