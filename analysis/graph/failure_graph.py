"""
Simulación de fallos sobre el grafo de recursos AWS.
"""
import json
import re
from collections import defaultdict
from pyvis.network import Network
from analysis.graph.aws_colors import get_service_color
import networkx as nx

STRUCTURAL = {("ec2", "vpc"), ("ec2", "subnet"), ("ec2", "security_group")}
SG = ("ec2", "security_group")
DATA_SERVICES = {"rds", "elasticache"}
ADMIN_PORTS = {22, 3389}  # SSH/RDP: acceso de administración, no dependencia
REDUNDANT = {("elbv2", "load_balancer"), ("autoscaling", "autoscaling_group"),
             ("ecs", "service"), ("rds", "aurora")}
MEMBERS = {("ec2", "instance"), ("ecs", "task"), ("lambda", "function"), ("rds", "db-instance")}
_LAMBDA_NAME = re.compile(r"function:([A-Za-z0-9_\-]+)")


def create_graph(resources) -> nx.DiGraph:
    """Grafo de descubrimiento (sin nodos fantasma)."""
    G = nx.DiGraph()
    for r in resources:
        G.add_node(r.id, service=r.service, type=r.type, name=r.name,
                   region=r.region, azs=list(r.azs or []), arn=r.arn)
    for r in resources:
        for rel in r.relations:
            if rel.target_id not in G:
                G.add_node(rel.target_id, service="external", type="unknown",
                           name=rel.target_id, region=r.region, azs=[], arn=None)
            G.add_edge(r.id, rel.target_id, rel_type=rel.type, origin=rel.source)
    return G


def _kind(F, n):
    return F.nodes[n].get("service"), F.nodes[n].get("type")


def _subnets(det):
    own = [det["subnet_id"]] if det.get("subnet_id") else []
    return own + (det.get("vpc_config") or {}).get("subnet_ids", [])


def build_failure_graph(G: nx.DiGraph, inspection: dict) -> nx.DiGraph:
    F = G.copy()
    ids = {}  # id / arn / nombre -> id de nodo
    for n, d in F.nodes(data=True):
        for k in (n, d.get("arn"), d.get("name")):
            if k:
                ids.setdefault(k, n)

    subnet_az = {n: inspection.get(n, {}).get("availability_zone")
                 for n in F if _kind(F, n) == ("ec2", "subnet")}

    # 1) AZ y min_size de cada nodo
    for n, d in F.nodes(data=True):
        det = inspection.get(n, {})
        azs = set(d.get("azs") or [])
        for a in det.get("availability_zones", []):
            azs.add(a if isinstance(a, str) else a.get("zone_name"))
        azs.add(det.get("availability_zone"))
        if det.get("multi_az"):
            azs.add(det.get("secondary_az"))
        azs.update(subnet_az.get(s) for s in _subnets(det))
        d["azs"] = sorted(a for a in azs if a)
        d["min_size"] = det.get("min_size")

    # 2) Aristas funcionales sacadas de la inspección
    for n in list(F):
        det = inspection.get(n, {})
        kind = _kind(F, n)
        targets = []
        if kind == ("elbv2", "load_balancer"):
            targets = [t["id"] for tg in det.get("target_groups", []) for t in tg.get("targets", [])]
        elif kind == ("autoscaling", "autoscaling_group"):
            targets = [i["instance_id"] for i in det.get("instances", [])]
        elif kind == ("rds", "aurora"):
            targets = [m["instance_identifier"] for m in det.get("members", [])]
        elif kind == ("apigateway", "restapi"):
            uris = [u for r in det.get("resources", []) for u in r.get("integrations", {}).values()]
            targets = [m.group(1) for u in uris if (m := _LAMBDA_NAME.search(u or ""))]
        for t in targets:
            if ids.get(t) not in (None, n):
                F.add_edge(n, ids[t], origin="inspection")

    # 3) Dependencias inferidas por security groups (antes de eliminarlos)
    sg_members = defaultdict(set)
    for n in F:
        if _kind(F, n) in STRUCTURAL:
            continue
        det = inspection.get(n, {})
        sgs = set(det.get("security_groups") or []) | set(det.get("vpc_security_groups") or []) \
            | set((det.get("vpc_config") or {}).get("security_group_ids", []))
        sgs |= {v for v in F.successors(n) if _kind(F, v) == SG}
        for sg in sgs:
            sg_members[sg].add(n)

    for dst_sg, servers in sg_members.items():
        for rule in inspection.get(dst_sg, {}).get("ingress_rules", []):
            port = rule.get("from_port")
            if port == rule.get("to_port") and port in ADMIN_PORTS:
                continue
            for src_sg in rule.get("source_groups", []):
                if src_sg == dst_sg:  # tráfico entre miembros del mismo SG
                    continue
                for client in sg_members.get(src_sg, ()):
                    if F.nodes[client].get("service") in DATA_SERVICES:
                        continue
                    for server in servers:
                        if client != server and not F.has_edge(client, server):
                            # los servidores de un mismo SG son intercambiables: basta con que viva uno
                            F.add_edge(client, server, origin="sg_inferred",
                                       group=f"{client}|sg:{dst_sg}", min_alive=1)

    # 4) NAT gateways como nodos, instancias/Lambdas dependen del NAT de su subred
    nat_of = {}
    for s in subnet_az:
        for r in (inspection.get(s, {}).get("routing") or {}).get("routes", []):
            if (r.get("destination") in ("0.0.0.0/0", "::/0") and r.get("state") == "active"
                    and str(r.get("target")).startswith("nat-")):
                nat_of[s] = r["target"]
    for vpc in [n for n in F if _kind(F, n) == ("ec2", "vpc")]:
        for g in inspection.get(vpc, {}).get("nat_gateways", []):
            az = subnet_az.get(g.get("subnet_id"))
            F.add_node(g["nat_gateway_id"], service="ec2", type="nat_gateway",
                       name=g["nat_gateway_id"], region=F.nodes[vpc].get("region"),
                       azs=[az] if az else [], arn=None)
    for n in list(F):
        if _kind(F, n) in {("ec2", "instance"), ("lambda", "function")}:
            for s in _subnets(inspection.get(n, {})):
                if nat_of.get(s) in F:
                    F.add_edge(n, nat_of[s], origin="nat_inferred")

    # 5) VPC, subredes y SG dejan de ser nodos
    F.remove_nodes_from([n for n in F if _kind(F, n) in STRUCTURAL])

    # 6) Redundancia: LB/ASG/ECS/Aurora -> miembros forman un grupo con mínimo
    for n, d in F.nodes(data=True):
        if _kind(F, n) in REDUNDANT:
            members = [v for v in F.successors(n) if _kind(F, v) in MEMBERS]
            if _kind(F, n) == ("ecs", "service") and len(members) < 2:
                continue
            need = max(1, min(d.get("min_size") or 1, len(members)))
            for v in members:
                F[n][v].update(group=f"{n}|members", min_alive=need)
    for _, _, d in F.edges(data=True):
        d.setdefault("group", None)
        d.setdefault("min_alive", 1)
    return F


