import hashlib
import html
import streamlit as st

_COMPACT_CSS = """
<style>
div[data-testid="stElementContainer"]:has(> div[data-testid="stMarkdown"] style) { display: none; }
[class*="st-key-resview-"] div[data-testid="stVerticalBlock"] { gap: 0.6rem; }
[class*="st-key-resview-"] div[data-testid="stMarkdownContainer"] p { margin: 0 0 0.2rem 0; }
[class*="st-key-resview-"] div[data-testid="stExpander"] details summary { padding: 0.3rem 0.6rem; }
[class*="st-key-resview-"] div[data-testid="stExpander"] div[data-testid="stExpanderDetails"] { padding: 0.3rem 0.6rem 0.5rem; }
.rv { font-size: 0.875rem; line-height: 1.5; padding-bottom: 0.5rem; }
.rv-tbl th, .rv-tbl td { border-left: none !important; border-right: none !important; }
.rv-sec { margin: 1.1rem 0 0.5rem; padding-bottom: 0.25rem; font-weight: 600; font-size: 0.95rem;
          border-bottom: 1px solid rgba(128,128,128,0.3); }
.rv-sec:first-child { margin-top: 0; }
.rv-grid { display: grid; gap: 0.4rem 1.5rem; }
.rv-c1 { grid-template-columns: minmax(0, 1fr); }
.rv-c2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.rv-c3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
@media (max-width: 760px) { .rv-c2, .rv-c3 { grid-template-columns: minmax(0, 1fr); } }
.rv-i { min-width: 0; overflow-wrap: anywhere; }
.rv-grid + .rv-grid, .rv-grid + .rv-tbl, .rv-tbl + .rv-grid { margin-top: 0.4rem; }
.rv-sub { margin: 0.2rem 0 0.2rem 0.4rem; padding-left: 0.7rem; border-left: 2px solid rgba(128,128,128,0.25); }
.rv-li { margin: 0 0 0.25rem; }
.rv-li:last-child { margin-bottom: 0; }
.rv-w { grid-column: 1 / -1; }
.rv-k { opacity: 0.65; margin-right: 0.35rem; }
.rv-k::after { content: ":"; }
.rv-mut { opacity: 0.6; }
.rv-chip { display: inline-block; margin: 2px 6px 3px 0; padding: 1px 0.6rem; border-radius: 0.7rem;
           background: rgba(128,128,128,0.16); font-size: 0.8rem; overflow-wrap: anywhere; }
.rv code { font-size: 0.8rem; padding: 0 0.25rem; }
.rv-tbl { width: 100%; border-collapse: collapse; font-size: 0.82rem; margin: 0.1rem 0 0.2rem; }
.rv-tbl th { text-align: left; opacity: 0.65; font-weight: 500; padding: 0.25rem 0.8rem 0.3rem 0;
             border-bottom: 1px solid rgba(128,128,128,0.3); }
.rv-tbl td { padding: 0.3rem 0.8rem 0.3rem 0; border-bottom: 1px solid rgba(128,128,128,0.12);
             vertical-align: top; overflow-wrap: anywhere; }
</style>
"""



# Primitivas HTML
class _H(str):
    """Cadena que ya es HTML seguro (no se vuelve a escapar)."""


def _esc(value):
    return html.escape(str(value)).replace("$", "&#36;")


def _val(value, depth=0, *, field_labels=None):
    """Convierte cualquier valor en HTML compacto."""
    if isinstance(value, _H):
        return value
    if value is None or value == "":
        return _H("N/A")
    if isinstance(value, bool):
        return _H("Sí" if value else "No")
    if isinstance(value, dict):
        if not value:
            return _H("N/A")
        field_labels = field_labels or {}
        sep = " · " if depth else "<br>"
        return _H(sep.join(
            f'<span class="rv-mut">{_esc(field_labels.get(k, k))}:</span> '
            f'{_val(v, depth + 1, field_labels=field_labels)}'
            for k, v in value.items()
        ))
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        if not items:
            return _H("N/A")
        if all(not isinstance(i, (dict, list, tuple, set)) for i in items):
            return _chips(items)
        return _H("".join(
            f'<div class="rv-li">{_val(i, depth + 1, field_labels=field_labels)}</div>' for i in items
        ))
    return _H(_esc(value))


def _is_complex(value):
    """True si el valor es un dict o una lista con elementos anidados (se muestra en bloque)."""
    if isinstance(value, _H):
        return False
    if isinstance(value, dict):
        return bool(value)
    if isinstance(value, (list, tuple, set)):
        return any(isinstance(i, (dict, list, tuple, set)) for i in value)
    return False


