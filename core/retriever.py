from typing import Dict, List, Any
import re
import threading
import numpy as np


# ---------------------------------------------------------------------------
# Process-wide embedding model cache.
#
# Loading sentence-transformers weights from disk (or downloading them) is
# the single most expensive step in the whole pipeline. Previously a brand
# new SentenceTransformer instance was created every time a project was
# analyzed, which meant re-loading the same weights on every ZIP/GitHub
# import. Caching by model name makes every analysis after the first one
# near-instant to initialize, which directly improves perceived chat speed.
# ---------------------------------------------------------------------------
_MODEL_CACHE: Dict[str, Any] = {}
_MODEL_CACHE_LOCK = threading.Lock()


def _get_cached_model(model_name: str):
    if model_name in _MODEL_CACHE:
        return _MODEL_CACHE[model_name]

    with _MODEL_CACHE_LOCK:
        if model_name not in _MODEL_CACHE:
            from sentence_transformers import SentenceTransformer

            _MODEL_CACHE[model_name] = SentenceTransformer(model_name)

    return _MODEL_CACHE[model_name]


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
    Hybrid RAG retriever for source code chunks.

    Primary signal:
        Semantic similarity using sentence-transformers embeddings
        (all-MiniLM-L6-v2 by default), cached across projects.

    Boost signals (always applied on top of the primary signal):
        - Keyword/token overlap between the query and the chunk text.
        - Exact matches between query tokens and symbol names
          (class/function/method names) defined in the chunk.
        - Exact matches between query tokens and the file path/name,
          so asking "what does chunker.py do" reliably surfaces that file.

    Fallback mode:
        If the embedding model cannot be loaded (e.g. no internet on a
        constrained environment), a pure keyword+symbol scorer is used
        instead, so the chat never becomes fully unusable.

    Diversity:
        Results are chosen greedily but capped per source file so a single
        large file cannot monopolize the whole context window, which keeps
        answers grounded across the actually relevant parts of the project.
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
        self.doc_tokens = [_tokenize(doc) for doc in self.documents]
        self.symbol_tokens = [self._symbol_tokens(chunk) for chunk in chunks]
        self.path_tokens = [_tokenize(chunk.get("path", "")) for chunk in chunks]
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

    def _symbol_tokens(self, chunk: Dict[str, Any]) -> set:
        tokens = set()
        for symbol in chunk.get("symbols", []):
            name = symbol.get("name", "")
            if name:
                tokens.update(_tokenize(name))
        return tokens

    def _build_embedding_index(self) -> None:
        try:
            self.model = _get_cached_model(self.model_name)
            self.chunk_embeddings = self.model.encode(
                self.documents,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
                batch_size=64,
            )
            self.mode = "semantic_embeddings"
        except Exception as exc:
            print(f"[CodeRetriever] Embedding model failed, using keyword fallback. Error: {exc}")
            self.model = None
            self.chunk_embeddings = None
            self.mode = "keyword_fallback"

    def _keyword_score(self, query_terms: set, doc_terms: set) -> float:
        if not query_terms or not doc_terms:
            return 0.0

        overlap = len(query_terms.intersection(doc_terms))
        return overlap / max(len(query_terms), 1)

    def _boost_score(self, query_terms: set, idx: int) -> float:
        """Extra relevance signal on top of the primary score: rewards
        chunks whose symbol names or file path directly match query terms,
        which strongly correlates with "the file/function the user meant"."""
        if not query_terms:
            return 0.0

        symbol_overlap = len(query_terms.intersection(self.symbol_tokens[idx]))
        path_overlap = len(query_terms.intersection(self.path_tokens[idx]))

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

        for score, idx in scored:
            if len(results) >= top_k:
                break

            chunk_id = self.chunks[idx].get("id")
            if chunk_id in seen_ids:
                continue

            path = self.chunks[idx].get("path", "")
            if per_file_count.get(path, 0) >= max_per_file:
                continue

            chunk = dict(self.chunks[idx])
            chunk["score"] = float(score)
            chunk["retrieval_mode"] = self.mode
            results.append(chunk)
            seen_ids.add(chunk_id)
            per_file_count[path] = per_file_count.get(path, 0) + 1

        # Backfill with whatever is left if diversity filtering left us short.
        if len(results) < top_k:
            for score, idx in scored:
                if len(results) >= top_k:
                    break

                chunk_id = self.chunks[idx].get("id")
                if chunk_id in seen_ids:
                    continue

                chunk = dict(self.chunks[idx])
                chunk["score"] = float(score)
                chunk["retrieval_mode"] = self.mode
                results.append(chunk)
                seen_ids.add(chunk_id)

        return results[:top_k]

    def _keyword_search(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        query_terms = _tokenize(query)
        scored = []

        for idx, doc_terms in enumerate(self.doc_tokens):
            score = self._keyword_score(query_terms, doc_terms) + self._boost_score(query_terms, idx)
            scored.append((score, idx))

        scored.sort(key=lambda item: item[0], reverse=True)
        return self._select_diverse(scored, top_k=top_k)

    def search(self, query: str, top_k: int = 6, fetch_multiplier: int = 4) -> List[Dict[str, Any]]:
        if not self.chunks:
            return []

        query = (query or "").strip()
        if not query:
            return []

        if self.model is None or self.chunk_embeddings is None:
            return self._keyword_search(query=query, top_k=top_k)

        query_terms = _tokenize(query)

        query_embedding = self.model.encode(
            [query],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )[0]

        semantic_scores = np.dot(self.chunk_embeddings, query_embedding)

        # Pull a wider candidate pool than top_k so the hybrid re-ranking
        # below has real room to promote strong keyword/symbol matches that
        # might rank slightly lower on pure embedding similarity.
        pool_size = min(len(self.chunks), max(top_k * fetch_multiplier, top_k))
        candidate_indices = np.argsort(semantic_scores)[::-1][:pool_size]

        scored = []
        for idx in candidate_indices:
            idx = int(idx)
            semantic = float(semantic_scores[idx])
            keyword = self._keyword_score(query_terms, self.doc_tokens[idx])
            boost = self._boost_score(query_terms, idx)

            hybrid = (semantic * 0.72) + (keyword * 0.18) + boost
            scored.append((hybrid, idx))

        scored.sort(key=lambda item: item[0], reverse=True)
        return self._select_diverse(scored, top_k=top_k)
