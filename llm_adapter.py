
import os
from pathlib import Path

from langchain_community.llms import Ollama
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from config import *

def get_llm(reasoning=False):
    """Returns the locally-running LLM. Drop-in for ChatAnthropic."""
    model = OLLAMA_REASONING_MODEL if reasoning else OLLAMA_MODEL
    return Ollama(
        base_url=OLLAMA_BASE_URL,
        model=model,
        temperature=0.1,
        num_ctx=32768,       # context window
        num_gpu=-1,          # use all available GPUs
    )

def _resolve_embedding_model_path() -> str:
    """Resolve embedding model path, falling back to a known working model."""
    model_path = EMBEDDING_MODEL_PATH
    
    # Check if the path exists as a local directory
    if os.path.isdir(model_path):
        return model_path
    
    # Check relative to project root
    project_root = Path(__file__).resolve().parents[1]
    local_path = project_root / model_path
    if local_path.is_dir():
        return str(local_path)
    
    # Fall back to a well-known small model from sentence-transformers
    # This model will be downloaded on first use if network is available
    fallback = "sentence-transformers/all-MiniLM-L6-v2"
    print(f"[embedding] Model path '{model_path}' not found locally, falling back to '{fallback}'")
    return fallback

def _configure_huggingface_auth() -> None:
    token = os.getenv("HF_TOKEN", "").strip() or os.getenv("HUGGINGFACE_HUB_TOKEN", "").strip()
    if not token:
        return

    os.environ.setdefault("HF_TOKEN", token)
    os.environ.setdefault("HUGGINGFACE_HUB_TOKEN", token)
    os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "1")

    try:
        from huggingface_hub import login
        login(token=token, add_to_git_credential=False)
    except Exception:
        pass


def get_embeddings():
    """Returns local sentence-transformer embeddings."""
    _configure_huggingface_auth()
    model_path = _resolve_embedding_model_path()
    
    # Auto-detect device: prefer CUDA if available, else CPU
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    return HuggingFaceEmbeddings(
        model_name=model_path,
        model_kwargs={'device': device},
        encode_kwargs={'normalize_embeddings': True},
    )

def get_vector_store(collection_name: str):
    """Returns a persistent local ChromaDB vector store."""
    return Chroma(
        collection_name=collection_name,
        embedding_function=get_embeddings(),
        persist_directory=CHROMA_PERSIST_DIR,
    )
