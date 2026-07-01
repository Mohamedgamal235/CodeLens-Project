from pathlib import Path
from typing import Dict, Any, Optional

from core.scanner import scan_project
from core.analyzer import analyze_files
from core.chunker import build_chunks
from core.retriever import CodeRetriever
from core.graph_builder import build_project_graph, graph_stats
from core.config import get_settings


def build_summary_text(project_name: str, analysis: Dict[str, Any], chunks_count: int, graph_info: Optional[Dict[str, Any]] = None) -> str:
    languages = analysis.get("languages", {})
    main_modules = analysis.get("main_modules", [])
    entry_points = analysis.get("entry_points", [])
    dependency_files = analysis.get("dependency_files", [])
    symbols_by_type = analysis.get("symbols_by_type", {})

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

    return "\n".join(lines)


def run_project_pipeline(project_path: Path, project_name: Optional[str] = None) -> Dict[str, Any]:
    project_path = Path(project_path)
    detected_project_name = project_name or project_path.name

    settings = get_settings()

    files = scan_project(project_path)
    analysis = analyze_files(files)
    chunks = build_chunks(files=files, symbols=analysis.get("symbols", []))
    retriever = CodeRetriever(chunks, model_name=settings.embedding_model)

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
