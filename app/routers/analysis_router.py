from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.analysis_schema import AnalysisSummary
from app.services.project_service import ProjectService


router = APIRouter(prefix="/api/analysis", tags=["Analysis"])
project_service = ProjectService()


@router.post("/{project_id}/run", response_model=AnalysisSummary)
def run_analysis(project_id: str, db: Session = Depends(get_db)):
    return project_service.run_project_analysis(db, project_id)


@router.get("/{project_id}/graph")
def get_graph(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_output_json(db, project_id, "graph")


@router.get("/{project_id}/symbols")
def get_symbols(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_output_json(db, project_id, "symbols")


@router.get("/{project_id}/chunks")
def get_chunks(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_output_json(db, project_id, "chunks")


@router.get("/{project_id}/complexity")
def get_complexity(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_output_json(db, project_id, "complexity")


@router.get("/{project_id}/analysis-raw")
def get_analysis_raw(project_id: str, db: Session = Depends(get_db)):
    return project_service.get_output_json(db, project_id, "analysis_raw")


@router.get("/{project_id}/download/{output_name}")
def download_output(project_id: str, output_name: str, db: Session = Depends(get_db)):
    file_path = project_service.get_output_file_path(db, project_id, output_name)
    return FileResponse(
        path=file_path,
        filename=file_path.name,
        media_type="application/json",
    )
