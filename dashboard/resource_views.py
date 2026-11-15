import streamlit as st
from generic_renderer import render_fields


def render_ec2_instance(details):
    """Vista de una instancia EC2 con información de red, seguridad y almacenamiento."""

    # Información general
    st.subheader("Información general")

    col1, col2 = st.columns(2)
    col1.metric("Estado", details.get("state") or "N/A")
    col2.metric("Tipo de instancia", details.get("instance_type") or "N/A")

    # Configuración de red
    st.divider()
    st.subheader("Configuración de red")

    col1, col2 = st.columns(2)

    with col1:
        st.write("**VPC asociada:**", details.get("vpc_id") or "N/A")
        st.write("**Subnet asociada:**", details.get("subnet_id") or "N/A")

    with col2:
        st.write("**IP privada:**", details.get("private_ip") or "N/A")
        st.write("**IP pública:**", details.get("public_ip") or "No asignada")

    # Seguridad
    st.divider()
    st.subheader("Seguridad")

    st.write("**Perfil IAM:**", details.get("iam_profile") or "N/A")

    security_groups = details.get("security_groups") or []

    st.write("**Grupos de seguridad asociados:**")
    if security_groups:
        for group_id in security_groups:
            st.write(f"- `{group_id}`")
    else:
        st.caption("No hay grupos de seguridad asociados.")

    # Almacenamiento
    st.divider()
    st.subheader("Almacenamiento")

    volumes = details.get("volumes") or []

    if volumes:
        for volume in volumes:
            with st.expander(volume.get("volume_id") or "Volumen EBS"):
                col1, col2, col3 = st.columns(3)

                col1.metric("Tipo", volume.get("volume_type") or "N/A")
                col2.metric("Capacidad", f'{volume.get("size_gib", "N/A")} GiB')
                col3.metric(
                    "Cifrado",
                    "Sí" if volume.get("encrypted") else "No"
                )
    else:
        st.caption("No hay volúmenes asociados.")

    # Métricas
    metrics = details.get("metrics") or {}

    if metrics:
        _render_metrics(metrics)

    # Etiquetas
    st.divider()
    st.subheader("Etiquetas")
    render_fields(details.get("tags") or {})


def render_lambda_function(details):
    st.subheader("Información general")

    col1, col2, col3 = st.columns(3)
    col1.metric("Runtime", details.get("runtime") or "N/A")
    col2.metric("Memoria", f'{details.get("memory_mb", "N/A")} MB')
    col3.metric("Timeout", f'{details.get("timeout_s", "N/A")} s')

    st.divider()
    st.subheader("Configuración")

    col1, col2 = st.columns(2)
    with col1:
        st.write("**Arquitectura:**", details.get("architecture"))
        st.write("**Handler:**", details.get("handler"))
        st.write("**Estado:**", details.get("state"))

    with col2:
        st.write("**Última actualización:**", details.get("last_update_status"))
        st.write("**Tracing:**", details.get("tracing_mode"))
        st.write("**Concurrencia reservada:**", details.get("reserved_concurrency"))

    st.divider()
    st.subheader("Red y seguridad")

    render_fields({
        "role": details.get("role"),
        "vpc_config": details.get("vpc_config"),
        "dead_letter_target": details.get("dead_letter_target"),
        "tags": details.get("tags")
    })
    _render_metrics(details.get("metrics"))


def _render_routes(routes):
    """Muestra las rutas de una tabla de enrutamiento o subnet."""
    if not routes:
        st.caption("No hay rutas disponibles.")
        return

    st.markdown("**Rutas**")
    st.table([
        {
            "Destino": route.get("destination") or "N/A",
            "Destino / target": route.get("target") or "N/A",
            "Estado": route.get("state") or "N/A",
        }
        for route in routes
    ])


