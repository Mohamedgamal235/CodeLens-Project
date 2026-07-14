"""
Kaggle Model Server Client

Provides a unified interface to communicate with the Kaggle notebook
running the LLM, embedding, audio, and video models.
"""

import requests
import base64
import logging
import time
from typing import List, Dict, Any, Optional
from pathlib import Path
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)

# Substrings that indicate a *transient* GPU-memory failure on the Kaggle
# side (as opposed to a bad request) — worth retrying, ideally with a
# smaller max_tokens so the retry has a real chance of fitting in whatever
# VRAM is free at that moment.
_RETRYABLE_ERROR_MARKERS = (
    "cuda out of memory",
    "out of memory",
    "cuda error",
    "device-side assert",
)


class KaggleModelClient:
    """Client for communicating with Kaggle model inference server."""

    def __init__(self, base_url: str, timeout: int = 300):
        """
        Initialize Kaggle model client.

        Args:
            base_url: Base URL of the Kaggle notebook or notebook API endpoint.
            timeout: Request timeout in seconds
        """
        self.base_url = self._normalize_base_url(base_url)
        self.timeout = timeout
        self.session = requests.Session()

    @staticmethod
    def _normalize_base_url(base_url: str) -> str:
        url = base_url.strip().rstrip("/")

        if not url:
            raise ValueError("Kaggle base URL is required")

        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"Invalid Kaggle base URL: {base_url}")

        # Convert Kaggle notebook page URLs to the notebook API base
        if parsed.netloc.endswith("kaggle.com") and parsed.path.startswith("/code/"):
            api_path = parsed.path.replace("/code/", "/api/kaggle_web_client/notebooks/", 1)
            normalized = urlunparse((parsed.scheme, parsed.netloc, api_path, "", "", ""))
            logger.info(f"Normalized Kaggle notebook URL to API base: {normalized}")
            return normalized

        # If the path already looks like the API endpoint, keep it
        if parsed.path.startswith("/api/"):
            return url

        # Otherwise assume this is already the correct Kaggle API base URL
        return url

    def health_check(self) -> bool:
        """Check if Kaggle model server is running."""
        try:
            response = self.session.get(
            f"{self.base_url}/health",
            timeout=10
        )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return False

    def _post_generate(
        self, prompt: str, model: str, temperature: float, max_tokens: int
    ) -> str:
        payload = {
            "prompt": prompt,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        response = self.session.post(
            f"{self.base_url}/api/generate",
            json=payload,
            timeout=self.timeout,
        )

        # Read the JSON body BEFORE raise_for_status(). The Kaggle
        # backend (CodeLens_Kaggle_Backend.ipynb) returns a useful
        # {"error": "..."} body with the actual exception message even
        # on a 500 — but raise_for_status() raises immediately on any
        # non-2xx status, discarding that body and surfacing only a
        # generic "500 Server Error: Internal Server Error for url:
        # ..." instead of the real cause (e.g. a CUDA out-of-memory
        # error, a tokenizer/chat-template issue, etc.).
        try:
            data = response.json()
        except ValueError:
            data = None

        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(
                f"Kaggle model server returned an error (HTTP {response.status_code}): "
                f"{data['error']}"
            )

        response.raise_for_status()

        if not isinstance(data, dict):
            # response.json() either failed (data is None) or returned
            # something that isn't a JSON object at all. This happens, for
            # example, when an ngrok free-tier tunnel serves its own HTML
            # interstitial/warning page instead of proxying through to the
            # actual Kaggle server (the HTTP status can still be 200).
            # Silently returning "" here (the previous behavior) meant this
            # failure surfaced many steps downstream as a confusing
            # "Expecting value: line 1 column 1 (char 0)" JSON-parse error
            # instead of the real cause.
            raise RuntimeError(
                f"Kaggle model server returned a non-JSON response body (HTTP "
                f"{response.status_code}). This often means the ngrok tunnel URL is stale/expired "
                f"or is showing an interstitial page instead of reaching the actual server. "
                f"First 200 chars of the response: {response.text[:200]!r}"
            )

        generated_text = data.get("response") or data.get("answer") or ""
        if not generated_text:
            raise RuntimeError(
                f"Kaggle model server returned HTTP {response.status_code} but no usable "
                f"'response'/'answer' text (response keys were: {list(data.keys())}). The model "
                "may have generated nothing, or the server's response schema doesn't match what "
                "this client expects."
            )
        return generated_text

    def generate_text(
        self,
        prompt: str,
        model: str = "qwen2.5-coder:14b-instruct-q5_K_M",
        temperature: float = 0.7,
        max_tokens: int = 2000,
        max_retries: int = 2,
    ) -> str:
        """
        Generate text using a model on Kaggle.

        Args:
            prompt: Input prompt
            model: Model name
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            max_retries: Retries on a transient GPU-memory error. A single
                Kaggle GPU has very little spare VRAM once the 7B model is
                loaded, so a "CUDA out of memory" response is often
                transient (another request just finished and freed memory,
                or the server's own OOM handler already ran
                torch.cuda.empty_cache()). Rather than surfacing that
                straight to the user as "I couldn't get an answer", retry
                a couple of times with backoff and — since a smaller
                KV-cache is more likely to fit — a shrinking max_tokens.

        Returns:
            Generated text
        """
        attempt_tokens = max_tokens
        last_exc: Optional[Exception] = None

        for attempt in range(max_retries + 1):
            try:
                return self._post_generate(prompt, model, temperature, attempt_tokens)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
                # A single shared/contended Kaggle GPU (plus an ngrok free
                # tunnel in front of it) can be slow enough on an
                # individual request to trip the read timeout even though
                # the server is healthy — this showed up in practice as a
                # chapter permanently failing with "Read timed out" on an
                # otherwise-working backend. Treat like the OOM retry path:
                # a transient hiccup worth one more attempt with backoff,
                # rather than failing the whole chapter outright.
                last_exc = e
                if attempt >= max_retries:
                    logger.error(f"Text generation timed out after {attempt + 1} attempts: {e}")
                    raise
                logger.warning(
                    "Kaggle generate_text timed out/disconnected (attempt %s/%s): %s. Retrying after backoff.",
                    attempt + 1, max_retries + 1, e,
                )
                time.sleep(3.0 * (attempt + 1))
            except requests.exceptions.RequestException as e:
                logger.error(f"Text generation failed: {e}")
                raise
            except RuntimeError as e:
                last_exc = e
                is_retryable = any(marker in str(e).lower() for marker in _RETRYABLE_ERROR_MARKERS)
                if not is_retryable or attempt >= max_retries:
                    raise
                next_tokens = max(256, attempt_tokens // 2)
                logger.warning(
                    "Kaggle generate_text hit a retryable error (attempt %s/%s): %s. "
                    "Retrying with max_tokens=%s after backoff.",
                    attempt + 1, max_retries + 1, e, next_tokens,
                )
                time.sleep(2.0 * (attempt + 1))
                attempt_tokens = next_tokens

        if last_exc:
            raise last_exc
        raise RuntimeError("Kaggle generate_text failed for an unknown reason.")

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for texts.

        Args:
            texts: List of texts to embed

        Returns:
            List of embedding vectors
        """
        try:
            payload = {"texts": texts}
            response = self.session.post(
                f"{self.base_url}/api/embed",
                json=payload,
                timeout=self.timeout,
            )
            try:
                data = response.json()
            except ValueError:
                data = None
            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError(
                    f"Kaggle model server returned an error (HTTP {response.status_code}): "
                    f"{data['error']}"
                )
            response.raise_for_status()
            return data.get("embeddings", []) if isinstance(data, dict) else []
        except requests.exceptions.RequestException as e:
            logger.error(f"Embedding generation failed: {e}")
            raise

    def transcribe_audio(self, audio_path: str) -> str:
        """
        Transcribe audio file using Whisper.

        Args:
            audio_path: Path to audio file or base64 encoded audio

        Returns:
            Transcribed text
        """
        try:
            # If audio_path is a file path, read and encode it
            if Path(audio_path).exists():
                with open(audio_path, "rb") as f:
                    audio_data = base64.b64encode(f.read()).decode("utf-8")
                payload = {"audio_data_b64": audio_data}
            else:
                # Assume it's already base64 encoded
                payload = {"audio_data_b64": audio_path}

            response = self.session.post(
                f"{self.base_url}/api/transcribe_audio",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
            return data.get("transcription", "")
        except requests.exceptions.RequestException as e:
            logger.error(f"Audio transcription failed: {e}")
            raise

    def analyze_video(self, video_url: str, prompt: str = "") -> str:
        """
        Analyze video using vision models.

        Args:
            video_url: URL to video file
            prompt: Analysis prompt

        Returns:
            Video analysis result
        """
        try:
            payload = {
                "video_url": video_url,
                "prompt": prompt or "Summarize the key points of the video.",
            }
            response = self.session.post(
                f"{self.base_url}/api/analyze_video",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
            return data.get("analysis", "")
        except requests.exceptions.RequestException as e:
            logger.error(f"Video analysis failed: {e}")
            raise

    def close(self):
        """Close the session."""
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
