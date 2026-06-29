from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.db.database import Base


class Project(Base):
    __tablename__ = "projects"

    id = Column(String, primary_key=True, index=True)

    name = Column(String, nullable=False)
    source_type = Column(String, nullable=False)  # zip / files / github / local_path
    original_filename = Column(String, nullable=True)
    repo_url = Column(String, nullable=True)

    status = Column(String, nullable=False, default="created")
    analysis_status = Column(String, nullable=False, default="not_started")

    storage_path = Column(String, nullable=False)
    source_path = Column(String, nullable=False)
    manifest_path = Column(String, nullable=True)
    outputs_path = Column(String, nullable=True)

    total_files = Column(Integer, default=0)
    total_size_bytes = Column(Integer, default=0)

    total_symbols = Column(Integer, default=0)
    total_chunks = Column(Integer, default=0)
    total_graph_nodes = Column(Integer, default=0)
    total_graph_edges = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    files = relationship(
        "ProjectFile",
        back_populates="project",
        cascade="all, delete-orphan",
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
