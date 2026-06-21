import json
from pathlib import Path
from typing import Dict, List

from app.core.config import settings


class ManifestService:
    EXTENSION_LANGUAGE_MAP = {
        ".py": "Python",
        ".js": "JavaScript",
        ".jsx": "JavaScript React",
        ".ts": "TypeScript",
        ".tsx": "TypeScript React",
        ".java": "Java",
        ".cs": "C#",
        ".cpp": "C++",
        ".c": "C",
        ".h": "C/C++ Header",
        ".hpp": "C++ Header",
        ".html": "HTML",
        ".css": "CSS",
        ".scss": "SCSS",
        ".json": "JSON",
        ".xml": "XML",
        ".yaml": "YAML",
        ".yml": "YAML",
        ".md": "Markdown",
        ".sql": "SQL",
        ".php": "PHP",
        ".go": "Go",
        ".rs": "Rust",
        ".rb": "Ruby",
        ".kt": "Kotlin",
        ".swift": "Swift",
        ".dart": "Dart",
    }

    def should_ignore_path(self, path: Path) -> bool:
        parts = set(path.parts)

        if parts.intersection(settings.IGNORED_DIRS):
            return True

        if path.name in settings.IGNORED_FILES:
            return True

        return False

    def detect_language(self, file_path: Path) -> str:
        extension = file_path.suffix.lower()
        return self.EXTENSION_LANGUAGE_MAP.get(extension, "Unknown")

    def is_binary_file(self, file_path: Path) -> bool:
        try:
            with file_path.open("rb") as file:
                chunk = file.read(2048)

            if b"\0" in chunk:
                return True

            try:
                chunk.decode("utf-8")
                return False
            except UnicodeDecodeError:
                return True

        except OSError:
            return True

    def scan_source_files(self, source_dir: Path) -> Dict:
        files: List[Dict] = []
        total_size_bytes = 0

        for file_path in source_dir.rglob("*"):
            if not file_path.is_file():
                continue

            relative_path_obj = file_path.relative_to(source_dir)

            if self.should_ignore_path(relative_path_obj):
                continue

            size_bytes = file_path.stat().st_size
            total_size_bytes += size_bytes

            is_binary = self.is_binary_file(file_path)
            extension = file_path.suffix.lower()
            language = self.detect_language(file_path)

            files.append({
                "relative_path": str(relative_path_obj).replace("\\", "/"),
                "extension": extension,
                "language": language,
                "size_bytes": size_bytes,
                "is_binary": is_binary,
            })

        files.sort(key=lambda item: item["relative_path"])

        return {
            "total_files": len(files),
            "total_size_bytes": total_size_bytes,
            "files": files,
        }

    def write_manifest(
        self,
        project_id: str,
        project_name: str,
        source_dir: Path,
        manifest_path: Path
    ) -> Dict:
        scan_result = self.scan_source_files(source_dir)

        manifest = {
            "project_id": project_id,
            "project_name": project_name,
            "total_files": scan_result["total_files"],
            "total_size_bytes": scan_result["total_size_bytes"],
            "files": scan_result["files"],
        }

        manifest_path.parent.mkdir(parents=True, exist_ok=True)

        with manifest_path.open("w", encoding="utf-8") as file:
            json.dump(manifest, file, ensure_ascii=False, indent=2)

        return manifest