from pathlib import Path
from typing import Dict, List, Any

from core.config import (
    get_settings,
    IGNORED_DIRS,
    IGNORED_FILES,
    TEXT_EXTENSIONS,
    EXTENSION_LANGUAGE,
)


def should_skip(path: Path) -> bool:
    if any(part in IGNORED_DIRS for part in path.parts):
        return True

    if path.name in IGNORED_FILES:
        return True

    return False


def detect_language(path: Path) -> str:
    return EXTENSION_LANGUAGE.get(path.suffix.lower(), "Unknown")


def read_text_file(path: Path, max_bytes: int) -> str:
    try:
        if path.stat().st_size > max_bytes:
            return ""
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def scan_project(project_path: Path) -> List[Dict[str, Any]]:
    settings = get_settings()
    project_path = Path(project_path)

    files: List[Dict[str, Any]] = []

    for path in project_path.rglob("*"):
        if not path.is_file():
            continue

        relative_path = path.relative_to(project_path)

        if should_skip(relative_path):
            continue

        suffix = path.suffix.lower()
        size_bytes = path.stat().st_size
        is_text = suffix in TEXT_EXTENSIONS

        content = ""
        if is_text:
            content = read_text_file(path, settings.max_file_read_bytes)

        line_count = content.count("\n") + 1 if content else 0

        files.append(
            {
                "path": relative_path.as_posix(),
                "absolute_path": str(path),
                "extension": suffix,
                "language": detect_language(path),
                "size_bytes": size_bytes,
                "is_text": is_text,
                "was_read": bool(content),
                "line_count": line_count,
                "content": content,
            }
        )

    files.sort(key=lambda item: item["path"])
    return files
