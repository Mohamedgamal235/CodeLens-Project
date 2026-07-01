from typing import Dict, List, Any
import re
import numpy as np


class CodeRetriever:
    """
    Semantic RAG retriever.

    Primary mode:
        sentence-transformers embeddings using all-MiniLM-L6-v2.

    Fallback mode:
        lightweight keyword overlap if the embedding model cannot be loaded.

    Note:
        google/flan-t5-large is a text generation model, not a retriever.
        For RAG, retrieval should be done with embeddings, then the selected
        chunks are sent to the remote LLM for generation.
    """

    def __init__(
        self,
        chunks: List[Dict[str, Any]],
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    ):
        self.chunks = chunks
        self.model_name = model_name
        self.model = None
        self.chunk_embeddings = None
        self.documents = [self._chunk_to_document(chunk) for chunk in chunks]
        self.mode = "keyword_fallback"

        if self.documents:
            self._build_embedding_index()

    def _chunk_to_document(self, chunk: Dict[str, Any]) -> str:
        symbols = " ".join(
            symbol.get("name", "")
            for symbol in chunk.get("symbols", [])
        )

        return (
            f"Path: {chunk.get('path', '')}\n"
            f"Language: {chunk.get('language', '')}\n"
            f"Symbols: {symbols}\n"
            f"Code:\n{chunk.get('text', '')}"
        )

    def _build_embedding_index(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(self.model_name)
            self.chunk_embeddings = self.model.encode(
                self.documents,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            self.mode = "semantic_embeddings"
        except Exception as exc:
            print(f"[CodeRetriever] Embedding model failed, using keyword fallback. Error: {exc}")
            self.model = None
            self.chunk_embeddings = None
            self.mode = "keyword_fallback"

    def _keyword_score(self, query: str, document: str) -> float:
        query_terms = set(re.findall(r"[A-Za-z0-9_./-]+", query.lower()))
        doc_terms = set(re.findall(r"[A-Za-z0-9_./-]+", document.lower()))

        if not query_terms or not doc_terms:
            return 0.0

        overlap = len(query_terms.intersection(doc_terms))
        return overlap / max(len(query_terms), 1)

    def _keyword_search(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        scored = []

        for idx, document in enumerate(self.documents):
            score = self._keyword_score(query, document)
            scored.append((score, idx))

        scored.sort(key=lambda item: item[0], reverse=True)
        results = []

        for score, idx in scored[:top_k]:
            chunk = dict(self.chunks[idx])
            chunk["score"] = float(score)
            chunk["retrieval_mode"] = self.mode
            results.append(chunk)

        return results

    def search(self, query: str, top_k: int = 6) -> List[Dict[str, Any]]:
        if not self.chunks:
            return []

        if self.model is None or self.chunk_embeddings is None:
            return self._keyword_search(query=query, top_k=top_k)

        query_embedding = self.model.encode(
            [query],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )[0]

        scores = np.dot(self.chunk_embeddings, query_embedding)
        ranked_indices = np.argsort(scores)[::-1][:top_k]

        results = []
        for idx in ranked_indices:
            chunk = dict(self.chunks[int(idx)])
            chunk["score"] = float(scores[int(idx)])
            chunk["retrieval_mode"] = self.mode
            results.append(chunk)

        return results
