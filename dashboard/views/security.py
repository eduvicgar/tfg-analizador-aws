import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from textwrap import shorten
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.security_report import SEVERITIES, Finding, parse_security_report


SEVERITY_COLORS = {"Crítico": "red", "Alto": "orange", "Medio": "yellow", "Bajo": "blue"}


def _label(value: str) -> str:
    return re.sub(r"([\\\[\]`*_:~!$<>&])", r"\\\1", " ".join(value.split()))


def show_finding(finding: Finding, *, expanded: bool):
    color = SEVERITY_COLORS[finding.severity]
    summary = shorten(finding.finding, width=82, placeholder="…") or finding.epigraph_id
    title = (
        f":{color}-badge[{finding.severity}] {_label(finding.service)} / "
        f"{_label(finding.resource_id)} - {_label(summary)}"
    )
    with st.expander(title, expanded=expanded):
        st.caption(f"Pilar: {_label(finding.pillar)}")
        st.markdown("**Hallazgo**")
        st.text(finding.finding)
        if finding.compromise:
            st.markdown("**Probabilidad de compromiso**")
            st.text(finding.compromise)
        if finding.exploit:
            st.markdown("**Facilidad de explotación**")
            st.text(finding.exploit)
        st.markdown("**Recomendación**")
        st.text(finding.recommendation)
        st.markdown("**Configuración observada**")
        st.code(finding.configuration_field, language=None, wrap_lines=True)
        st.markdown("**Referencia de AWS Well-Architected**")
        st.text(f"{finding.epigraph_id}: {finding.epigraph_description}")
        if finding.documentation_link.startswith(("https://", "http://")):
            st.link_button("Abrir documentación", finding.documentation_link)
        elif finding.documentation_link:
            st.text(finding.documentation_link)


st.title("Análisis de seguridad")
folder = PROJECT_ROOT / Path(os.environ.get("SECURITY_ANALYSIS_DIR") or "analysis/security/results")
try:
    reports = sorted(
        (path for path in folder.iterdir() if path.suffix.lower() == ".json" and path.is_file()),
        key=lambda path: path.name.casefold(),
    )
except FileNotFoundError:
    reports = []
except OSError:
    st.error("No se pudo acceder a la carpeta de informes de seguridad.")
    st.text(str(folder))
    st.stop()

if not reports:
    st.info("Coloca un informe JSON en la carpeta indicada o configura la variable SECURITY_ANALYSIS_DIR.")
    st.text(str(folder))
    st.stop()

path = st.selectbox("Informe guardado", reports, format_func=lambda report: report.name)
try:
    report = parse_security_report(path.read_bytes())
except OSError:
    st.error("No se pudo leer el informe seleccionado.")
    st.stop()
except UnicodeDecodeError:
    st.error("El informe debe estar guardado como JSON en formato Unicode, por ejemplo UTF-8.")
    st.stop()
except json.JSONDecodeError as error:
    st.error(f"El informe contiene JSON no válido en la línea {error.lineno}, columna {error.colno}.")
    st.stop()
except ValueError as error:
    st.error(_label(str(error)))
    st.stop()

metadata_line = f"Fecha del análisis: {_label(report.last_analysis)} | Modelo: {_label(report.model)}"
if report.mcp_used:
    metadata_line += f" | MCP usado: {_label(report.mcp_used)}"
st.caption(metadata_line)
counts = Counter(finding.severity for finding in report.findings)
for column, severity in zip(st.columns(len(SEVERITIES)), SEVERITIES):
    column.metric(f":{SEVERITY_COLORS[severity]}[{severity}]", counts[severity], border=True)

st.subheader("Hallazgos")
if not report.findings:
    st.info("El informe no contiene hallazgos.")
    st.stop()

severity_col, pillar_col, service_col, search_col = st.columns(4)
filter_key = f"security-{path.name}"
severities = severity_col.multiselect("Gravedad", SEVERITIES, placeholder="Todas", key=f"{filter_key}-severity")
pillars = sorted({finding.pillar for finding in report.findings})
pillar = pillar_col.selectbox(
    "Pilar", [None, *pillars], format_func=lambda value: value or "Todos", key=f"{filter_key}-pillar",
)
services = sorted({finding.service for finding in report.findings if pillar is None or finding.pillar == pillar})
service = service_col.selectbox(
    "Servicio", [None, *services], format_func=lambda value: value or "Todos", key=f"{filter_key}-service-{pillar!r}",
)
resource_query = search_col.text_input(
    "ID del recurso", placeholder="Buscar por ID", key=f"{filter_key}-resource",
).strip().casefold()

filtered = [
    finding for finding in report.findings
    if (not severities or finding.severity in severities)
    and (pillar is None or finding.pillar == pillar)
    and (service is None or finding.service == service)
    and resource_query in finding.resource_id.casefold()
]
filtered.sort(key=lambda finding: SEVERITIES.index(finding.severity))
st.caption(f"{len(filtered)} de {len(report.findings)} hallazgos")
if not filtered:
    st.info("No hay hallazgos que coincidan con los filtros.")
for finding in filtered:
    show_finding(finding, expanded=len(filtered) == 1)
