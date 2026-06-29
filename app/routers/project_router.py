from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.project_schema import (
    GithubImportRequest,
    ProjectDetailsResponse,
    ProjectFileResponse,
    ProjectResponse,
    UploadProjectResponse,
)
from app.services.project_service import ProjectService


router = APIRouter(prefix="/api/projects", tags=["Projects"])
project_service = ProjectService()


def build_upload_response(project, analysis=None) -> UploadProjectResponse:
    return UploadProjectResponse(
        project_id=project.id,
        name=project.name,
        source_type=project.source_type,
        status=project.status,
        analysis_status=project.analysis_status,
        total_files=project.total_files,
        total_size_bytes=project.total_size_bytes,
        manifest_url=f"/api/projects/{project.id}/manifest",
        files_url=f"/api/projects/{project.id}/files",
        analysis=analysis,
    )


@router.post("/upload", response_model=UploadProjectResponse)
async def upload_project(
    files: List[UploadFile] = File(...),
    project_name: Optional[str] = Form(default=None),
    auto_analyze: bool = Form(default=True),
    db: Session = Depends(get_db),
):
    project, analysis = await project_service.upload_project(
        db=db,
        files=files,
        project_name=project_name,
        auto_analyze=auto_analyze,
    )
    return build_upload_response(project, analysis)


@router.post("/import-github", response_model=UploadProjectResponse)
def import_github_project(
    request: GithubImportRequest,
    db: Session = Depends(get_db),
):
    project, analysis = project_service.import_github_project(
        db=db,
        repo_url=request.repo_url,
        project_name=request.project_name,
        auto_analyze=request.auto_analyze,
    )
    return build_upload_response(project, analysis)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_project(db, project_id)


@router.get("/{project_id}/details", response_model=ProjectDetailsResponse)
def get_project_details(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_project(db, project_id)


@router.get("/{project_id}/files", response_model=List[ProjectFileResponse])
def get_project_files(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_project_files(db, project_id)


@router.get("/{project_id}/manifest")
def get_project_manifest(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_manifest(db, project_id)


@router.get("/{project_id}/status")
def get_project_status(project_id: str, db: Session = Depends(get_db)):
    project = project_service.get_project(db, project_id)
    return {
        "project_id": project.id,
        "status": project.status,
        "analysis_status": project.analysis_status,
        "total_files": project.total_files,
        "total_size_bytes": project.total_size_bytes,
        "total_symbols": project.total_symbols,
        "total_chunks": project.total_chunks,
        "total_graph_nodes": project.total_graph_nodes,
        "total_graph_edges": project.total_graph_edges,
    }


@router.get("/{project_id}/download/manifest")
def download_manifest(project_id: str, db: Session = Depends(get_db)):
    manifest_path = project_service.get_manifest_file_path(db, project_id)
    return FileResponse(
        path=manifest_path,
        filename="manifest.json",
        media_type="application/json",
    )
