import networkx as nx
import json
import math
from collections import defaultdict
from discovery.diagram_builder.resource import load_resources
from analysis.graph.graph import create_graph


# Características generales del grafo

def get_graph_summary(G: nx.DiGraph):
    """Devuelve características generales del grafo."""
    n_nodes = G.number_of_nodes()
    n_edges = G.number_of_edges()

    avg_degree = sum(dict(G.degree()).values()) / n_nodes
    avg_in_degree = sum(dict(G.in_degree()).values()) / n_nodes
    avg_out_degree = sum(dict(G.out_degree()).values()) / n_nodes
    is_dag = nx.is_directed_acyclic_graph(G)

    return {
        "nodes": n_nodes,
        "edges": n_edges,
        "avg_degree": avg_degree,
        "avg_in_degree": avg_in_degree,
        "avg_out_degree": avg_out_degree,
        "is_dag": is_dag
    }


def get_resource_distribution(G: nx.DiGraph):
    """Devuelve la distribución de recursos por servicio de AWS y tipo de recurso."""
    def count_attribute(attribute):
        counts = defaultdict(int)
        for _, data in G.nodes(data=True):
            value = data.get(attribute, "unknown")
            counts[value] += 1
        return counts

    by_service = count_attribute("service")
    by_type = count_attribute("type")
    by_region = count_attribute("region")
    by_az = defaultdict(int)
    for _, data in G.nodes(data=True):
        azs = data.get("azs", ())
        for az in azs:
            by_az[az] += 1

    n_nodes = G.number_of_nodes()
    service_percentages = {service: count / n_nodes * 100 for service, count in by_service.items()}

    return {
        "by_service": dict(by_service),
        "by_type": dict(by_type),
        "service_percentages": service_percentages,
        "by_region": dict(by_region),
        "by_availability_zone": dict(by_az),
    }


# Análisis de conextividad

def get_connectivity_metrics(G: nx.DiGraph):
    """Analiza la conectividad y fragmentación del grafo."""
    weak_components = list(nx.weakly_connected_components(G))
    n_weak_components = len(weak_components)
    strong_components = list(nx.strongly_connected_components(G))
    n_strong_components = len(strong_components)
    weak_sizes = [len(component) for component in weak_components]
    n_nodes = G.number_of_nodes()
    largest_size = max(weak_sizes)
    isolated_nodes = list(nx.isolates(G))  # Grado total cero: sin aristas entrantes ni salientes
    component_size_distribution = defaultdict(int)
    for size in weak_sizes:
        component_size_distribution[size] += 1

    return {
        "weakly_connected_components": n_weak_components,
        "strongly_connected_components": n_strong_components,
        "largest_weak_component_size": largest_size,
        "largest_weak_component_percentage": largest_size / n_nodes * 100,
        "isolated_nodes": len(isolated_nodes),
        "isolated_nodes_percentage": len(isolated_nodes) / n_nodes * 100,
        "component_size_distribution": component_size_distribution
    }


def get_degree_distribution(G: nx.DiGraph):
    """Analiza la distribución de grados de los nodos."""
    in_degrees = dict(G.in_degree())
    out_degrees = dict(G.out_degree())
    total_degrees = dict(G.degree())
    n_nodes = G.number_of_nodes()

    def distribution(degrees):
        result = defaultdict(int)
        for degree in degrees.values():
            result[degree] += 1
        return result

    max_in = max(in_degrees.values())
    max_out = max(out_degrees.values())

    return {
        "in_degree_distribution": distribution(in_degrees),
        "out_degree_distribution": distribution(out_degrees),
        "total_degree_distribution": distribution(total_degrees),
        "max_degree": max(total_degrees.values()),
        "min_degree": min(total_degrees.values()),
        "avg_degree": sum(total_degrees.values()) / n_nodes,
        "nodes_with_highest_in_degree": [node for node, degree in in_degrees.items() if degree == max_in],
        "nodes_with_highest_out_degree": [node for node, degree in out_degrees.items() if degree == max_out]
    }


# Análisis de centralidad

def get_degree_centrality(G: nx.DiGraph):
    """Calcula las métricas de centralidad."""
    in_centrality = nx.in_degree_centrality(G)
    out_centrality = nx.out_degree_centrality(G)
    total_centrality = nx.degree_centrality(G)

    return {
        "in_degree_centrality": in_centrality,
        "out_degree_centrality": out_centrality,
        "total_degree_centrality": total_centrality,
        "ranked_resources": sorted(total_centrality.items(),
                                   key=lambda item: item[1],
                                   reverse=True)
    }


