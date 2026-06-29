from typing import Optional

import requests

from app.core.config import settings


class HuggingFaceLLMService:
    """LLM wrapper for CodeLens.

    In this final setup the local app does NOT load Mistral/Qwen locally.
    Local app does RAG retrieval, then optionally calls a remote Kaggle/ngrok LLM server.

    Provider modes:
    - none: retrieval-only answer, works without GPU.
    - remote: POST context/question to CODELENS_REMOTE_LLM_URL/generate.
    """

    def is_enabled(self) -> bool:
        return settings.LLM_PROVIDER in {"remote", "kaggle"}

    def generate_answer(self, question: str, context: str) -> dict:
        context = (context or "")[: settings.LLM_MAX_CONTEXT_CHARS]

        if not self.is_enabled():
            return {
                "answer": self._retrieval_only_answer(question, context),
                "provider": "retrieval_only",
                "model_name": None,
            }

        try:
            return self._generate_remote(question=question, context=context)
        except Exception as ex:
            return {
                "answer": (
                    "Remote LLM failed, so I am returning the retrieved project context instead.\n\n"
                    f"Error: {type(ex).__name__}: {ex}\n\n"
                    f"{self._retrieval_only_answer(question, context)}"
                ),
                "provider": "retrieval_only_after_remote_error",
                "model_name": settings.LLM_MODEL_NAME,
            }

    def generate_text(self, prompt: str, max_new_tokens: Optional[int] = None) -> dict:
        """Generic generation helper used by slide-outline polishing."""
        if not self.is_enabled():
            return {"text": "", "provider": "retrieval_only", "model_name": None}

        try:
            payload = {
                "prompt": prompt[: settings.LLM_MAX_CONTEXT_CHARS],
                "max_new_tokens": max_new_tokens or settings.LLM_MAX_NEW_TOKENS,
            }
            headers = self._headers()
            response = requests.post(
                self._remote_url("/generate-text"),
                json=payload,
                headers=headers,
                timeout=settings.REMOTE_LLM_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            data = response.json()
            return {
                "text": data.get("text") or data.get("answer") or "",
                "provider": data.get("provider", "remote"),
                "model_name": data.get("model_name", settings.LLM_MODEL_NAME),
            }
        except Exception as ex:
            return {
                "text": "",
                "provider": "remote_error",
                "model_name": settings.LLM_MODEL_NAME,
                "error": f"{type(ex).__name__}: {ex}",
            }

    def _generate_remote(self, question: str, context: str) -> dict:
        if not settings.REMOTE_LLM_URL:
            raise RuntimeError("CODELENS_REMOTE_LLM_URL is missing. Put your Kaggle ngrok URL in .env.")

        payload = {
            "question": question,
            "context": context,
            "max_new_tokens": settings.LLM_MAX_NEW_TOKENS,
        }
        response = requests.post(
            self._remote_url("/generate"),
            json=payload,
            headers=self._headers(),
            timeout=settings.REMOTE_LLM_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()

        answer = (data.get("answer") or "").strip()
        if not answer:
            answer = self._retrieval_only_answer(question, context)

        return {
            "answer": answer,
            "provider": data.get("provider", "remote"),
            "model_name": data.get("model_name", settings.LLM_MODEL_NAME),
        }

    def _remote_url(self, path: str) -> str:
        return f"{settings.REMOTE_LLM_URL}{path}"

    def _headers(self) -> dict:
        headers = {
            "Content-Type": "application/json",
            "ngrok-skip-browser-warning": "true",
        }
        if settings.REMOTE_LLM_API_KEY:
            headers["Authorization"] = f"Bearer {settings.REMOTE_LLM_API_KEY}"
        return headers

    def _retrieval_only_answer(self, question: str, context: str) -> str:
        trimmed_context = context[:5000]
        return (
            "I found relevant code chunks for your question, but the remote LLM is not enabled.\n\n"
            f"Question: {question}\n\n"
            "Relevant retrieved context:\n"
            f"{trimmed_context}"
        )
