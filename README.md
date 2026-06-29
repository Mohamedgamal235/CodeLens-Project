# CodeLens — Local RAG + Kaggle LLM + Slides

Final architecture for the deadline:

- Local app handles: upload ZIP/files, public GitHub import, SQLite metadata, static analysis, graph, chunks, FAISS RAG, chat history, and PPTX slides.
- Kaggle handles: heavy LLM only. It receives retrieved context + question and returns the answer through ngrok.

## 1) Local setup

```bash
cd codelens_local_rag_kaggle_llm_app
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Open:

```text
http://127.0.0.1:8000/docs
```

## 2) First local test without Kaggle

Keep `.env` as:

```env
CODELENS_LLM_PROVIDER=none
```

Then test:

1. `POST /api/projects/upload` with `auto_analyze=true`.
2. Copy `project_id`.
3. `POST /api/rag/{project_id}/index`.
4. `POST /api/chat/{project_id}` with `use_llm=false`.
5. `POST /api/slides/{project_id}/generate`.
6. `GET /api/slides/{project_id}/download`.

This proves upload, analysis, FAISS retrieval, and PPTX work locally.

## 3) Kaggle LLM server

Use the cells in:

```text
notebooks/kaggle_llm_server_cells.md
```

Kaggle will print:

```env
CODELENS_LLM_PROVIDER=remote
CODELENS_REMOTE_LLM_URL=https://your-ngrok-url.ngrok-free.app
CODELENS_REMOTE_LLM_API_KEY=secret123
```

Paste these into local `.env`, then restart local FastAPI.

## 4) Local test with Kaggle LLM

After Kaggle is running and local `.env` is updated:

```json
POST /api/chat/{project_id}
{
  "question": "Explain the main flow of this project",
  "top_k": 5,
  "use_llm": true
}
```

Local app will:

```text
FAISS search locally -> send top chunks to Kaggle -> get LLM answer -> return sources
```

## 5) Slides

Generate slides:

```http
POST /api/slides/{project_id}/generate
```

Body:

```json
{
  "max_slides": 8,
  "use_llm": false,
  "include_recommendations": true
}
```

Download:

```http
GET /api/slides/{project_id}/download
```

`use_llm=false` is recommended for stable deadline demo. It creates deterministic slides from `manifest.json`, `graph.json`, `symbols.json`, `complexity.json`, and `chunks.json`.

## 6) APIs

### Project

```text
POST /api/projects/upload
POST /api/projects/import-github
GET  /api/projects/{project_id}
GET  /api/projects/{project_id}/files
GET  /api/projects/{project_id}/manifest
GET  /api/projects/{project_id}/status
```

### Analysis

```text
POST /api/analysis/{project_id}/run
GET  /api/analysis/{project_id}/graph
GET  /api/analysis/{project_id}/symbols
GET  /api/analysis/{project_id}/chunks
GET  /api/analysis/{project_id}/complexity
```

### RAG / Chat

```text
POST /api/rag/{project_id}/index
GET  /api/rag/{project_id}/search
POST /api/chat/{project_id}
GET  /api/chat/{project_id}/history
```

### Slides

```text
POST /api/slides/{project_id}/generate
GET  /api/slides/{project_id}/outline
GET  /api/slides/{project_id}/download
```

## 7) Runtime files not pushed to GitHub

`.gitignore` excludes:

```text
.venv/
codelens.db
storage/projects/
.env
__pycache__/
```
