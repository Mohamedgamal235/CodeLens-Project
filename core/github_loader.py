from pathlib import Path
import re
import shutil
import subprocess

from core.ingestion import create_project_workspace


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


def clone_github_repo(repo_url: str) -> Path:
    normalized_url = _normalize_github_url(repo_url)

    if shutil.which("git") is None:
        raise RuntimeError("Git is not installed or not available in PATH.")

    repo_name = _repo_name_from_url(normalized_url)
    workspace = create_project_workspace(repo_name)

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

    return workspace
