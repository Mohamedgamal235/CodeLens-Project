from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class GenerateSlidesRequest(BaseModel):
    max_slides: int = Field(default=7, ge=5, le=10)
    use_llm: bool = False
    include_recommendations: bool = True


class SlideItem(BaseModel):
    title: str
    bullets: List[str]
    speaker_notes: Optional[str] = None


class GenerateSlidesResponse(BaseModel):
    project_id: str
    status: str
    total_slides: int
    pptx_path: str
    outline_path: str
    download_url: str
    outline: List[Dict[str, Any]]
