from pathlib import Path
from typing import Dict, List, Any, Tuple

import networkx as nx
import plotly.graph_objects as go


NODE_COLORS = {
    "project": "#A78BFA",
    "module": "#22D3EE",
    "file": "#34D399",
    "class": "#FBBF24",
    "interface": "#FBBF24",
    "record": "#FBBF24",
    "enum": "#FBBF24",
    "function": "#FB7185",
    "method": "#FB7185",
    "import": "#94A3B8",
}

NODE_SYMBOLS = {
    "project": "star",
    "module": "diamond",
    "file": "square",
    "class": "circle",
    "interface": "circle",
    "record": "circle",
    "enum": "circle",
    "function": "circle",
    "method": "circle",
    "import": "triangle-up",
}

# Every node kind is bucketed into one of five architectural "layers" so the
# resulting figure reads like a layered class/architecture diagram: Project
# at the top, fanning down into Modules, Files, Classes & Functions, and
# finally external Dependencies.
KIND_TO_LAYER = {
    "project": 0,
    "module": 1,
    "file": 2,
    "class": 3,
    "interface": 3,
    "record": 3,
    "enum": 3,
    "function": 3,
    "method": 3,
    "import": 4,
}

LAYER_TITLES = {
    0: "Project",
    1: "Modules",
    2: "Files",
    3: "Classes & Functions",
    4: "Dependencies",
}

LAYER_BAND_COLORS = {
    0: "rgba(167,139,250,0.08)",
    1: "rgba(34,211,238,0.07)",
    2: "rgba(52,211,153,0.06)",
    3: "rgba(251,191,36,0.06)",
    4: "rgba(148,163,184,0.06)",
}

