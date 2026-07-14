from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class GitHubImportRequest(BaseModel):
    repo_url: str = Field(..., description="Public GitHub repo URL, e.g. https://github.com/user/repo")


class ProjectSummaryResponse(BaseModel):
    project_id: str
    project_name: str
    total_files: int
    readable_files: int
    total_lines: int
    languages: Dict[str, int]
    main_modules: List[Dict[str, Any]]
    entry_points: List[str]
    dependency_files: List[str]
    symbols_by_type: Dict[str, int]
    graph_stats: Dict[str, Any]
    chunks_count: int
    summary_text: str
    retrieval_mode: str


class FileInfo(BaseModel):
    path: str
    language: str
    extension: str
    size_bytes: int
    is_text: bool
    was_read: bool
    line_count: int


class FilesResponse(BaseModel):
    project_id: str
    files: List[FileInfo]


class GraphResponse(BaseModel):
    project_id: str
    figure: Dict[str, Any]
    stats: Dict[str, Any]


class GraphDataResponse(BaseModel):
    project_id: str
    graph: Dict[str, Any]
    stats: Dict[str, Any]


class ChatTurn(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str
    history: Optional[List[ChatTurn]] = None
    top_k: Optional[int] = None


class ChatResponse(BaseModel):
    answer: str
    important_files: List[Dict[str, str]]
    flow_steps: List[str]
    confidence: str
    sources: List[str]
    warning: Optional[str] = None


class SlidesRequest(BaseModel):
    use_llm: bool = True
    generate_audio: bool = True
    export_pdf: bool = False
    slide_count: Optional[int] = Field(
        default=None,
        ge=3,
        le=100,
        description="Requested number of slides (3-100). Omit to auto-scale to project size.",
    )


class SlidesResponse(BaseModel):
    project_id: str
    slide_count: int
    markdown: str
    pptx_url: str
    html_url: str
    audio_url: Optional[str] = None
    pdf_url: Optional[str] = None
    warning: Optional[str] = None


class SlidesJobStartResponse(BaseModel):
    job_id: str
    status: str


class SlidesJobStatusResponse(BaseModel):
    job_id: str
    status: str  # queued | running | done | error
    completed_batches: int = 0
    total_batches: int = 0
    result: Optional[SlidesResponse] = None
    error: Optional[str] = None


class VideoRequest(BaseModel):
    use_llm: bool = True
    scene_count: Optional[int] = Field(
        default=None,
        ge=4,
        le=40,
        description="Requested number of scenes (4-40). Omit to auto-scale to project size.",
    )


class VideoResponse(BaseModel):
    project_id: str
    scene_count: int
    video_url: str
    warning: Optional[str] = None


class VideoJobStartResponse(BaseModel):
    job_id: str
    status: str


class VideoJobStatusResponse(BaseModel):
    job_id: str
    status: str  # queued | planning | rendering | done | error
    completed_steps: int = 0
    total_steps: int = 0
    result: Optional[VideoResponse] = None
    error: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    network_mode: str
    llm_provider: str
    llm_reachable: Optional[bool] = None
    active_projects: int
