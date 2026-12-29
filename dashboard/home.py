import streamlit as st
import json
import sys
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent


if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.data_source import select_data_source
from discovery.main_discovery import descubrimiento
from resource_catalog import RESOURCE_CATALOG
from resource_views import RESOURCE_VIEWS
from generic_renderer import render_fields, render_resource_header


st.set_page_config(page_title="Analizador AWS", page_icon=APP_DIR / "extension-icon.svg", layout="wide")
st.title("Analizador AWS")
account, results = select_data_source("home")

try:
    data = json.loads(results.inspection.read_bytes()) if results is not None else {}
except FileNotFoundError:
    data = {}

col1, col2, col3 = st.columns(3)
if data == {}:
    col1.metric("Regiones analizadas", "—")
    col2.metric("Recursos inventariados", "—")
    col3.metric("Fecha de último análisis", "—")
else:
    # Información general
    metadata = data["metadata"]
    fecha = datetime.fromisoformat(metadata["collected_at"])

    col1.metric("Regiones analizadas", len(metadata["regions"]))
    col2.metric("Recursos inventariados", len(data["resources"]))
    col3.metric("Fecha de último análisis", fecha.strftime("%d/%m/%Y"))


tab_inicio, tab_servicios, tab_diagrama = st.tabs(["Inicio", "Servicios", "Diagrama"])

with tab_inicio:
    if st.session_state.use_historical_results:
        st.info("Desmarca «Consultar datos históricos» para ejecutar un descubrimiento.")
    elif account is None:
        st.info("Valida la sesión de AWS para ejecutar un descubrimiento.")
    else:
        identity = account.identity
        st.write(f"**ID de usuario:** {identity['UserId']}")
        st.write(f"**Cuenta:** {identity['Account']}")
        st.write(f"**ARN:** {identity['Arn']}")
        st.success("Sesión válida")
        st.divider()

        if st.button("Ejecutar descubrimiento"):
            with st.spinner("Ejecutando descubrimiento...", show_time=True):
                try:
                    descubrimiento(account)
                except Exception as err:
                    st.error(f"Ha ocurrido un error: {err}")
                else:
                    st.rerun()

with tab_servicios:
    if data == {}:
        st.write("No se ha ejecutado el analizador")
    else:
        services = {}

        for resource in data.get("resources", []):
            service = resource.get("service", "unknown")
            resource_type = resource.get("resource_type", "unknown")

            if (service, resource_type) == ("ecs", "service"):
                continue

            # Excepción: VPC y Subnet se muestran bajo Amazon VPC
            if service == "ec2" and resource_type in ("vpc", "subnet"):
                service = "vpc"

            services.setdefault(service, []).append(resource)

        for service, resources in services.items():
            service_info = RESOURCE_CATALOG.get(service, {})

            if service == "vpc":
                service_info = RESOURCE_CATALOG.get("vpc", {})

            service_name = service_info.get("name", service.upper())
            service_icon = service_info.get("icon")

            # Cabecera del servicio
            icon_col, expander_col = st.columns([0.45, 9.55], gap="small", vertical_alignment="center")

            with icon_col:
                if service_icon:
                    st.image(APP_DIR / service_icon, width=64)

            with expander_col:
                with st.expander(f"{service_name} ({len(resources)})", expanded=False):
                    # Recursos del servicio
                    for resource in resources:
                        resource_type = resource.get("resource_type", "unknown")
                        type_info = service_info.get("types", {}).get(resource_type, {})
                        resource_name = type_info.get("name", resource_type.replace("-", " ").title())

                        resource_icon = type_info.get("icon")
                        resource_id = resource.get("resource_id", "Unknown")
                        resource_title = f"{resource_name} - {resource_id}"

                        # Cabecera del recurso
                        resource_icon_col, resource_expander_col = st.columns([0.45, 9.55],
                                                                              gap="small",
                                                                              vertical_alignment="center")
                        with resource_icon_col:
                            if resource_icon:
                                st.image(APP_DIR / resource_icon, width=48)

                        with resource_expander_col:
                            with st.expander(resource_title):
                                # Metadatos comunes y estado de recopilación (cabecera compacta)
                                render_resource_header(resource)

                                # Obtener detalles
                                details = resource.get("details")

                                # Si no hay detalles, no ejecutar ningún renderizador
                                if details is None:
                                    if resource.get("status") != "FAILED":
                                        st.info("No hay información detallada disponible.")
                                else:
                                    # Visualización específica o genérica
                                    renderer = RESOURCE_VIEWS.get(
                                        ("ec2" if service == "vpc" else service, resource_type)
                                    )
                                    if renderer:
                                        renderer(details)
                                    else:
                                        render_fields(details)
            st.divider()

with tab_diagrama:
    if results is not None and results.diagram.is_file():
        st.image(str(results.diagram))
    else:
        st.write("No se ha ejecutado el analizador")
