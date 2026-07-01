"""
Kaggle LLM server for CodeLens Chat using Qwen/Qwen2.5-Coder-7B-Instruct.

Behavior:
- The model is preloaded before the API is used.
- Use 4-bit quantization on Kaggle to reduce memory usage.
"""

import asyncio
import os
import threading
import traceback
from typing import Optional

import torch
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel


MODEL_NAME = os.getenv("MODEL_NAME", "Qwen/Qwen2.5-Coder-7B-Instruct")
API_KEY = os.getenv("CODELENS_REMOTE_LLM_API_KEY", "secret123")
USE_4BIT = os.getenv("USE_4BIT", "true").lower() in {"1", "true", "yes"}
MAX_INPUT_TOKENS = int(os.getenv("MAX_INPUT_TOKENS", "5000"))

app = FastAPI(title="CodeLens Kaggle Qwen LLM Server")

_tokenizer = None
_model = None
_model_lock = threading.Lock()


class GenerateRequest(BaseModel):
    prompt: str
    temperature: float = 0.2
    max_tokens: Optional[int] = 1200
    max_new_tokens: Optional[int] = None


def check_auth(x_api_key: Optional[str], authorization: Optional[str]) -> None:
    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()

    if x_api_key == API_KEY or bearer == API_KEY:
        return

    raise HTTPException(status_code=401, detail="Invalid API key")


def load_model_once():
    global _tokenizer, _model

    with _model_lock:
        if _tokenizer is not None and _model is not None:
            return _tokenizer, _model

        from transformers import AutoModelForCausalLM, AutoTokenizer

        print("=" * 80)
        print(f"Loading model now: {MODEL_NAME}")
        print(f"CUDA available: {torch.cuda.is_available()}")
        print(f"USE_4BIT: {USE_4BIT}")
        print("=" * 80)

        hf_token = os.getenv("HF_TOKEN") or None

        _tokenizer = AutoTokenizer.from_pretrained(
            MODEL_NAME,
            trust_remote_code=True,
            token=hf_token,
        )

        if _tokenizer.pad_token_id is None:
            _tokenizer.pad_token = _tokenizer.eos_token

        if torch.cuda.is_available() and USE_4BIT:
            from transformers import BitsAndBytesConfig

            quant_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4",
            )

            _model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                quantization_config=quant_config,
                device_map="auto",
                trust_remote_code=True,
                token=hf_token,
            )
        elif torch.cuda.is_available():
            _model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                torch_dtype=torch.float16,
                device_map="auto",
                trust_remote_code=True,
                token=hf_token,
            )
        else:
            _model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                torch_dtype=torch.float32,
                device_map="cpu",
                trust_remote_code=True,
                token=hf_token,
            )

        _model.eval()
        print("Model loaded successfully. API is ready.")
        return _tokenizer, _model


def build_chat_prompt(tokenizer, prompt: str) -> str:
    system_text = (
        "You are a precise software project analysis assistant. "
        "Return only the JSON requested by the prompt. "
        "Do not add markdown outside JSON."
    )

    messages = [
        {"role": "system", "content": system_text},
        {"role": "user", "content": prompt},
    ]

    if hasattr(tokenizer, "apply_chat_template"):
        return tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

    return f"{system_text}\n\n{prompt}"


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_name": MODEL_NAME,
        "cuda": torch.cuda.is_available(),
        "use_4bit": USE_4BIT,
        "model_loaded": _model is not None,
        "max_input_tokens": MAX_INPUT_TOKENS,
    }


@app.post("/generate")
def generate(
    request: GenerateRequest,
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    try:
        check_auth(x_api_key=x_api_key, authorization=authorization)

        tok, mdl = load_model_once()
        prompt_text = build_chat_prompt(tok, request.prompt)

        inputs = tok(
            prompt_text,
            return_tensors="pt",
            truncation=True,
            max_length=MAX_INPUT_TOKENS,
        )

        model_device = next(mdl.parameters()).device
        inputs = {key: value.to(model_device) for key, value in inputs.items()}

        max_new_tokens = min(request.max_new_tokens or request.max_tokens or 900, 1200)
        temperature = float(request.temperature)

        gen_kwargs = {
            **inputs,
            "max_new_tokens": max_new_tokens,
            "do_sample": temperature > 0,
            "repetition_penalty": 1.05,
            "pad_token_id": tok.eos_token_id,
        }

        if temperature > 0:
            gen_kwargs["temperature"] = max(temperature, 0.01)
            gen_kwargs["top_p"] = 0.9

        with torch.no_grad():
            output_ids = mdl.generate(**gen_kwargs)

        generated_ids = output_ids[0][inputs["input_ids"].shape[-1]:]
        text = tok.decode(generated_ids, skip_special_tokens=True).strip()

        return {"text": text, "model": MODEL_NAME}

    except Exception as exc:
        traceback.print_exc()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/generate-text")
def generate_text(
    request: GenerateRequest,
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    return generate(
        request=request,
        x_api_key=x_api_key,
        authorization=authorization,
    )


def start_ngrok(port: int = 8000):
    ngrok_token = os.getenv("NGROK_AUTH_TOKEN", "").strip()

    if not ngrok_token or ngrok_token == "PASTE_NGROK_TOKEN_HERE":
        print("NGROK_AUTH_TOKEN is missing or still placeholder. Server will run without creating a new public tunnel.")
        return None

    from pyngrok import ngrok

    ngrok.set_auth_token(ngrok_token)
    public_url = ngrok.connect(port).public_url

    print("=" * 80)
    print(f"Public ngrok URL: {public_url}")
    print("Use this in local .env:")
    print(f"CODELENS_REMOTE_LLM_URL={public_url}/generate")
    print("=" * 80)

    return public_url


def preload_model():
    print("Preloading Qwen before starting API...")
    load_model_once()


def run_server(port: int = 8000):
    import nest_asyncio
    import uvicorn

    nest_asyncio.apply()
    preload_model()
    start_ngrok(port=port)

    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=port,
        log_level="info",
    )
    server = uvicorn.Server(config)

    loop = asyncio.get_event_loop()
    loop.run_until_complete(server.serve())


if __name__ == "__main__":
    run_server(port=8000)
