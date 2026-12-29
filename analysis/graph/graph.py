import networkx as nx
from analysis.graph.aws_colors import get_service_color
from discovery.diagram_builder.resource import load_resources
from pyvis.network import Network


def visualize_graph(G):
    net = Network(
        height="640px",
        width="100%",
        directed=True,
        notebook=False,
        cdn_resources="in_line"
    )

    # Importar nodos y atributos
    for node, data in G.nodes(data=True):
        service = data.get("service", "unknown")
        color = get_service_color(service)

        net.add_node(
            node,
            label=data.get("name", str(node)),
            title=f"""
                ID: {node}
                Service: {service}
                Type: {data.get('type')}
                Region: {data.get('region')}
            """,
            color={
                "background": color,
                "border": color,
                "highlight": {
                    "background": color,
                    "border": "#232F3E"
                },
                "hover": {
                    "background": color,
                    "border": "#232F3E"
                }
            }
        )

    # Importar relaciones
    for source, target, data in G.edges(data=True):
        net.add_edge(
            source,
            target,
            title=str(data)
        )

    return net.generate_html()


def create_graph(resources ):
    G = nx.DiGraph()
    for resource in resources:
        G.add_node(resource.id,
                   service=resource.service,
                   type=resource.type,
                   name=resource.name,
                   region=resource.region,
                   azs=resource.azs,
                   arn=resource.arn)
    for resource in resources:
        relations = resource.relations
        for relation in relations:
            G.add_edge(resource.id, relation.target_id, source=relation.source)

    return G


if __name__ == '__main__':
    resources = load_resources("../../discovery/discovery_results.json")
    G = create_graph(resources)
    html = visualize_graph(G)
    with open("graph.html", "w", encoding="utf-8") as f:
        f.write(html)