def _code(value):
    if value is None or value == "":
        return _H("N/A")
    return _H(f"<code>{_esc(value)}</code>")


def _chips(values, empty="—"):
    values = list(values or [])
    if not values:
        return _H(f'<span class="rv-mut">{_esc(empty)}</span>')
    return _H("".join(f'<span class="rv-chip">{_esc(v)}</span>' for v in values))


def _note(text):
    return _H(f'<div class="rv-mut">{_esc(text)}</div>')


def _sec(title):
    return _H(f'<div class="rv-sec">{_esc(title)}</div>')


def _grid(items, cols=3, *, field_labels=None):
    """Cuadrícula de pares etiqueta: valor. Un 3.er elemento True ocupa la fila entera."""
    cells = []
    for item in items:
        label, value = item[0], item[1]
        nested = _is_complex(value)
        wide = nested or (len(item) > 2 and item[2])
        label_html = f'<span class="rv-k">{_esc(label)}</span>'
        value_html = _val(value, field_labels=field_labels)
        if nested:
            value_html = f'<div class="rv-sub">{value_html}</div>'
        cells.append(f'<div class="rv-i{" rv-w" if wide else ""}">{label_html}{value_html}</div>')
    return _H(f'<div class="rv-grid rv-c{cols}">{"".join(cells)}</div>')


def _table(rows, empty=None):
    rows = list(rows or [])
    if not rows:
        return _note(empty) if empty else _H("")
    headers = list(rows[0].keys())
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_val(row.get(h))}</td>" for h in headers) + "</tr>"
        for row in rows
    )
    return _H(f'<table class="rv-tbl"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>')


def _tags_html(details):
    tags = details.get("tags")
    if not tags:
        return _H("")
    if isinstance(tags, dict):
        chips = "".join(
            f'<span class="rv-chip"><b>{_esc(k)}</b> {_esc(v)}</span>' for k, v in tags.items()
        )
        return _H(f'{_sec("Etiquetas")}<div>{chips}</div>')
    return _H(f'{_sec("Etiquetas")}{_val(tags)}')


def _emit(*parts):
    body = "".join(str(p) for p in parts if p)
    if body:
        st.markdown(f'<div class="rv">{body}</div>', unsafe_allow_html=True)


def _finish(details):
    _emit(_tags_html(details))


def _yes_no(value, yes="Sí", no="No"):
    return yes if value else no


# ---------------------------------------------------------------------------
# EC2 / Lambda
# ---------------------------------------------------------------------------
def render_ec2_instance(details):
    volumes = details.get("volumes") or []
    _emit(
        _sec("Información general y red"),
        _grid([
            ("Estado", details.get("state")),
            ("Tipo de instancia", details.get("instance_type")),
            ("IP privada", details.get("private_ip")),
            ("VPC asociada", _code(details.get("vpc_id"))),
            ("Subred asociada", _code(details.get("subnet_id"))),
            ("IP pública", details.get("public_ip") or "No asignada"),
        ]),
        _sec("Seguridad"),
        _grid([
            ("Perfil IAM", details.get("iam_profile"), True),
            ("Grupos de seguridad asociados",
             _chips(details.get("security_groups"), "No hay grupos de seguridad asociados."), True),
        ], 1),
        _sec("Almacenamiento"),
        _table([{
            "Volumen": _code(v.get("volume_id")),
            "Tipo": v.get("volume_type"),
            "Capacidad": f'{v.get("size_gib", "N/A")} GiB',
            "Cifrado": bool(v.get("encrypted")),
        } for v in volumes], "No hay volúmenes asociados."),
    )
    _finish(details)


def render_lambda_function(details):
    _emit(
        _sec("Información general"),
        _grid([
            ("Runtime", details.get("runtime")),
            ("Memoria", f'{details.get("memory_mb", "N/A")} MB'),
            ("Timeout", f'{details.get("timeout_s", "N/A")} s'),
        ]),
        _sec("Red y seguridad"),
        _grid([
            ("Rol de ejecución", details.get("role")),
            ("Configuración de VPC", details.get("vpc_config")),
            ("Destino de mensajes fallidos", details.get("dead_letter_target")),
        ], 1, field_labels={
            "vpc_id": "ID de VPC",
            "subnet_ids": "Subredes",
            "security_group_ids": "Grupos de seguridad",
        }),
    )
    _finish(details)


