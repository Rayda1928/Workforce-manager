"""Application métier « Ozone Voyages — Centre de relation client » : UNE page (metier/ozone.py), entièrement en français.

Run:  demo\\.venv\\Scripts\\python.exe -m streamlit run demo/dashboard/main.py   (see demo/run_dashboard.ps1)
Earlier interfaces stay in the repository but are not registered: metier/centre.py, demandes.py, performance.py (the
former three tabs), views/*.py and the technical Lab (app.py: policy selector and policy comparisons, not part of
the PPO V3 product).
"""

import streamlit as st

st.set_page_config(page_title="Ozone Voyages — Centre de relation client", page_icon="✈", layout="wide",
                   initial_sidebar_state="collapsed")
pages = [st.Page("metier/ozone.py", title="Ozone Voyages — Centre de relation client", default=True)]
st.navigation(pages, position="hidden").run()
