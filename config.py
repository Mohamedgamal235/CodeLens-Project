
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


# ── OFFLINE MODE (air-gapped — use this) ──
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:14b-instruct-q5_K_M")
OLLAMA_REASONING_MODEL = os.getenv("OLLAMA_REASONING_MODEL", "deepseek-r1:14b-qwen-distill-q4_K_M")
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "local")
EMBEDDING_MODEL_PATH = os.getenv("EMBEDDING_MODEL_PATH", "./models/nomic-embed-text-v1.5")
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", "768"))
CHROMA_MODE = os.getenv("CHROMA_MODE", "embedded")  # no server needed
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")
NETWORK_MODE = os.getenv("NETWORK_MODE", "air-gapped")  # disables all outbound calls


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
    llm_provider: str = "ollama"
    kaggle_base_url: str = ""
    chat_max_tokens: int = 2200
    # A single Kaggle GPU (T4, ~14.6GB usable) hosting a 7B model has almost
    # no VRAM headroom left over for KV-cache/activations (see kaggle_client
    # docstring). Firing several slide-batch LLM calls at it in parallel is
    # what was causing "CUDA out of memory" errors, since each concurrent
    # generate() call needs its own KV-cache allocation on top of the model
    # weights that already occupy nearly the whole GPU. Keep this low (1-2)
    # for the Kaggle backend; a beefier remote API can use more.
    kaggle_max_concurrent_batches: int = 1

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
        top_k_chunks=int(os.getenv("TOP_K_CHUNKS", "14")),
        embedding_model=EMBEDDING_MODEL_PATH,
        remote_llm_url=os.getenv("CODELENS_REMOTE_LLM_URL", OLLAMA_BASE_URL),
        remote_llm_api_key=os.getenv("CODELENS_REMOTE_LLM_API_KEY", ""),
        llm_timeout=int(os.getenv("CODELENS_LLM_TIMEOUT", "240")),
        chat_max_tokens=int(os.getenv("CODELENS_CHAT_MAX_TOKENS", "2200")),
        llm_provider=os.getenv("LLM_PROVIDER", "ollama"),
        kaggle_base_url=os.getenv("KAGGLE_BASE_URL", ""),
        kaggle_max_concurrent_batches=int(os.getenv("KAGGLE_MAX_CONCURRENT_BATCHES", "1")),
    )

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.projects_dir.mkdir(parents=True, exist_ok=True)
    settings.generated_slides_dir.mkdir(parents=True, exist_ok=True)

    return settings
