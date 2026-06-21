from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.project_schema import (
    ProjectDetailsResponse,
    ProjectFileResponse,
    ProjectResponse,
    UploadProjectResponse,
)
from app.services.project_service import ProjectService


router = APIRouter(
    prefix="/api/projects",
    tags=["Projects"]
)

project_service = ProjectService()


@router.post("/upload", response_model=UploadProjectResponse)
async def upload_project(
    files: List[UploadFile] = File(...),
    project_name: Optional[str] = Form(default=None),
    db: Session = Depends(get_db)
):
    project = await project_service.upload_project(
        db=db,
        files=files,
        project_name=project_name
    )

    return UploadProjectResponse(
        project_id=project.id,
        name=project.name,
        upload_type=project.upload_type,
        status=project.status,
        total_files=project.total_files,
        total_size_bytes=project.total_size_bytes,
        manifest_url=f"/api/projects/{project.id}/manifest",
        files_url=f"/api/projects/{project.id}/files",
    )


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    db: Session = Depends(get_db)
):
    return project_service.get_project(db, project_id)


@router.get("/{project_id}/details", response_model=ProjectDetailsResponse)
def get_project_details(
    project_id: str,
    db: Session = Depends(get_db)
):
    return project_service.get_project(db, project_id)


@router.get("/{project_id}/files", response_model=List[ProjectFileResponse])
def get_project_files(
    project_id: str,
    db: Session = Depends(get_db)
):
    return project_service.get_project_files(db, project_id)


@router.get("/{project_id}/manifest")
def get_project_manifest(
    project_id: str,
    db: Session = Depends(get_db)
):
    return project_service.get_manifest(db, project_id)


@router.get("/{project_id}/status")
def get_project_status(
    project_id: str,
    db: Session = Depends(get_db)
):
    project = project_service.get_project(db, project_id)

    return {
        "project_id": project.id,
        "status": project.status,
        "total_files": project.total_files,
        "total_size_bytes": project.total_size_bytes,
    }


@router.get("/{project_id}/download/manifest")
def download_manifest(
    project_id: str,
    db: Session = Depends(get_db)
):
    manifest_path = project_service.get_manifest_file_path(db, project_id)

    return FileResponse(
        path=manifest_path,
        filename="manifest.json",
        media_type="application/json"
    )