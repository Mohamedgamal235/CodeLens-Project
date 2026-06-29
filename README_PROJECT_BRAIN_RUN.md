# CodeLens Full-Code Project Brain Run Guide

This version is designed for the flow you described:

1. Upload a project ZIP or import a public GitHub repo.
2. Run analysis.
3. Generate chunks from every supported readable source file.
4. Build a FAISS RAG index.
5. Build a Project Brain from all code chunks using Kaggle/Mistral or Qwen.
6. Chat using Project Brain + relevant source chunks.
7. Generate exactly 7 slides from the Project Brain.

## What changed

- `chunks.json` now covers the full source files with line windows.
- `project_brain.json` is generated inside:

```text
storage/projects/{project_id}/outputs/project_brain.json
```

- Chat context now contains:

```text
PROJECT_BRAIN_SUMMARY
+
RETRIEVED_SOURCE_CODE_CHUNKS
```

- Slides are generated from Project Brain and have exactly:

```text
1. Project Overview
2. Main Files & Modules
3. Architecture / Layers
4. Data Flow
5. Important Functions
6. Complexity Hotspots
7. Summary & Recommendations
```

## Local run

Terminal 1:

```bash
uvicorn app.main:app --reload
```

Terminal 2:

```bash
streamlit run frontend_streamlit/app_streamlit.py
```

## Required `.env` for Kaggle remote LLM

```env
CODELENS_LLM_PROVIDER=remote
CODELENS_REMOTE_LLM_URL=https://your-ngrok-url.ngrok-free.dev
CODELENS_REMOTE_LLM_API_KEY=secret123
CODELENS_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
CODELENS_LLM_MAX_CONTEXT_CHARS=9000
CODELENS_LLM_MAX_NEW_TOKENS=512
CODELENS_REMOTE_LLM_TIMEOUT_SECONDS=180
CODELENS_PROJECT_BRAIN_BATCH_CHARS=8500
CODELENS_PROJECT_BRAIN_BATCH_OUTPUT_TOKENS=700
CODELENS_PROJECT_BRAIN_FINAL_OUTPUT_TOKENS=1400
```

## Streamlit test order

1. Test Backend.
2. Upload ZIP with auto-analysis ON.
3. Build RAG Index.
4. Build / Refresh Project Brain with Mistral/Qwen ON.
5. Ask questions in RAG Chat with remote LLM ON.
6. Generate Project Slides with Mistral/Qwen project brain ON.
7. Download PPTX.

## Kaggle changes

No new endpoint is required. The same notebook endpoints work:

```text
POST /generate
POST /generate-text
```

Recommended values in the Kaggle notebook:

```python
MAX_INPUT_TOKENS = 16000
DEFAULT_MAX_NEW_TOKENS = 900
```

Use Qwen Coder if you want stronger code understanding:

```python
MODEL_NAME = "Qwen/Qwen2.5-Coder-7B-Instruct"
```

or Mistral:

```python
MODEL_NAME = "mistralai/Mistral-7B-Instruct-v0.3"
```
