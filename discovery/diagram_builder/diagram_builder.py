import sys
from collections import defaultdict
from diagrams import Cluster, Diagram, Edge
from .resource_mapping import node_class
from .resource import load_resources

# Relaciones que ya expresan los clusters, no se dibujan como aristas
HIERARCHY_RELATIONS = ("vpc", "subnet", "security_group")


# ----------------------- ÍNDICE Y RELACIONES -----------------------

def build_index(resource_list):
    index = {(r.type, r.id): r for r in resource_list if r.id}
    # fallback para relaciones cuyo tipo no coinciden con el tipo de recurso del destino
    index.update({r.id: r for r in resource_list if r.id})
    return index


def resolve(resource, index):
    for rel in resource.relations:
        target = index.get((rel.type, rel.target_id)) or index.get(rel.target_id)
        if target is not None:
            yield rel.type, target, rel.source


# ----------------------- FORMACIÓN DE CLUSTERS -----------------------

def group_by_parent(resource_list, index):
    """
    Calcula dónde se encuentra cada recurso

    Un recurso va a su subnet si tiene exactamente una, a la VPC si tiene varias
    subnets o solo VPC y a la región si no tiene ninguna
    """
    subnets_by_vpc = defaultdict(list)
    children = defaultdict(list)

    for r in resource_list:
        if r.type == "vpc":
            continue
        rels = list(resolve(r, index))
        subnets = [t for rt, t, _ in rels if rt == "subnet"]
        vpcs = [t for rt, t, _ in rels if rt == "vpc"]

        if r.type == "subnet":
            for v in vpcs:
                subnets_by_vpc[v.id].append(r)
        elif len(subnets) == 1:
            children[subnets[0].id].append(r)
        elif vpcs:
            children[vpcs[0].id].append(r)
        else:
            children[None].append(r)

    return subnets_by_vpc, children


# ----------------------- FORMACÍON DE NODOS Y DIBUJADO -----------------------

def create_group_nodes(resource_list, nodes):
    """
    Un nodo por servicio dentro del cluster (con ×N si hay varios recursos del mismo servicio).
    Todos los recursos del grupo van al mismo nodo.
    """
    groups = defaultdict(list)
    for r in resource_list:
        cls = node_class(r)
        if cls is not None:  # vpc, subnet y security group sin icono
            groups[cls].append(r)

    for cls, members in groups.items():
        label = cls.__name__ if len(members) == 1 else f"{cls.__name__} ×{len(members)}"
        node = cls(label)
        for m in members:
            nodes[m.id] = node


def render_nodes(resource_list, subnets_by_vpc, children, nodes):
    """
    Muestra todos los nodos siguiendo la jerarquía VPC > subred
    (primero crea el VPC y sus recursos, después crea las subredes y sus recursos).
    """
    create_group_nodes(children[None], nodes)

    for vpc in (r for r in resource_list if r.type == "vpc"):
        with Cluster(vpc.id):
            create_group_nodes(children[vpc.id], nodes)
            for subnet in subnets_by_vpc[vpc.id]:
                with Cluster(subnet.id):
                    create_group_nodes(children[subnet.id], nodes)


def render_edges(resource_list, index, nodes):
    pairs = defaultdict(set)
    for r in resource_list:
        for rel_type, target, source in resolve(r, index):
            if rel_type in HIERARCHY_RELATIONS:
                continue
            src, dst = nodes.get(r.id), nodes.get(target.id)
            if src is None or dst is None or src is dst:
                continue
            # una única flecha por par de nodos
            pairs[src, dst].add(source)

    for (src, dst), sources in pairs.items():
        style = "solid" if "config" in sources else "dashed"
        src >> Edge(style=style) >> dst


# ----------------------- MAIN -----------------------

def main(input_path="discovery_results.json", output_name="infra"):
    resources = load_resources(input_path)
    index = build_index(resources)
    graph_attr = {
        "fontsize": "26",
        "nodesep": "0.4",
        "ranksep": "1.2",
        "splines": "spline"
    }

    nodes = {}  # resource.id: nodo de diagrams
    with Diagram("Infraestructura", filename=output_name, show=False, graph_attr=graph_attr):
        for region in sorted({r.region for r in resources if r.region}):
            in_region = [r for r in resources if r.region == region]
            subnets_by_vpc, children = group_by_parent(in_region, index)
            with Cluster(region):
                render_nodes(in_region, subnets_by_vpc, children, nodes)
        render_edges(resources, index, nodes)


if __name__ == "__main__":
    # uso: python diagram_builder.py [discovery_results.json] [nombre_salida]
    main(*sys.argv[1:3])