def render_vpc(details):
    """Vista detallada de una VPC y sus componentes de red."""
    cidr_blocks = details.get("cidr_blocks") or []
    route_tables = details.get("route_tables") or []
    internet_gateways = details.get("internet_gateways") or []
    nat_gateways = details.get("nat_gateways") or []
    vpc_endpoints = details.get("vpc_endpoints") or []

    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("state") or "N/A")
    col2.metric("Bloques CIDR", len(cidr_blocks))
    col3.metric("Tablas de rutas", len(route_tables))

    if cidr_blocks:
        st.markdown("**Rangos de red (CIDR)**")
        st.write(" · ".join(
            block.get("cidr", "N/A") for block in cidr_blocks
        ))

    st.divider()
    st.subheader("Enrutamiento")
    if route_tables:
        for index, table in enumerate(route_tables, start=1):
            table_id = table.get("route_table_id") or f"Tabla {index}"
            label = f"{table_id} · {'Principal' if table.get('main') else 'Personalizada'}"
            with st.expander(label):
                st.write("**Asociaciones**")
                associations = table.get("associations") or []
                if associations:
                    st.table([
                        {
                            "Subnet": association.get("subnet_id") or "Todas las subnets (asociación principal)",
                            "Principal": "Sí" if association.get("main") else "No",
                        }
                        for association in associations
                    ])
                else:
                    st.caption("Sin asociaciones registradas.")

                _render_routes(table.get("routes"))
                col1, col2 = st.columns(2)
                col1.metric("Ruta a Internet", "Sí" if table.get("has_internet_route") else "No")
                col2.metric("Ruta NAT", "Sí" if table.get("has_nat_route") else "No")
    else:
        st.info("No hay tablas de rutas disponibles para esta VPC.")

    st.divider()
    st.subheader("Gateways y conectividad")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Internet Gateways**")
        if internet_gateways:
            for gateway in internet_gateways:
                st.write(f"- `{gateway.get('internet_gateway_id', 'N/A')}`")
        else:
            st.caption("No hay Internet Gateways registrados.")

    with col2:
        st.markdown("**NAT Gateways**")
        if nat_gateways:
            for index, gateway in enumerate(nat_gateways, start=1):
                gateway_id = gateway.get("nat_gateway_id") or f"NAT Gateway {index}"
                with st.expander(gateway_id):
                    render_fields({
                        "subnet_id": gateway.get("subnet_id"),
                        "state": gateway.get("state"),
                        "connectivity_type": gateway.get("connectivity_type"),
                    })
        else:
            st.caption("No hay NAT Gateways registrados.")

    st.divider()
    st.subheader("VPC Endpoints")
    if vpc_endpoints:
        st.table([
            {
                "ID": endpoint.get("vpc_endpoint_id") or "N/A",
                "Servicio": endpoint.get("service_name") or "N/A",
                "Tipo": endpoint.get("endpoint_type") or "N/A",
            }
            for endpoint in vpc_endpoints
        ])
    else:
        st.caption("No hay VPC Endpoints registrados.")

    st.divider()
    st.subheader("Etiquetas")
    render_fields(details.get("tags") or {})


def render_subnet(details):
    """Vista de una subnet, incluyendo su zona y configuración de rutas."""
    routing = details.get("routing") or {}
    is_public = routing.get("is_public")
    subnet_type = "Pública" if is_public is True else "Privada" if is_public is False else "No determinado"

    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Tipo", subnet_type)
    col2.metric("CIDR", details.get("cidr") or "N/A")
    col3.metric("Zona de disponibilidad", details.get("availability_zone") or "N/A")

    st.divider()
    st.subheader("Configuración de red")
    col1, col2 = st.columns(2)
    col1.metric(
        "Asignación automática de IP pública",
        "Activada" if details.get("map_public_ip_on_launch") else "Desactivada",
    )
    col2.metric(
        "Asociación explícita de tabla",
        "Sí" if routing.get("explicit_association") else "No (principal)",
    )

    st.write("**VPC asociada:**", details.get("vpc_id") or "N/A")
    st.write("**Tabla de rutas:**", routing.get("route_table_id") or "N/A")
    _render_routes(routing.get("routes"))

    col1, col2 = st.columns(2)
    col1.metric("Acceso directo a Internet", "Sí" if is_public else "No")
    col2.metric("Salida mediante NAT", "Sí" if routing.get("has_nat_route") else "No")

    st.divider()
    st.subheader("Etiquetas")
    render_fields(details.get("tags") or {})


RESOURCE_VIEWS = {
    ("ec2", "instance"): render_ec2_instance,
    ("lambda", "function"): render_lambda_function,
    ("ec2", "vpc"): render_vpc,
    ("ec2", "subnet"): render_subnet
}


# -----------------------------------------------------------------------------
# Vistas adicionales
# -----------------------------------------------------------------------------

