import streamlit as st


def render_fields(data):
    if isinstance(data, dict):
        for key, value in data.items():
            if key == "metrics":
                continue
            label = key.replace("_", " ").title()
            if isinstance(value, (dict, list)):
                st.markdown(f"**{label}**")
                render_fields(value)
            else:
                if value is None:
                    value = "No disponible"
                elif isinstance(value, bool):
                    value = "Sí" if value else "No"
                st.write(f"**{label}:** {value}")

    elif isinstance(data, list):
        for index, item in enumerate(data):
            with st.container(border=True):
                st.markdown(f"**Elemento {index + 1}**")
                render_fields(item)
    else:
        st.write(data)


_STATUS_BADGES = {
    "SUCCESS": ("green", "Recopilación correcta"),
    "PARTIAL": ("orange", "Recopilación parcial"),
    "FAILED": ("red", "Recopilación fallida"),
}


def _status_badge_md(status):
    color, text = _STATUS_BADGES.get(status, ("gray", f"Estado: {status}"))
    return f":{color}-badge[{text}]"


def _render_warnings(resource, status):
    warnings = resource.get("warnings") or []
    if warnings:
        with st.expander("Advertencias", expanded=(status == "FAILED")):
            for warning in warnings:
                st.warning(warning)


def render_resource_header(resource):
    """Cabecera compacta: ARN, región y estado de recopilación en un único bloque."""
    status = resource.get("status", "UNKNOWN")
    st.markdown(
        f"**ARN:** {resource.get('arn', 'N/A')}  \n"
        f"**Región:** {resource.get('region', 'N/A')} &nbsp;&nbsp; {_status_badge_md(status)}"
    )
    if status == "FAILED":
        st.warning("No ha sido posible obtener la información de este recurso.")
    _render_warnings(resource, status)


def render_collection_status(resource):
    status = resource.get("status", "UNKNOWN")
    st.markdown(_status_badge_md(status))
    if status == "FAILED":
        st.warning("No ha sido posible obtener la información de este recurso.")
    _render_warnings(resource, status)