# ---------------------------------------------------------------------------
# Red: VPC / Subnet / Security group / EBS
# ---------------------------------------------------------------------------
def _routes_table(routes):
    return _table([{
        "Destino": r.get("destination"),
        "Destino / target": r.get("target"),
        "Estado": r.get("state"),
    } for r in routes or []], "No hay rutas disponibles.")


def render_vpc(details):
    cidr_blocks = details.get("cidr_blocks") or []
    route_tables = details.get("route_tables") or []
    internet_gateways = details.get("internet_gateways") or []
    nat_gateways = details.get("nat_gateways") or []
    vpc_endpoints = details.get("vpc_endpoints") or []

    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("state")),
            (f"Bloques CIDR ({len(cidr_blocks)})", _chips([b.get("cidr", "N/A") for b in cidr_blocks])),
            ("Tablas de rutas", len(route_tables)),
        ]),
        _sec("Enrutamiento"),
        "" if route_tables else _note("No hay tablas de rutas disponibles para esta VPC."),
    )
    for index, table in enumerate(route_tables, start=1):
        table_id = table.get("route_table_id") or f"Tabla {index}"
        label = f"{table_id} · {'Principal' if table.get('main') else 'Personalizada'}"
        with st.expander(label):
            associations = table.get("associations") or []
            _emit(
                _grid([
                    ("Ruta a Internet", bool(table.get("has_internet_route"))),
                    ("Ruta NAT", bool(table.get("has_nat_route"))),
                ], 3),
                _table([{
                    "Subnet": a.get("subnet_id") or "Todas las subnets (asociación principal)",
                    "Principal": bool(a.get("main")),
                } for a in associations], "Sin asociaciones registradas."),
                _routes_table(table.get("routes")),
            )

    _emit(
        _sec("Gateways y conectividad"),
        _grid([
            ("Internet Gateways",
             _chips([g.get("internet_gateway_id", "N/A") for g in internet_gateways],
                    "No hay Internet Gateways registrados."), True),
        ], 1),
        _table([{
            "NAT Gateway": _code(g.get("nat_gateway_id") or f"NAT Gateway {i}"),
            "Subnet": g.get("subnet_id"),
            "Estado": g.get("state"),
            "Conectividad": g.get("connectivity_type"),
        } for i, g in enumerate(nat_gateways, start=1)], "No hay NAT Gateways registrados."),
        _sec("VPC Endpoints"),
        _table([{
            "ID": e.get("vpc_endpoint_id"),
            "Servicio": e.get("service_name"),
            "Tipo": e.get("endpoint_type"),
        } for e in vpc_endpoints], "No hay VPC Endpoints registrados."),
        _tags_html(details),
    )


def render_subnet(details):
    routing = details.get("routing") or {}
    is_public = routing.get("is_public")
    subnet_type = "Pública" if is_public is True else "Privada" if is_public is False else "No determinado"

    _emit(
        _sec("Información general y red"),
        _grid([
            ("Tipo", subnet_type),
            ("CIDR", details.get("cidr")),
            ("Zona de disponibilidad", details.get("availability_zone")),
            ("IP pública automática", _yes_no(details.get("map_public_ip_on_launch"), "Activada", "Desactivada")),
            ("Asociación explícita de tabla", _yes_no(routing.get("explicit_association"), "Sí", "No (principal)")),
            ("VPC asociada", _code(details.get("vpc_id"))),
            ("Tabla de rutas", _code(routing.get("route_table_id"))),
            ("Acceso directo a Internet", bool(is_public)),
            ("Salida mediante NAT", bool(routing.get("has_nat_route"))),
        ]),
        _sec("Rutas"),
        _routes_table(routing.get("routes")),
        _tags_html(details),
    )


def _security_group_rules(rules):
    rows = []
    for rule in rules or []:
        protocol = rule.get("protocol") or "N/A"
        from_port, to_port = rule.get("from_port"), rule.get("to_port")
        if protocol == "-1" or (from_port is None and to_port is None):
            port_range = "Todos"
        elif from_port == to_port:
            port_range = str(from_port)
        else:
            port_range = f"{from_port if from_port is not None else '—'}–{to_port if to_port is not None else '—'}"
        sources = [*(rule.get("cidr_ipv4") or []), *(rule.get("cidr_ipv6") or []),
                   *(rule.get("source_groups") or [])]
        rows.append({
            "Protocolo": protocol,
            "Puertos": port_range,
            "Origen / destino": _chips(sources) if sources else "No especificado",
        })
    return _table(rows, "No hay reglas registradas.")