def _render_tags(details):
    tags = details.get("tags") or {}
    if tags:
        st.subheader("Etiquetas")
        render_fields(tags)


def _render_metrics(metrics):
    """Representa las métricas de CloudWatch incluidas en los detalles."""
    if not isinstance(metrics, dict) or not metrics:
        return

    st.divider()
    st.subheader("Métricas (últimas 24 horas)")
    for metric_name, metric in metrics.items():
        if not isinstance(metric, dict):
            continue
        timestamps = metric.get("timestamps") or []
        values = metric.get("values") or []
        if not timestamps or not values or len(timestamps) != len(values):
            with st.expander(metric_name):
                st.caption("No hay suficientes datos para representar esta métrica.")
            continue

        with st.expander(metric_name, expanded=False):
            if metric.get("status"):
                st.caption(f"Estado de recopilación: {metric.get('status')}")
            try:
                import pandas as pd
                chart_data = pd.DataFrame({"Fecha": timestamps, "Valor": values})
                chart_data["Fecha"] = pd.to_datetime(chart_data["Fecha"], errors="coerce")
                chart_data = chart_data.dropna(subset=["Fecha"]).set_index("Fecha")
                if not chart_data.empty:
                    st.line_chart(chart_data)
                else:
                    st.info("No hay valores válidos para representar.")
            except (ImportError, ValueError, TypeError):
                st.dataframe({"Fecha": timestamps, "Valor": values}, use_container_width=True)


def _render_security_group_rules(rules, title):
    st.markdown(f"**{title}**")
    if not rules:
        st.caption("No hay reglas registradas.")
        return

    rows = []
    for rule in rules:
        protocol = rule.get("protocol") or "N/A"
        from_port = rule.get("from_port")
        to_port = rule.get("to_port")
        if protocol == "-1":
            port_range = "Todos"
        elif from_port is None and to_port is None:
            port_range = "Todos"
        elif from_port == to_port:
            port_range = str(from_port)
        else:
            port_range = f"{from_port if from_port is not None else '—'}–{to_port if to_port is not None else '—'}"

        sources = []
        sources.extend(rule.get("cidr_ipv4") or [])
        sources.extend(rule.get("cidr_ipv6") or [])
        sources.extend(rule.get("source_groups") or [])
        rows.append({
            "Protocolo": protocol,
            "Puertos": port_range,
            "Origen / destino": ", ".join(sources) if sources else "No especificado",
        })
    st.table(rows)


def render_security_group(details):
    st.subheader("Información general")
    col1, col2 = st.columns(2)
    col1.metric("Reglas de entrada", len(details.get("ingress_rules") or []))
    col2.metric("Reglas de salida", len(details.get("egress_rules") or []))
    st.write("**Nombre:**", details.get("name") or "N/A")
    st.write("**VPC asociada:**", details.get("vpc_id") or "N/A")

    st.divider()
    st.subheader("Reglas de tráfico")
    _render_security_group_rules(details.get("ingress_rules"), "Entrada (Ingress)")
    _render_security_group_rules(details.get("egress_rules"), "Salida (Egress)")
    _render_tags(details)


def render_ebs_volume(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("state") or "N/A")
    col2.metric("Tipo", details.get("volume_type") or "N/A")
    col3.metric("Tamaño", f"{details.get('size_gib', 'N/A')} GiB")

    st.divider()
    st.subheader("Almacenamiento y seguridad")
    col1, col2 = st.columns(2)
    col1.metric("Cifrado", "Sí" if details.get("encrypted") else "No")
    col2.metric("Adjuntos", len(details.get("attachments") or []))
    attachments = details.get("attachments") or []
    if attachments:
        st.markdown("**Instancias asociadas**")
        st.table([{
            "Instancia": item.get("instance_id") or "N/A",
            "Dispositivo": item.get("device") or "N/A",
        } for item in attachments])
    _render_tags(details)


