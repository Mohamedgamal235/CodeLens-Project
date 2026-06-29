import json
from pathlib import Path
from typing import List, Optional

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectFile
from app.repositories.project_repository import ProjectRepository
from app.services.analysis_service import AnalysisService
from app.services.github_service import GithubService
from app.services.manifest_service import ManifestService
from app.services.storage_service import StorageService


class ProjectService:
    def __init__(self):
        self.storage_service = StorageService()
        self.manifest_service = ManifestService()
        self.github_service = GithubService()
        self.analysis_service = AnalysisService()
        self.project_repository = ProjectRepository()

    async def upload_project(
        self,
        db: Session,
        files: List[UploadFile],
        project_name: Optional[str],
        auto_analyze: bool = True,
    ) -> tuple[Project, Optional[dict]]:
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
            source_type=upload_result["source_type"],
            original_filename=upload_result["original_filename"],
            repo_url=None,
            status="created",
            analysis_status="not_started",
            storage_path=str(folders["project_root"]),
            source_path=str(folders["source_dir"]),
            outputs_path=str(folders["outputs_dir"]),
        )
        self.project_repository.create_project(db, project)

        project = self._build_manifest_and_files(
            db=db,
            project=project,
            source_type=upload_result["source_type"],
            folders=folders,
        )

        analysis = None
        if auto_analyze:
            analysis = self.run_project_analysis(db, project.id)
            project = self.get_project(db, project.id)

        return project, analysis

    def import_github_project(
        self,
        db: Session,
        repo_url: str,
        project_name: Optional[str],
        auto_analyze: bool = True,
    ) -> tuple[Project, Optional[dict]]:
        project_id = self.storage_service.create_project_id()
        folders = self.storage_service.create_project_folders(project_id)

        self.github_service.clone_public_repo(repo_url, folders["source_dir"])

        if not project_name:
            project_name = self._infer_project_name_from_github_url(repo_url) or f"project-{project_id[:8]}"

        project = Project(
            id=project_id,
            name=project_name,
            source_type="github",
            original_filename=None,
            repo_url=repo_url,
            status="created",
            analysis_status="not_started",
            storage_path=str(folders["project_root"]),
            source_path=str(folders["source_dir"]),
            outputs_path=str(folders["outputs_dir"]),
        )
        self.project_repository.create_project(db, project)

        project = self._build_manifest_and_files(
            db=db,
            project=project,
            source_type="github",
            folders=folders,
        )

        analysis = None
        if auto_analyze:
            analysis = self.run_project_analysis(db, project.id)
            project = self.get_project(db, project.id)

        return project, analysis

    def run_project_analysis(self, db: Session, project_id: str) -> dict:
        project = self.get_project(db, project_id)
        self.project_repository.set_analysis_status(db, project_id, "running")

        try:
            analysis = self.analysis_service.run_analysis(
                project_id=project.id,
                source_dir=Path(project.source_path),
                outputs_dir=Path(project.outputs_path or Path(project.storage_path) / "outputs"),
            )
        except Exception:
            self.project_repository.set_analysis_status(db, project_id, "failed")
            raise

        self.project_repository.update_analysis_summary(
            db=db,
            project_id=project.id,
            analysis_status="completed",
            outputs_path=analysis["outputs_dir"],
            total_symbols=analysis["total_symbols"],
            total_chunks=analysis["total_chunks"],
            total_graph_nodes=analysis["total_graph_nodes"],
            total_graph_edges=analysis["total_graph_edges"],
        )

        return analysis

    def get_project(self, db: Session, project_id: str) -> Project:
        project = self.project_repository.get_project_by_id(db, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return project

    def get_project_files(self, db: Session, project_id: str):
        project = self.get_project(db, project_id)
        return self.project_repository.get_project_files(db, project.id)

    def get_manifest(self, db: Session, project_id: str):
        manifest_path = self.get_manifest_file_path(db, project_id)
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

    def get_output_json(self, db: Session, project_id: str, output_name: str):
        project = self.get_project(db, project_id)
        outputs_path = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        return self.analysis_service.read_output_json(outputs_path, output_name)

    def get_output_file_path(self, db: Session, project_id: str, output_name: str) -> Path:
        project = self.get_project(db, project_id)
        outputs_path = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        return self.analysis_service.get_output_file(outputs_path, output_name)

    def _build_manifest_and_files(self, db: Session, project: Project, source_type: str, folders: dict) -> Project:
        manifest_path = folders["project_root"] / "manifest.json"
        manifest = self.manifest_service.write_manifest(
            project_id=project.id,
            project_name=project.name,
            source_type=source_type,
            source_dir=folders["source_dir"],
            manifest_path=manifest_path,
        )

        project_files = [
            ProjectFile(
                project_id=project.id,
                relative_path=file_item["relative_path"],
                extension=file_item["extension"],
                language=file_item["language"],
                size_bytes=file_item["size_bytes"],
                is_binary=file_item["is_binary"],
            )
            for file_item in manifest["files"]
        ]
        self.project_repository.replace_project_files(db, project.id, project_files)

        updated_project = self.project_repository.update_project_manifest_summary(
            db=db,
            project_id=project.id,
            total_files=manifest["total_files"],
            total_size_bytes=manifest["total_size_bytes"],
            manifest_path=str(manifest_path),
            status="uploaded" if source_type in {"zip", "files"} else "imported",
        )

        return updated_project

    def _infer_project_name_from_github_url(self, repo_url: str) -> Optional[str]:
        clean_url = repo_url.rstrip("/")
        repo_name = clean_url.split("/")[-1]
        if repo_name.endswith(".git"):
            repo_name = repo_name[:-4]
        return repo_name or None
