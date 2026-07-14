from pathlib import Path
import re
import shutil
import subprocess
import uuid
from typing import Tuple

from ingestion import create_project_workspace


GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/[\w.-]+/[\w.-]+/?(?:\.git)?$"
)


def _normalize_github_url(repo_url: str) -> str:
    repo_url = repo_url.strip()

    if repo_url.endswith("/"):
        repo_url = repo_url[:-1]

    if not GITHUB_URL_PATTERN.match(repo_url):
        raise ValueError(
            "Invalid GitHub URL. Use a public repo URL like https://github.com/user/repo"
        )

    if repo_url.endswith(".git"):
        return repo_url

    return repo_url + ".git"


def _repo_name_from_url(repo_url: str) -> str:
    clean = repo_url.rstrip("/")
    if clean.endswith(".git"):
        clean = clean[:-4]
    return clean.split("/")[-1]


def clone_github_repo(repo_url: str, project_id: str = "") -> Tuple[Path, str]:
    """
    Clone a public GitHub repository into a fresh project workspace.

    Returns (workspace_path, project_id). If project_id isn't supplied, one
    is generated so callers (e.g. the API layer) can key their project store
    and the vector-store collection with the same id used on disk.

    NOTE (bug fix): the previous version called
    `create_project_workspace(repo_name)` with a single argument, but
    `ingestion.create_project_workspace(source_name, project_id)` requires
    two — every GitHub import raised a TypeError before reaching git clone.
    """
    normalized_url = _normalize_github_url(repo_url)

    if shutil.which("git") is None:
        raise RuntimeError("Git is not installed or not available in PATH.")

    repo_name = _repo_name_from_url(normalized_url)
    project_id = project_id or uuid.uuid4().hex[:12]
    workspace = create_project_workspace(repo_name, project_id)

    cmd = [
        "git",
        "clone",
        "--depth",
        "1",
        normalized_url,
        str(workspace),
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=180,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Failed to clone repository. Make sure it is public.\n"
            f"Git error: {result.stderr.strip()}"
        )

    git_dir = workspace / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir, ignore_errors=True)

    return workspace, project_id
