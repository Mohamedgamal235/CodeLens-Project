import os
import shutil
import stat
import subprocess
from pathlib import Path

from fastapi import HTTPException


class GithubService:
    def validate_repo_url(self, repo_url: str) -> str:
        if not repo_url:
            raise HTTPException(status_code=400, detail="GitHub repo URL is required.")

        repo_url = repo_url.strip()

        if not (
            repo_url.startswith("https://github.com/")
            or repo_url.startswith("http://github.com/")
        ):
            raise HTTPException(
                status_code=400,
                detail="Only public GitHub repository URLs are supported."
            )

        if repo_url.endswith("/"):
            repo_url = repo_url[:-1]

        if repo_url.endswith(".git"):
            repo_url = repo_url[:-4]

        return repo_url + ".git"

    def make_writable_and_remove(self, path: Path) -> None:
        if not path.exists():
            return

        def on_rm_error(func, failed_path, exc_info):
            try:
                os.chmod(failed_path, stat.S_IWRITE)
                func(failed_path)
            except Exception:
                pass

        shutil.rmtree(path, onerror=on_rm_error)

    def clone_public_repo(self, repo_url: str, destination_dir: Path) -> None:
        repo_url = self.validate_repo_url(repo_url)

        destination_dir.mkdir(parents=True, exist_ok=True)

        command = [
            "git",
            "clone",
            "--depth",
            "1",
            repo_url,
            str(destination_dir)
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=120
            )
        except FileNotFoundError:
            raise HTTPException(
                status_code=500,
                detail="Git is not installed or not available in PATH."
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(
                status_code=408,
                detail="GitHub clone timed out. Try a smaller repository."
            )

        if result.returncode != 0:
            raise HTTPException(
                status_code=400,
                detail=f"Failed to clone repository: {result.stderr}"
            )

        git_dir = destination_dir / ".git"

        # Windows-safe removal for .git folder
        self.make_writable_and_remove(git_dir)