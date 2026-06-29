from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field


class RagIndexResponse(BaseModel):
    project_id: str
    status: str
    total_chunks: int
    embedding_model: str
    index_path: str
    metadata_path: str


class RagSearchResult(BaseModel):
    chunk_id: str
    file: str
    language: Optional[str] = None
    symbol_name: Optional[str] = None
    symbol_type: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    score: float
    content_preview: str
    content: Optional[str] = None


class RagSearchResponse(BaseModel):
    project_id: str
    query: str
    top_k: int
    results: List[RagSearchResult]


class BuildProjectBrainRequest(BaseModel):
    use_llm: bool = True
    force: bool = False


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=15)
    use_llm: bool = True
    include_source_code: bool = False


class ChatSource(BaseModel):
    chunk_id: str
    file: str
    start_line: Optional[int]
    end_line: Optional[int]
    symbol_name: Optional[str]
    symbol_type: Optional[str]
    score: float
    content_preview: str


class ChatResponse(BaseModel):
    project_id: str
    question: str
    answer: str
    provider: str
    model_name: Optional[str]
    sources: List[ChatSource]


class ChatHistoryItem(BaseModel):
    id: int
    question: str
    answer: str
    provider: str
    model_name: Optional[str]
    sources: List[Any]
    created_at: datetime

    class Config:
        from_attributes = True
