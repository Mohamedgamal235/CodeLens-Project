from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.slides_schema import GenerateSlidesRequest, GenerateSlidesResponse
from app.services.slides_service import SlidesService


router = APIRouter(prefix="/api/slides", tags=["Slides"])
slides_service = SlidesService()


@router.post("/{project_id}/generate", response_model=GenerateSlidesResponse)
def generate_slides(project_id: str, request: GenerateSlidesRequest, db: Session = Depends(get_db)):
    return slides_service.generate_slides(
        db=db,
        project_id=project_id,
        max_slides=request.max_slides,
        use_llm=request.use_llm,
        include_recommendations=request.include_recommendations,
    )


@router.get("/{project_id}/outline")
def get_slides_outline(project_id: str, db: Session = Depends(get_db)):
    return slides_service.get_outline(db, project_id)


@router.get("/{project_id}/download")
def download_slides(project_id: str, db: Session = Depends(get_db)):
    pptx_path = slides_service.get_pptx_path(db, project_id)
    return FileResponse(
        path=pptx_path,
        filename="CodeLens_Project_Explanation_Deck.pptx",
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
