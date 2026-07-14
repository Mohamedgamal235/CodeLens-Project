from typing import Dict, List, Any
import re
import numpy as np

from config import get_settings
from llm_adapter import get_embeddings, get_vector_store


_TOKEN_RE = re.compile(r"[A-Za-z0-9_./-]+")
_SPLIT_RE = re.compile(r"[/._-]+")


def _tokenize(text: str) -> set:
    """Tokenizes text into whole tokens AND their path/identifier
    sub-parts, so a query mentioning a bare filename ("chunker.py") or a
    bare symbol name still matches a longer path/identifier token like
    "core/chunker.py" or "CodeRetriever_init"."""
    raw_tokens = _TOKEN_RE.findall(text.lower())
    tokens = set(raw_tokens)

    for token in raw_tokens:
        if "/" in token or "." in token or "_" in token or "-" in token:
            tokens.update(part for part in _SPLIT_RE.split(token) if part)

    return tokens


class CodeRetriever:
    """
    Hybrid RAG retriever for source code chunks using ChromaDB.

    Primary signal:
        Semantic similarity using embeddings from `llm_adapter` via ChromaDB.

    Boost signals (always applied on top of the primary signal):
        - Keyword/token overlap between the query and the chunk text.
        - Exact matches between query tokens and symbol names
          (class/function/method names) defined in the chunk.
        - Exact matches between query tokens and the file path/name,
          so asking "what does chunker.py do" reliably surfaces that file.

    Diversity:
        Results are chosen greedily but capped per source file so a single
        large file cannot monopolize the whole context window, which keeps
        answers grounded across the actually relevant parts of the project.
    """

    def __init__(
        self,
        chunks: List[Dict[str, Any]],
        collection_name: str = "code_chunks",
    ):
        self.chunks = chunks
        self.collection_name = collection_name
        self.mode = "chromadb"
        self.settings = get_settings()

        # Initialize ChromaDB
        self.embeddings = get_embeddings()
        self.vector_store = get_vector_store(collection_name=self.collection_name)

        # Add chunks to ChromaDB if not already present
        self._add_chunks_to_vector_store()

    def _chunk_to_document(self, chunk: Dict[str, Any]) -> str:
        symbols = " ".join(
            symbol.get("name", "")
            for symbol in chunk.get("symbols", [])
        )

        path = chunk.get("path", "")
        lang = chunk.get("language", "")
        code = chunk.get("text", "")
        return f"Path: {path}\nLanguage: {lang}\nSymbols: {symbols}\nCode:\n{code}"

    def _add_chunks_to_vector_store(self) -> None:
        documents = []
        metadatas = []
        ids = []

        for chunk in self.chunks:
            doc_content = self._chunk_to_document(chunk)
            documents.append(doc_content)
            symbols = [s.get("name", "") for s in chunk.get("symbols", []) if s.get("name")]
            metadatas.append({
                "id": str(chunk.get("id", "")),
                "path": str(chunk.get("path", "")),
                "language": str(chunk.get("language", "")),
                "start_line": int(chunk.get("start_line", 0)),
                "end_line": int(chunk.get("end_line", 0)),
                "symbols": ",".join(symbols) if symbols else "",
            })
            ids.append(str(chunk.get("id", "")))
        
        if documents:
            self.vector_store.add_texts(texts=documents, metadatas=metadatas, ids=ids)

    def _keyword_search(self, query: str, top_k: int = 6) -> List[tuple]:
        query_terms = _tokenize(query)
        if not query_terms:
            return []

        scored = []
        for chunk in self.chunks:
            text = " ".join([
                str(chunk.get("path", "")),
                str(chunk.get("text", "")),
                str(chunk.get("language", "")),
            ])
            chunk_terms = _tokenize(text)
            if not chunk_terms:
                continue

            overlap = len(query_terms.intersection(chunk_terms))
            path_overlap = len(query_terms.intersection(_tokenize(str(chunk.get("path", "")))))
            symbol_overlap = len(query_terms.intersection(self._symbol_tokens({
                "symbols": ",".join(
                    symbol.get("name", "")
                    for symbol in chunk.get("symbols", [])
                    if symbol.get("name")
                )
            })))
            score = overlap * 0.12 + path_overlap * 0.22 + symbol_overlap * 0.18
            if score <= 0:
                continue

            scored.append((score, str(chunk.get("id", "")), {
                "id": str(chunk.get("id", "")),
                "path": str(chunk.get("path", "")),
                "language": str(chunk.get("language", "")),
                "start_line": int(chunk.get("start_line", 0)),
                "end_line": int(chunk.get("end_line", 0)),
                "symbols": ",".join(
                    symbol.get("name", "") for symbol in chunk.get("symbols", []) if symbol.get("name")
                ),
            }))

        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[: max(top_k, 4)]

    def _symbol_tokens(self, chunk_metadata: Dict[str, Any]) -> set:
        tokens = set()
        symbols_raw = chunk_metadata.get("symbols", "")
        if isinstance(symbols_raw, str) and symbols_raw:
            for name in symbols_raw.split(","):
                name = name.strip()
                if name:
                    tokens.update(_tokenize(name))
        elif isinstance(symbols_raw, list):
            for name in symbols_raw:
                if name:
                    tokens.update(_tokenize(str(name)))
        return tokens

    def _boost_score(self, query_terms: set, chunk_metadata: Dict[str, Any]) -> float:
        """Extra relevance signal on top of the primary score: rewards
        chunks whose symbol names or file path directly match query terms,
        which strongly correlates with "the file/function the user meant"."""
        if not query_terms:
            return 0.0

        symbol_overlap = len(query_terms.intersection(self._symbol_tokens(chunk_metadata)))
        path_overlap = len(query_terms.intersection(_tokenize(chunk_metadata.get("path", ""))))

        return min(0.35, symbol_overlap * 0.12) + min(0.20, path_overlap * 0.10)

    def _select_diverse(
        self,
        scored: List[tuple],
        top_k: int,
        max_per_file: int = 3,
    ) -> List[Dict[str, Any]]:
        results = []
        seen_ids = set()
        per_file_count: Dict[str, int] = {}

        # Re-map chunk IDs to original chunks for full data
        chunk_map = {chunk['id']: chunk for chunk in self.chunks}

        for score, doc_id, metadata in scored:
            if len(results) >= top_k:
                break

            if doc_id in seen_ids:
                continue

            path = metadata.get("path", "")
            if per_file_count.get(path, 0) >= max_per_file:
                continue
            
            original_chunk = chunk_map.get(doc_id)
            if original_chunk:
                chunk = dict(original_chunk)
                chunk["score"] = float(score)
                chunk["retrieval_mode"] = self.mode
                results.append(chunk)
                seen_ids.add(doc_id)
                per_file_count[path] = per_file_count.get(path, 0) + 1

        # Backfill with whatever is left if diversity filtering left us short.
        if len(results) < top_k:
            for score, doc_id, metadata in scored:
                if len(results) >= top_k:
                    break

                if doc_id in seen_ids:
                    continue
                
                original_chunk = chunk_map.get(doc_id)
                if original_chunk:
                    chunk = dict(original_chunk)
                    chunk["score"] = float(score)
                    chunk["retrieval_mode"] = self.mode
                    results.append(chunk)
                    seen_ids.add(doc_id)

        return results[:top_k]

    def search(self, query: str, top_k: int = 6, fetch_multiplier: int = 4) -> List[Dict[str, Any]]:
        if not self.chunks:
            return []

        query = (query or "").strip()
        if not query:
            return []

        scored: List[tuple] = []
        query_terms = _tokenize(query)

        try:
            chroma_results = self.vector_store.similarity_search_with_score(query, k=top_k * fetch_multiplier)
            for doc, score in chroma_results:
                similarity_score = 1 - score if score <= 1 else 0.0
                boost = self._boost_score(query_terms, doc.metadata)
                hybrid_score = similarity_score + boost
                doc_id = str(doc.metadata.get("id", ""))
                if doc_id:
                    scored.append((hybrid_score, doc_id, doc.metadata))
        except Exception:
            scored = []

        for score, doc_id, metadata in self._keyword_search(query, top_k=top_k * fetch_multiplier):
            if not any(existing_doc_id == doc_id for _, existing_doc_id, _ in scored):
                scored.append((score, doc_id, metadata))

        scored.sort(key=lambda item: item[0], reverse=True)
        return self._select_diverse(scored, top_k=top_k)
