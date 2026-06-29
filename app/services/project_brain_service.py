import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.hf_llm_service import HuggingFaceLLMService
from app.services.project_service import ProjectService


class ProjectBrainService:
    """Build a whole-project understanding layer from every RAG chunk.

    RAG is good for answering focused questions, but slide generation needs a global
    view. This service reads all chunks generated from all supported files, summarizes
    them in batches with the remote Kaggle LLM, and saves a persistent
    `project_brain.json` used by chat and slides.
    """

    BRAIN_FILENAME = "project_brain.json"

    def __init__(self):
        self.project_service = ProjectService()
        self.llm_service = HuggingFaceLLMService()

    def ensure_brain(self, db: Session, project_id: str, use_llm: bool = False, force: bool = False) -> Dict[str, Any]:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        brain_path = outputs_dir / self.BRAIN_FILENAME

        if brain_path.exists() and not force:
            return self._read_json(brain_path, default={})

        return self.build_brain(db=db, project_id=project_id, use_llm=use_llm)

    def build_brain(self, db: Session, project_id: str, use_llm: bool = True) -> Dict[str, Any]:
        project = self.project_service.get_project(db, project_id)

        if project.analysis_status != "completed":
            self.project_service.run_analysis(db, project_id)
            project = self.project_service.get_project(db, project_id)

        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        outputs_dir.mkdir(parents=True, exist_ok=True)

        manifest = self._read_json(Path(project.manifest_path), default={})
        graph = self._read_output(outputs_dir, "graph.json", default={"nodes": [], "edges": [], "summary": {}})
        symbols = self._read_output(outputs_dir, "symbols.json", default=[])
        complexity = self._read_output(outputs_dir, "complexity.json", default=[])
        chunks = self._read_output(outputs_dir, "chunks.json", default=[])

        if not chunks:
            raise HTTPException(status_code=404, detail="chunks.json not found or empty. Run analysis first.")

        deterministic = self._build_deterministic_brain(
            project_name=project.name,
            manifest=manifest,
            graph=graph,
            symbols=symbols,
            complexity=complexity,
            chunks=chunks,
        )

        llm_batch_summaries: List[Dict[str, Any]] = []
        llm_global_summary: Dict[str, Any] = {}

        if use_llm and self.llm_service.is_enabled():
            llm_batch_summaries = self._summarize_all_chunks_with_llm(
                project_name=project.name,
                chunks=chunks,
                manifest=manifest,
            )
            llm_global_summary = self._synthesize_project_with_llm(
                project_name=project.name,
                deterministic=deterministic,
                batch_summaries=llm_batch_summaries,
            )

        brain = {
            "project_id": project.id,
            "project_name": project.name,
            "mode": "llm_batch_project_understanding" if llm_global_summary else "deterministic_project_understanding",
            "coverage": {
                "manifest_total_files": manifest.get("total_files", 0),
                "analyzed_chunks": len(chunks),
                "chunk_source": "outputs/chunks.json",
                "coverage_note": "Every supported readable source file is chunked by line windows. Binary/ignored/unsupported files are excluded by design.",
            },
            "deterministic": deterministic,
            "llm_batch_summaries": llm_batch_summaries,
            "llm_global_summary": llm_global_summary,
            "slide_plan": self._build_slide_plan(deterministic, llm_global_summary),
        }

        brain_path = outputs_dir / self.BRAIN_FILENAME
        self._write_json(brain_path, brain)
        return brain

    def get_brain_path(self, db: Session, project_id: str) -> Path:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        brain_path = outputs_dir / self.BRAIN_FILENAME
        if not brain_path.exists():
            raise HTTPException(status_code=404, detail="project_brain.json not found. Build project brain first.")
        return brain_path

    def build_context_for_chat(self, brain: Dict[str, Any], max_chars: int = 3500) -> str:
        if not brain:
            return ""

        payload = {
            "project_name": brain.get("project_name"),
            "coverage": brain.get("coverage"),
            "deterministic_summary": {
                "languages": brain.get("deterministic", {}).get("languages"),
                "main_modules": brain.get("deterministic", {}).get("main_modules"),
                "important_symbols": brain.get("deterministic", {}).get("important_symbols")[:12],
                "complexity_hotspots": brain.get("deterministic", {}).get("complexity_hotspots")[:10],
            },
            "llm_global_summary": brain.get("llm_global_summary"),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        return text[:max_chars]

    def _build_deterministic_brain(
        self,
        project_name: str,
        manifest: Dict,
        graph: Dict,
        symbols: List[Dict],
        complexity: List[Dict],
        chunks: List[Dict],
    ) -> Dict[str, Any]:
        files = manifest.get("files", []) or []
        language_counts = Counter((f.get("language") or "Unknown") for f in files)
        folder_counts = Counter(self._top_dir(f.get("relative_path", "")) for f in files)
        folder_counts.pop("", None)

        symbol_counts = Counter((s.get("type") or "symbol") for s in symbols)
        graph_summary = graph.get("summary", {}) or {}
        edge_counts = Counter((e.get("type") or "edge") for e in graph.get("edges", []) or [])

        return {
            "project_overview": {
                "name": project_name,
                "total_files": manifest.get("total_files", len(files)),
                "total_size_bytes": manifest.get("total_size_bytes", 0),
                "total_chunks": len(chunks),
                "total_symbols": len(symbols),
                "graph_nodes": graph_summary.get("total_nodes", 0),
                "graph_edges": graph_summary.get("total_edges", 0),
            },
            "languages": [{"language": k, "count": v} for k, v in language_counts.most_common(12)],
            "main_modules": [{"module": k, "files": v} for k, v in folder_counts.most_common(12)],
            "symbol_counts": dict(symbol_counts),
            "edge_counts": dict(edge_counts),
            "important_symbols": self._important_symbols(symbols),
            "complexity_hotspots": self._complexity_hotspots(complexity),
            "entry_candidates": self._entry_candidates(files),
            "service_candidates": self._path_candidates(files, ["service", "manager", "handler", "processor"]),
            "data_candidates": self._path_candidates(files, ["repository", "repo", "database", "db", "model", "schema", "entity"]),
        }

    def _summarize_all_chunks_with_llm(self, project_name: str, chunks: List[Dict], manifest: Dict) -> List[Dict[str, Any]]:
        batches = self._make_chunk_batches(chunks, max_chars=settings.PROJECT_BRAIN_BATCH_CHARS)
        summaries: List[Dict[str, Any]] = []

        for batch_index, batch in enumerate(batches, start=1):
            prompt = (
                "You are CodeLens. Analyze this batch of source code chunks from a project. "
                "Return VALID JSON only with keys: batch_overview, files, main_responsibilities, architecture_clues, "
                "data_flow_clues, important_functions, risks. Do not invent files. Use file names exactly as provided.\n\n"
                f"Project: {project_name}\n"
                f"Batch: {batch_index}/{len(batches)}\n"
                f"Project manifest summary: total_files={manifest.get('total_files')} total_size_bytes={manifest.get('total_size_bytes')}\n\n"
                f"SOURCE_CODE_CHUNKS:\n{self._format_chunks_for_llm(batch)}"
            )
            result = self.llm_service.generate_text(prompt, max_new_tokens=settings.PROJECT_BRAIN_BATCH_OUTPUT_TOKENS)
            text = (result.get("text") or "").strip()
            parsed = self._safe_json_object(text)
            if not parsed:
                parsed = {
                    "batch_overview": text[:1200] if text else "LLM returned no parseable JSON for this batch.",
                    "files": sorted({c.get("file") for c in batch if c.get("file")}),
                    "main_responsibilities": [],
                    "architecture_clues": [],
                    "data_flow_clues": [],
                    "important_functions": [],
                    "risks": [],
                }
            parsed["batch_index"] = batch_index
            parsed["chunk_count"] = len(batch)
            summaries.append(parsed)

        return summaries

    def _synthesize_project_with_llm(
        self,
        project_name: str,
        deterministic: Dict[str, Any],
        batch_summaries: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        payload = {
            "project_name": project_name,
            "deterministic_analysis": deterministic,
            "batch_summaries": batch_summaries,
        }
        prompt = (
            "You are CodeLens. Build a complete project understanding from the deterministic analysis and batch code summaries. "
            "Return VALID JSON only with exactly these keys: project_overview, main_files_and_modules, architecture_layers, "
            "data_flow, important_functions, complexity_hotspots, summary_and_recommendations, slide_outline. "
            "slide_outline must be exactly 7 slides with titles: Project Overview, Main Files & Modules, Architecture / Layers, "
            "Data Flow, Important Functions, Complexity Hotspots, Summary & Recommendations. "
            "Each slide must contain title, bullets, speaker_notes. Keep bullets short and based only on evidence.\n\n"
            f"INPUT_JSON:\n{json.dumps(payload, ensure_ascii=False)[:settings.LLM_MAX_CONTEXT_CHARS]}"
        )
        result = self.llm_service.generate_text(prompt, max_new_tokens=settings.PROJECT_BRAIN_FINAL_OUTPUT_TOKENS)
        text = (result.get("text") or "").strip()
        parsed = self._safe_json_object(text)
        return parsed or {"raw_summary": text, "provider": result.get("provider"), "model_name": result.get("model_name")}

    def _build_slide_plan(self, deterministic: Dict[str, Any], llm_global_summary: Dict[str, Any]) -> List[Dict[str, Any]]:
        if isinstance(llm_global_summary.get("slide_outline"), list) and llm_global_summary["slide_outline"]:
            return llm_global_summary["slide_outline"][:7]

        overview = deterministic.get("project_overview", {})
        modules = deterministic.get("main_modules", [])[:6]
        symbols = deterministic.get("important_symbols", [])[:6]
        hotspots = deterministic.get("complexity_hotspots", [])[:6]

        return [
            {
                "title": "Project Overview",
                "bullets": [
                    f"Analyzed {overview.get('total_files', 0)} files and generated {overview.get('total_chunks', 0)} RAG chunks.",
                    f"Detected {overview.get('total_symbols', 0)} functions/classes/symbols across the project.",
                    f"Dependency graph contains {overview.get('graph_nodes', 0)} nodes and {overview.get('graph_edges', 0)} edges.",
                ],
                "speaker_notes": "Introduce what the project contains based on CodeLens ingestion and analysis results.",
            },
            {
                "title": "Main Files & Modules",
                "bullets": [f"{m.get('module')}: {m.get('files')} files" for m in modules] or ["No dominant module folder was detected."],
                "speaker_notes": "Explain the main folders/modules detected from the project structure.",
            },
            {
                "title": "Architecture / Layers",
                "bullets": [
                    "Entry candidates: " + ", ".join(deterministic.get("entry_candidates", [])[:3]) if deterministic.get("entry_candidates") else "Entry layer should be inspected via chat.",
                    "Service candidates: " + ", ".join(deterministic.get("service_candidates", [])[:3]) if deterministic.get("service_candidates") else "Service layer is not obvious from filenames.",
                    "Data/model candidates: " + ", ".join(deterministic.get("data_candidates", [])[:3]) if deterministic.get("data_candidates") else "Data layer is not obvious from filenames.",
                ],
                "speaker_notes": "Describe likely layers inferred from filenames, symbols, and graph relationships.",
            },
            {
                "title": "Data Flow",
                "bullets": [
                    "Requests or execution likely start from app/main/server/router/controller files.",
                    "Business logic is usually handled by services/handlers/managers when present.",
                    "Data persistence is usually handled by repository/model/database/schema files when present.",
                ],
                "speaker_notes": "Explain the likely data flow and mention that exact paths can be verified through RAG chat sources.",
            },
            {
                "title": "Important Functions",
                "bullets": [s.get("text", str(s)) if isinstance(s, dict) else str(s) for s in symbols] or ["No important symbols were detected."],
                "speaker_notes": "Highlight functions/classes that are large or central enough to explain during the demo.",
            },
            {
                "title": "Complexity Hotspots",
                "bullets": [h.get("text", str(h)) if isinstance(h, dict) else str(h) for h in hotspots] or ["No complexity hotspots detected."],
                "speaker_notes": "Explain areas that may need tests or refactoring.",
            },
            {
                "title": "Summary & Recommendations",
                "bullets": [
                    "Use RAG chat to ask targeted questions with file and line evidence.",
                    "Review important symbols and complexity hotspots before modifying the code.",
                    "Regenerate slides after major codebase changes.",
                ],
                "speaker_notes": "Close with practical recommendations based on the analysis.",
            },
        ]

    def _make_chunk_batches(self, chunks: List[Dict], max_chars: int) -> List[List[Dict]]:
        batches: List[List[Dict]] = []
        current: List[Dict] = []
        current_chars = 0

        for chunk in chunks:
            estimated = len(chunk.get("content") or "") + 280
            if current and current_chars + estimated > max_chars:
                batches.append(current)
                current = []
                current_chars = 0
            current.append(chunk)
            current_chars += estimated

        if current:
            batches.append(current)
        return batches

    def _format_chunks_for_llm(self, chunks: List[Dict]) -> str:
        parts = []
        for idx, chunk in enumerate(chunks, start=1):
            content = chunk.get("content") or ""
            parts.append(
                f"[Chunk {idx}] file={chunk.get('file')} lines={chunk.get('start_line')}-{chunk.get('end_line')} "
                f"language={chunk.get('language')} symbol={chunk.get('symbol_name')}\n{content}"
            )
        return "\n\n".join(parts)

    def _safe_json_object(self, text: str) -> Dict[str, Any]:
        if not text:
            return {}
        try:
            return json.loads(text)
        except Exception:
            pass
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except Exception:
                return {}
        return {}

    def _important_symbols(self, symbols: List[Dict]) -> List[Dict[str, Any]]:
        scored = []
        for s in symbols:
            file_name = s.get("file", "unknown")
            name = s.get("qualified_name") or s.get("name") or "symbol"
            typ = s.get("type") or "symbol"
            start = s.get("start_line") or "?"
            end = s.get("end_line") or start
            length = max(0, (s.get("end_line") or 0) - (s.get("start_line") or 0))
            score = length + (10 if typ == "class" else 0)
            scored.append({
                "score": score,
                "file": file_name,
                "name": name,
                "type": typ,
                "start_line": start,
                "end_line": end,
                "text": f"{name} ({typ}) — {file_name}:{start}-{end}",
            })
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:20]

    def _complexity_hotspots(self, complexity: List[Dict]) -> List[Dict[str, Any]]:
        valid = [c for c in complexity if isinstance(c.get("complexity"), int)]
        valid.sort(key=lambda item: item.get("complexity", 0), reverse=True)
        result = []
        for item in valid[:20]:
            result.append({
                "file": item.get("file"),
                "name": item.get("name"),
                "line": item.get("line"),
                "complexity": item.get("complexity"),
                "rank": item.get("rank"),
                "text": f"{item.get('name')} — complexity {item.get('complexity')} rank {item.get('rank')} in {item.get('file')}:{item.get('line')}",
            })
        return result

    def _entry_candidates(self, files: List[Dict]) -> List[str]:
        return self._path_candidates(files, ["main", "app", "server", "program", "startup", "router", "controller", "route"])

    def _path_candidates(self, files: List[Dict], keys: List[str]) -> List[str]:
        paths = [f.get("relative_path", "") for f in files]
        result = []
        for path in paths:
            lower = path.lower()
            if any(key in lower for key in keys):
                result.append(path)
        return result[:20]

    def _top_dir(self, path: str) -> str:
        parts = [p for p in path.replace("\\", "/").split("/") if p]
        return parts[0] if len(parts) > 1 else "root"

    def _read_output(self, outputs_dir: Path, filename: str, default):
        return self._read_json(outputs_dir / filename, default=default)

    def _read_json(self, path: Path | str | None, default):
        if not path:
            return default
        path = Path(path)
        if not path.exists():
            return default
        try:
            with path.open("r", encoding="utf-8") as file:
                return json.load(file)
        except Exception:
            return default

    def _write_json(self, path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