RELATION_STYLE = {
    "contains": {"color": "#94A3B8", "dash": "solid"},
    "imports": {"color": "#F59E0B", "dash": "dot"},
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


def build_interactive_graph_data(
    project_name: str,
    files: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    max_files: int = 300,
) -> Dict[str, Any]:
    """Build a plain-JSON, click-to-expand graph description for the frontend widget.

    Structure (all client-side, no server round-trips needed to expand/collapse):
      - project: the single root node.
      - files: one box per file (id, label, path, module, language, lines, symbol_count).
      - fileRelations: aggregated edges *between files* (import / calls / extends),
        shown immediately so the collapsed view already conveys how files relate.
      - symbols: per-file list of functions/classes/methods (only sent once; the
        widget shows them when a file box is clicked).
      - symbolRelations: "extends" and "calls" edges between individual symbols,
        which may cross file boundaries — the widget draws these once both
        endpoints' files are expanded.
    """

    readable_files = [f for f in files if f.get("is_text")]
    readable_files = sorted(readable_files, key=lambda f: f.get("line_count", 0), reverse=True)[:max_files]
    file_paths = {f["path"] for f in readable_files}

    def file_id(path: str) -> str:
        return f"file::{path}"

    file_nodes = []
    for f in readable_files:
        path = f["path"]
        file_nodes.append({
            "id": file_id(path),
            "label": Path(path).name,
            "path": path,
            "module": _module_from_path(path),
            "language": f.get("language", "Unknown"),
            "lines": f.get("line_count", 0),
        })

    symbols = [s for s in analysis.get("symbols", []) if s.get("file") in file_paths]

    def symbol_id(symbol: Dict[str, Any]) -> str:
        return f"sym::{symbol['file']}::{symbol.get('name','')}::{symbol.get('line',0)}"

    symbols_by_file: Dict[str, List[Dict[str, Any]]] = {}
    id_by_key: Dict[str, str] = {}
    for s in symbols:
        sid = symbol_id(s)
        id_by_key[f"{s['file']}:{s.get('name','')}:{s.get('line',0)}"] = sid
        symbols_by_file.setdefault(s["file"], []).append({
            "id": sid,
            "label": s.get("name", "symbol"),
            "kind": s.get("type", "symbol"),
            "line": s.get("line", 0),
        })

    # Symbol-level relations (extends / calls), remapped to widget ids.
    symbol_relations = []
    for rel in analysis.get("relations", []):
        src = id_by_key.get(rel.get("source"))
        tgt = id_by_key.get(rel.get("target"))
        if src and tgt and src != tgt:
            symbol_relations.append({"source": src, "target": tgt, "type": rel.get("type", "calls")})

    # File-level aggregation: imports (file -> external dependency, shown as a
    # small pill under the file box) and file-to-file edges derived from
    # symbol relations that cross files, plus import-based file-to-file links
    # when the imported module name matches another file in the project.
    imports_by_file: Dict[str, List[str]] = {}
    for imp in analysis.get("imports", []):
        path = imp.get("file")
        module = imp.get("module")
        if path in file_paths and module:
            imports_by_file.setdefault(path, []).append(module)

    file_pair_relations: Dict[Tuple[str, str], Dict[str, int]] = {}

    def bump(a: str, b: str, kind: str):
        if a == b:
            return
        key = (a, b)
        bucket = file_pair_relations.setdefault(key, {})
        bucket[kind] = bucket.get(kind, 0) + 1

    symbol_owner_file: Dict[str, str] = {}
    for path, syms in symbols_by_file.items():
        for s in syms:
            symbol_owner_file[s["id"]] = path

    for rel in symbol_relations:
        src_file = symbol_owner_file.get(rel["source"])
        tgt_file = symbol_owner_file.get(rel["target"])
        if src_file and tgt_file and src_file != tgt_file:
            bump(file_id(src_file), file_id(tgt_file), rel["type"])

    # best-effort import -> file match (module name matches another file's stem)
    stem_to_file = {Path(f["path"]).stem: f["path"] for f in readable_files}
    for path, modules in imports_by_file.items():
        for module in modules:
            candidate = stem_to_file.get(module.split(".")[-1])
            if candidate and candidate != path:
                bump(file_id(path), file_id(candidate), "imports")

    file_relations = [
        {"source": a, "target": b, "kinds": kinds}
        for (a, b), kinds in file_pair_relations.items()
    ]

    return {
        "project": {"id": "project::root", "label": project_name},
        "files": file_nodes,
        "fileRelations": file_relations,
        "symbols": symbols_by_file,
        "symbolRelations": symbol_relations,
        "importsByFile": imports_by_file,
    }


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


def _simplify_for_clarity(
    graph: nx.DiGraph,
    max_files: int = 16,
    max_symbols_per_file: int = 3,
    max_imports: int = 14,
) -> Tuple[nx.DiGraph, bool]:
    """Build a small, readable subgraph for the diagram itself.

    The full analysis graph can have hundreds of nodes, which turns into an
    unreadable hairball once rendered. Instead we pick a representative
    top-down slice: the most substantial files first, then only the
    modules/symbols/imports connected to those files, so every node shown
    still connects cleanly through the layers (Project -> Modules -> Files
    -> Classes & Functions -> Dependencies) with no dangling orphans.
    """

    if graph.number_of_nodes() == 0:
        return graph, False

    project_nodes = [n for n, d in graph.nodes(data=True) if d.get("kind") == "project"]
    file_nodes = [n for n, d in graph.nodes(data=True) if d.get("kind") == "file"]

    was_simplified = len(file_nodes) > max_files

    ranked_files = sorted(
        file_nodes,
        key=lambda n: graph.degree(n),
        reverse=True,
    )[:max_files]
    ranked_files_set = set(ranked_files)

    keep_nodes = set(project_nodes) | ranked_files_set

    # Modules that contain a kept file.
    for module_node in [n for n, d in graph.nodes(data=True) if d.get("kind") == "module"]:
        if any(graph.has_edge(module_node, f) for f in ranked_files_set):
            keep_nodes.add(module_node)

    # Symbols owned by a kept file, capped per file.
    for file_node in ranked_files_set:
        symbol_children = [
            n for n in graph.successors(file_node)
            if graph.nodes[n].get("kind") not in {"import"}
        ]
        for child in symbol_children[:max_symbols_per_file]:
            keep_nodes.add(child)

    # Imports used by kept files, capped globally, most-referenced first.
    import_usage: Dict[str, int] = {}
    for file_node in ranked_files_set:
        for succ in graph.successors(file_node):
            if graph.nodes[succ].get("kind") == "import":
                import_usage[succ] = import_usage.get(succ, 0) + graph.in_degree(succ)

    top_imports = sorted(import_usage.items(), key=lambda item: item[1], reverse=True)[:max_imports]
    keep_nodes.update(node for node, _ in top_imports)

    was_simplified = was_simplified or (graph.number_of_nodes() > len(keep_nodes))

    subgraph = graph.subgraph(keep_nodes).copy()
    return subgraph, was_simplified


def create_plotly_graph(graph: nx.DiGraph, max_nodes: int = 60) -> go.Figure:
    if graph.number_of_nodes() == 0:
        return go.Figure()

    display_graph, was_simplified = _simplify_for_clarity(graph)

    # Layout: assign each node to a horizontal layer band, then spread
    # nodes within a layer vertically so the whole figure reads left-to-right
    # like a layered architecture / class diagram.
    layers: Dict[int, List[str]] = {0: [], 1: [], 2: [], 3: [], 4: []}
    for node, data in display_graph.nodes(data=True):
        layer = KIND_TO_LAYER.get(data.get("kind"), 3)
        layers[layer].append(node)

    for layer_nodes in layers.values():
        layer_nodes.sort(key=lambda n: display_graph.degree(n), reverse=True)

    max_layer_count = max((len(nodes) for nodes in layers.values() if nodes), default=1)
    layer_gap_x = 4.0
    node_gap_y = 1.15
    band_height = max(max_layer_count * node_gap_y, node_gap_y) + 1.4

    pos: Dict[str, Tuple[float, float]] = {}
    for layer_index, nodes in layers.items():
        count = len(nodes)
        if count == 0:
            continue
        total_height = (count - 1) * node_gap_y
        start_y = total_height / 2
        for i, node in enumerate(nodes):
            x = layer_index * layer_gap_x
            y = start_y - i * node_gap_y
            pos[node] = (x, y)

    # --- Layer background bands + titles -------------------------------------------------
    shapes = []
    band_annotations = []
    for layer_index in sorted(layers.keys()):
        if not layers[layer_index]:
            continue
        x = layer_index * layer_gap_x
        shapes.append(
            dict(
                type="rect",
                xref="x",
                yref="paper",
                x0=x - layer_gap_x / 2 + 0.15,
                x1=x + layer_gap_x / 2 - 0.15,
                y0=0,
                y1=1,
                fillcolor=LAYER_BAND_COLORS.get(layer_index, "rgba(148,163,184,0.05)"),
                line=dict(width=0),
                layer="below",
            )
        )
        band_annotations.append(
            dict(
                x=x,
                y=1.045,
                xref="x",
                yref="paper",
                text=f"<b>{LAYER_TITLES.get(layer_index, '')}</b>",
                showarrow=False,
                font=dict(size=13, color="#E2E8F0"),
                align="center",
            )
        )

    # --- Directed edges as arrow annotations ----------------------------------------------
    edge_annotations = []
    for source, target, data in display_graph.edges(data=True):
        if source not in pos or target not in pos:
            continue
        x0, y0 = pos[source]
        x1, y1 = pos[target]
        relation = data.get("relation", "contains")
        style = RELATION_STYLE.get(relation, RELATION_STYLE["contains"])

        edge_annotations.append(
            dict(
                x=x1,
                y=y1,
                ax=x0,
                ay=y0,
                xref="x",
                yref="y",
                axref="x",
                ayref="y",
                showarrow=True,
                arrowhead=2,
                arrowsize=1,
                arrowwidth=1.3,
                arrowcolor=style["color"],
                opacity=0.55,
                standoff=10,
                startstandoff=10,
            )
        )

    # --- Node traces (one trace per kind so a legend is generated for free) --------------
    node_traces = []
    seen_kinds = []
    for node, data in display_graph.nodes(data=True):
        kind = data.get("kind", "file")
        if kind not in seen_kinds:
            seen_kinds.append(kind)

    for kind in seen_kinds:
        kind_nodes = [n for n, d in display_graph.nodes(data=True) if d.get("kind") == kind]
        xs, ys, labels, hover = [], [], [], []

        for node in kind_nodes:
            if node not in pos:
                continue
            x, y = pos[node]
            data = display_graph.nodes[node]
            xs.append(x)
            ys.append(y)
            labels.append(_short_label(str(data.get("label", node)), 20))
            hover.append(data.get("title", str(node)))

        node_traces.append(
            go.Scatter(
                x=xs,
                y=ys,
                mode="markers+text",
                text=labels,
                textposition="middle right",
                textfont=dict(size=10, color="#E5E7EB"),
                hovertext=hover,
                hoverinfo="text",
                name=kind.capitalize(),
                marker=dict(
                    color=NODE_COLORS.get(kind, "#CBD5E1"),
                    size=22 if kind == "project" else 16,
                    symbol=NODE_SYMBOLS.get(kind, "circle"),
                    line=dict(width=1.4, color="#0F172A"),
                ),
            )
        )

    figure = go.Figure(data=node_traces)

    figure.update_layout(
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.12,
            xanchor="center",
            x=0.5,
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=11, color="#CBD5E1"),
        ),
        hovermode="closest",
        margin=dict(b=40, l=20, r=20, t=45),
        height=680,
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        shapes=shapes,
        annotations=band_annotations + edge_annotations,
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-1.2, 4 * layer_gap_x + 1.2]),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-band_height / 2 - 0.6, band_height / 2 + 0.6]),
    )

    if was_simplified:
        figure.add_annotation(
            x=0.5,
            y=-0.19,
            xref="paper",
            yref="paper",
            text="Showing the most representative nodes for clarity — see stats below for full counts.",
            showarrow=False,
            font=dict(size=10, color="#64748B"),
        )

    return figure