def simulate(F: nx.DiGraph, failed) -> set:
    """
    Devuelve los nodos AFECTADOS (sin incluir los que fallan directamente).
    Un nodo cae si cae una dependencia dura o si un grupo redundante queda
    por debajo de su min_alive.
    """
    failed = set(failed) & set(F)
    dead = set(failed)
    changed = True
    while changed:
        changed = False
        for n in F:
            if n in dead:
                continue
            groups = defaultdict(list)
            for _, v, d in F.out_edges(n, data=True):
                groups[d["group"] or ("edge", v)].append((v, d["min_alive"]))
            for members in groups.values():
                need = min(members[0][1], len(members))
                if sum(v not in dead for v, _ in members) < need:
                    dead.add(n)
                    changed = True
                    break
    return dead - failed


def az_failure(F: nx.DiGraph, az: str) -> set:
    """Nodos que viven únicamente en esa AZ (los multi-AZ sobreviven)."""
    return {n for n, d in F.nodes(data=True) if d.get("azs") == [az]}


def blast_radius(F: nx.DiGraph) -> list:
    """Impacto de que falle cada nodo por separado, de mayor a menor. Impacto > 0 => SPOF."""
    rows = []
    for n, d in F.nodes(data=True):
        affected = sorted(simulate(F, {n}))
        rows.append({"id": n, "name": d.get("name"), "type": f"{d.get('service')}/{d.get('type')}",
                     "azs": d.get("azs"), "n_affected": len(affected), "affected": affected})
    return sorted(rows, key=lambda r: r["n_affected"], reverse=True)


def visualize_failure(F: nx.DiGraph, failed=(), affected=()) -> str:
    """HTML (pyvis). Negro = fallo directo. Rojo = afectado. Arista verde = grupo redundante."""
    net = Network(height="720px", width="100%", directed=True, cdn_resources="in_line")
    for n, d in F.nodes(data=True):
        color = ("#000000" if n in failed else "#D13212" if n in affected
                 else get_service_color(d.get("service", "unknown")))
        net.add_node(n, label=d.get("name") or str(n), color=color,
                     title=f"{d.get('service')}/{d.get('type')}\nAZs: {d.get('azs')}")
    for u, v, d in F.edges(data=True):
        # La misma curvatura en sentidos opuestos separa las flechas de ida y vuelta.
        smooth = {"type": "curvedCW", "roundness": 0.25} if F.has_edge(v, u) else False
        net.add_edge(u, v, color="#1D8102" if d.get("group") else "#879196", smooth=smooth)
    net.set_options(json.dumps({
        "layout": {"randomSeed": 42},
        "physics": {"barnesHut": {
            "gravitationalConstant": -6000,
            "centralGravity": 0.15,
            "springLength": 180,
            "avoidOverlap": 1,
        }},
    }))
    return net.generate_html()
