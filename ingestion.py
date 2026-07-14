from pathlib import Path
import shutil
import uuid
import zipfile
from typing import Optional

from config import get_settings, IGNORED_DIRS, IGNORED_FILES
def _clean_name(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name)
    return safe.strip("._") or "project"


def create_project_workspace(source_name: str, project_id: str) -> Path:
    settings = get_settings()
    workspace_name = f"{_clean_name(source_name)}_{project_id}"
    workspace = settings.projects_dir / workspace_name
    workspace.mkdir(parents=True, exist_ok=False)
    return workspace


def is_ignored_path(path: Path) -> bool:
    parts = set(path.parts)
    if parts.intersection(IGNORED_DIRS):
        return True

    if path.name in IGNORED_FILES:
        return True

    return False


def _is_safe_zip_member(member_name: str, destination: Path) -> bool:
    target_path = (destination / member_name).resolve()
    destination_resolved = destination.resolve()
    return str(target_path).startswith(str(destination_resolved))


def safe_extract_zip(zip_path: Path, destination: Path) -> None:
    settings = get_settings()
    total_size = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()

        for info in members:
            member_name = info.filename

            if not member_name or member_name.endswith("/"):
                continue

            member_path = Path(member_name)

            if member_path.is_absolute():
                continue

            if ".." in member_path.parts:
                continue

            if is_ignored_path(member_path):
                continue

            if not _is_safe_zip_member(member_name, destination):
                continue

            total_size += info.file_size
            if total_size > settings.max_project_size_bytes:
                raise ValueError(
                    f"Project is too large. Max allowed size is {settings.max_project_size_mb} MB."
                )

            target_path = destination / member_path
            target_path.parent.mkdir(parents=True, exist_ok=True)

            with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                shutil.copyfileobj(src, dst)


def save_uploaded_zip(zip_bytes: bytes, original_filename: str, project_id: str) -> Path:
    if not original_filename.lower().endswith(".zip"):
        raise ValueError("Only .zip files are supported.")

    workspace = create_project_workspace(Path(original_filename).stem, project_id)

    raw_zip_path = workspace / "_uploaded_project.zip"
    raw_zip_path.write_bytes(zip_bytes)

    extract_dir = workspace / "source"
    extract_dir.mkdir(parents=True, exist_ok=True)

    try:
        safe_extract_zip(raw_zip_path, extract_dir)
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

    try:
        raw_zip_path.unlink()
    except OSError:
        pass

    return extract_dir


def delete_project(project_path: Optional[Path]) -> None:
    if not project_path:
        return

    path = Path(project_path)
    settings = get_settings()

    if settings.projects_dir.resolve() not in path.resolve().parents:
        return

    shutil.rmtree(path, ignore_errors=True)
