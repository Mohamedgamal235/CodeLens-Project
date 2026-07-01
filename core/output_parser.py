import json
import re
from typing import Any, Dict, List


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

    return normalized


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


def _normalize_answer(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, str):
        return value.strip()

    if isinstance(value, list):
        return "\n".join(str(item).strip() for item in value if str(item).strip())

    return str(value).strip()


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    if not raw_text:
        return {
            "answer": "No response was returned from the model.",
            "important_files": [],
            "flow_steps": [],
            "confidence": "low",
        }

    objects = _find_json_objects(raw_text)

    if objects:
        data = _select_best_json_object(objects)
    else:
        try:
            json_text = extract_json_text(raw_text)
            data = json.loads(json_text)
        except json.JSONDecodeError:
            return {
                "answer": raw_text.strip(),
                "important_files": [],
                "flow_steps": [],
                "confidence": "low",
            }

    if not isinstance(data, dict):
        return {
            "answer": str(data),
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