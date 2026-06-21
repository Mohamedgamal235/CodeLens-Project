from pathlib import Path


class Settings:
    APP_NAME: str = "CodeLens Backend"

    BASE_DIR: Path = Path(__file__).resolve().parents[2]

    STORAGE_DIR: Path = BASE_DIR / "storage"
    PROJECTS_DIR: Path = STORAGE_DIR / "projects"

    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'codelens.db'}"

    MAX_FILE_SIZE_MB: int = 10

    IGNORED_DIRS = {
        ".git",
        ".idea",
        ".vscode",
        "__pycache__",
        "node_modules",
        "venv",
        ".venv",
        "env",
        "dist",
        "build",
        "target",
        "bin",
        "obj",
        ".next",
        ".pytest_cache",
    }

    IGNORED_FILES = {
        ".DS_Store",
        "Thumbs.db",
    }


settings = Settings()