def render_security_group(details):
    _emit(
        _sec("Información general"),
        _grid([
            ("Nombre", details.get("name")),
            ("VPC asociada", _code(details.get("vpc_id"))),
            ("Reglas de entrada / salida",
             f'{len(details.get("ingress_rules") or [])} / {len(details.get("egress_rules") or [])}'),
        ]),
        _sec("Entrada (Ingress)"),
        _security_group_rules(details.get("ingress_rules")),
        _sec("Salida (Egress)"),
        _security_group_rules(details.get("egress_rules")),
        _tags_html(details),
    )


def render_ebs_volume(details):
    attachments = details.get("attachments") or []
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("state")),
            ("Tipo", details.get("volume_type")),
            ("Tamaño", f"{details.get('size_gib', 'N/A')} GiB"),
            ("Cifrado", bool(details.get("encrypted"))),
            ("Adjuntos", len(attachments)),
        ]),
        _table([{
            "Instancia": _code(a.get("instance_id")),
            "Dispositivo": a.get("device"),
        } for a in attachments]) if attachments else "",
        _tags_html(details),
    )


# ---------------------------------------------------------------------------
# Bases de datos
# ---------------------------------------------------------------------------
def render_rds_instance(details):
    endpoint = details.get("endpoint") or {}
    subnet_group = details.get("db_subnet_group") or {}
    storage = details.get("storage") or {}
    backup = details.get("backup") or {}
    monitoring = details.get("monitoring") or {}

    storage_items = [
        ("Tipo de almacenamiento", storage.get("type")),
        ("Capacidad", f'{storage["allocated_gib"]} GiB' if storage.get("allocated_gib") is not None else "N/A"),
        ("Cifrado", _yes_no(storage.get("encrypted"), "Activado", "Desactivado")),
        ("Retención de copias",
         f'{backup["retention_days"]} días' if backup.get("retention_days") is not None else "N/A"),
    ]
    if monitoring:
        storage_items.append(("Performance Insights",
                              _yes_no(monitoring.get("performance_insights"), "Activado", "Desactivado")))

    _emit(
        _sec("Información general y disponibilidad"),
        _grid([
            ("Estado", details.get("status")),
            ("Motor", details.get("engine")),
            ("Clase", details.get("instance_class")),
            ("Versión", details.get("engine_version")),
            ("Multi-AZ", bool(details.get("multi_az"))),
            ("Acceso público", bool(details.get("publicly_accessible"))),
            ("Zona principal", details.get("availability_zone")),
            ("Zona secundaria", details.get("secondary_az")),
            ("Protección contra eliminación",
             _yes_no(details.get("deletion_protection"), "Activada", "Desactivada")),
        ]),
        _sec("Conectividad"),
        _grid([
            ("Endpoint", _code(endpoint.get("address")), True),
            ("Puerto", endpoint.get("port")),
            ("Grupo de subredes", subnet_group.get("name")),
            ("VPC asociada", _code(subnet_group.get("vpc_id"))),
            ("Subredes asociadas", _chips(subnet_group.get("subnet_ids"), "No hay subredes registradas."), True),
            ("Grupos de seguridad",
             _chips(details.get("vpc_security_groups"), "No hay grupos de seguridad asociados."), True),
        ]),
        _sec("Almacenamiento y copias de seguridad"),
        _grid(storage_items),
    )
    _finish(details)


