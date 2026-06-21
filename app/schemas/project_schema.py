from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class ProjectFileResponse(BaseModel):
    id: int
    relative_path: str
    extension: Optional[str]
    language: Optional[str]
    size_bytes: int
    is_binary: bool

    class Config:
        from_attributes = True


class ProjectResponse(BaseModel):
    id: str
    name: str
    original_filename: Optional[str]
    upload_type: str
    status: str
    storage_path: str
    manifest_path: Optional[str]
    total_files: int
    total_size_bytes: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectDetailsResponse(ProjectResponse):
    files: List[ProjectFileResponse] = []


class UploadProjectResponse(BaseModel):
    project_id: str
    name: str
    upload_type: str
    status: str
    total_files: int
    total_size_bytes: int
    manifest_url: str
    files_url: str