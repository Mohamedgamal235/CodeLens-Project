from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel

from app.schemas.analysis_schema import AnalysisSummary


class ProjectFileResponse(BaseModel):
    id: int
    relative_path: str
    extension: Optional[str]
    language: Optional[str]
    size_bytes: int
    is_binary: bool

    class Config:
        from_attributes = True


class ProjectResponse(BaseModel):
    id: str
    name: str
    source_type: str
    original_filename: Optional[str]
    repo_url: Optional[str]
    status: str
    analysis_status: str
    storage_path: str
    source_path: str
    manifest_path: Optional[str]
    outputs_path: Optional[str]
    total_files: int
    total_size_bytes: int
    total_symbols: int
    total_chunks: int
    total_graph_nodes: int
    total_graph_edges: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectDetailsResponse(ProjectResponse):
    files: List[ProjectFileResponse] = []


class UploadProjectResponse(BaseModel):
    project_id: str
    name: str
    source_type: str
    status: str
    analysis_status: str
    total_files: int
    total_size_bytes: int
    manifest_url: str
    files_url: str
    analysis: Optional[AnalysisSummary] = None


class GithubImportRequest(BaseModel):
    repo_url: str
    project_name: Optional[str] = None
    auto_analyze: bool = True
