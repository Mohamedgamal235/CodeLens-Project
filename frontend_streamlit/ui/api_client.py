from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests


class ApiError(Exception):
    """Raised when the backend API returns an error or cannot be reached."""


@dataclass
class CodeLensApiClient:
    base_url: str
    timeout: int = 300

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")

    def _url(self, path: str) -> str:
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path

    def _raise_for_response(self, response: requests.Response) -> None:
        if response.ok:
            return

        try:
            detail = response.json()
        except Exception:
            detail = response.text

        raise ApiError(f"HTTP {response.status_code}: {detail}")

    def health(self) -> Dict[str, Any]:
        response = requests.get(self._url("/health"), timeout=30)
        self._raise_for_response(response)
        return response.json()

    def upload_project(
        self,
        uploaded_files: Iterable[Any],
        project_name: str = "",
        auto_analyze: bool = True,
    ) -> Dict[str, Any]:
        files_payload: List[Tuple[str, Tuple[str, bytes, str]]] = []

        for uploaded_file in uploaded_files:
            content = uploaded_file.getvalue()
            content_type = uploaded_file.type or "application/octet-stream"
            files_payload.append(
                (
                    "files",
                    (
                        uploaded_file.name,
                        content,
                        content_type,
                    ),
                )
            )

        if not files_payload:
            raise ApiError("No files selected.")

        data = {
            "project_name": project_name,
            "auto_analyze": "true" if auto_analyze else "false",
        }

        response = requests.post(
            self._url("/api/projects/upload"),
            files=files_payload,
            data=data,
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def import_github(
        self,
        repo_url: str,
        project_name: str = "",
        auto_analyze: bool = True,
    ) -> Dict[str, Any]:
        payload = {
            "repo_url": repo_url,
            "project_name": project_name or None,
            "auto_analyze": auto_analyze,
        }
        response = requests.post(
            self._url("/api/projects/import-github"),
            json=payload,
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def get_project(self, project_id: str) -> Dict[str, Any]:
        response = requests.get(
            self._url(f"/api/projects/{project_id}"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def get_status(self, project_id: str) -> Dict[str, Any]:
        response = requests.get(
            self._url(f"/api/projects/{project_id}/status"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def get_files(self, project_id: str) -> List[Dict[str, Any]]:
        response = requests.get(
            self._url(f"/api/projects/{project_id}/files"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def run_analysis(self, project_id: str) -> Dict[str, Any]:
        response = requests.post(
            self._url(f"/api/analysis/{project_id}/run"),
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def get_graph(self, project_id: str) -> Dict[str, Any]:
        response = requests.get(
            self._url(f"/api/analysis/{project_id}/graph"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def get_symbols(self, project_id: str) -> List[Dict[str, Any]]:
        response = requests.get(
            self._url(f"/api/analysis/{project_id}/symbols"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def get_complexity(self, project_id: str) -> List[Dict[str, Any]]:
        response = requests.get(
            self._url(f"/api/analysis/{project_id}/complexity"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def build_rag_index(self, project_id: str) -> Dict[str, Any]:
        response = requests.post(
            self._url(f"/api/rag/{project_id}/index"),
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()


    def build_project_brain(
        self,
        project_id: str,
        use_llm: bool = True,
        force: bool = False,
    ) -> Dict[str, Any]:
        payload = {
            "use_llm": use_llm,
            "force": force,
        }
        response = requests.post(
            self._url(f"/api/project-brain/{project_id}/build"),
            json=payload,
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def search(self, project_id: str, query: str, top_k: int = 5) -> Dict[str, Any]:
        response = requests.get(
            self._url(f"/api/rag/{project_id}/search"),
            params={"query": query, "top_k": top_k, "include_content": False},
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def ask(
        self,
        project_id: str,
        question: str,
        top_k: int = 5,
        use_llm: bool = True,
    ) -> Dict[str, Any]:
        payload = {
            "question": question,
            "top_k": top_k,
            "use_llm": use_llm,
            "include_source_code": False,
        }
        response = requests.post(
            self._url(f"/api/chat/{project_id}"),
            json=payload,
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def get_chat_history(self, project_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        response = requests.get(
            self._url(f"/api/chat/{project_id}/history"),
            params={"limit": limit},
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def generate_slides(
        self,
        project_id: str,
        max_slides: int = 7,
        use_llm: bool = False,
        include_recommendations: bool = True,
    ) -> Dict[str, Any]:
        payload = {
            "max_slides": max_slides,
            "use_llm": use_llm,
            "include_recommendations": include_recommendations,
        }
        response = requests.post(
            self._url(f"/api/slides/{project_id}/generate"),
            json=payload,
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.json()

    def get_slides_outline(self, project_id: str) -> List[Dict[str, Any]]:
        response = requests.get(
            self._url(f"/api/slides/{project_id}/outline"),
            timeout=60,
        )
        self._raise_for_response(response)
        return response.json()

    def download_slides(self, project_id: str) -> bytes:
        response = requests.get(
            self._url(f"/api/slides/{project_id}/download"),
            timeout=self.timeout,
        )
        self._raise_for_response(response)
        return response.content
