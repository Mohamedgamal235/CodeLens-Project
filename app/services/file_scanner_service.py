from pathlib import Path
from typing import Dict, List

from app.core.config import settings
from app.services.manifest_service import ManifestService


class FileScannerService:
    def __init__(self):
        self.manifest_service = ManifestService()

    def should_ignore(self, relative_path: Path) -> bool:
        if any(part in settings.IGNORED_DIRS for part in relative_path.parts):
            return True
        if relative_path.name in settings.IGNORED_FILES:
            return True
        return False

    def is_supported_file(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in settings.SUPPORTED_EXTENSIONS

    def read_text_file(self, file_path: Path) -> str:
        encodings = ["utf-8", "utf-8-sig", "latin-1"]

        for encoding in encodings:
            try:
                return file_path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
            except OSError:
                return ""

        return ""

    def scan_files(self, source_dir: Path) -> List[Dict]:
        files = []

        for file_path in source_dir.rglob("*"):
            if not file_path.is_file():
                continue

            relative_path = file_path.relative_to(source_dir)
            if self.should_ignore(relative_path):
                continue

            if not self.is_supported_file(file_path):
                continue

            content = self.read_text_file(file_path)
            if not content.strip():
                continue

            files.append({
                "absolute_path": str(file_path),
                "relative_path": str(relative_path).replace("\\", "/"),
                "extension": file_path.suffix.lower(),
                "language": self.manifest_service.detect_language(file_path),
                "size_bytes": file_path.stat().st_size,
                "content": content,
            })

        files.sort(key=lambda item: item["relative_path"])
        return files
