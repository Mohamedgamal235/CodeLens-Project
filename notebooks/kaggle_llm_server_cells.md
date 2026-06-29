# Kaggle LLM Server Cells

This notebook runs the heavy LLM only. The local FastAPI app does upload, analysis, FAISS RAG, SQLite, and PPTX slides. Kaggle receives `context + question` and returns an answer.

---

## Cell 1 — Install dependencies

```python
!pip install -q fastapi uvicorn[standard] transformers==4.52.4 accelerate bitsandbytes pyngrok huggingface-hub requests pydantic
```

---

## Cell 2 — Tokens and model settings

```python
import os

# Do not commit these tokens to GitHub.
# Since you said you will not use Kaggle Secrets, paste temporarily here in a private notebook.
HF_TOKEN = "hf_your_token_here"          # optional for public models, needed for gated models
NGROK_TOKEN = "your_ngrok_token_here"    # required
API_KEY = "secret123"                    # must match CODELENS_REMOTE_LLM_API_KEY in local .env

# Option A: Mistral. Good general instruct model, heavier.
MODEL_NAME = "mistralai/Mistral-7B-Instruct-v0.3"

# Option B: Qwen Coder. Better for code, usually recommended for this project.
# MODEL_NAME = "Qwen/Qwen2.5-Coder-7B-Instruct"

MAX_INPUT_TOKENS = 16000
DEFAULT_MAX_NEW_TOKENS = 900
```

---

## Cell 3 — HuggingFace login

```python
from huggingface_hub import login

if HF_TOKEN and HF_TOKEN != "hf_your_token_here":
    login(token=HF_TOKEN)
else:
    print("HF token skipped. Public models may still load if accessible.")
```

---

## Cell 4 — Load model in 4-bit

```python
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig

quant_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_use_double_quant=True,
)

tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    device_map="auto",
    quantization_config=quant_config,
    torch_dtype=torch.float16,
    trust_remote_code=True,
)

if tokenizer.pad_token_id is None and tokenizer.eos_token_id is not None:
    tokenizer.pad_token = tokenizer.eos_token

print("Loaded:", MODEL_NAME)
```

---

## Cell 5 — Generation helpers

```python
import torch

SYSTEM_PROMPT = """
You are CodeLens, a codebase analysis assistant.
Answer using ONLY the provided project context.
Do not invent files, functions, classes, or behavior.
Mention relevant file names and line ranges when possible.
If the answer is not clear from the context, say that clearly.
Keep the answer direct and useful. For project-brain or slide-outline prompts, return valid JSON only when requested.
""".strip()


def build_chat_prompt(question: str, context: str) -> str:
    user_content = f"Context:\n{context}\n\nQuestion: {question}"
    if getattr(tokenizer, "chat_template", None):
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return f"[SYSTEM]\n{SYSTEM_PROMPT}\n\n[USER]\n{user_content}\n\n[ASSISTANT]\n"


def generate_from_prompt(prompt: str, max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS) -> str:
    inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=MAX_INPUT_TOKENS)
    device = next(model.parameters()).device
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        output_ids = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    generated_ids = output_ids[0][inputs["input_ids"].shape[-1]:]
    return tokenizer.decode(generated_ids, skip_special_tokens=True).strip()


def answer_question(question: str, context: str, max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS) -> str:
    prompt = build_chat_prompt(question, context)
    return generate_from_prompt(prompt, max_new_tokens=max_new_tokens)
```

---

## Cell 6 — FastAPI server

```python
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI(title="CodeLens Kaggle LLM Server")

class GenerateRequest(BaseModel):
    question: str
    context: str
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS

class GenerateTextRequest(BaseModel):
    prompt: str
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS


def check_auth(authorization: str | None):
    if not API_KEY:
        return
    expected = f"Bearer {API_KEY}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/health")
def health():
    return {"status": "ok", "model_name": MODEL_NAME}


@app.post("/generate")
def generate(req: GenerateRequest, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    answer = answer_question(req.question, req.context, req.max_new_tokens)
    return {
        "answer": answer,
        "provider": "kaggle-ngrok",
        "model_name": MODEL_NAME,
    }


@app.post("/generate-text")
def generate_text(req: GenerateTextRequest, authorization: str | None = Header(default=None)):
    check_auth(authorization)
    text = generate_from_prompt(req.prompt, req.max_new_tokens)
    return {
        "text": text,
        "provider": "kaggle-ngrok",
        "model_name": MODEL_NAME,
    }
```

---

## Cell 7 — Start ngrok + uvicorn

```python
import socket, threading, time
import uvicorn
from pyngrok import ngrok

if not NGROK_TOKEN or NGROK_TOKEN == "your_ngrok_token_here":
    raise RuntimeError("Paste your NGROK_TOKEN first.")

ngrok.set_auth_token(NGROK_TOKEN)


def free_port():
    s = socket.socket()
    s.bind(("", 0))
    port = s.getsockname()[1]
    s.close()
    return port

port = free_port()
public_url = ngrok.connect(port).public_url

print("Public URL:", public_url)
print("Health:", public_url + "/health")
print("Local .env values:")
print("CODELENS_LLM_PROVIDER=remote")
print(f"CODELENS_REMOTE_LLM_URL={public_url}")
print(f"CODELENS_REMOTE_LLM_API_KEY={API_KEY}")


def run_server():
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False)

threading.Thread(target=run_server, daemon=True).start()
time.sleep(3)
```

---

## Cell 8 — Test Kaggle server from inside Kaggle

```python
import requests

r = requests.get(public_url + "/health")
print(r.status_code, r.json())

payload = {
    "question": "What does this project do?",
    "context": "File: app/main.py lines 1-20\nThis FastAPI app includes project upload, analysis, chat, and slides routers.",
    "max_new_tokens": 120,
}
headers = {"Authorization": f"Bearer {API_KEY}"}

r = requests.post(public_url + "/generate", json=payload, headers=headers)
print(r.status_code)
print(r.text[:1000])
```

---

## Cell 9 — Paste ngrok URL into local `.env`

After Cell 7 prints the URL, open your local project `.env` file and put:

```env
CODELENS_LLM_PROVIDER=remote
CODELENS_REMOTE_LLM_URL=https://your-ngrok-url.ngrok-free.app
CODELENS_REMOTE_LLM_API_KEY=secret123
```

Restart local FastAPI after changing `.env`.
