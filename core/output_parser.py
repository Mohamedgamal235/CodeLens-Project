import json
import re
from typing import Any, Dict


def extract_json_text(text: str) -> str:
    cleaned = text.strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned.strip(), flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned.strip()).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")

    if start != -1 and end != -1 and end > start:
        return cleaned[start:end + 1]

    return cleaned


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    if not raw_text:
        return {
            "answer": "No response was returned from the model.",
            "important_files": [],
            "flow_steps": [],
            "confidence": "low",
        }

    json_text = extract_json_text(raw_text)

    try:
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

    data.setdefault("answer", "")
    data.setdefault("important_files", [])
    data.setdefault("flow_steps", [])
    data.setdefault("confidence", "medium")

    return data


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
