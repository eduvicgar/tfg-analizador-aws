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


def render_collection_status(resource):
    status = resource.get("status", "UNKNOWN")
    if status == "SUCCESS":
        st.badge("Recopilación correcta", color="green")
    elif status == "PARTIAL":
        st.badge("Recopilación parcial", color="orange")
    elif status == "FAILED":
        st.badge("Recopilación fallida", color="red")
        st.warning(
            "No ha sido posible obtener la información de este recurso."
        )
    else:
        st.badge(f"Estado: {status}")

    # Mostrar advertencias
    warnings = resource.get("warnings") or []

    if warnings:
        with st.expander("Advertencias", expanded=(status == "FAILED")):
            for warning in warnings:
                st.warning(warning)