from typing import Optional
import requests

from core.config import get_settings


class RemoteLLMClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        settings = get_settings()

        self.base_url = (base_url or settings.remote_llm_url).strip()
        self.api_key = api_key or settings.remote_llm_api_key
        self.timeout = timeout or settings.llm_timeout

    def _generate_url(self) -> str:
        if not self.base_url:
            raise RuntimeError("Remote LLM URL is missing. Add CODELENS_REMOTE_LLM_URL in .env")

        url = self.base_url.rstrip("/")

        if url.endswith("/generate") or url.endswith("/generate-text"):
            return url

        return url + "/generate"

    def generate(
        self,
        prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> str:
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

        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Failed to call remote LLM: {exc}") from exc

        if response.status_code >= 400:
            raise RuntimeError(
                f"Remote LLM returned HTTP {response.status_code}: {response.text[:500]}"
            )

        data = response.json()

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