def render_aurora_cluster(details):
    subnet_group = details.get("db_subnet_group") or {}
    storage = details.get("storage") or {}
    backup = details.get("backup") or {}
    members = details.get("members") or []
    writers = sum(1 for m in members if m.get("is_writer"))

    _emit(
        _sec("Información general y disponibilidad"),
        _grid([
            ("Estado", details.get("status")),
            ("Motor", details.get("engine")),
            ("Versión", details.get("engine_version")),
            ("Multi-AZ", bool(details.get("multi_az"))),
            ("Protección contra eliminación",
             _yes_no(details.get("deletion_protection"), "Activada", "Desactivada")),
            ("Zonas de disponibilidad",
             _chips(details.get("availability_zones"), "No hay zonas de disponibilidad registradas."), True),
        ]),
        _sec("Conectividad"),
        _grid([
            ("Endpoint de escritura", _code(details.get("endpoint")), True),
            ("Endpoint de lectura", _code(details.get("reader_endpoint")), True),
        ], 1),
        _sec("Red y seguridad"),
        _grid([
            ("Grupo de subredes", subnet_group.get("name")),
            ("VPC asociada", _code(subnet_group.get("vpc_id"))),
            ("Grupos de seguridad",
             _chips(details.get("vpc_security_groups"), "No hay grupos de seguridad asociados.")),
            ("Subnets asociadas", _chips(subnet_group.get("subnet_ids"), "No hay subnets registradas."), True),
        ]),
        _sec("Almacenamiento y copias de seguridad"),
        _grid([
            ("Tipo de almacenamiento", storage.get("storage_type")),
            ("Cifrado", _yes_no(storage.get("encrypted"), "Activado", "Desactivado")),
            ("Retención de copias",
             f'{backup["retention_days"]} días' if backup.get("retention_days") is not None else "N/A"),
        ]),
        _sec(f"Instancias del clúster · {writers} writer · {len(members) - writers} reader"),
        _table([{
            "Instancia": member.get("instance_identifier") or "Instancia",
            "Rol": "Writer" if member.get("is_writer") else "Reader",
            "Prioridad de promoción": member.get("promotion_tier", "N/A"),
        } for member in members], "No hay instancias asociadas registradas."),
    )
    _finish(details)


def render_dynamodb_table(details):
    gsi = details.get("global_secondary_indexes") or []
    lsi = details.get("local_secondary_indexes") or []

    def indexes_table(indexes, empty=None):
        return _table([{
            "Nombre": index.get("name"),
            "Esquema de claves": _val(index.get("key_schema") or {}, field_labels={
                "HASH": "Clave de partición",
                "RANGE": "Clave de ordenación",
            }),
        } for index in indexes], empty)

    _emit(
        _sec("Información general y claves"),
        _grid([
            ("Estado", details.get("status")),
            ("Modo de facturación", details.get("billing_mode")),
            ("Índices secundarios", len(gsi) + len(lsi)),
            ("Clave de partición", details.get("partition_key")),
            ("Clave de ordenación", details.get("sort_key") or "No configurada"),
        ]),
        _sec("Características"),
        _grid([
            ("Capacidad aprovisionada", details.get("provisioned_throughput")),
            ("Streams", details.get("streams")),
            ("TTL", details.get("ttl")),
            ("Recuperación a un momento dado (PITR)", details.get("pitr")),
            ("Réplicas", details.get("replicas")),
        ], field_labels={
            "read_capacity_units": "Unidades de capacidad de lectura",
            "write_capacity_units": "Unidades de capacidad de escritura",
            "enabled": "Activado",
            "view_type": "Tipo de vista",
            "stream_arn": "ARN del stream",
            "status": "Estado",
            "attribute_name": "Nombre del atributo",
            "region": "Región",
        }),
        _sec("Índices secundarios globales"),
        indexes_table(gsi, "No hay índices secundarios globales."),
        _sec("Índices secundarios locales") if lsi else "",
        indexes_table(lsi),
    )
    _finish(details)


def render_elasticache_cluster(details):
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("status")),
            ("Motor", details.get("engine")),
            ("Versión", details.get("engine_version")),
            ("Tipo de nodo", details.get("cache_node_type")),
            ("Número de nodos", details.get("num_cache_nodes", "N/A")),
            ("Grupo de replicación", details.get("replication_group_id")),
        ]),
        _sec("Red y seguridad"),
        _grid([
            ("Cifrado en reposo", _yes_no(details.get("at_rest_encryption"), "Activado", "Desactivado")),
            ("Cifrado en tránsito", _yes_no(details.get("transit_encryption"), "Activado", "Desactivado")),
        ], 3),
        _grid([
            ("Grupos de seguridad", details.get("security_groups")),
            ("Grupo de subredes de caché", details.get("cache_subnet_group")),
            ("Configuración de replicación", details.get("replication_group")),
            ("Nodos", details.get("nodes")),
        ], 1, field_labels={
            "name": "Nombre",
            "vpc_id": "ID de VPC",
            "subnet_ids": "Subredes",
            "status": "Estado",
            "description": "Descripción",
            "multi_az": "Multi-AZ",
            "automatic_failover": "Conmutación por error automática",
            "num_node_groups": "Número de grupos de nodos",
            "cluster_mode": "Modo clúster",
            "member_clusters": "Clústeres miembros",
            "primary_endpoint": "Endpoint principal",
            "address": "Dirección",
            "port": "Puerto",
            "cache_node_id": "ID del nodo",
        }),
    )
    _finish(details)


