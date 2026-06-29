from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.chat_schema import (
    BuildProjectBrainRequest,
    ChatHistoryItem,
    ChatRequest,
    ChatResponse,
    RagIndexResponse,
    RagSearchResponse,
)
from app.services.chat_service import ChatService


router = APIRouter(tags=["RAG / Chat"])
chat_service = ChatService()


@router.post("/api/rag/{project_id}/index", response_model=RagIndexResponse)
def build_rag_index(project_id: str, db: Session = Depends(get_db)):
    return chat_service.build_rag_index(db=db, project_id=project_id)


@router.post("/api/project-brain/{project_id}/build")
def build_project_brain(project_id: str, request: BuildProjectBrainRequest, db: Session = Depends(get_db)):
    return chat_service.build_project_brain(
        db=db,
        project_id=project_id,
        use_llm=request.use_llm,
        force=request.force,
    )


@router.get("/api/project-brain/{project_id}")
def get_project_brain(project_id: str, db: Session = Depends(get_db)):
    return chat_service.build_project_brain(db=db, project_id=project_id, use_llm=False, force=False)


@router.get("/api/rag/{project_id}/search", response_model=RagSearchResponse)
def search_project(
    project_id: str,
    query: str = Query(..., min_length=1),
    top_k: int = Query(default=5, ge=1, le=15),
    include_content: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return chat_service.search(
        db=db,
        project_id=project_id,
        query=query,
        top_k=top_k,
        include_content=include_content,
    )


@router.post("/api/chat/{project_id}", response_model=ChatResponse)
def chat_with_project(project_id: str, request: ChatRequest, db: Session = Depends(get_db)):
    return chat_service.ask(
        db=db,
        project_id=project_id,
        question=request.question,
        top_k=request.top_k,
        use_llm=request.use_llm,
    )


@router.get("/api/chat/{project_id}/history", response_model=list[ChatHistoryItem])
def get_chat_history(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return chat_service.history(db=db, project_id=project_id, limit=limit)
