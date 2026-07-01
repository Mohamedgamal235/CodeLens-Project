from pathlib import Path
from typing import Dict, List, Any, Tuple
import math

import networkx as nx
import plotly.graph_objects as go


NODE_COLORS = {
    "project": "#8B5CF6",
    "module": "#06B6D4",
    "file": "#22C55E",
    "class": "#F59E0B",
    "interface": "#F59E0B",
    "record": "#F59E0B",
    "enum": "#F59E0B",
    "function": "#EF4444",
    "method": "#EF4444",
    "import": "#94A3B8",
}


def _node_id(kind: str, value: str) -> str:
    return f"{kind}:{value}"


def _short_label(value: str, max_len: int = 35) -> str:
    if len(value) <= max_len:
        return value
    return "..." + value[-max_len:]


def _module_from_path(path: str) -> str:
    parts = Path(path).parts
    if len(parts) > 1:
        return parts[0]
    return "root"


def build_project_graph(
    project_name: str,
    files: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    max_files: int = 220,
    max_symbols: int = 350,
    max_imports: int = 220,
) -> nx.DiGraph:
    graph = nx.DiGraph()

    project_id = _node_id("project", project_name)
    graph.add_node(
        project_id,
        label=project_name,
        kind="project",
        title=f"Project: {project_name}",
    )

    readable_files = [file for file in files if file.get("is_text")]
    readable_files = sorted(readable_files, key=lambda item: item.get("line_count", 0), reverse=True)[:max_files]
    file_paths = {file["path"] for file in readable_files}

    modules = sorted({_module_from_path(file["path"]) for file in readable_files})
    for module in modules:
        module_id = _node_id("module", module)
        graph.add_node(
            module_id,
            label=module,
            kind="module",
            title=f"Module/folder: {module}",
        )
        graph.add_edge(project_id, module_id, relation="contains")

    for file in readable_files:
        path = file["path"]
        file_id = _node_id("file", path)
        module_id = _node_id("module", _module_from_path(path))
        label = Path(path).name

        graph.add_node(
            file_id,
            label=label,
            kind="file",
            title=(
                f"File: {path}<br>"
                f"Language: {file.get('language', 'Unknown')}<br>"
                f"Lines: {file.get('line_count', 0)}"
            ),
        )
        graph.add_edge(module_id, file_id, relation="contains")

    symbols = analysis.get("symbols", [])[:max_symbols]
    for symbol in symbols:
        file_path = symbol.get("file", "")
        if file_path not in file_paths:
            continue

        symbol_key = f"{file_path}:{symbol.get('name', '')}:{symbol.get('line', 0)}"
        symbol_id = _node_id(symbol.get("type", "symbol"), symbol_key)
        file_id = _node_id("file", file_path)

        graph.add_node(
            symbol_id,
            label=symbol.get("name", "symbol"),
            kind=symbol.get("type", "symbol"),
            title=(
                f"{symbol.get('type', 'symbol')}: {symbol.get('name', '')}<br>"
                f"File: {file_path}<br>"
                f"Line: {symbol.get('line', 0)}"
            ),
        )
        graph.add_edge(file_id, symbol_id, relation="contains")

    imports = analysis.get("imports", [])[:max_imports]
    for imp in imports:
        file_path = imp.get("file", "")
        module = imp.get("module", "")
        if file_path not in file_paths or not module:
            continue

        file_id = _node_id("file", file_path)
        import_id = _node_id("import", module)

        if not graph.has_node(import_id):
            graph.add_node(
                import_id,
                label=_short_label(module, 28),
                kind="import",
                title=f"Import/dependency: {module}",
            )

        graph.add_edge(file_id, import_id, relation="imports")

    return graph


def graph_stats(graph: nx.DiGraph) -> Dict[str, Any]:
    kinds: Dict[str, int] = {}
    relations: Dict[str, int] = {}

    for _, data in graph.nodes(data=True):
        kind = data.get("kind", "unknown")
        kinds[kind] = kinds.get(kind, 0) + 1

    for _, _, data in graph.edges(data=True):
        relation = data.get("relation", "related")
        relations[relation] = relations.get(relation, 0) + 1

    return {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "kinds": kinds,
        "relations": relations,
    }


def create_plotly_graph(graph: nx.DiGraph, max_nodes: int = 450) -> go.Figure:
    if graph.number_of_nodes() == 0:
        return go.Figure()

    if graph.number_of_nodes() > max_nodes:
        nodes = list(graph.nodes())[:max_nodes]
        graph = graph.subgraph(nodes).copy()

    try:
        pos = nx.spring_layout(graph, k=0.55, iterations=80, seed=42)
    except Exception:
        pos = nx.circular_layout(graph)

    edge_x = []
    edge_y = []
    edge_text = []

    for source, target, data in graph.edges(data=True):
        x0, y0 = pos[source]
        x1, y1 = pos[target]
        edge_x.extend([x0, x1, None])
        edge_y.extend([y0, y1, None])
        edge_text.append(data.get("relation", "related"))

    edge_trace = go.Scatter(
        x=edge_x,
        y=edge_y,
        line=dict(width=0.7, color="#475569"),
        hoverinfo="none",
        mode="lines",
    )

    node_x = []
    node_y = []
    node_text = []
    node_labels = []
    node_colors = []
    node_sizes = []

    degree_map = dict(graph.degree())
    max_degree = max(degree_map.values()) if degree_map else 1

    for node, data in graph.nodes(data=True):
        x, y = pos[node]
        kind = data.get("kind", "file")
        degree = degree_map.get(node, 1)
        size = 12 + 18 * math.sqrt(degree / max(max_degree, 1))

        node_x.append(x)
        node_y.append(y)
        node_labels.append(_short_label(str(data.get("label", node)), 18))
        node_text.append(data.get("title", str(node)))
        node_colors.append(NODE_COLORS.get(kind, "#CBD5E1"))
        node_sizes.append(size)

    node_trace = go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=node_labels,
        textposition="top center",
        hovertext=node_text,
        hoverinfo="text",
        marker=dict(
            color=node_colors,
            size=node_sizes,
            line=dict(width=1, color="#0F172A"),
        ),
        textfont=dict(size=10, color="#E5E7EB"),
    )

    figure = go.Figure(data=[edge_trace, node_trace])
    figure.update_layout(
        showlegend=False,
        hovermode="closest",
        margin=dict(b=10, l=10, r=10, t=10),
        height=680,
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
    )

    return figure