def render_rds_instance(details):
    """Vista de una instancia RDS, incluyendo disponibilidad, conectividad y almacenamiento."""

    # Información general
    st.subheader("Información general")

    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Motor", details.get("engine") or "N/A")
    col3.metric("Clase", details.get("instance_class") or "N/A")

    # Configuración y disponibilidad
    st.divider()
    st.subheader("Configuración y disponibilidad")

    col1, col2, col3 = st.columns(3)
    col1.metric("Versión", details.get("engine_version") or "N/A")
    col2.metric("Multi-AZ", "Sí" if details.get("multi_az") else "No")
    col3.metric(
        "Acceso público",
        "Sí" if details.get("publicly_accessible") else "No"
    )

    col1, col2 = st.columns(2)

    with col1:
        st.write("**Zona principal:**", details.get("availability_zone") or "N/A")
        st.write("**Zona secundaria:**", details.get("secondary_az") or "N/A")

    with col2:
        st.write(
            "**Protección contra eliminación:**",
            "Activada" if details.get("deletion_protection") else "Desactivada"
        )

    # Conectividad
    st.divider()
    st.subheader("Conectividad")

    endpoint = details.get("endpoint") or {}

    col1, col2 = st.columns(2)

    with col1:
        st.write("**Endpoint:**")
        st.code(endpoint.get("address") or "N/A")

    with col2:
        st.write("**Puerto:**", endpoint.get("port") or "N/A")

    # Grupo de subredes
    subnet_group = details.get("db_subnet_group") or {}

    st.write("**Grupo de subredes:**", subnet_group.get("name") or "N/A")
    st.write("**VPC asociada:**", subnet_group.get("vpc_id") or "N/A")

    subnet_ids = subnet_group.get("subnet_ids") or []

    st.write("**Subnets asociadas:**")
    if subnet_ids:
        for subnet_id in subnet_ids:
            st.write(f"- `{subnet_id}`")
    else:
        st.caption("No hay subnets registradas.")

    # Seguridad
    security_groups = details.get("vpc_security_groups") or []

    st.write("**Grupos de seguridad:**")
    if security_groups:
        for group_id in security_groups:
            st.write(f"- `{group_id}`")
    else:
        st.caption("No hay grupos de seguridad asociados.")

    # Almacenamiento y copias de seguridad
    st.divider()
    st.subheader("Almacenamiento y copias de seguridad")

    storage = details.get("storage") or {}
    backup = details.get("backup") or {}

    col1, col2, col3 = st.columns(3)

    col1.metric("Tipo de almacenamiento", storage.get("type") or "N/A")
    col2.metric(
        "Capacidad",
        f'{storage["allocated_gib"]} GiB'
        if storage.get("allocated_gib") is not None else "N/A"
    )
    col3.metric(
        "Cifrado",
        "Activado" if storage.get("encrypted") else "Desactivado"
    )

    st.write(
        "**Retención de copias de seguridad:**",
        f'{backup["retention_days"]} días'
        if backup.get("retention_days") is not None else "N/A"
    )

    # Monitorización
    monitoring = details.get("monitoring") or {}

    if monitoring:
        st.divider()
        st.subheader("Monitorización")

        st.metric(
            "Performance Insights",
            "Activado" if monitoring.get("performance_insights") else "Desactivado"
        )

    # Métricas
    metrics = details.get("metrics") or {}

    if metrics:
        st.divider()
        st.subheader("Métricas de rendimiento")
        _render_metrics(metrics)

    # Etiquetas
    st.divider()
    st.subheader("Etiquetas")
    _render_tags(details)


