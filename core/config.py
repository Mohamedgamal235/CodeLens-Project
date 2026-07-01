from pathlib import Path
from dataclasses import dataclass
import os

from dotenv import load_dotenv


load_dotenv()


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
PROJECTS_DIR = DATA_DIR / "projects"
GENERATED_SLIDES_DIR = DATA_DIR / "generated_slides"


IGNORED_DIRS = {
    ".git",
    ".github",
    ".idea",
    ".vscode",
    ".vs",
    "__pycache__",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "bin",
    "obj",
    "dist",
    "build",
    "target",
    ".next",
    ".nuxt",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".gradle",
    ".dart_tool",
    "packages",
    "storage",
    "uploads",
    "logs",
}

IGNORED_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
}

TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".cs",
    ".java",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".go",
    ".php",
    ".rb",
    ".swift",
    ".kt",
    ".kts",
    ".dart",
    ".rs",
    ".html",
    ".css",
    ".scss",
    ".json",
    ".xml",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".md",
    ".txt",
    ".sql",
    ".sh",
    ".bat",
    ".ps1",
}

EXTENSION_LANGUAGE = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "React JSX",
    ".ts": "TypeScript",
    ".tsx": "React TSX",
    ".cs": "C#",
    ".java": "Java",
    ".cpp": "C++",
    ".c": "C",
    ".h": "C/C++ Header",
    ".hpp": "C++ Header",
    ".go": "Go",
    ".php": "PHP",
    ".rb": "Ruby",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".dart": "Dart",
    ".rs": "Rust",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".json": "JSON",
    ".xml": "XML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".ini": "INI",
    ".md": "Markdown",
    ".txt": "Text",
    ".sql": "SQL",
    ".sh": "Shell",
    ".bat": "Batch",
    ".ps1": "PowerShell",
}


@dataclass(frozen=True)
class AppSettings:
    app_name: str
    root_dir: Path
    data_dir: Path
    projects_dir: Path
    generated_slides_dir: Path
    max_project_size_mb: int
    max_file_read_mb: int
    top_k_chunks: int
    embedding_model: str
    remote_llm_url: str
    remote_llm_api_key: str
    llm_timeout: int

    @property
    def max_project_size_bytes(self) -> int:
        return self.max_project_size_mb * 1024 * 1024

    @property
    def max_file_read_bytes(self) -> int:
        return self.max_file_read_mb * 1024 * 1024


def get_settings() -> AppSettings:
    settings = AppSettings(
        app_name=os.getenv("APP_NAME", "CodeLens Chat"),
        root_dir=ROOT_DIR,
        data_dir=DATA_DIR,
        projects_dir=PROJECTS_DIR,
        generated_slides_dir=GENERATED_SLIDES_DIR,
        max_project_size_mb=int(os.getenv("MAX_PROJECT_SIZE_MB", "100")),
        max_file_read_mb=int(os.getenv("MAX_FILE_READ_MB", "1")),
        top_k_chunks=int(os.getenv("TOP_K_CHUNKS", "8")),
        embedding_model=os.getenv("CODELENS_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2").strip(),
        remote_llm_url=os.getenv("CODELENS_REMOTE_LLM_URL", "").strip(),
        remote_llm_api_key=os.getenv("CODELENS_REMOTE_LLM_API_KEY", "secret123").strip(),
        llm_timeout=int(os.getenv("CODELENS_LLM_TIMEOUT", "240")),
    )

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.projects_dir.mkdir(parents=True, exist_ok=True)
    settings.generated_slides_dir.mkdir(parents=True, exist_ok=True)

    return settings