def get_betweenness_centrality(G: nx.DiGraph, top_fraction=0.10):
    """Identifica recursos que actuan como puente en la infraestructura."""
    centrality = nx.betweenness_centrality(G)
    ranked = sorted(centrality.items(), key=lambda item: item[1], reverse=True)

    mean = sum(centrality.values()) / len(centrality)
    # El 10 % superior de los nodos (mínimo 1), ignorando los de betweenness 0
    top_n = max(1, math.ceil(top_fraction * len(ranked)))

    return {
        "betweenness_centrality": centrality,
        "ranked_resources": ranked,
        "unusually_high_resources": [(node, score) for node, score in ranked[:top_n] if score > mean]
    }


def get_closeness_centrality(G: nx.DiGraph):
    """Analiza la proximidad de los recursos."""
    in_closeness = nx.closeness_centrality(G)
    out_closeness = nx.closeness_centrality(G.reverse(copy=False))

    return {
        "in_closeness_centrality": in_closeness,
        "out_closeness_centrality": out_closeness,
        "ranked_by_in_closeness": sorted(in_closeness.items(), key=lambda item: item[1], reverse=True),
        "ranked_by_out_closeness": sorted(out_closeness.items(), key=lambda item: item[1], reverse=True)
    }


def get_pagerank(G: nx.DiGraph, alpha=0.85):
    """Estima la importancia estructural de los recursos con PageRank."""
    scores = nx.pagerank(G, alpha=alpha)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    return {
        "pagerank": scores,
        "ranked_resources": ranked,
        "resources_with_incoming_links": [(node, scores[node]) for node in G if G.in_degree(node) > 0]
    }


# Análisis de dependencia

def get_interaction_metrics(G: nx.DiGraph):
    """Resume interacciones dirigidas."""
    in_degree = dict(G.in_degree())  # Interacciones recibidas
    out_degree = dict(G.out_degree())  # Interacciones iniciadas
    max_in = max(in_degree.values(), default=0)
    max_out = max(out_degree.values(), default=0)

    # Grupos donde cada recurso puede alcanzar a los demás siguiendo las aristas.
    # Indican ciclos de interacción, no necesariamente ciclos de dependencia.
    cyclic_groups = [
        list(component)
        for component in nx.strongly_connected_components(G)
        if len(component) > 1 or any(G.has_edge(node, node) for node in component)
    ]

    return {
        "most_interacted_resources": [(node, degree) for node, degree in in_degree.items() if 0 < max_in == degree],
        "resources_interacting_with_most_others": [(node, degree) for node, degree in out_degree.items() if
                                                   0 < max_out == degree],
        "without_incoming_interactions": [node for node, degree in in_degree.items() if degree == 0],
        "without_outgoing_interactions": [node for node, degree in out_degree.items() if degree == 0],
        "cyclic_interaction_groups": cyclic_groups
    }


def get_path_analysis(G: nx.DiGraph):
    """Analiza caminos dirigidos, alcanzabilidad y posibles recursos de conexión."""
    # Para cada origen, calcula las distancias mínimas a los demás nodos alcanzables.
    reachable_from = {node: 0 for node in G}
    reachable_to = {node: 0 for node in G}
    pair_count = 0
    distance_sum = 0
    min_distance = None
    max_distance = None

    for source, distances in nx.all_pairs_shortest_path_length(G):
        for target, distance in distances.items():
            if source == target:
                continue
            pair_count += 1
            distance_sum += distance
            min_distance = distance if min_distance is None else min(min_distance, distance)
            max_distance = distance if max_distance is None else max(max_distance, distance)
            reachable_from[source] += 1
            reachable_to[target] += 1

    top_n = 10
    most_reachable = sorted(reachable_to.items(), key=lambda item: item[1], reverse=True)[:top_n]
    reaches_most_nodes = sorted(reachable_from.items(), key=lambda item: item[1], reverse=True)[:top_n]

    # Una cadena máxima se calcula de forma eficiente si el grafo no tiene ciclos.
    is_dag = nx.is_directed_acyclic_graph(G)
    longest_chain = list(nx.dag_longest_path(G)) if is_dag else None

    # En el grafo no dirigido subyacente, estos nodos son puntos de articulación:
    # quitarlos aumenta el número de componentes conexos.
    connecting_resources = list(nx.articulation_points(G.to_undirected()))

    return {
        "reachable_ordered_pairs": pair_count,
        "shortest_path_lengths": {
            "min": min_distance,
            "max": max_distance,
            "avg": distance_sum / pair_count if pair_count else None,
        },
        "most_reachable": most_reachable,
        "reaches_most_nodes": reaches_most_nodes,
        "longest_dependency_chain": longest_chain,
        "chain_analysis_note": (
            "Cadena máxima calculada porque el grafo es un DAG."
            if is_dag
            else "No se calcula una cadena máxima: el grafo contiene ciclos."
        ),
        "connecting_resources": connecting_resources,
    }


