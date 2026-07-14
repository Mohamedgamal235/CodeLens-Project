"""
CodeLens REST API.

Wraps the existing core/ pipeline (scan -> analyze -> chunk -> retrieve ->
graph), the chat engine, and the slides+audio generator behind a small,
stable HTTP surface so any frontend (Streamlit, a JS app, curl) can drive
CodeLens without importing its internals directly.

Run with:
    uvicorn api.main:app --reload --port 8000
"""

import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from  config import get_settings, NETWORK_MODE
from  ingestion import save_uploaded_zip
from  github_loader import clone_github_repo
from  pipeline import run_project_pipeline
from  graph_builder import create_plotly_graph, build_interactive_graph_data
from  llm_client import LLMClient
from  chat_engine import answer_question
from  output_parser import format_answer_for_ui  # noqa: F401 (available for callers that want plain text)
from  slides_generator import generate_slides, create_pptx, create_pdf_deck, format_slides_markdown
from  video_generator import generate_video_plan, render_video

from schemas import (
    ChatRequest,
    ChatResponse,
    FileInfo,
    FilesResponse,
    GitHubImportRequest,
    GraphResponse,
    GraphDataResponse,
    HealthResponse,
    ProjectSummaryResponse,
    SlidesJobStartResponse,
    SlidesJobStatusResponse,
    SlidesRequest,
    SlidesResponse,
    VideoJobStartResponse,
    VideoJobStatusResponse,
    VideoRequest,
    VideoResponse,
)
from store import (
    count_projects,
    delete_project,
    get_project,
    put_project,
)


app = FastAPI(
    title="CodeLens API",
    version="1.0.0",
    description="REST API connecting the CodeLens frontend to the analysis, chat, and slide-generation backend.",
)

# Dev-friendly CORS. Tighten allow_origins to your real frontend origin(s)
# before deploying this anywhere it isn't just you + localhost Streamlit.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_llm_client: Optional[LLMClient] = None


def _get_llm_client() -> Optional[LLMClient]:
    """Lazily construct one shared LLMClient. Returns None if construction
    fails (e.g. remote URL missing) so callers can fall back gracefully
    instead of 500ing the whole request."""
    global _llm_client

    if _llm_client is not None:
        return _llm_client

    try:
        _llm_client = LLMClient()
        return _llm_client
    except Exception:
        return None


def _project_summary_payload(project_id: str, project: dict) -> ProjectSummaryResponse:
    analysis = project["analysis"]
    return ProjectSummaryResponse(
        project_id=project_id,
        project_name=project["project_name"],
        total_files=analysis.get("total_files", 0),
        readable_files=analysis.get("readable_files", 0),
        total_lines=analysis.get("total_lines", 0),
        languages=analysis.get("languages", {}),
        main_modules=analysis.get("main_modules", []),
        entry_points=analysis.get("entry_points", []),
        dependency_files=analysis.get("dependency_files", []),
        symbols_by_type=analysis.get("symbols_by_type", {}),
        graph_stats=project.get("graph_stats", {}),
        chunks_count=len(project.get("chunks", [])),
        summary_text=project.get("summary_text", ""),
        retrieval_mode=project.get("retrieval_mode", "unknown"),
    )


# --------------------------------------------------------------------------
# Health
# --------------------------------------------------------------------------

@app.get("/api/health", response_model=HealthResponse)
def health_check():
    settings = get_settings()
    llm_client = _get_llm_client()
    llm_reachable = None

    if llm_client is not None and settings.llm_provider == "kaggle" and settings.kaggle_base_url:
        try:
            from  kaggle_client import KaggleModelClient
            llm_reachable = KaggleModelClient(settings.kaggle_base_url).health_check()
        except Exception:
            llm_reachable = False

    return HealthResponse(
        status="ok",
        network_mode=NETWORK_MODE,
        llm_provider=settings.llm_provider,
        llm_reachable=llm_reachable,
        active_projects=count_projects(),
    )


# --------------------------------------------------------------------------
# Project ingestion
# --------------------------------------------------------------------------

