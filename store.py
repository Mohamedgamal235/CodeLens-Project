"""
In-memory project store.

Keeps the pipeline result (files, analysis, chunks, retriever, graph, ...)
for every project the API has processed in this run, keyed by project_id.

This is intentionally simple (a dict + a lock) so it's easy to swap out for
Redis/a database later without touching the router code — every access goes
through get_project / put_project / delete_project below.
"""

import threading
from typing import Any, Dict, Optional

from fastapi import HTTPException

from ingestion import delete_project as delete_project_workspace

_lock = threading.Lock()
_projects: Dict[str, Dict[str, Any]] = {}


def put_project(project_id: str, data: Dict[str, Any]) -> None:
    with _lock:
        _projects[project_id] = data


def get_project(project_id: str) -> Dict[str, Any]:
    with _lock:
        project = _projects.get(project_id)

    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

    return project


def get_project_or_none(project_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        return _projects.get(project_id)


def list_project_ids() -> list:
    with _lock:
        return list(_projects.keys())


def count_projects() -> int:
    with _lock:
        return len(_projects)


def delete_project(project_id: str) -> None:
    with _lock:
        project = _projects.pop(project_id, None)

    if project is None:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

    project_path = project.get("project_path")
    if project_path:
        # project_path points at .../<workspace>/source for zip uploads or
        # straight at the workspace for GitHub clones; delete_project_workspace
        # only removes paths inside settings.projects_dir, so this is safe
        # even if project_path is the "source" subdirectory.
        try:
            delete_project_workspace(project_path)
        except Exception:
            pass