# Relaciones entre servicios de AWS

def get_service_relationships(G: nx.DiGraph):
    """Analiza relaciones entre servicios de AWS."""
    relationship_counts = defaultdict(int)
    incoming = defaultdict(int)
    outgoing = defaultdict(int)

    for source, target in G.edges():
        source_service = G.nodes[source].get("service", "unknown")
        target_service = G.nodes[target].get("service", "unknown")

        relationship = (source_service, target_service)
        relationship_counts[relationship] += 1
        outgoing[source_service] += 1
        incoming[target_service] += 1

    matrix = defaultdict(lambda: defaultdict(int))
    for (source, target), count in relationship_counts.items():
        matrix[source][target] = count

    ranked_relationships = sorted(
        ({"source": source, "target": target, "count": count} for (source, target), count in
         relationship_counts.items()),
        key=lambda item: item["count"],
        reverse=True
    )

    structural_connectivity = {service: incoming[service] + outgoing[service] for service in
                               set(incoming) | set(outgoing)}
    most_connected_services = sorted(structural_connectivity.items(), key=lambda item: item[1], reverse=True)

    return {
        "relationship_matrix": {source: dict(targets) for source, targets in matrix.items()},
        "relationship_counts": {f"{source}->{target}": count for (source, target), count in relationship_counts.items()},
        "most_frequent_relationships": ranked_relationships,
        "incoming_relationships": dict(incoming),
        "outgoing_relationships": dict(outgoing),
        "structural_connectivity": dict(structural_connectivity),
        "most_connected_services": most_connected_services
    }


# Estructura de la arquitectura

def get_architecture_metrics(G: nx.DiGraph):
    """Analiza características estructurales de la infraestructura."""
    resources = get_resource_distribution(G)
    service_relationships = get_service_relationships(G)

    cross_region_interactions = []
    cross_az_interactions = []

    for source, target in G.edges():
        source_data = G.nodes[source]
        target_data = G.nodes[target]

        source_region = source_data.get("region")
        target_region = target_data.get("region")
        if (source_region and target_region
                and source_region != "unknown"
                and target_region != "unknown"
                and source_region != target_region):
            cross_region_interactions.append((source, target))

        source_azs = source_data.get("azs", ())
        target_azs = target_data.get("azs", ())

        source_azs = {az for az in source_azs if az and az != "unknown"}
        target_azs = {az for az in target_azs if az and az != "unknown"}
        if source_azs and target_azs and source_azs.isdisjoint(target_azs):
            cross_az_interactions.append((source, target))

    cross_service_interactions = [
        relationship
        for relationship in service_relationships["most_frequent_relationships"]
        if relationship["source"] != relationship["target"]
    ]

    return {
        "resources_by_region": resources["by_region"],
        "resources_by_availability_zone": resources["by_availability_zone"],
        "resources_without_relationships": list(nx.isolates(G)),
        "cross_region_interactions": cross_region_interactions,
        "cross_az_interactions": cross_az_interactions,
        "cross_service_interactions": cross_service_interactions,
    }


# Análisis completo

def analyze_graph(G: nx.DiGraph):
    if G.number_of_nodes() == 0:
        return {"summary": {"nodes": 0, "edges": 0}}

    return {
        "summary": get_graph_summary(G),
        "resources": get_resource_distribution(G),
        "connectivity": get_connectivity_metrics(G),
        "degree": get_degree_distribution(G),
        "degree_centrality": get_degree_centrality(G),
        "betweenness": get_betweenness_centrality(G),
        "closeness": get_closeness_centrality(G),
        "pagerank": get_pagerank(G),
        "interactions": get_interaction_metrics(G),
        "paths": get_path_analysis(G),
        "service_relationships": get_service_relationships(G),
        "architecture": get_architecture_metrics(G)
    }


if __name__ == '__main__':
    resources = load_resources("../../discovery_results.json")
    G = create_graph(resources)
    print(json.dumps(analyze_graph(G), indent=4, ensure_ascii=False))
