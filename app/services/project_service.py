import json
from pathlib import Path
from typing import List

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectFile
from app.repositories.project_repository import ProjectRepository
from app.services.manifest_service import ManifestService
from app.services.storage_service import StorageService


class ProjectService:
    def __init__(self):
        self.storage_service = StorageService()
        self.manifest_service = ManifestService()
        self.project_repository = ProjectRepository()

    async def upload_project(
        self,
        db: Session,
        files: List[UploadFile],
        project_name: str | None
    ):
        project_id = self.storage_service.create_project_id()

        folders = self.storage_service.create_project_folders(project_id)

        upload_result = await self.storage_service.save_uploaded_files(
            files=files,
            original_dir=folders["original_dir"],
            source_dir=folders["source_dir"],
        )

        if not project_name:
            if upload_result["original_filename"]:
                project_name = Path(upload_result["original_filename"]).stem
            else:
                project_name = f"project-{project_id[:8]}"

        project = Project(
            id=project_id,
            name=project_name,
            original_filename=upload_result["original_filename"],
            upload_type=upload_result["upload_type"],
            status="uploading",
            storage_path=str(folders["project_root"]),
        )

        self.project_repository.create_project(db, project)

        manifest_path = folders["project_root"] / "manifest.json"

        manifest = self.manifest_service.write_manifest(
            project_id=project_id,
            project_name=project_name,
            source_dir=folders["source_dir"],
            manifest_path=manifest_path,
        )

        project_files = [
            ProjectFile(
                project_id=project_id,
                relative_path=file_item["relative_path"],
                extension=file_item["extension"],
                language=file_item["language"],
                size_bytes=file_item["size_bytes"],
                is_binary=file_item["is_binary"],
            )
            for file_item in manifest["files"]
        ]

        self.project_repository.add_project_files(db, project_files)

        updated_project = self.project_repository.update_project_summary(
            db=db,
            project_id=project_id,
            total_files=manifest["total_files"],
            total_size_bytes=manifest["total_size_bytes"],
            manifest_path=str(manifest_path),
            status="uploaded",
        )

        return updated_project

    def get_project(self, db: Session, project_id: str):
        project = self.project_repository.get_project_by_id(db, project_id)

        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")

        return project

    def get_project_files(self, db: Session, project_id: str):
        project = self.get_project(db, project_id)
        return self.project_repository.get_project_files(db, project.id)

    def get_manifest(self, db: Session, project_id: str):
        project = self.get_project(db, project_id)

        if not project.manifest_path:
            raise HTTPException(status_code=404, detail="Manifest not found.")

        manifest_path = Path(project.manifest_path)

        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="Manifest file missing.")

        with manifest_path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def get_manifest_file_path(self, db: Session, project_id: str) -> Path:
        project = self.get_project(db, project_id)

        if not project.manifest_path:
            raise HTTPException(status_code=404, detail="Manifest not found.")

        manifest_path = Path(project.manifest_path)

        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="Manifest file missing.")

        return manifest_path