# ---------------------------------------------------------------------------
# Almacenamiento, contenedores y cómputo
# ---------------------------------------------------------------------------
def render_s3_bucket(details):
    encryption = details.get("encryption") or {}
    public_block = details.get("public_access_block")
    public_access_labels = {
        "BlockPublicAcls": "Bloquear nuevas ACL públicas",
        "IgnorePublicAcls": "Ignorar ACL públicas",
        "BlockPublicPolicy": "Bloquear nuevas políticas públicas",
        "RestrictPublicBuckets": "Restringir el acceso a buckets públicos",
    }
    _emit(
        _sec("Información general y seguridad"),
        _grid([
            ("Versionado", details.get("versioning")),
            ("Cifrado", encryption.get("sse_algorithm") or "No disponible"),
            ("Política de bucket", _yes_no(details.get("has_bucket_policy"), "Configurada", "No configurada")),
            ("Política pública", bool(details.get("policy_is_public"))),
            ("Bloqueo de acceso público", _yes_no(public_block, "Configurado", "No configurado")),
            ("Replicación", _yes_no(details.get("replication_enabled"), "Activada", "Desactivada")),
            ("Logging", _yes_no(details.get("logging_enabled"), "Activado", "Desactivado")),
        ]),
        _grid([(public_access_labels.get(key, key), value) for key, value in public_block.items()])
        if isinstance(public_block, dict) and public_block else "",
        _note("No se ha podido obtener la configuración de bloqueo de acceso público.")
        if public_block is None else "",
        _tags_html(details),
    )


def render_ecs_cluster(details):
    service_labels = {
        "awsvpcConfiguration": "Configuración de red awsvpc",
        "assignPublicIp": "Asignación de IP pública",
        "securityGroups": "Grupos de seguridad",
        "subnets": "Subredes",
        "targetGroupArn": "ARN del grupo de destino",
        "loadBalancerName": "Nombre del balanceador de carga",
        "containerName": "Nombre del contenedor",
        "containerPort": "Puerto del contenedor",
    }
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("status")),
            ("Servicios activos", details.get("active_services_count", 0)),
            ("Tareas en ejecución", details.get("running_tasks_count", 0)),
            ("Capacity providers", _chips(details.get("capacity_providers"), "N/A"), True),
        ]),
        _sec("Servicios del clúster"),
    )
    for service in details.get("services") or []:
        with st.expander(service.get("service_name") or "Servicio sin nombre"):
            _emit(
                _grid([
                    ("Estado", service.get("status")),
                    ("Deseadas", service.get("desired_count", "N/A")),
                    ("En ejecución", service.get("running_count", "N/A")),
                ]),
                _grid([
                    ("Tipo de lanzamiento", service.get("launch_type")),
                    ("Definición de tarea", service.get("task_definition")),
                    ("Configuración de red", service.get("network_configuration")),
                    ("Balanceadores de carga", service.get("load_balancers")),
                ], field_labels=service_labels),
                _tags_html(service),
            )
    _finish(details)


def render_ecs_task(details):
    containers = details.get("containers") or []
    task_definition = details.get("task_definition") or {}
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("last_status")),
            ("Salud", details.get("health_status")),
            ("Tipo de lanzamiento", details.get("launch_type")),
            ("Zona de disponibilidad", details.get("availability_zone")),
        ]),
        _sec("Contenedores"),
        _table([{
            "Nombre": c.get("name"),
            "Imagen": c.get("image"),
            "Estado": c.get("last_status"),
            "Salud": c.get("health_status"),
        } for c in containers], "No hay contenedores registrados."),
        _sec("Definición de tarea"),
        _grid([
            ("Familia", task_definition.get("family")),
            ("Modo de red", task_definition.get("network_mode")),
            ("Compatibilidades requeridas", task_definition.get("requires_compatibilities")),
            ("ARN del rol de la tarea", task_definition.get("task_role_arn")),
            ("ARN del rol de ejecución", task_definition.get("execution_role_arn")),
            ("Definiciones de contenedor", task_definition.get("container_definitions")),
        ], field_labels={"name": "Nombre", "image": "Imagen", "essential": "Esencial"})
        if task_definition else "",
        _tags_html(details),
    )


def render_ecr_repository(details):
    _emit(
        _sec("Información general"),
        _grid([
            ("Nombre del repositorio", details.get("repository_name")),
            ("Política de ciclo de vida",
             _yes_no(details.get("has_lifecycle_policy"), "Configurada", "No configurada")),
            ("Repositorio", "Disponible" if details.get("repository_uri") else "Información incompleta"),
            ("URI", _code(details.get("repository_uri")), True),
        ]),
        _tags_html(details),
    )


