import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parents[2]
if load_dotenv:
    load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "y", "on"}


class Settings:
    APP_NAME: str = "CodeLens Local RAG + Kaggle LLM + Slides"
    VERSION: str = "2.0.0"

    BASE_DIR: Path = BASE_DIR

    STORAGE_DIR: Path = BASE_DIR / "storage"
    PROJECTS_DIR: Path = STORAGE_DIR / "projects"
    SAMPLE_REPOS_DIR: Path = BASE_DIR / "sample_repos"

    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'codelens.db'}"

    MAX_UPLOAD_FILE_SIZE_MB: int = 50
    GIT_CLONE_TIMEOUT_SECONDS: int = 240

    IGNORED_DIRS = {
        ".git", ".idea", ".vscode", "__pycache__", "node_modules",
        "venv", ".venv", "env", "dist", "build", "target", "bin", "obj",
        ".next", ".pytest_cache", "coverage", ".mypy_cache", ".ruff_cache",
    }

    IGNORED_FILES = {
        ".DS_Store", "Thumbs.db", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    }

    # Local RAG settings. This runs on your laptop.
    EMBEDDING_MODEL_NAME: str = os.getenv(
        "CODELENS_EMBEDDING_MODEL",
        "sentence-transformers/all-MiniLM-L6-v2",
    )

    # LLM_PROVIDER options:
    # none   => retrieval-only local answer, no model needed.
    # remote => local app sends retrieved context + question to Kaggle/ngrok LLM server.
    LLM_PROVIDER: str = os.getenv("CODELENS_LLM_PROVIDER", "none").strip().lower()
    REMOTE_LLM_URL: str = os.getenv("CODELENS_REMOTE_LLM_URL", "").strip().rstrip("/")
    REMOTE_LLM_API_KEY: str = os.getenv("CODELENS_REMOTE_LLM_API_KEY", "").strip()
    REMOTE_LLM_TIMEOUT_SECONDS: int = int(os.getenv("CODELENS_REMOTE_LLM_TIMEOUT_SECONDS", "180"))

    LLM_MODEL_NAME: str = os.getenv("CODELENS_LLM_MODEL", "remote-kaggle-llm")
    LLM_MAX_NEW_TOKENS: int = int(os.getenv("CODELENS_LLM_MAX_NEW_TOKENS", "512"))
    LLM_MAX_CONTEXT_CHARS: int = int(os.getenv("CODELENS_LLM_MAX_CONTEXT_CHARS", "9000"))

    # Project Brain settings. The local app chunks every supported source file,
    # then sends batches of code chunks to the remote Kaggle LLM to build a global
    # project understanding used by chat and slides.
    PROJECT_BRAIN_BATCH_CHARS: int = int(os.getenv("CODELENS_PROJECT_BRAIN_BATCH_CHARS", "8500"))
    PROJECT_BRAIN_BATCH_OUTPUT_TOKENS: int = int(os.getenv("CODELENS_PROJECT_BRAIN_BATCH_OUTPUT_TOKENS", "700"))
    PROJECT_BRAIN_FINAL_OUTPUT_TOKENS: int = int(os.getenv("CODELENS_PROJECT_BRAIN_FINAL_OUTPUT_TOKENS", "1400"))

    SUPPORTED_EXTENSIONS = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".cs",
        ".cpp", ".c", ".h", ".hpp", ".html", ".css", ".scss",
        ".json", ".xml", ".yaml", ".yml", ".md", ".sql", ".php",
        ".go", ".rs", ".rb", ".kt", ".swift", ".dart",
    }


settings = Settings()
settings.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
