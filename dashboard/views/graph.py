import json
import sys
from pathlib import Path
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.data_source import select_data_source
from analysis.graph.failure_graph import az_failure, build_failure_graph, create_graph, simulate, visualize_failure
from analysis.graph.graph import visualize_graph
from analysis.graph.graph_analysis import (get_architecture_metrics, get_betweenness_centrality, get_closeness_centrality,
                                           get_degree_centrality, get_interaction_metrics, get_pagerank, get_path_analysis,
                                           get_resource_distribution)
from discovery.diagram_builder.resource import parse_resources


st.title("Análisis estructural")


def _load_inspection(content: bytes) -> dict:
    """{resource_id: details} de los recursos inspeccionados."""
    data = json.loads(content)
    return {r["resource_id"]: r["details"] for r in data.get("resources", []) if r.get("details")}


@st.cache_resource(max_entries=8)
def build_graphs(discovery_content: bytes, inspection_content: bytes):
    G = create_graph(parse_resources(json.loads(discovery_content)))
    return G, build_failure_graph(G, _load_inspection(inspection_content))


@st.cache_data(max_entries=8)
def run_structural(discovery_content: bytes, inspection_content: bytes) -> dict:
    """Métricas estructurales de graph_analysis.py sobre el grafo de fallos."""
    _, F = build_graphs(discovery_content, inspection_content)
    in_degree = get_degree_centrality(F)["in_degree_centrality"]
    results = {
        "betweenness": get_betweenness_centrality(F),
        "pagerank": get_pagerank(F),
        "in_degree": sorted(in_degree.items(), key=lambda item: item[1], reverse=True),
        "closeness": get_closeness_centrality(F),
        "interactions": get_interaction_metrics(F),
        "paths": get_path_analysis(F),
        "architecture": get_architecture_metrics(F),
    }
    # Ida y vuelta por JSON (como en graph.py): tuplas -> listas, claves -> str
    return json.loads(json.dumps(results, default=str, ensure_ascii=False))


@st.cache_data(max_entries=8)
def load_full_graph_html(discovery_content: bytes, inspection_content: bytes) -> str:
    G, _ = build_graphs(discovery_content, inspection_content)
    return visualize_graph(G)


def _azs(azs) -> str:
    return ", ".join(azs) or "—"


def _table(pairs, labels, n=10, column="valor"):
    return pd.DataFrame([(labels.get(k, k), v) for k, v in pairs[:n]], columns=["recurso", column])


def show_simulation(F, labels):
    mode = st.radio("Escenario", ["Recursos concretos", "Caída de una AZ"], horizontal=True)
    if mode == "Recursos concretos":
        failed = set(st.multiselect("Recursos que fallan", sorted(F.nodes, key=labels.get),
                                    format_func=labels.get))
    else:
        azs = sorted({a for _, d in F.nodes(data=True) for a in d["azs"]})
        az = st.selectbox("AZ que cae", azs) if azs else None
        failed = az_failure(F, az) if az else set()
        if az and not failed:
            st.info("Ningún recurso vive únicamente en esa AZ.")
        st.caption("Caen directamente los recursos que viven solo en esa AZ; los multi-AZ "
                   "sobreviven y se evalúa si su redundancia aguanta.")

    affected = simulate(F, failed)

    total = F.number_of_nodes()
    a, b, c = st.columns(3)
    a.metric("Fallo directo", len(failed))
    b.metric("Afectados", len(affected))
    c.metric("% del sistema", f"{100 * (len(failed) + len(affected)) / total:.1f}%")

    st.iframe(visualize_failure(F, failed, affected), height=740)
    st.caption("Nodo negro: fallo directo | Nodo rojo: afectado | Arista verde: grupo redundante")

    if affected:
        st.dataframe(pd.DataFrame([
            {"recurso": labels[x], "tipo": f"{F.nodes[x].get('service')}/{F.nodes[x].get('type')}",
             "AZs": _azs(F.nodes[x]["azs"])}
            for x in sorted(affected, key=labels.get)
        ]), hide_index=True)
    elif failed:
        st.info("Ningún otro recurso se ve afectado: la redundancia absorbe el fallo.")


def show_centrality(struct, labels):
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Intermediación (betweenness)")
        st.dataframe(_table(struct["betweenness"]["ranked_resources"], labels), hide_index=True)
        st.subheader("Grado de entrada")
        st.dataframe(_table(struct["in_degree"], labels), hide_index=True)
    with col2:
        st.subheader("PageRank")
        st.dataframe(_table(struct["pagerank"]["ranked_resources"], labels), hide_index=True)
        st.subheader("Cercanía de entrada (closeness)")
        st.dataframe(_table(struct["closeness"]["ranked_by_in_closeness"], labels), hide_index=True)