def render_aurora_cluster(details):
    """Vista de un clúster Aurora, incluyendo disponibilidad, conectividad e instancias."""

    # Información general
    st.subheader("Información general")

    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Motor", details.get("engine") or "N/A")
    col3.metric("Versión", details.get("engine_version") or "N/A")

    # Disponibilidad
    st.divider()
    st.subheader("Disponibilidad")

    col1, col2 = st.columns(2)

    col1.metric("Multi-AZ", "Sí" if details.get("multi_az") else "No")
    col2.metric(
        "Protección contra eliminación",
        "Activada" if details.get("deletion_protection") else "Desactivada"
    )

    availability_zones = details.get("availability_zones") or []

    st.write("**Zonas de disponibilidad:**")
    if availability_zones:
        st.write(" · ".join(availability_zones))
    else:
        st.caption("No hay zonas de disponibilidad registradas.")

    # Conectividad
    st.divider()
    st.subheader("Conectividad")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Endpoint de escritura**")
        st.code(details.get("endpoint") or "N/A")

    with col2:
        st.markdown("**Endpoint de lectura**")
        st.code(details.get("reader_endpoint") or "N/A")

    # Red y seguridad
    st.divider()
    st.subheader("Red y seguridad")

    subnet_group = details.get("db_subnet_group") or {}

    col1, col2 = st.columns(2)

    with col1:
        st.write("**Grupo de subredes:**", subnet_group.get("name") or "N/A")
        st.write("**VPC asociada:**", subnet_group.get("vpc_id") or "N/A")

    with col2:
        st.write("**Grupos de seguridad:**")

        security_groups = details.get("vpc_security_groups") or []

        if security_groups:
            for group_id in security_groups:
                st.write(f"- `{group_id}`")
        else:
            st.caption("No hay grupos de seguridad asociados.")

    subnet_ids = subnet_group.get("subnet_ids") or []

    st.write("**Subnets asociadas:**")
    if subnet_ids:
        for subnet_id in subnet_ids:
            st.write(f"- `{subnet_id}`")
    else:
        st.caption("No hay subnets registradas.")

    # Almacenamiento y copias de seguridad
    st.divider()
    st.subheader("Almacenamiento y copias de seguridad")

    storage = details.get("storage") or {}
    backup = details.get("backup") or {}

    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "Tipo de almacenamiento",
            storage.get("storage_type") or "N/A"
        )
        st.write(
            "**Cifrado:**",
            "Activado" if storage.get("encrypted") else "Desactivado"
        )

    with col2:
        st.metric(
            "Retención de copias",
            f'{backup["retention_days"]} días'
            if backup.get("retention_days") is not None else "N/A"
        )

    # Instancias del clúster
    st.divider()
    st.subheader("Instancias del clúster")

    members = details.get("members") or []

    if members:
        col1, col2 = st.columns(2)

        writers = sum(1 for member in members if member.get("is_writer"))
        readers = len(members) - writers

        col1.metric("Instancias writer", writers)
        col2.metric("Instancias reader", readers)

        for member in members:
            role = "Writer" if member.get("is_writer") else "Reader"

            with st.expander(
                f'{member.get("instance_identifier") or "Instancia"} · {role}'
            ):
                col1, col2 = st.columns(2)

                col1.metric("Rol", role)
                col2.metric(
                    "Prioridad de promoción",
                    member.get("promotion_tier", "N/A")
                )
    else:
        st.caption("No hay instancias asociadas registradas.")

    # Etiquetas
    st.divider()
    st.subheader("Etiquetas")
    _render_tags(details)


