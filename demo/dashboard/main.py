"""Dashboard entry point: ONE page for the defence (views/simple.py, French) plus the hidden Admin / Lab page.

Run:  demo\\.venv\\Scripts\\python.exe -m streamlit run demo/dashboard/main.py   (see demo/run_dashboard.ps1)
The earlier three product pages (views/live.py, performance.py, audit.py) are no longer registered: any old address
now opens the single page. The Lab is the earlier dashboard (app.py, unchanged), reached by the small "Admin" link.
"""

import streamlit as st

st.set_page_config(page_title="Ozone Voyages — Workforce Manager", page_icon="✈", layout="wide",
                   initial_sidebar_state="collapsed")
pages = [st.Page("views/simple.py", title="Démonstration", default=True),
         st.Page("app.py", title="Admin", url_path="lab")]
st.navigation(pages, position="hidden").run()
