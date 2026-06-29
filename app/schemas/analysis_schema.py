from typing import Optional

from pydantic import BaseModel


class AnalysisSummary(BaseModel):
    project_id: str
    source_dir: str
    status: str
    total_files: int
    total_symbols: int
    total_chunks: int
    total_graph_nodes: int
    total_graph_edges: int
    outputs_dir: str
    graph_path: str
    symbols_path: str
    chunks_path: str
    complexity_path: str


class RunAnalysisRequest(BaseModel):
    source_dir: Optional[str] = None
