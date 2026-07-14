
from typing import Optional
import time
import requests

from config import get_settings, LLM_PROVIDER, NETWORK_MODE
from llm_adapter import get_llm
from kaggle_client import KaggleModelClient


class LLMClient:
    """Client for the LLM generation endpoint, supporting both remote and local (Ollama) models.

    This class acts as a unified interface, routing requests to either a remote LLM
    (if NETWORK_MODE is not 'air-gapped') or a local Ollama instance (if 'air-gapped').
    """

    _session: Optional[requests.Session] = None

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: Optional[int] = None,
        max_retries: int = 2,
    ):
        settings = get_settings()

        self.base_url = (base_url or settings.remote_llm_url).strip()
        self.api_key = api_key or settings.remote_llm_api_key
        self.timeout = timeout or settings.llm_timeout
        self.max_retries = max_retries

        if NETWORK_MODE != "air-gapped":
            if LLMClient._session is None:
                LLMClient._session = requests.Session()

    def _generate_url(self) -> str:
        if not self.base_url:
            raise RuntimeError(
                "Remote LLM URL is missing. Set CODELENS_REMOTE_LLM_URL in your .env file "
                "to the public ngrok/Kaggle endpoint that serves the model."
            )

        url = self.base_url.rstrip("/")

        if url.endswith("/generate") or url.endswith("/generate-text"):
            return url

        return url + "/generate"

    @staticmethod
    def _extract_text(data) -> str:
        if isinstance(data, str):
            return data

        if not isinstance(data, dict):
            return str(data)

        for key in ("text", "answer", "content", "generated_text", "response"):
            if key in data and isinstance(data[key], str):
                return data[key]

        if "choices" in data and data["choices"]:
            choice = data["choices"][0]
            if isinstance(choice, dict):
                if "text" in choice:
                    return choice["text"]
                if "message" in choice and "content" in choice["message"]:
                    return choice["message"]["content"]

        return str(data)

    def generate(
        self,
        prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        reasoning: bool = False,
    ) -> str:
        settings = get_settings()
        
        if NETWORK_MODE == "air-gapped":
            # Use local Ollama LLM
            llm = get_llm(reasoning=reasoning)
            return llm.invoke(prompt)
        elif settings.llm_provider == "kaggle":
            # Use Kaggle model server
            kaggle_client = KaggleModelClient(settings.kaggle_base_url)
            model = "deepseek-r1:14b-qwen-distill-q4_K_M" if reasoning else "qwen2.5-coder:14b-instruct-q5_K_M"
            return kaggle_client.generate_text(prompt, model=model, temperature=temperature, max_tokens=max_tokens)
        else:
            # Use remote LLM
            url = self._generate_url()

            headers = {
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "Authorization": f"Bearer {self.api_key}",
            }

            payload = {
                "prompt": prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "max_new_tokens": max_tokens,
            }

            last_error: Optional[Exception] = None
            retryable_status = {502, 503, 504}

            for attempt in range(self.max_retries + 1):
                try:
                    response = self._session.post(
                        url,
                        json=payload,
                        headers=headers,
                        timeout=self.timeout,
                    )
                except requests.RequestException as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    raise RuntimeError(
                        f"Failed to reach the remote LLM after {attempt + 1} attempt(s): {exc}. "
                        "Check that your Kaggle notebook / ngrok tunnel is still running and that "
                        "CODELENS_REMOTE_LLM_URL in .env is up to date."
                    ) from exc

                if response.status_code in retryable_status and attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue

                if response.status_code == 401 or response.status_code == 403:
                    raise RuntimeError(
                        "Remote LLM rejected the request (auth error). "
                        "Check that CODELENS_REMOTE_LLM_API_KEY in .env matches the server\'s key."
                    )

                if response.status_code >= 400:
                    raise RuntimeError(
                        f"Remote LLM returned HTTP {response.status_code}: {response.text[:500]}"
                    )

                data = response.json()
                return self._extract_text(data)

            if last_error:
                raise RuntimeError(f"Failed to call remote LLM: {last_error}") from last_error

            raise RuntimeError("Failed to call remote LLM: unknown error.")