@app.post("/api/projects/upload", response_model=ProjectSummaryResponse)
async def upload_project(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip files are supported.")

    project_id = uuid.uuid4().hex[:12]
    zip_bytes = await file.read()

    try:
        extract_dir = save_uploaded_zip(zip_bytes, file.filename, project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    project_name = Path(file.filename).stem

    try:
        project = run_project_pipeline(extract_dir, project_name=project_name, project_id=project_id)
    except Exception as exc:
        shutil.rmtree(extract_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Failed to analyze project: {exc}") from exc

    put_project(project_id, project)
    return _project_summary_payload(project_id, project)


@app.post("/api/projects/github", response_model=ProjectSummaryResponse)
def import_github_project(payload: GitHubImportRequest):
    project_id = uuid.uuid4().hex[:12]

    try:
        workspace, project_id = clone_github_repo(payload.repo_url, project_id=project_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    project_name = workspace.name.rsplit("_", 1)[0]

    try:
        project = run_project_pipeline(workspace, project_name=project_name, project_id=project_id)
    except Exception as exc:
        shutil.rmtree(workspace, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Failed to analyze project: {exc}") from exc

    put_project(project_id, project)
    return _project_summary_payload(project_id, project)


@app.get("/api/projects/{project_id}", response_model=ProjectSummaryResponse)
def get_project_summary(project_id: str):
    project = get_project(project_id)
    return _project_summary_payload(project_id, project)


@app.get("/api/projects/{project_id}/files", response_model=FilesResponse)
def get_project_files(project_id: str):
    project = get_project(project_id)
    files = [
        FileInfo(
            path=f["path"],
            language=f["language"],
            extension=f["extension"],
            size_bytes=f["size_bytes"],
            is_text=f["is_text"],
            was_read=f["was_read"],
            line_count=f["line_count"],
        )
        for f in project.get("files", [])
    ]
    return FilesResponse(project_id=project_id, files=files)


@app.get("/api/projects/{project_id}/graph", response_model=GraphResponse)
def get_project_graph(project_id: str):
    project = get_project(project_id)
    figure = create_plotly_graph(project["graph"])
    return GraphResponse(
        project_id=project_id,
        figure=figure.to_dict(),
        stats=project.get("graph_stats", {}),
    )


@app.get("/api/projects/{project_id}/graph-data", response_model=GraphDataResponse)
def get_project_graph_data(project_id: str):
    """Click-to-expand graph data: Project -> Files -> (on click) Classes/Functions,
    with extends/calls relations, for the interactive frontend widget."""
    project = get_project(project_id)
    graph_data = build_interactive_graph_data(
        project_name=project.get("project_name", project_id),
        files=project.get("files", []),
        analysis=project.get("analysis", {}),
    )
    return GraphDataResponse(
        project_id=project_id,
        graph=graph_data,
        stats=project.get("graph_stats", {}),
    )


@app.delete("/api/projects/{project_id}")
def remove_project(project_id: str):
    delete_project(project_id)
    return {"project_id": project_id, "deleted": True}


# --------------------------------------------------------------------------
# Chat
# --------------------------------------------------------------------------

@app.post("/api/projects/{project_id}/chat", response_model=ChatResponse)
def chat_with_project(project_id: str, request: ChatRequest):
    project = get_project(project_id)
    settings = get_settings()

    retriever = project["retriever"]
    top_k = request.top_k or settings.top_k_chunks
    chunks = retriever.search(request.question, top_k=top_k)

    llm_client = _get_llm_client()
    history = [turn.dict() for turn in request.history] if request.history else None

    answer_data, warning = answer_question(
        project=project,
        question=request.question,
        chunks=chunks,
        llm_client=llm_client,
        history=history,
    )

    return ChatResponse(
        answer=answer_data["answer"],
        important_files=answer_data.get("important_files", []),
        flow_steps=answer_data.get("flow_steps", []),
        confidence=answer_data.get("confidence", "medium"),
        sources=[c.get("path", "") for c in chunks],
        warning=warning,
    )


# --------------------------------------------------------------------------
# Slides + audio narration
# --------------------------------------------------------------------------

def _build_slides_response(
    project_id: str, project: Dict[str, Any], slides, warning, generate_audio: bool, export_pdf: bool = False
) -> SlidesResponse:
    """Shared by both the synchronous endpoint and the background job: turns
    a (slides, warning) result from generate_slides into the PPTX/HTML/audio
    (and optionally PDF) files plus the response payload."""
    pptx_path, audio_path, html_path = create_pptx(
        slides, project["project_name"], generate_audio=generate_audio, project_id=project_id
    )

    pdf_path = None
    if export_pdf:
        pdf_run_id = f"{project_id or 'anon'}_{int(time.time() * 1000)}"
        pdf_path = create_pdf_deck(slides, project["project_name"], project_id=project_id, run_id=pdf_run_id)

    project["last_slides"] = {
        "pptx_path": str(pptx_path),
        "html_path": str(html_path),
        "audio_path": str(audio_path) if audio_path else None,
        "pdf_path": str(pdf_path) if pdf_path else None,
    }

    return SlidesResponse(
        project_id=project_id,
        slide_count=len(slides),
        markdown=format_slides_markdown(slides),
        pptx_url=f"/api/projects/{project_id}/slides/download/pptx",
        html_url=f"/api/projects/{project_id}/slides/download/html",
        audio_url=(f"/api/projects/{project_id}/slides/download/audio" if audio_path else None),
        pdf_url=(f"/api/projects/{project_id}/slides/download/pdf" if pdf_path else None),
        warning=warning,
    )


# In-memory job tracker for background slide generation. Keyed by a random
# job_id; each entry tracks status/progress so the frontend can poll instead
# of holding one giant HTTP request open for as long as generation takes
# (which is what let a slow/queued LLM backend make a big deck silently
# "time out into nothing" from the user's point of view, even though the
# server might still have been working on it).
_slides_jobs: Dict[str, Dict[str, Any]] = {}
_slides_jobs_lock = threading.Lock()


def _run_slides_job(
    job_id: str,
    project_id: str,
    project: Dict[str, Any],
    llm_client,
    requested_slide_count: Optional[int],
    generate_audio: bool,
    export_pdf: bool = False,
) -> None:
    def progress_callback(completed: int, total: int) -> None:
        with _slides_jobs_lock:
            job = _slides_jobs.get(job_id)
            if job is not None:
                job["status"] = "running"
                job["completed_batches"] = completed
                job["total_batches"] = total

    try:
        slides, warning = generate_slides(
            project,
            llm_client=llm_client,
            requested_slide_count=requested_slide_count,
            progress_callback=progress_callback,
        )
        result = _build_slides_response(project_id, project, slides, warning, generate_audio, export_pdf)
        with _slides_jobs_lock:
            job = _slides_jobs.get(job_id)
            if job is not None:
                job["status"] = "done"
                job["result"] = result
    except Exception as exc:  # noqa: BLE001 - surface any failure to the poller instead of losing it
        with _slides_jobs_lock:
            job = _slides_jobs.get(job_id)
            if job is not None:
                job["status"] = "error"
                job["error"] = str(exc)


@app.post("/api/projects/{project_id}/slides/start", response_model=SlidesJobStartResponse)
def start_project_slides(project_id: str, request: SlidesRequest = SlidesRequest()):
    """Kicks off slide generation in a background thread and returns
    immediately with a job_id. Poll /slides/status/{job_id} for progress and
    the final result — this is what lets slide generation take as long as it
    needs (many sequential LLM batches on a memory-constrained backend can
    genuinely take a while) without any HTTP client timeout turning that into
    an apparent failure."""
    project = get_project(project_id)  # 404s early if the project doesn't exist
    llm_client = _get_llm_client() if request.use_llm else None

    job_id = str(uuid.uuid4())
    with _slides_jobs_lock:
        _slides_jobs[job_id] = {
            "status": "queued",
            "completed_batches": 0,
            "total_batches": 0,
            "result": None,
            "error": None,
        }

    thread = threading.Thread(
        target=_run_slides_job,
        args=(job_id, project_id, project, llm_client, request.slide_count, request.generate_audio, request.export_pdf),
        daemon=True,
    )
    thread.start()

    return SlidesJobStartResponse(job_id=job_id, status="queued")


@app.get("/api/projects/{project_id}/slides/status/{job_id}", response_model=SlidesJobStatusResponse)
def get_slides_job_status(project_id: str, job_id: str):
    with _slides_jobs_lock:
        job = _slides_jobs.get(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown slides job_id '{job_id}'.")

    return SlidesJobStatusResponse(
        job_id=job_id,
        status=job["status"],
        completed_batches=job["completed_batches"],
        total_batches=job["total_batches"],
        result=job["result"],
        error=job["error"],
    )


@app.post("/api/projects/{project_id}/slides", response_model=SlidesResponse)
def generate_project_slides(project_id: str, request: SlidesRequest = SlidesRequest()):
    """Synchronous variant, kept for direct API callers (e.g. curl/scripts)
    who are fine waiting inline — small decks finish quickly enough that
    this is still convenient. The Streamlit UI uses the async job endpoints
    above instead, since large decks can take long enough to make a single
    blocking request impractical regardless of the client timeout."""
    project = get_project(project_id)
    llm_client = _get_llm_client() if request.use_llm else None

    slides, warning = generate_slides(
        project,
        llm_client=llm_client,
        requested_slide_count=request.slide_count,
    )
    return _build_slides_response(project_id, project, slides, warning, request.generate_audio, request.export_pdf)


@app.get("/api/projects/{project_id}/slides/download/{kind}")
def download_slide_asset(project_id: str, kind: str):
    project = get_project(project_id)
    last_slides = project.get("last_slides")

    if not last_slides:
        raise HTTPException(status_code=404, detail="No slides have been generated for this project yet.")

    key = f"{kind}_path"
    if key not in last_slides or not last_slides[key]:
        raise HTTPException(status_code=404, detail=f"No '{kind}' asset available for this project.")

    file_path = Path(last_slides[key])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Generated file is no longer on disk.")

    media_types = {
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "html": "text/html",
        "audio": "audio/mpeg",
        "pdf": "application/pdf",
    }

    return FileResponse(
        path=file_path,
        media_type=media_types.get(kind, "application/octet-stream"),
        filename=file_path.name,
    )


# --------------------------------------------------------------------------
# Explainer video (Manim-rendered, narrated)
# --------------------------------------------------------------------------

# Same in-memory job tracker pattern as slides: video generation is two
# sequential phases (LLM scene planning, then Manim+ffmpeg rendering) that
# together can take much longer than a slide deck, so this always runs as
# a background job the frontend polls rather than a blocking request.
_video_jobs: Dict[str, Dict[str, Any]] = {}
_video_jobs_lock = threading.Lock()


def _run_video_job(
    job_id: str,
    project_id: str,
    project: Dict[str, Any],
    llm_client,
    requested_scene_count: Optional[int],
) -> None:
    def plan_progress(completed: int, total: int) -> None:
        with _video_jobs_lock:
            job = _video_jobs.get(job_id)
            if job is not None:
                job["status"] = "planning"
                job["completed_steps"] = completed
                job["total_steps"] = total

    def render_progress(completed: int, total: int) -> None:
        with _video_jobs_lock:
            job = _video_jobs.get(job_id)
            if job is not None:
                job["status"] = "rendering"
                job["completed_steps"] = completed
                job["total_steps"] = total

    try:
        scenes, plan_warning = generate_video_plan(
            project,
            llm_client=llm_client,
            requested_scene_count=requested_scene_count,
            progress_callback=plan_progress,
        )
        video_path, render_warning = render_video(
            scenes,
            project["project_name"],
            project_id=project_id,
            progress_callback=render_progress,
        )
        warning = " ".join(w for w in (plan_warning, render_warning) if w) or None

        project["last_video"] = {"video_path": str(video_path)}

        result = VideoResponse(
            project_id=project_id,
            scene_count=len(scenes),
            video_url=f"/api/projects/{project_id}/video/download",
            warning=warning,
        )
        with _video_jobs_lock:
            job = _video_jobs.get(job_id)
            if job is not None:
                job["status"] = "done"
                job["result"] = result
    except Exception as exc:  # noqa: BLE001 - surface any failure to the poller instead of losing it
        with _video_jobs_lock:
            job = _video_jobs.get(job_id)
            if job is not None:
                job["status"] = "error"
                job["error"] = str(exc)


@app.post("/api/projects/{project_id}/video/start", response_model=VideoJobStartResponse)
def start_project_video(project_id: str, request: VideoRequest = VideoRequest()):
    """Kicks off explainer-video generation (LLM scene planning, then Manim
    + ffmpeg rendering) in a background thread. Poll /video/status/{job_id}
    for progress — this can take a while (each scene is a real Manim render
    plus a TTS call), so there's no synchronous variant."""
    project = get_project(project_id)  # 404s early if the project doesn't exist
    llm_client = _get_llm_client() if request.use_llm else None

    job_id = str(uuid.uuid4())
    with _video_jobs_lock:
        _video_jobs[job_id] = {
            "status": "queued",
            "completed_steps": 0,
            "total_steps": 0,
            "result": None,
            "error": None,
        }

    thread = threading.Thread(
        target=_run_video_job,
        args=(job_id, project_id, project, llm_client, request.scene_count),
        daemon=True,
    )
    thread.start()

    return VideoJobStartResponse(job_id=job_id, status="queued")


@app.get("/api/projects/{project_id}/video/status/{job_id}", response_model=VideoJobStatusResponse)
def get_video_job_status(project_id: str, job_id: str):
    with _video_jobs_lock:
        job = _video_jobs.get(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown video job_id '{job_id}'.")

    return VideoJobStatusResponse(
        job_id=job_id,
        status=job["status"],
        completed_steps=job["completed_steps"],
        total_steps=job["total_steps"],
        result=job["result"],
        error=job["error"],
    )


@app.get("/api/projects/{project_id}/video/download")
def download_project_video(project_id: str):
    project = get_project(project_id)
    last_video = project.get("last_video")

    if not last_video or not last_video.get("video_path"):
        raise HTTPException(status_code=404, detail="No video has been generated for this project yet.")

    file_path = Path(last_video["video_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Generated video is no longer on disk.")

    return FileResponse(path=file_path, media_type="video/mp4", filename=file_path.name)