def render_s3_bucket(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Versionado", details.get("versioning") or "N/A")
    encryption = details.get("encryption") or {}
    col2.metric("Cifrado", encryption.get("sse_algorithm") or "No disponible")
    col3.metric("Política de bucket", "Configurada" if details.get("has_bucket_policy") else "No configurada")

    st.divider()
    st.subheader("Seguridad y acceso público")
    col1, col2 = st.columns(2)
    col1.metric("Política pública", "Sí" if details.get("policy_is_public") else "No")
    col2.metric("Bloqueo de acceso público", "Configurado" if details.get("public_access_block") else "No configurado")
    public_block = details.get("public_access_block")
    if isinstance(public_block, dict):
        render_fields(public_block)
    elif public_block is None:
        st.info("No se ha podido obtener la configuración de bloqueo de acceso público.")

    st.divider()
    st.subheader("Protección y registro")
    col1, col2 = st.columns(2)
    col1.metric("Replicación", "Activada" if details.get("replication_enabled") else "Desactivada")
    col2.metric("Logging", "Activado" if details.get("logging_enabled") else "Desactivado")
    _render_tags(details)


def render_ecs_cluster(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Servicios activos", details.get("active_services_count", 0))
    col3.metric("Tareas en ejecución", details.get("running_tasks_count", 0))
    st.write("**Capacity providers:**", ", ".join(details.get("capacity_providers") or []) or "N/A")

    st.divider()
    st.subheader("Servicios del clúster")
    services = details.get("services") or []
    for service in services:
        name = service.get("service_name") or "Servicio sin nombre"
        with st.expander(name):
            col1, col2, col3 = st.columns(3)
            col1.metric("Estado", service.get("status") or "N/A")
            col2.metric("Deseadas", service.get("desired_count", "N/A"))
            col3.metric("En ejecución", service.get("running_count", "N/A"))
            render_fields({
                "launch_type": service.get("launch_type"),
                "task_definition": service.get("task_definition"),
                "network_configuration": service.get("network_configuration"),
                "load_balancers": service.get("load_balancers"),
                "tags": service.get("tags"),
            })
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_ecs_task(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("last_status") or "N/A")
    col2.metric("Salud", details.get("health_status") or "N/A")
    col3.metric("Tipo de lanzamiento", details.get("launch_type") or "N/A")
    st.write("**Zona de disponibilidad:**", details.get("availability_zone") or "N/A")

    st.divider()
    st.subheader("Contenedores")
    containers = details.get("containers") or []
    if containers:
        st.table([{
            "Nombre": container.get("name") or "N/A",
            "Imagen": container.get("image") or "N/A",
            "Estado": container.get("last_status") or "N/A",
            "Salud": container.get("health_status") or "N/A",
        } for container in containers])
    else:
        st.caption("No hay contenedores registrados.")

    st.divider()
    st.subheader("Definición de tarea")
    render_fields(details.get("task_definition") or {})
    _render_tags(details)


def render_load_balancer(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("state") or "N/A")
    col2.metric("Tipo", details.get("type") or "N/A")
    col3.metric("Esquema", details.get("scheme") or "N/A")
    st.write("**VPC:**", details.get("vpc_id") or "N/A")
    st.write("**DNS:**", details.get("dns_name") or "N/A")

    st.divider()
    st.subheader("Zonas de disponibilidad")
    zones = details.get("availability_zones") or []
    if zones:
        st.table([{
            "Zona": zone.get("zone_name") or "N/A",
            "Subnet": zone.get("subnet_id") or "N/A",
        } for zone in zones])
    st.write("**Security Groups:**", ", ".join(details.get("security_groups") or []) or "N/A")

    st.divider()
    st.subheader("Listeners")
    listeners = details.get("listeners") or []
    for listener in listeners:
        with st.expander(f"{listener.get('protocol', 'N/A')} · Puerto {listener.get('port', 'N/A')}"):
            render_fields(listener.get("default_actions") or [])

    st.divider()
    st.subheader("Target Groups")
    for target_group in details.get("target_groups") or []:
        with st.expander(target_group.get("target_group_name") or "Target Group"):
            render_fields({key: value for key, value in target_group.items() if key != "targets"})
            targets = target_group.get("targets") or []
            if targets:
                st.markdown("**Targets registrados**")
                st.table([{"Target": target.get("id") or "N/A", "Salud": target.get("health") or "N/A"} for target in
                          targets])
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_apigateway_rest_api(details):
    st.subheader("Información general")
    col1, col2 = st.columns(2)
    col1.metric("Tipo de endpoint", ", ".join(details.get("endpoint_type") or []) or "N/A")
    col2.metric("Stages", len(details.get("stages") or []))
    st.write("**Nombre:**", details.get("name") or "N/A")
    st.write("**Endpoint execute-api deshabilitado:**", "Sí" if details.get("disable_execute_api_endpoint") else "No")

    st.divider()
    st.subheader("Stages")
    stages = details.get("stages") or []
    if stages:
        st.table(
            [{"Stage": stage.get("stage_name") or "N/A", "Deployment": stage.get("deployment_id") or "N/A"} for stage in
             stages])

    st.divider()
    st.subheader("Rutas y métodos")
    for resource in details.get("resources") or []:
        path = resource.get("path") or "/"
        with st.expander(path):
            methods = resource.get("methods") or []
            st.write("**Métodos:**", ", ".join(methods) if methods else "Sin métodos configurados")
            integrations = resource.get("integrations") or {}
            if integrations:
                render_fields(integrations)
            else:
                st.caption("No hay integraciones registradas para este recurso.")
    _render_tags(details)


def render_apigateway_http_api(details):
    st.subheader("Información general")
    col1, col2 = st.columns(2)
    col1.metric("Protocolo", details.get("protocol_type") or "N/A")
    col2.metric("Stages", len(details.get("stages") or []))
    st.write("**Nombre:**", details.get("name") or "N/A")
    st.write("**Endpoint:**", details.get("api_endpoint") or "N/A")

    st.divider()
    st.subheader("Stages")
    stages = details.get("stages") or []
    if stages:
        st.table([{"Stage": stage.get("stage_name") or "N/A"} for stage in stages])

    st.divider()
    st.subheader("Routes")
    routes = details.get("routes") or []
    if routes:
        st.table([{
            "Ruta": route.get("route_key") or "N/A",
            "Target": route.get("target") or "Sin integración",
            "Autorización": route.get("authorization_type") or "N/A",
        } for route in routes])
    else:
        st.caption("No hay rutas registradas.")
    _render_tags(details)


def render_dynamodb_table(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Modo de facturación", details.get("billing_mode") or "N/A")
    col3.metric("Índices secundarios",
                len(details.get("global_secondary_indexes") or []) + len(details.get("local_secondary_indexes") or []))

    st.divider()
    st.subheader("Claves")
    col1, col2 = st.columns(2)
    col1.metric("Partition key", details.get("partition_key") or "N/A")
    col2.metric("Sort key", details.get("sort_key") or "No configurada")
    render_fields({"provisioned_throughput": details.get("provisioned_throughput")})

    st.divider()
    st.subheader("Características")
    render_fields(
        {"streams": details.get("streams"), "ttl": details.get("ttl"), "point_in_time_recovery": details.get("pitr"),
         "replicas": details.get("replicas")})

    st.divider()
    st.subheader("Índices secundarios globales")
    indexes = details.get("global_secondary_indexes") or []
    if indexes:
        st.table(
            [{"Nombre": index.get("name") or "N/A", "Esquema de claves": str(index.get("key_schema") or {})} for index
             in indexes])
    else:
        st.caption("No hay índices secundarios globales.")
    local_indexes = details.get("local_secondary_indexes") or []
    if local_indexes:
        st.markdown("**Índices secundarios locales**")
        render_fields(local_indexes)
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_sqs_queue(details):
    st.subheader("Información general")
    col1, col2 = st.columns(2)
    col1.metric("Tipo de cola", details.get("queue_type") or "N/A")
    col2.metric("Timeout de visibilidad", f"{details.get('visibility_timeout_s', 'N/A')} s")

    st.divider()
    st.subheader("Dead-letter queue")
    dlq = details.get("dead_letter_queue")
    if dlq:
        render_fields(dlq)
    else:
        st.caption("Esta cola no tiene una dead-letter queue configurada.")

    st.divider()
    st.subheader("Cifrado")
    render_fields(details.get("encryption") or {})
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_sns_topic(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Tipo", details.get("topic_type") or "N/A")
    col2.metric("Suscripciones confirmadas", details.get("subscriptions_confirmed", 0))
    col3.metric("Política", "Configurada" if details.get("has_policy") else "No configurada")

    st.divider()
    st.subheader("Suscripciones")
    subscriptions = details.get("subscriptions") or []
    if subscriptions:
        st.table([{"Protocolo": subscription.get("protocol") or "N/A"} for subscription in subscriptions])
    else:
        st.caption("No hay suscripciones registradas.")
    st.write("**Clave KMS:**", details.get("kms_key_id") or "Cifrado KMS no configurado / no disponible")
    _render_tags(details)


def render_stepfunctions_state_machine(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Tipo", details.get("type") or "N/A")
    col3.metric("Número de estados", details.get("state_count", "N/A"))
    st.write("**Nombre:**", details.get("name") or "N/A")
    st.write("**Rol de ejecución:**", details.get("role_arn") or "N/A")
    st.write("**Ejecuciones recientes recopiladas:**", details.get("recent_executions", "N/A"))
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_autoscaling_group(details):
    st.subheader("Capacidad y escalado")
    col1, col2, col3 = st.columns(3)
    col1.metric("Capacidad deseada", details.get("desired_capacity", "N/A"))
    col2.metric("Mínimo", details.get("min_size", "N/A"))
    col3.metric("Máximo", details.get("max_size", "N/A"))
    st.write("**Tipo de health check:**", details.get("health_check_type") or "N/A")
    st.write("**Zonas:**", ", ".join(details.get("availability_zones") or []) or "N/A")

    st.divider()
    st.subheader("Instancias")
    instances = details.get("instances") or []
    if instances:
        st.table([{
            "Instance ID": instance.get("instance_id") or "N/A",
            "Salud": instance.get("health_status") or "N/A",
            "Estado del ciclo de vida": instance.get("lifecycle_state") or "N/A",
        } for instance in instances])
    else:
        st.caption("No hay instancias asociadas.")

    st.divider()
    st.subheader("Políticas de escalado")
    policies = details.get("scaling_policies") or []
    if policies:
        st.table(
            [{"Política": policy.get("policy_name") or "N/A", "Tipo": policy.get("policy_type") or "N/A"} for policy in
             policies])
    else:
        st.caption("No hay políticas registradas.")
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_elasticache_cluster(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Motor", details.get("engine") or "N/A")
    col3.metric("Versión", details.get("engine_version") or "N/A")
    st.write("**Tipo de nodo:**", details.get("cache_node_type") or "N/A")
    st.write("**Número de nodos:**", details.get("num_cache_nodes", "N/A"))
    st.write("**Replication Group:**", details.get("replication_group_id") or "N/A")

    st.divider()
    st.subheader("Red y seguridad")
    col1, col2 = st.columns(2)
    col1.metric("Cifrado en reposo", "Activado" if details.get("at_rest_encryption") else "Desactivado")
    col2.metric("Cifrado en tránsito", "Activado" if details.get("transit_encryption") else "Desactivado")
    render_fields({
        "security_groups": details.get("security_groups"),
        "cache_subnet_group": details.get("cache_subnet_group"),
        "replication_group": details.get("replication_group"),
        "nodes": details.get("nodes"),
    })
    _render_metrics(details.get("metrics"))
    _render_tags(details)


def render_elasticbeanstalk_environment(details):
    st.subheader("Información general")
    col1, col2, col3 = st.columns(3)
    col1.metric("Estado", details.get("status") or "N/A")
    col2.metric("Salud", details.get("health") or "N/A")
    col3.metric("Tier", (details.get("tier") or {}).get("name") or "N/A")
    st.write("**Entorno:**", details.get("environment_name") or "N/A")
    st.write("**Aplicación:**", details.get("application_name") or "N/A")

    st.divider()
    st.subheader("Plataforma")
    st.write(details.get("solution_stack_name") or "No disponible")
    st.write("**Tipo de entorno:**", (details.get("tier") or {}).get("type") or "N/A")
    st.write("**URL:**", details.get("endpoint_url") or "N/A")

    st.divider()
    st.subheader("Salud de las instancias")
    health = details.get("instance_health") or []
    if health:
        render_fields(health)
    else:
        st.caption("No hay información de salud individual de instancias disponible.")
    _render_tags(details)


def render_ecr_repository(details):
    st.subheader("Información general")
    st.write("**Nombre del repositorio:**", details.get("repository_name") or "N/A")
    st.write("**URI:**", details.get("repository_uri") or "N/A")
    col1, col2 = st.columns(2)
    col1.metric("Política de ciclo de vida", "Configurada" if details.get("has_lifecycle_policy") else "No configurada")
    col2.metric("Repositorio", "Disponible" if details.get("repository_uri") else "Información incompleta")
    _render_tags(details)


# Se amplía el catálogo de vistas con los tipos de recurso presentes en el
# inventario de ejemplo. Los recursos sin vista específica siguen usando el
# renderizador genérico del dashboard.
RESOURCE_VIEWS.update({
    ("ec2", "security_group"): render_security_group,
    ("ec2", "volume"): render_ebs_volume,
    ("rds", "db-instance"): render_rds_instance,
    ("rds", "aurora"): render_aurora_cluster,
    ("s3", "bucket"): render_s3_bucket,
    ("ecs", "cluster"): render_ecs_cluster,
    ("ecs", "task"): render_ecs_task,
    ("elbv2", "load_balancer"): render_load_balancer,
    ("apigateway", "restapi"): render_apigateway_rest_api,
    ("apigatewayv2", "api"): render_apigateway_http_api,
    ("dynamodb", "ddb_table"): render_dynamodb_table,
    ("sqs", "queue"): render_sqs_queue,
    ("sns", "topic"): render_sns_topic,
    ("stepfunctions", "state_machine"): render_stepfunctions_state_machine,
    ("autoscaling", "autoscaling_group"): render_autoscaling_group,
    ("elasticache", "cache_cluster"): render_elasticache_cluster,
    ("elasticbeanstalk", "environment"): render_elasticbeanstalk_environment,
    ("ecr", "repository"): render_ecr_repository,
})
