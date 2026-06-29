import json
from pathlib import Path
from typing import Dict, List

from fastapi import HTTPException

from app.services.chunk_service import ChunkService
from app.services.complexity_service import ComplexityService
from app.services.file_scanner_service import FileScannerService
from app.services.generic_analyzer_service import GenericAnalyzerService
from app.services.graph_service import GraphService
from app.services.python_analyzer_service import PythonAnalyzerService


class AnalysisService:
    def __init__(self):
        self.file_scanner = FileScannerService()
        self.python_analyzer = PythonAnalyzerService()
        self.generic_analyzer = GenericAnalyzerService()
        self.complexity_service = ComplexityService()
        self.graph_service = GraphService()
        self.chunk_service = ChunkService()

    def run_analysis(self, project_id: str, source_dir: Path, outputs_dir: Path) -> Dict:
        source_dir = source_dir.resolve()
        outputs_dir = outputs_dir.resolve()

        if not source_dir.exists() or not source_dir.is_dir():
            raise HTTPException(status_code=404, detail=f"Source directory not found: {source_dir}")

        files = self.file_scanner.scan_files(source_dir)
        if not files:
            raise HTTPException(status_code=400, detail="No supported source files found for analysis.")

        analysis_results = []
        complexity_results = []

        for file_item in files:
            if file_item["extension"] == ".py":
                analysis_result = self.python_analyzer.analyze(file_item)
                complexity_results.extend(self.complexity_service.analyze_python_complexity(file_item))
            else:
                analysis_result = self.generic_analyzer.analyze(file_item)
            analysis_results.append(analysis_result)

        all_symbols = self._flatten_symbols(analysis_results)
        graph = self.graph_service.build_graph(files, analysis_results)
        chunks = self.chunk_service.build_chunks(files, analysis_results)

        outputs_dir.mkdir(parents=True, exist_ok=True)

        graph_path = outputs_dir / "graph.json"
        symbols_path = outputs_dir / "symbols.json"
        chunks_path = outputs_dir / "chunks.json"
        complexity_path = outputs_dir / "complexity.json"
        analysis_path = outputs_dir / "analysis_raw.json"

        self._write_json(graph_path, graph)
        self._write_json(symbols_path, all_symbols)
        self._write_json(chunks_path, chunks)
        self._write_json(complexity_path, complexity_results)
        self._write_json(analysis_path, analysis_results)

        return {
            "project_id": project_id,
            "source_dir": str(source_dir),
            "status": "analysis_completed",
            "total_files": len(files),
            "total_symbols": len(all_symbols),
            "total_chunks": len(chunks),
            "total_graph_nodes": graph["summary"]["total_nodes"],
            "total_graph_edges": graph["summary"]["total_edges"],
            "outputs_dir": str(outputs_dir),
            "graph_path": str(graph_path),
            "symbols_path": str(symbols_path),
            "chunks_path": str(chunks_path),
            "complexity_path": str(complexity_path),
        }

    def get_output_file(self, outputs_dir: Path, output_name: str) -> Path:
        allowed_outputs = {
            "graph": "graph.json",
            "symbols": "symbols.json",
            "chunks": "chunks.json",
            "complexity": "complexity.json",
            "analysis_raw": "analysis_raw.json",
        }

        if output_name not in allowed_outputs:
            raise HTTPException(status_code=400, detail="Invalid output name.")

        file_path = outputs_dir / allowed_outputs[output_name]
        if not file_path.exists():
            raise HTTPException(
                status_code=404,
                detail=f"{allowed_outputs[output_name]} not found. Run analysis first.",
            )

        return file_path

    def read_output_json(self, outputs_dir: Path, output_name: str):
        file_path = self.get_output_file(outputs_dir, output_name)
        with file_path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def _flatten_symbols(self, analysis_results: List[Dict]) -> List[Dict]:
        symbols = []
        for result in analysis_results:
            symbols.extend(result["symbols"])
        symbols.sort(key=lambda item: (item["file"], item["start_line"], item["name"]))
        return symbols

    def _write_json(self, file_path: Path, data) -> None:
        with file_path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
