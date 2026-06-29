from typing import Dict, List

import networkx as nx


class GraphService:
    def build_graph(self, files: List[Dict], analysis_results: List[Dict]) -> Dict:
        graph = nx.DiGraph()

        self._add_file_nodes(graph, files)
        self._add_symbol_nodes_and_edges(graph, analysis_results)
        self._add_import_edges(graph, analysis_results)
        self._add_call_edges(graph, analysis_results)

        return self._export_graph(graph)

    def _add_file_nodes(self, graph: nx.DiGraph, files: List[Dict]) -> None:
        for file_item in files:
            graph.add_node(
                file_item["relative_path"],
                id=file_item["relative_path"],
                label=file_item["relative_path"].split("/")[-1],
                type="file",
                language=file_item["language"],
                path=file_item["relative_path"],
            )

    def _add_symbol_nodes_and_edges(self, graph: nx.DiGraph, analysis_results: List[Dict]) -> None:
        for result in analysis_results:
            file_path = result["file"]
            for symbol in result["symbols"]:
                symbol_id = f'{file_path}::{symbol["qualified_name"]}'
                graph.add_node(
                    symbol_id,
                    id=symbol_id,
                    label=symbol["name"],
                    type=symbol["type"],
                    file=file_path,
                    start_line=symbol.get("start_line"),
                    end_line=symbol.get("end_line"),
                )
                graph.add_edge(file_path, symbol_id, type="contains", label="contains")

    def _add_import_edges(self, graph: nx.DiGraph, analysis_results: List[Dict]) -> None:
        file_paths = {result["file"] for result in analysis_results}

        for result in analysis_results:
            source_file = result["file"]
            for import_item in result["imports"]:
                module = import_item.get("module") or import_item.get("name")
                if not module:
                    continue

                possible_target = self._resolve_import_to_file(module, file_paths)
                if possible_target:
                    graph.add_edge(
                        source_file,
                        possible_target,
                        type="imports",
                        label="imports",
                        line=import_item.get("line"),
                        module=module,
                    )
                else:
                    external_node_id = f"external::{module}"
                    graph.add_node(
                        external_node_id,
                        id=external_node_id,
                        label=module,
                        type="external_module",
                        module=module,
                    )
                    graph.add_edge(
                        source_file,
                        external_node_id,
                        type="external_import",
                        label="external import",
                        line=import_item.get("line"),
                        module=module,
                    )

    def _add_call_edges(self, graph: nx.DiGraph, analysis_results: List[Dict]) -> None:
        symbol_name_to_ids = {}
        for result in analysis_results:
            file_path = result["file"]
            for symbol in result["symbols"]:
                symbol_id = f'{file_path}::{symbol["qualified_name"]}'
                symbol_name_to_ids.setdefault(symbol["name"], []).append(symbol_id)

        for result in analysis_results:
            file_path = result["file"]
            for call in result["calls"]:
                call_name = call.get("call_name")
                if not call_name:
                    continue

                simple_call_name = call_name.split(".")[-1]
                target_ids = symbol_name_to_ids.get(simple_call_name, [])
                if not target_ids:
                    continue

                caller_scope = call.get("caller_scope")
                caller_id = f"{file_path}::{caller_scope}" if caller_scope else None
                source_id = caller_id if caller_id and graph.has_node(caller_id) else file_path

                for target_id in target_ids:
                    if source_id == target_id:
                        continue
                    graph.add_edge(
                        source_id,
                        target_id,
                        type="calls",
                        label="calls",
                        line=call.get("line"),
                        call_name=call_name,
                    )

    def _resolve_import_to_file(self, module: str, file_paths: set[str]) -> str | None:
        normalized = module.replace(".", "/").strip("/")
        normalized = normalized.removeprefix("./").removeprefix("../")

        candidates = [
            f"{normalized}.py", f"{normalized}.js", f"{normalized}.ts",
            f"{normalized}.jsx", f"{normalized}.tsx", f"{normalized}.cs",
            f"{normalized}.java", f"{normalized}/index.js", f"{normalized}/index.ts",
            f"{normalized}/__init__.py",
        ]

        for candidate in candidates:
            if candidate in file_paths:
                return candidate

        for file_path in file_paths:
            if any(file_path.endswith(f"/{candidate}") for candidate in candidates):
                return file_path
        return None

    def _export_graph(self, graph: nx.DiGraph) -> Dict:
        nodes = []
        edges = []

        for node_id, attributes in graph.nodes(data=True):
            node_data = dict(attributes)
            node_data["id"] = node_id
            nodes.append(node_data)

        for source, target, attributes in graph.edges(data=True):
            edge_data = dict(attributes)
            edge_data["from"] = source
            edge_data["to"] = target
            edges.append(edge_data)

        nodes.sort(key=lambda item: item["id"])
        edges.sort(key=lambda item: (item["from"], item["to"], item.get("type", "")))

        return {
            "nodes": nodes,
            "edges": edges,
            "summary": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
            },
        }
