# CodeLens Project Brain Upgrade

This version changes the system from metadata-only slides to code-aware project understanding.

## What changed

1. `chunks.json` now contains line-window chunks from every supported readable source file.
   - Old behavior: mostly function/class chunks and previews.
   - New behavior: every supported text/code file is split into chunks, so RAG covers the actual code.

2. New `ProjectBrainService`.
   - Reads all chunks from `storage/projects/{project_id}/outputs/chunks.json`.
   - Sends them to the remote Kaggle LLM in batches when `use_llm=true`.
   - Saves the full summary into `project_brain.json`.

3. Chat now uses:
   - `PROJECT_BRAIN_SUMMARY`
   - plus relevant RAG source-code chunks.

4. Slides now use `project_brain.json` and generate these fixed slides:
   1. Project Overview
   2. Main Files & Modules
   3. Architecture / Layers
   4. Data Flow
   5. Important Functions
   6. Complexity Hotspots
   7. Summary & Recommendations

## Recommended demo flow

1. Start Kaggle LLM server.
2. Set `.env` to `CODELENS_LLM_PROVIDER=remote` and paste ngrok URL.
3. Start FastAPI.
4. Start Streamlit.
5. Upload a ZIP project with auto-analysis ON.
6. Build RAG Index.
7. Build / Refresh Project Brain.
8. Ask chat questions with remote LLM ON.
9. Generate slides with Mistral/Qwen project brain ON.

## Kaggle changes required?

No endpoint changes are required. The same `/generate` and `/generate-text` endpoints work.

Recommended Kaggle notebook settings:

```python
MAX_INPUT_TOKENS = 16000
DEFAULT_MAX_NEW_TOKENS = 900
```

For Qwen or Mistral, keep the 4-bit loading setup.