def render_autoscaling_group(details):
    _emit(
        _sec("Capacidad y escalado"),
        _grid([
            ("Capacidad deseada", details.get("desired_capacity", "N/A")),
            ("Mínimo", details.get("min_size", "N/A")),
            ("Máximo", details.get("max_size", "N/A")),
            ("Tipo de health check", details.get("health_check_type")),
            ("Zonas", _chips(details.get("availability_zones"), "N/A"), True),
        ]),
        _sec("Instancias"),
        _table([{
            "Instance ID": _code(i.get("instance_id")),
            "Salud": i.get("health_status"),
            "Estado del ciclo de vida": i.get("lifecycle_state"),
        } for i in details.get("instances") or []], "No hay instancias asociadas."),
        _sec("Políticas de escalado"),
        _table([{
            "Política": p.get("policy_name"),
            "Tipo": p.get("policy_type"),
        } for p in details.get("scaling_policies") or []], "No hay políticas registradas."),
    )
    _finish(details)


def render_elasticbeanstalk_environment(details):
    tier = details.get("tier") or {}
    health = details.get("instance_health") or []
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("status")),
            ("Salud", details.get("health")),
            ("Tier", tier.get("name")),
            ("Entorno", details.get("environment_name")),
            ("Aplicación", details.get("application_name")),
            ("Tipo de entorno", tier.get("type")),
            ("Plataforma", details.get("solution_stack_name") or "No disponible", True),
            ("URL", details.get("endpoint_url"), True),
        ]),
        _sec("Salud de las instancias"),
        _table([{
            "ID de instancia": instance.get("instance_id"),
            "Estado de salud": instance.get("health_status"),
        } for instance in health], "No hay información de salud individual de instancias disponible."),
        _tags_html(details),
    )


# ---------------------------------------------------------------------------
# Redes de aplicación, mensajería y orquestación
# ---------------------------------------------------------------------------
def render_load_balancer(details):
    zones = details.get("availability_zones") or []
    listeners = details.get("listeners") or []
    target_groups = details.get("target_groups") or []

    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("state")),
            ("Tipo", details.get("type")),
            ("Esquema", details.get("scheme")),
            ("VPC", _code(details.get("vpc_id"))),
            ("Security Groups", _chips(details.get("security_groups"), "N/A")),
            ("DNS", _code(details.get("dns_name")), True),
        ]),
        _sec("Zonas de disponibilidad"),
        _table([{"Zona": z.get("zone_name"), "Subnet": z.get("subnet_id")} for z in zones]),
        _sec("Listeners"),
        _table([{
            "Protocolo": l.get("protocol", "N/A"),
            "Puerto": l.get("port", "N/A"),
            "Acciones por defecto": _val(l.get("default_actions") or [], field_labels={
                "type": "Tipo",
                "target_group_arn": "ARN del grupo de destino",
            }),
        } for l in listeners], "No hay listeners registrados."),
        _sec("Target Groups"),
        "" if target_groups else _note("No hay target groups registrados."),
    )
    for target_group in target_groups:
        with st.expander(target_group.get("target_group_name") or "Target Group"):
            targets = target_group.get("targets") or []
            _emit(
                _grid([
                    ("Nombre del grupo de destino", target_group.get("target_group_name")),
                    ("ARN del grupo de destino", target_group.get("target_group_arn")),
                    ("Protocolo", target_group.get("protocol")),
                    ("Puerto", target_group.get("port")),
                    ("Tipo de destino", target_group.get("target_type")),
                ]),
                _table([{"Target": _code(t.get("id")), "Salud": t.get("health")} for t in targets])
                if targets else "",
            )
    _finish(details)


def render_apigateway_rest_api(details):
    stages = details.get("stages") or []
    resources = details.get("resources") or []
    _emit(
        _sec("Información general"),
        _grid([
            ("Nombre", details.get("name")),
            ("Tipo de endpoint", ", ".join(details.get("endpoint_type") or []) or "N/A"),
            ("Stages", len(stages)),
            ("Endpoint execute-api deshabilitado", bool(details.get("disable_execute_api_endpoint"))),
        ], 3),
        _sec("Stages"),
        _table([{"Stage": s.get("stage_name"), "Deployment": s.get("deployment_id")} for s in stages]),
        _sec("Rutas y métodos"),
        _table([{
            "Ruta": _code(r.get("path") or "/"),
            "Métodos": _chips(r.get("methods"), "Sin métodos configurados"),
            "Integraciones": _val(r.get("integrations") or {})
            if r.get("integrations") else _H('<span class="rv-mut">No hay integraciones registradas</span>'),
        } for r in resources]),
        _tags_html(details),
    )


