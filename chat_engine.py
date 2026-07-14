"""
RAG chat engine — answers questions about an analyzed project using the
same retrieval + LLM + JSON-parsing pattern slides_generator.py uses for
slide generation, so behavior (fallbacks, JSON robustness) stays consistent
across features.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import get_settings
from output_parser import parse_llm_json
from project_context import build_symbol_index, build_import_relations

_CHAT_PROMPT_PATH = Path(__file__).resolve().parent / "chat_prompt.txt"


def _format_chunks_for_prompt(chunks: List[Dict[str, Any]], max_chars_per_chunk: int = 1600) -> str:
    if not chunks:
        return "No relevant code chunks were retrieved for this question."

    parts = []
    for idx, chunk in enumerate(chunks, start=1):
        path = chunk.get("path", "unknown")
        language = chunk.get("language", "unknown")
        lines = f"{chunk.get('start_line', '?')}-{chunk.get('end_line', '?')}"
        symbols = ", ".join(
            symbol.get("name", "") for symbol in chunk.get("symbols", [])[:8]
        ) or "none"
        text = (chunk.get("text", "") or "")[:max_chars_per_chunk]

        parts.append(
            f"--- Chunk {idx}: {path} (lines {lines}, {language}) ---\n"
            f"Symbols: {symbols}\n"
            f"Code:\n{text}"
        )

    return "\n\n".join(parts)


def build_chat_prompt(
    project: Dict[str, Any],
    question: str,
    chunks: List[Dict[str, Any]],
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    settings = get_settings()
    template = _CHAT_PROMPT_PATH.read_text(encoding="utf-8")

    analysis = project.get("analysis", {})

    history_text = ""
    if history:
        history_lines = [
            f"{turn.get('role', 'user').upper()}: {turn.get('content', '')}"
            for turn in history[-6:]
        ]
        history_text = "\n".join(history_lines)

    payload = {
        "project_name": project.get("project_name"),
        "summary_text": project.get("summary_text"),
        "languages": analysis.get("languages", {}),
        "entry_points": analysis.get("entry_points", []),
        "main_modules": analysis.get("main_modules", []),
        # Real parsed dependencies (not just manifest file paths) plus
        # heuristic hardware/complexity estimates, so chat can answer
        # "what are the dependencies" / "what hardware do I need" / "how
        # complex is this project" accurately instead of guessing.
        "dependencies": analysis.get("dependencies", []),
        "hardware_requirements": analysis.get("hardware_requirements", {}),
        "complexity": analysis.get("complexity", {}),
        # Real detected problems in how files relate to each other:
        # circular imports, imports that look internal but don't resolve
        # to any real file, and files nothing else imports. Heuristic, but
        # grounded in this project's actual import data.
        "relation_issues": analysis.get("relation_issues", {}),
        # Full-project ground truth (every detected class/function/method,
        # and which files import which modules), not just whatever files
        # the retriever happened to surface — this is what lets chat name
        # specific real functions/classes and describe how files relate to
        # each other, even for files outside the retrieved chunks.
        "project_symbol_index": build_symbol_index(analysis, max_files=60),
        "project_import_relations": build_import_relations(analysis, max_files=60),
    }
    payload_text = json.dumps(payload, ensure_ascii=False, indent=2)

    code_context = _format_chunks_for_prompt(chunks)

    return (
        template.replace("{{PROJECT_PAYLOAD}}", payload_text)
        .replace("{{CODE_CONTEXT}}", code_context)
        .replace("{{QUESTION}}", question)
        .replace("{{HISTORY}}", history_text or "None")
    )


_STRICT_JSON_RETRY_PREFIX = (
    "Your previous response for this exact question got cut off before its JSON finished "
    "(it was too long and hit the output length limit), so it couldn't be used. Answer "
    "again, but keep \"answer\" focused and complete within a few solid paragraphs — "
    "still name specific real files/functions, just don't pad it — and make sure the "
    "JSON actually closes properly. Output ONLY the raw JSON object.\n\n"
)


def _generate_chat_json(llm_client: Any, prompt: str, max_tokens: int) -> Dict[str, Any]:
    """Same retry-once-on-malformed-JSON pattern used in slides_generator.py
    and video_generator.py. This mattered less for a single "whole answer"
    response than for multi-item batches, but chat was the one place that
    never got this: on the Kaggle backend (hard-capped at 1024 output
    tokens regardless of what's requested — chat_max_tokens defaults to
    2200, i.e. well above that ceiling), a sufficiently detailed answer
    routinely got cut off mid-JSON, which used to just surface as a raw,
    unparsed JSON fragment in the chat UI with no second attempt. Retrying
    with an explicit "keep it complete, not padded" instruction gives the
    model a real chance to self-correct into something that actually
    closes, instead of only ever falling back to output_parser's salvage
    logic."""
    raw_text = llm_client.generate(prompt=prompt, temperature=0.15, max_tokens=max_tokens)
    result = parse_llm_json(raw_text)
    # A confidently-parsed, complete response has more than just the
    # salvage fallback's bare answer text — low-effort heuristic: if the
    # first attempt's raw text didn't contain a full, closing JSON object
    # at all, it's worth one retry.
    if not _looks_like_complete_json_response(raw_text):
        retry_prompt = _STRICT_JSON_RETRY_PREFIX + prompt
        raw_text_retry = llm_client.generate(prompt=retry_prompt, temperature=0.1, max_tokens=max_tokens)
        retry_result = parse_llm_json(raw_text_retry)
        if _looks_like_complete_json_response(raw_text_retry):
            return retry_result
        # Neither attempt produced valid JSON — prefer whichever salvaged
        # answer text is longer/more complete rather than always taking
        # the retry blindly.
        if len((retry_result.get("answer") or "")) > len((result.get("answer") or "")):
            return retry_result
    return result


def _looks_like_complete_json_response(raw_text: str) -> bool:
    text = (raw_text or "").strip()
    if not text:
        return False
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return False
    try:
        json.loads(text[start:end + 1])
        return True
    except json.JSONDecodeError:
        return False


def answer_question(
    project: Dict[str, Any],
    question: str,
    chunks: List[Dict[str, Any]],
    llm_client: Optional[Any] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Returns (answer_dict, warning). answer_dict has keys:
    answer, important_files, flow_steps, confidence — same shape
    output_parser.parse_llm_json already normalizes to, so the same UI
    rendering (`output_parser.format_answer_for_ui`) works for chat too.
    """
    if not question or not question.strip():
        return (
            {
                "answer": "Please ask a question about the project.",
                "important_files": [],
                "flow_steps": [],
                "confidence": "low",
            },
            None,
        )

    analysis = project.get("analysis", {})
    has_any_project_data = bool(chunks) or bool(analysis.get("symbols"))

    if not has_any_project_data:
        # Nothing was retrieved AND the whole-project symbol index is also
        # empty — something upstream (extraction, scanning, or analysis)
        # didn't actually produce usable data for THIS project. Calling the
        # LLM in this state gives it nothing concrete to describe except
        # its own system instructions, which is how answers can end up
        # describing the analysis tool itself rather than the uploaded
        # project. Say so plainly instead of risking that.
        return (
            {
                "answer": (
                    "I don't have any analyzed code or symbols for this project to answer "
                    "from — the scan/analysis step may not have found any readable source "
                    "files. Try re-uploading the project, or check that the ZIP/repo actually "
                    "contains source files (not just binaries, assets, or an empty folder)."
                ),
                "important_files": [],
                "flow_steps": [],
                "confidence": "low",
            },
            "No chunks and no project symbols were available — skipped the LLM call.",
        )

    if llm_client is None:
        fallback_text = (
            f"No LLM is configured, so I can't generate a written answer. "
            f"Based on retrieval, the most relevant files for \"{question.strip()}\" are: "
            + ", ".join(c.get("path", "?") for c in chunks[:5]) if chunks else
            "No LLM configured and no relevant chunks were found for this question."
        )
        return (
            {
                "answer": fallback_text,
                "important_files": [{"path": c.get("path", ""), "reason": "Retrieved as relevant"} for c in chunks[:5]],
                "flow_steps": [],
                "confidence": "low",
            },
            "LLM client was not provided. Returned retrieval-only fallback.",
        )

    try:
        settings = get_settings()
        prompt = build_chat_prompt(project, question, chunks, history=history)
        return _generate_chat_json(llm_client, prompt, max_tokens=settings.chat_max_tokens), None
    except Exception as exc:
        return (
            {
                "answer": (
                    "I couldn't get an answer from the model. "
                    f"Error: {exc}. Here are the most relevant files found by retrieval instead."
                ),
                "important_files": [{"path": c.get("path", ""), "reason": "Retrieved as relevant"} for c in chunks[:5]],
                "flow_steps": [],
                "confidence": "low",
            },
            f"LLM chat call failed: {exc}",
        )
