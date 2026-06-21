from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Boolean
from sqlalchemy.orm import relationship

from app.db.database import Base


class Project(Base):
    __tablename__ = "projects"

    id = Column(String, primary_key=True, index=True)

    name = Column(String, nullable=False)
    original_filename = Column(String, nullable=True)

    upload_type = Column(String, nullable=False)  # zip / files
    status = Column(String, nullable=False, default="uploaded")

    storage_path = Column(String, nullable=False)
    manifest_path = Column(String, nullable=True)

    total_files = Column(Integer, default=0)
    total_size_bytes = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    files = relationship(
        "ProjectFile",
        back_populates="project",
        cascade="all, delete-orphan"
    )


class ProjectFile(Base):
    __tablename__ = "project_files"

    id = Column(Integer, primary_key=True, index=True)

    project_id = Column(String, ForeignKey("projects.id"), nullable=False)

    relative_path = Column(String, nullable=False)
    extension = Column(String, nullable=True)
    language = Column(String, nullable=True)

    size_bytes = Column(Integer, default=0)
    is_binary = Column(Boolean, default=False)

    created_at = Column(DateTime, default=datetime.utcnow)

    project = relationship("Project", back_populates="files")