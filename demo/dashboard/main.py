"""Application métier « Ozone Voyages — Centre de relation client » : UNE page (metier/ozone.py), entièrement en français.

Run:  demo\\.venv\\Scripts\\python.exe -m streamlit run demo/dashboard/main.py   (see demo/run_dashboard.ps1)
Earlier interfaces stay in the repository but are not registered: metier/centre.py, demandes.py, performance.py (the
former three tabs) and views/*.py. The technical Lab (app.py) is reachable only by typing /lab.
"""

import streamlit as st

st.set_page_config(page_title="Ozone Voyages — Centre de relation client", page_icon="✈", layout="wide",
                   initial_sidebar_state="collapsed")
pages = [st.Page("metier/ozone.py", title="Ozone Voyages — Centre de relation client", default=True),
         st.Page("app.py", title="Lab", url_path="lab")]  # technical, not linked from the business page
st.navigation(pages, position="hidden").run()
