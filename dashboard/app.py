import sys
from pathlib import Path

import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.metrics_update import show_auto_refresh


page = st.navigation([
    st.Page("home.py", title="Inicio", default=True),
    st.Page("views/graph.py", title="Análisis estructural", url_path="graph"),
    st.Page("views/performance.py", title="Análisis de rendimiento", url_path="performance"),
    st.Page("views/security.py", title="Análisis de seguridad", url_path="security"),
])
show_auto_refresh(refresh_page=page.url_path == "performance")
page.run()
