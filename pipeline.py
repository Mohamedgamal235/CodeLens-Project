from pathlib import Path
from typing import Dict, Any, Optional

from   scanner import scan_project
from   analyzer import analyze_files
from   chunker import build_chunks
from   retriever import CodeRetriever
from   graph_builder import build_project_graph, graph_stats
from   config import get_settings


def build_summary_text(project_name: str, analysis: Dict[str, Any], chunks_count: int, graph_info: Optional[Dict[str, Any]] = None) -> str:
    languages = analysis.get("languages", {})
    main_modules = analysis.get("main_modules", [])
    entry_points = analysis.get("entry_points", [])
    dependency_files = analysis.get("dependency_files", [])
    symbols_by_type = analysis.get("symbols_by_type", {})
    dependencies = analysis.get("dependencies", [])
    hardware_requirements = analysis.get("hardware_requirements", {})
    complexity = analysis.get("complexity", {})
    relation_issues = analysis.get("relation_issues", {})

    lines = [
        f"Project Name: {project_name}",
        f"Total Files: {analysis.get('total_files', 0)}",
        f"Readable Files: {analysis.get('readable_files', 0)}",
        f"Total Lines: {analysis.get('total_lines', 0)}",
        f"RAG Chunks: {chunks_count}",
    ]

    if graph_info:
        lines.append(f"Graph Nodes: {graph_info.get('nodes', 0)}")
        lines.append(f"Graph Edges: {graph_info.get('edges', 0)}")

    lines.extend(["", "Languages:"])

    for lang, count in languages.items():
        lines.append(f"- {lang}: {count} files")

    lines.append("")
    lines.append("Symbols:")
    if symbols_by_type:
        for symbol_type, count in symbols_by_type.items():
            lines.append(f"- {symbol_type}: {count}")
    else:
        lines.append("- No symbols detected")

    lines.append("")
    lines.append("Main Modules:")
    if main_modules:
        for module in main_modules:
            lines.append(f"- {module['module']}: {module['files']} files")
    else:
        lines.append("- No modules detected")

    lines.append("")
    lines.append("Entry Point Candidates:")
    if entry_points:
        for path in entry_points:
            lines.append(f"- {path}")
    else:
        lines.append("- No clear entry point detected")

    lines.append("")
    lines.append("Dependency Files:")
    if dependency_files:
        for path in dependency_files:
            lines.append(f"- {path}")
    else:
        lines.append("- No dependency files detected")

    lines.append("")
    lines.append("Dependencies (parsed from manifest files):")
    if dependencies:
        for dep in dependencies[:40]:
            version = f" {dep['version']}".rstrip() if dep.get("version") else ""
            lines.append(f"- {dep['name']}{version} (from {dep['source']})")
        if len(dependencies) > 40:
            lines.append(f"- ...and {len(dependencies) - 40} more")
    else:
        lines.append("- No dependencies could be parsed from manifest files")

    lines.append("")
    lines.append("Estimated Hardware Requirements (heuristic, not a guarantee):")
    if hardware_requirements:
        lines.append(f"- Estimated minimum RAM: {hardware_requirements.get('estimated_min_ram_gb', '?')} GB")
        lines.append(f"- GPU recommended: {'Yes' if hardware_requirements.get('gpu_recommended') else 'No'}")
        for note in hardware_requirements.get("notes", []):
            lines.append(f"- {note}")
    else:
        lines.append("- Not estimated")

    lines.append("")
    lines.append("Estimated Complexity (heuristic, based on static counts):")
    if complexity:
        lines.append(f"- Overall complexity: {complexity.get('level', '?')}")
        lines.append(f"- Files: {complexity.get('total_files', 0)}, Lines: {complexity.get('total_lines', 0)}")
        lines.append(f"- Symbols: {complexity.get('symbol_count', 0)}, Modules: {complexity.get('module_count', 0)}")
        lines.append(f"- Import edges: {complexity.get('import_edge_count', 0)}, Dependencies: {complexity.get('dependency_count', 0)}")
    else:
        lines.append("- Not estimated")

    lines.append("")
    lines.append("Detected Relation/Association Issues (heuristic, static analysis only):")
    if relation_issues:
        circular = relation_issues.get("circular_import_chains", [])
        unresolved = relation_issues.get("unresolved_internal_imports", [])
        orphaned = relation_issues.get("orphaned_files", [])

        if circular:
            lines.append(f"- Circular imports detected ({len(circular)}):")
            for chain in circular[:10]:
                lines.append(f"  - {chain}")
        else:
            lines.append("- No circular imports detected")

        if unresolved:
            lines.append(f"- Possibly unresolved internal imports ({len(unresolved)}):")
            for u in unresolved[:10]:
                lines.append(f"  - {u['file']} imports '{u['module']}' (line {u['line']}), no matching file found")
        else:
            lines.append("- No unresolved internal imports detected")

        if orphaned:
            lines.append(f"- Orphaned files, not imported anywhere and not an entry point ({len(orphaned)}):")
            for path in orphaned[:10]:
                lines.append(f"  - {path}")
        else:
            lines.append("- No orphaned files detected")
    else:
        lines.append("- Not analyzed")

    return "\n".join(lines)


def run_project_pipeline(
    project_path: Path,
    project_name: Optional[str] = None,
    project_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run the full scan -> analyze -> chunk -> retrieve -> graph pipeline.

    `project_id`, when given, is used to build a *per-project* vector-store
    collection name ("code_chunks__<project_id>"). Without this, every
    project run in the same process shares the single default ChromaDB
    collection "code_chunks", so a second uploaded project's chat would
    retrieve (and mix in) chunks from the first project. Pass the same id
    you use to key your project store / workspace so collections stay
    isolated per project.
    """
    project_path = Path(project_path)
    detected_project_name = project_name or project_path.name

    settings = get_settings()

    files = scan_project(project_path)
    analysis = analyze_files(files)
    chunks = build_chunks(files=files, symbols=analysis.get("symbols", []))

    collection_name = f"code_chunks__{project_id}" if project_id else "code_chunks"
    retriever = CodeRetriever(chunks, collection_name=collection_name)

    graph = build_project_graph(
        project_name=detected_project_name,
        files=files,
        analysis=analysis,
    )
    graph_info = graph_stats(graph)

    summary_text = build_summary_text(
        project_name=detected_project_name,
        analysis=analysis,
        chunks_count=len(chunks),
        graph_info=graph_info,
    )

    return {
        "project_id": project_id,
        "project_name": detected_project_name,
        "project_path": str(project_path),
        "files": files,
        "analysis": analysis,
        "chunks": chunks,
        "retriever": retriever,
        "graph": graph,
        "graph_stats": graph_info,
        "summary_text": summary_text,
        "retrieval_mode": getattr(retriever, "mode", "unknown"),
    }
