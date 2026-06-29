import json
import pickle
from pathlib import Path
from typing import Dict, List

import faiss
import numpy as np
from fastapi import HTTPException
from sentence_transformers import SentenceTransformer

from app.core.config import settings


class RagService:
    def __init__(self):
        self._embedding_model_cache: dict[str, SentenceTransformer] = {}

    def get_embedding_model(self, model_name: str | None = None) -> SentenceTransformer:
        selected_model = model_name or settings.EMBEDDING_MODEL_NAME

        if selected_model not in self._embedding_model_cache:
            self._embedding_model_cache[selected_model] = SentenceTransformer(selected_model)

        return self._embedding_model_cache[selected_model]

    def build_index(self, project_id: str, outputs_dir: Path, embedding_model_name: str | None = None) -> Dict:
        outputs_dir = outputs_dir.resolve()
        chunks_path = outputs_dir / "chunks.json"

        if not chunks_path.exists():
            raise HTTPException(status_code=404, detail="chunks.json not found. Run analysis first.")

        with chunks_path.open("r", encoding="utf-8") as file:
            chunks = json.load(file)

        valid_chunks = [chunk for chunk in chunks if (chunk.get("content") or "").strip()]

        if not valid_chunks:
            raise HTTPException(status_code=400, detail="No valid chunks found for RAG indexing.")

        model_name = embedding_model_name or settings.EMBEDDING_MODEL_NAME
        model = self.get_embedding_model(model_name)

        texts = [self._chunk_to_embedding_text(chunk) for chunk in valid_chunks]
        embeddings = model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        embeddings = np.asarray(embeddings, dtype="float32")
        dim = embeddings.shape[1]

        index = faiss.IndexFlatIP(dim)
        index.add(embeddings)

        index_path = outputs_dir / "rag_index.faiss"
        metadata_path = outputs_dir / "rag_metadata.pkl"
        metadata_json_path = outputs_dir / "rag_metadata.json"

        faiss.write_index(index, str(index_path))

        metadata = {
            "project_id": project_id,
            "embedding_model": model_name,
            "total_chunks": len(valid_chunks),
            "chunks": valid_chunks,
        }

        with metadata_path.open("wb") as file:
            pickle.dump(metadata, file)

        with metadata_json_path.open("w", encoding="utf-8") as file:
            json.dump(
                {
                    "project_id": project_id,
                    "embedding_model": model_name,
                    "total_chunks": len(valid_chunks),
                    "index_path": str(index_path),
                    "metadata_path": str(metadata_path),
                },
                file,
                ensure_ascii=False,
                indent=2,
            )

        return {
            "project_id": project_id,
            "status": "indexed",
            "total_chunks": len(valid_chunks),
            "embedding_model": model_name,
            "index_path": str(index_path),
            "metadata_path": str(metadata_path),
        }

    def search(self, outputs_dir: Path, query: str, top_k: int = 5, include_content: bool = False) -> List[Dict]:
        outputs_dir = outputs_dir.resolve()
        index_path = outputs_dir / "rag_index.faiss"
        metadata_path = outputs_dir / "rag_metadata.pkl"

        if not index_path.exists() or not metadata_path.exists():
            raise HTTPException(status_code=404, detail="RAG index not found. Run POST /api/rag/{project_id}/index first.")

        with metadata_path.open("rb") as file:
            metadata = pickle.load(file)

        model_name = metadata.get("embedding_model") or settings.EMBEDDING_MODEL_NAME
        chunks = metadata.get("chunks") or []

        if not chunks:
            raise HTTPException(status_code=400, detail="RAG metadata has no chunks.")

        model = self.get_embedding_model(model_name)
        index = faiss.read_index(str(index_path))

        query_embedding = model.encode(
            [query],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        query_embedding = np.asarray(query_embedding, dtype="float32")

        safe_top_k = max(1, min(top_k, len(chunks)))
        scores, indices = index.search(query_embedding, safe_top_k)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(chunks):
                continue

            chunk = chunks[int(idx)]
            content = chunk.get("content") or ""

            result = {
                "chunk_id": chunk.get("chunk_id", f"chunk_{idx}"),
                "file": chunk.get("file", "Unknown"),
                "language": chunk.get("language"),
                "symbol_name": chunk.get("symbol_name"),
                "symbol_type": chunk.get("symbol_type"),
                "start_line": chunk.get("start_line"),
                "end_line": chunk.get("end_line"),
                "score": float(score),
                "content_preview": self._preview(content),
            }

            if include_content:
                result["content"] = content

            results.append(result)

        return results

    def ensure_index(self, project_id: str, outputs_dir: Path) -> Dict | None:
        outputs_dir = outputs_dir.resolve()
        index_path = outputs_dir / "rag_index.faiss"
        metadata_path = outputs_dir / "rag_metadata.pkl"

        if index_path.exists() and metadata_path.exists():
            return None

        return self.build_index(project_id=project_id, outputs_dir=outputs_dir)

    def get_context_from_results(self, results: List[Dict], max_chars_per_chunk: int = 2200) -> str:
        context_parts = []

        for idx, item in enumerate(results, start=1):
            content = item.get("content") or ""
            if len(content) > max_chars_per_chunk:
                content = content[:max_chars_per_chunk] + "\n... [truncated]"

            source_header = (
                f"[Source {idx}] file={item.get('file')} "
                f"lines={item.get('start_line')}-{item.get('end_line')} "
                f"symbol={item.get('symbol_name')}"
            )
            context_parts.append(f"{source_header}\n{content}")

        return "\n\n".join(context_parts)

    def _chunk_to_embedding_text(self, chunk: Dict) -> str:
        header = (
            f"file: {chunk.get('file')}\n"
            f"symbol: {chunk.get('symbol_name')}\n"
            f"type: {chunk.get('symbol_type')}\n"
            f"language: {chunk.get('language')}\n"
        )
        return f"{header}\n{chunk.get('content', '')}"

    def _preview(self, content: str, max_length: int = 450) -> str:
        compact = " ".join(content.split())
        if len(compact) <= max_length:
            return compact
        return compact[:max_length] + "..."
