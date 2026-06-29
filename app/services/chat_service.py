import json
from pathlib import Path
from typing import Dict, List

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.chat import ChatMessage
from app.repositories.chat_repository import ChatRepository
from app.services.hf_llm_service import HuggingFaceLLMService
from app.services.project_brain_service import ProjectBrainService
from app.services.project_service import ProjectService
from app.services.rag_service import RagService


class ChatService:
    def __init__(self):
        self.project_service = ProjectService()
        self.rag_service = RagService()
        self.llm_service = HuggingFaceLLMService()
        self.project_brain_service = ProjectBrainService()
        self.chat_repository = ChatRepository()

    def build_rag_index(self, db: Session, project_id: str) -> Dict:
        project = self.project_service.get_project(db, project_id)

        if project.analysis_status != "completed":
            raise HTTPException(status_code=400, detail="Project analysis must be completed before RAG indexing.")

        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        return self.rag_service.build_index(project.id, outputs_dir)

    def build_project_brain(self, db: Session, project_id: str, use_llm: bool = True, force: bool = False) -> Dict:
        if force:
            return self.project_brain_service.build_brain(db=db, project_id=project_id, use_llm=use_llm)
        return self.project_brain_service.ensure_brain(db=db, project_id=project_id, use_llm=use_llm, force=False)

    def search(self, db: Session, project_id: str, query: str, top_k: int = 5, include_content: bool = False) -> Dict:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")

        self.rag_service.ensure_index(project_id=project.id, outputs_dir=outputs_dir)
        results = self.rag_service.search(
            outputs_dir=outputs_dir,
            query=query,
            top_k=top_k,
            include_content=include_content,
        )

        return {
            "project_id": project.id,
            "query": query,
            "top_k": top_k,
            "results": results,
        }

    def ask(self, db: Session, project_id: str, question: str, top_k: int = 5, use_llm: bool = True) -> Dict:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")

        self.rag_service.ensure_index(project_id=project.id, outputs_dir=outputs_dir)
        retrieval_results = self.rag_service.search(
            outputs_dir=outputs_dir,
            query=question,
            top_k=top_k,
            include_content=True,
        )

        if not retrieval_results:
            raise HTTPException(status_code=404, detail="No relevant chunks found.")

        # Build or load a whole-project brain. If LLM is ON and no brain exists yet,
        # the first call may take longer because it summarizes all code chunks in batches.
        # If remote is unavailable, it falls back to deterministic project understanding.
        brain = self.project_brain_service.ensure_brain(
            db=db,
            project_id=project.id,
            use_llm=use_llm,
            force=False,
        )
        brain_context = self.project_brain_service.build_context_for_chat(brain, max_chars=3500)
        rag_context = self.rag_service.get_context_from_results(retrieval_results)

        context = (
            "PROJECT_BRAIN_SUMMARY:\n"
            f"{brain_context}\n\n"
            "RETRIEVED_SOURCE_CODE_CHUNKS:\n"
            f"{rag_context}"
        )

        if use_llm:
            generation = self.llm_service.generate_answer(question=question, context=context)
        else:
            generation = {
                "answer": self.llm_service._retrieval_only_answer(question, context),
                "provider": "retrieval_only",
                "model_name": None,
            }

        sources = [self._to_source(item) for item in retrieval_results]

        chat_message = ChatMessage(
            project_id=project.id,
            question=question,
            answer=generation["answer"],
            provider=generation["provider"],
            model_name=generation.get("model_name"),
            sources_json=json.dumps(sources, ensure_ascii=False),
        )
        self.chat_repository.create_message(db, chat_message)

        return {
            "project_id": project.id,
            "question": question,
            "answer": generation["answer"],
            "provider": generation["provider"],
            "model_name": generation.get("model_name"),
            "sources": sources,
        }

    def history(self, db: Session, project_id: str, limit: int = 50) -> List[Dict]:
        self.project_service.get_project(db, project_id)
        messages = self.chat_repository.get_project_history(db, project_id, limit)

        results = []
        for message in messages:
            sources = []
            if message.sources_json:
                try:
                    sources = json.loads(message.sources_json)
                except json.JSONDecodeError:
                    sources = []

            results.append({
                "id": message.id,
                "question": message.question,
                "answer": message.answer,
                "provider": message.provider,
                "model_name": message.model_name,
                "sources": sources,
                "created_at": message.created_at,
            })

        return results

    def _to_source(self, item: Dict) -> Dict:
        return {
            "chunk_id": item.get("chunk_id"),
            "file": item.get("file"),
            "start_line": item.get("start_line"),
            "end_line": item.get("end_line"),
            "symbol_name": item.get("symbol_name"),
            "symbol_type": item.get("symbol_type"),
            "score": item.get("score"),
            "content_preview": item.get("content_preview"),
        }
