from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.project import Project, ProjectFile


class ProjectRepository:
    def create_project(self, db: Session, project: Project) -> Project:
        db.add(project)
        db.commit()
        db.refresh(project)
        return project

    def add_project_files(self, db: Session, project_files: List[ProjectFile]) -> List[ProjectFile]:
        if not project_files:
            return []
        db.add_all(project_files)
        db.commit()
        for item in project_files:
            db.refresh(item)
        return project_files

    def replace_project_files(self, db: Session, project_id: str, project_files: List[ProjectFile]) -> List[ProjectFile]:
        db.query(ProjectFile).filter(ProjectFile.project_id == project_id).delete()
        db.commit()
        return self.add_project_files(db, project_files)

    def get_project_by_id(self, db: Session, project_id: str) -> Optional[Project]:
        return db.query(Project).filter(Project.id == project_id).first()

    def get_project_files(self, db: Session, project_id: str) -> List[ProjectFile]:
        return (
            db.query(ProjectFile)
            .filter(ProjectFile.project_id == project_id)
            .order_by(ProjectFile.relative_path.asc())
            .all()
        )

    def update_project_manifest_summary(
        self,
        db: Session,
        project_id: str,
        total_files: int,
        total_size_bytes: int,
        manifest_path: str,
        status: str,
    ) -> Optional[Project]:
        project = self.get_project_by_id(db, project_id)
        if project is None:
            return None

        project.total_files = total_files
        project.total_size_bytes = total_size_bytes
        project.manifest_path = manifest_path
        project.status = status
        project.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(project)
        return project

    def update_analysis_summary(
        self,
        db: Session,
        project_id: str,
        analysis_status: str,
        outputs_path: str,
        total_symbols: int,
        total_chunks: int,
        total_graph_nodes: int,
        total_graph_edges: int,
    ) -> Optional[Project]:
        project = self.get_project_by_id(db, project_id)
        if project is None:
            return None

        project.analysis_status = analysis_status
        project.outputs_path = outputs_path
        project.total_symbols = total_symbols
        project.total_chunks = total_chunks
        project.total_graph_nodes = total_graph_nodes
        project.total_graph_edges = total_graph_edges
        project.updated_at = datetime.utcnow()

        db.commit()
        db.refresh(project)
        return project

    def set_analysis_status(self, db: Session, project_id: str, status: str) -> Optional[Project]:
        project = self.get_project_by_id(db, project_id)
        if project is None:
            return None
        project.analysis_status = status
        project.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(project)
        return project