def show_paths(struct, labels, F):
    p, i, arch = struct["paths"], struct["interactions"], struct["architecture"]

    st.subheader("Dependientes transitivos")
    st.dataframe(_table(p["most_reachable"], labels, column="dependientes transitivos"), hide_index=True)
    st.caption("Recursos de los que dependen, directa o indirectamente, más recursos: impacto potencial sin "
               "tener en cuenta la redundancia.")

    st.subheader("Puntos de articulación")
    points = p["connecting_resources"]
    if points:
        st.dataframe(pd.DataFrame([
            {"recurso": labels.get(x, x), "tipo": f"{F.nodes[x].get('service')}/{F.nodes[x].get('type')}"}
            for x in points
        ]), hide_index=True)
    else:
        st.info("Ninguno.")
    st.caption("Recursos cuya eliminación desconecta el grafo.")

    st.subheader("Ciclos de dependencia")
    cycles = i["cyclic_interaction_groups"]
    if cycles:
        st.dataframe(pd.DataFrame([
            {"recursos": len(g), "grupo": ", ".join(labels.get(x, x) for x in g)} for g in cycles
        ]), hide_index=True)
    else:
        st.info("No hay ciclos: el grafo de dependencias es un DAG.")

    st.subheader("Cadena de dependencia más larga")
    st.caption(p["chain_analysis_note"])
    if p["longest_dependency_chain"]:
        chain = p["longest_dependency_chain"]
        st.write(" ⟶ ".join(labels.get(x, x) for x in chain))
        st.caption(f"{len(chain)} recursos. Cada flecha significa «depende de».")
    else:
        st.caption("Las dependencias inferidas (SG) suelen causar los ciclos que impiden calcularla.")

    cross = arch["cross_az_interactions"]
    st.subheader(f"Dependencias entre AZs ({len(cross)})")
    if cross:
        st.dataframe(pd.DataFrame([
            {"origen": labels.get(s, s), "AZ origen": _azs(F.nodes[s]["azs"]),
             "destino": labels.get(t, t), "AZ destino": _azs(F.nodes[t]["azs"])}
            for s, t in cross
        ]), hide_index=True)
    st.caption("Dependencias entre recursos sin ninguna AZ en común: si cae la AZ del destino, el origen pierde "
               "una dependencia aunque viva en otra.")


def show_full_graph(G, html):
    st.iframe(html, height=640)
    st.caption("Grafo de descubrimiento completo: incluye VPC, subredes y security groups.")

    dist = get_resource_distribution(G)
    for title, key in [("Por servicio", "by_service"), ("Por tipo", "by_type"),
                       ("Por región", "by_region"), ("Por zona de disponibilidad", "by_availability_zone")]:
        st.subheader(title)
        if dist[key]:
            st.bar_chart(
                pd.DataFrame({"recurso": [str(k) for k in dist[key]], "n": list(dist[key].values())}),
                x="recurso", y="n", sort="-n", horizontal=True,
            )
        else:
            st.caption("Sin datos.")


# ----------------------- Entrada -----------------------

_, results = select_data_source("graph")
if results is None:
    st.info("No se han encontrado los ficheros de descubrimiento o inspección.")
    st.stop()

try:
    discovery_content = results.inventory.read_bytes()
    inspection_content = results.inspection.read_bytes()
    G, F = build_graphs(discovery_content, inspection_content)
except FileNotFoundError:
    st.write("No se han encontrado los ficheros de descubrimiento o inspección.")
    st.stop()

if F.number_of_nodes() == 0:
    st.info("El grafo de fallos está vacío: no hay nada que analizar.")
    st.stop()

# Etiqueta legible; añade el id solo si el nombre se repite
_by_name = {}
for n, d in F.nodes(data=True):
    _by_name.setdefault(d.get("name") or n, []).append(n)
labels = {n: name if len(ids) == 1 else f"{name} ({n})" for name, ids in _by_name.items() for n in ids}

struct = run_structural(discovery_content, inspection_content)

c1, c2, c3 = st.columns(3)
c1.metric("Nodos (grafo completo)", G.number_of_nodes())
c2.metric("Nodos (grafo de fallos)", F.number_of_nodes())
c3.metric("Dependencias", F.number_of_edges())

tabs = st.tabs(["Grafo completo", "Simulación", "Centralidad", "Caminos y ciclos"])
with tabs[0]:
    show_full_graph(G, load_full_graph_html(discovery_content, inspection_content))
with tabs[1]:
    show_simulation(F, labels)
with tabs[2]:
    show_centrality(struct, labels)
with tabs[3]:
    show_paths(struct, labels, F)
