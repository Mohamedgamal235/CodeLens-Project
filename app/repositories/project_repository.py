from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.project import Project, ProjectFile


class ProjectRepository:
    def create_project(self, db: Session, project: Project) -> Project:
        db.add(project)
        db.commit()
        db.refresh(project)
        return project

    def add_project_files(
        self,
        db: Session,
        project_files: List[ProjectFile]
    ) -> List[ProjectFile]:
        db.add_all(project_files)
        db.commit()

        for project_file in project_files:
            db.refresh(project_file)

        return project_files

    def get_project_by_id(
        self,
        db: Session,
        project_id: str
    ) -> Optional[Project]:
        return db.query(Project).filter(Project.id == project_id).first()

    def get_project_files(
        self,
        db: Session,
        project_id: str
    ) -> List[ProjectFile]:
        return (
            db.query(ProjectFile)
            .filter(ProjectFile.project_id == project_id)
            .order_by(ProjectFile.relative_path.asc())
            .all()
        )

    def update_project_summary(
        self,
        db: Session,
        project_id: str,
        total_files: int,
        total_size_bytes: int,
        manifest_path: str,
        status: str = "uploaded"
    ) -> Optional[Project]:
        project = self.get_project_by_id(db, project_id)

        if project is None:
            return None

        project.total_files = total_files
        project.total_size_bytes = total_size_bytes
        project.manifest_path = manifest_path
        project.status = status

        db.commit()
        db.refresh(project)

        return project