def render_sqs_queue(details):
    dlq = details.get("dead_letter_queue")
    encryption = details.get("encryption")
    _emit(
        _sec("Información general"),
        _grid([
            ("Tipo de cola", details.get("queue_type")),
            ("Timeout de visibilidad", f"{details.get('visibility_timeout_s', 'N/A')} s"),
        ], 3),
        _sec("Cola de mensajes fallidos (DLQ)"),
        _grid([
            ("ARN de la cola de mensajes fallidos", dlq.get("dead_letter_target_arn")),
            ("Número máximo de recepciones", dlq.get("max_receive_count")),
        ]) if dlq else _note("Esta cola no tiene una cola de mensajes fallidos configurada."),
        _sec("Cifrado"),
        _grid([
            ("ID de la clave KMS", encryption.get("kms_key_id")),
            ("Cifrado SSE administrado por SQS", encryption.get("sqs_managed_sse")),
        ]) if encryption else "",
    )
    _finish(details)


def render_sns_topic(details):
    subscriptions = details.get("subscriptions") or []
    _emit(
        _sec("Información general"),
        _grid([
            ("Tipo", details.get("topic_type")),
            ("Suscripciones confirmadas", details.get("subscriptions_confirmed", 0)),
            ("Política", _yes_no(details.get("has_policy"), "Configurada", "No configurada")),
            ("Clave KMS", details.get("kms_key_id") or "Cifrado KMS no configurado / no disponible", True),
        ]),
        _sec("Suscripciones"),
        _table([{"Protocolo": s.get("protocol")} for s in subscriptions], "No hay suscripciones registradas."),
        _tags_html(details),
    )


def render_stepfunctions_state_machine(details):
    _emit(
        _sec("Información general"),
        _grid([
            ("Estado", details.get("status")),
            ("Tipo", details.get("type")),
            ("Número de estados", details.get("state_count", "N/A")),
            ("Nombre", details.get("name")),
            ("Ejecuciones recientes recopiladas", details.get("recent_executions", "N/A")),
            ("Rol de ejecución", details.get("role_arn"), True),
        ]),
    )
    _finish(details)


# Se asigna a cada recurso su renderizador.
# Los recursos sin vista específica usan el renderizador genérico del dashboard.
_RAW_RESOURCE_VIEWS = {
    ("ec2", "instance"): render_ec2_instance,
    ("lambda", "function"): render_lambda_function,
    ("ec2", "vpc"): render_vpc,
    ("ec2", "subnet"): render_subnet,
    ("ec2", "security_group"): render_security_group,
    ("ec2", "volume"): render_ebs_volume,
    ("rds", "db-instance"): render_rds_instance,
    ("rds", "aurora"): render_aurora_cluster,
    ("s3", "bucket"): render_s3_bucket,
    ("ecs", "cluster"): render_ecs_cluster,
    ("ecs", "task"): render_ecs_task,
    ("elbv2", "load_balancer"): render_load_balancer,
    ("apigateway", "restapi"): render_apigateway_rest_api,
    ("dynamodb", "ddb_table"): render_dynamodb_table,
    ("sqs", "queue"): render_sqs_queue,
    ("sns", "topic"): render_sns_topic,
    ("stepfunctions", "state_machine"): render_stepfunctions_state_machine,
    ("autoscaling", "autoscaling_group"): render_autoscaling_group,
    ("elasticache", "cache_cluster"): render_elasticache_cluster,
    ("elasticbeanstalk", "environment"): render_elasticbeanstalk_environment,
    ("ecr", "repository"): render_ecr_repository,
}


def _with_compact_css(render_fn):
    def wrapper(details):
        # key estable y único por recurso para poder acotar el CSS a este bloque
        uid = hashlib.md5(repr(details).encode("utf-8")).hexdigest()[:10]
        with st.container(key=f"resview-{render_fn.__name__}-{uid}"):
            st.markdown(_COMPACT_CSS, unsafe_allow_html=True)
            return render_fn(details)

    wrapper.__name__ = render_fn.__name__
    return wrapper


RESOURCE_VIEWS = {key: _with_compact_css(fn) for key, fn in _RAW_RESOURCE_VIEWS.items()}
