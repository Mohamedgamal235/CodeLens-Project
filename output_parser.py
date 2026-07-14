import json
import re
from typing import Any, Dict, List, Optional


def _strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()

    return cleaned


def _find_json_objects(text: str) -> List[Dict[str, Any]]:
    """
    Extract all valid JSON objects from messy LLM output.

    Handles cases where the model returns:
    - explanation before JSON
    - schema before answer
    - multiple JSON objects
    - markdown code fences
    """
    cleaned = _strip_code_fences(text)
    decoder = json.JSONDecoder()

    objects: List[Dict[str, Any]] = []
    index = 0

    while index < len(cleaned):
        brace_index = cleaned.find("{", index)

        if brace_index == -1:
            break

        try:
            obj, end_index = decoder.raw_decode(cleaned[brace_index:])

            if isinstance(obj, dict):
                objects.append(obj)

            index = brace_index + end_index

        except json.JSONDecodeError:
            index = brace_index + 1

    return objects


def _select_best_json_object(objects: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Select the best JSON object from model output.

    Priority:
    1. Object containing answer + confidence.
    2. Object containing answer.
    3. Last JSON object.
    """
    if not objects:
        return {}

    valid_answer_objects = [
        obj
        for obj in objects
        if isinstance(obj, dict)
        and isinstance(obj.get("answer"), str)
        and "confidence" in obj
    ]

    if valid_answer_objects:
        return valid_answer_objects[-1]

    answer_objects = [
        obj
        for obj in objects
        if isinstance(obj, dict)
        and isinstance(obj.get("answer"), str)
    ]

    if answer_objects:
        return answer_objects[-1]

    return objects[-1]


def extract_json_text(text: str) -> str:
    """
    Backward-compatible helper used by slides_generator.py.

    It returns the best JSON object as text.
    """
    if not text:
        return ""

    objects = _find_json_objects(text)

    if objects:
        best_object = _select_best_json_object(objects)
        return json.dumps(best_object, ensure_ascii=False)

    cleaned = _strip_code_fences(text)
    start = cleaned.find("{")
    end = cleaned.rfind("}")

    if start != -1 and end != -1 and end > start:
        return cleaned[start:end + 1]

    return cleaned


def _normalize_important_files(value: Any) -> List[Dict[str, str]]:
    if value is None:
        return []

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []

        return [
            {
                "path": value,
                "reason": "",
            }
        ]

    if not isinstance(value, list):
        return []

    normalized: List[Dict[str, str]] = []

    for item in value:
        if isinstance(item, dict):
            path = str(item.get("path", "")).strip()
            reason = str(item.get("reason", "")).strip()

            if path:
                normalized.append(
                    {
                        "path": path,
                        "reason": reason,
                    }
                )

        elif isinstance(item, str):
            path = item.strip()

            if path:
                normalized.append(
                    {
                        "path": path,
                        "reason": "",
                    }
                )

    # Defensive cap to match the "AT MOST 6" instruction in chat_prompt.txt —
    # a weaker model over-enumerating every loosely-related file (e.g.
    # listing 20+ individual DTO files one by one) is exactly what made a
    # chat answer look like an unstylized data dump rather than a curated
    # answer, even after the JSON itself parses correctly.
    return normalized[:6]


def _normalize_flow_steps(value: Any) -> List[str]:
    if value is None:
        return []

    if isinstance(value, str):
        value = value.strip()
        return [value] if value else []

    if not isinstance(value, list):
        return []

    return [
        str(item).strip()
        for item in value
        if str(item).strip()
    ]


def _normalize_confidence(value: Any) -> str:
    confidence = str(value or "medium").strip().lower()

    if confidence not in {"high", "medium", "low"}:
        return "medium"

    return confidence


def _normalize_answer(value: Any, _depth: int = 0) -> str:
    if value is None:
        return ""

    if isinstance(value, str):
        text = value.strip()
        # Occasionally the model double-encodes: "answer" is a plain JSON
        # string type, but its *content* is itself JSON text (e.g.
        # '{"summary": "..."}') rather than prose — valid as far as the
        # outer parse is concerned, so this would otherwise slip through
        # untouched and show literal braces/quotes in the chat UI. Only
        # attempt this for strings that look unambiguously like a full
        # JSON object/array (avoids misfiring on prose that merely
        # mentions a dict/config inline).
        if _depth < 4 and len(text) > 1 and text[0] in "{[" and text[-1] in "}]":
            try:
                nested = json.loads(text)
            except (json.JSONDecodeError, ValueError):
                nested = None
            if isinstance(nested, (dict, list)):
                unwrapped = _normalize_answer(nested, _depth + 1)
                if unwrapped:
                    return unwrapped
        return text

    if isinstance(value, list):
        return "\n".join(
            piece for piece in (_normalize_answer(item, _depth + 1) for item in value) if piece
        )

    if isinstance(value, dict):
        # Weaker models sometimes nest the actual prose one level deeper
        # (e.g. {"answer": {"text": "..."}}) instead of returning a plain
        # string, especially right after being shown a lot of nested JSON
        # in the project payload. Prefer whichever recognizable text field
        # is present rather than falling through to a raw dict dump.
        if _depth < 4:
            for key in ("answer", "text", "summary", "content", "description", "message"):
                if key in value:
                    nested = _normalize_answer(value[key], _depth + 1)
                    if nested:
                        return nested

        # No recognizable text field — this is what used to leak as a raw
        # Python dict repr (e.g. "{'key': 'value'}") straight into the chat
        # UI. Render it as readable lines instead.
        if _depth >= 4:
            return ""
        lines = []
        for key, val in value.items():
            val_text = _normalize_answer(val, _depth + 1) if isinstance(val, (dict, list)) else str(val).strip()
            if val_text:
                lines.append(f"**{key}**: {val_text}")
        return "\n".join(lines)

    return str(value).strip()


def _salvage_answer_from_truncated_json(text: str) -> Optional[str]:
    """Last-resort recovery for a response that got cut off mid-generation
    — e.g. a backend silently enforcing a hard output-token ceiling lower
    than what was requested — before its JSON ever closes. json.loads()
    always fails on that, and the old fallback was to show the raw,
    unclosed JSON text verbatim (visible braces/quotes and all) as the
    "answer", which is exactly the "shown as unstyled json" symptom.
    Manually walks the "answer" field's string value instead, handling
    JSON escape sequences by hand, and returns whatever was captured
    before truncation cut it off — an incomplete sentence beats a wall of
    raw JSON syntax.
    """
    match = re.search(r'"answer"\s*:\s*"', text)
    if not match:
        return None

    i = match.end()
    n = len(text)
    chars: List[str] = []
    escape_map = {'"': '"', "\\": "\\", "/": "/", "n": "\n", "t": "\t", "r": "\r"}

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in escape_map:
                chars.append(escape_map[nxt])
                i += 2
                continue
            chars.append(ch)  # unsupported escape (e.g. \uXXXX) — keep as-is
            i += 1
            continue
        if ch == '"':
            break  # real closing quote — this was a complete string, not truncation
        chars.append(ch)
        i += 1

    salvaged = "".join(chars).strip()
    return salvaged or None


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    if not raw_text:
        return {
            "answer": "No response was returned from the model.",
            "important_files": [],
            "flow_steps": [],
            "confidence": "low",
        }

    objects = _find_json_objects(raw_text)
    data = None

    if objects:
        candidate = _select_best_json_object(objects)
        # _find_json_objects will happily pick up any valid-JSON-looking
        # substring — e.g. a config snippet or dict literal the model
        # quoted while explaining code — not just the intended structured
        # response. Only trust a candidate that actually looks like our
        # answer shape (has an "answer" field); otherwise it's more likely
        # a coincidental embedded blob than the real response, and using it
        # was how raw JSON/dict text ended up leaking into the chat UI
        # instead of the model's actual prose answer.
        if isinstance(candidate, dict) and "answer" in candidate:
            data = candidate

    if data is None:
        try:
            json_text = extract_json_text(raw_text)
            parsed = json.loads(json_text)
            if isinstance(parsed, dict) and "answer" in parsed:
                data = parsed
        except json.JSONDecodeError:
            pass

    if data is None:
        salvaged = _salvage_answer_from_truncated_json(raw_text)
        if salvaged:
            return {
                "answer": salvaged,
                "important_files": [],
                "flow_steps": [],
                "confidence": "low",
            }

    if data is None:
        # Nothing that actually looks like our structured answer shape was
        # found — treat the whole response as plain prose (stripping any
        # code fences) rather than guessing at a spurious JSON fragment.
        cleaned = _strip_code_fences(raw_text).strip()
        return {
            "answer": cleaned or "No response was returned from the model.",
            "important_files": [],
            "flow_steps": [],
            "confidence": "low",
        }

    answer = _normalize_answer(data.get("answer"))

    if not answer:
        answer = "The model returned JSON, but the answer field was empty."

    return {
        "answer": answer,
        "important_files": _normalize_important_files(data.get("important_files")),
        "flow_steps": _normalize_flow_steps(data.get("flow_steps")),
        "confidence": _normalize_confidence(data.get("confidence")),
    }


def _safe_text(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, str):
        return value.strip()

    if isinstance(value, list):
        return "\n".join(str(item) for item in value)

    return str(value)


def format_answer_for_ui(data: Dict[str, Any]) -> str:
    answer = _safe_text(data.get("answer"))
    flow_steps = data.get("flow_steps") or []
    important_files = data.get("important_files") or []
    confidence = _safe_text(data.get("confidence")) or "medium"

    parts = []

    if answer:
        parts.append(answer)

    if flow_steps:
        parts.append("### Flow Steps")
        for idx, step in enumerate(flow_steps, start=1):
            parts.append(f"{idx}. {step}")

    if important_files:
        parts.append("### Important Files")
        for item in important_files:
            if isinstance(item, dict):
                path = item.get("path", "Unknown file")
                reason = item.get("reason", "")

                if reason:
                    parts.append(f"- `{path}` — {reason}")
                else:
                    parts.append(f"- `{path}`")
            else:
                parts.append(f"- `{item}`")

    parts.append(f"\n**Confidence:** `{confidence}`")

    return "\n\n".join(parts)