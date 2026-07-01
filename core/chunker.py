from typing import Dict, List, Any
import hashlib


def _chunk_id(file_path: str, start_line: int, end_line: int) -> str:
    raw = f"{file_path}:{start_line}:{end_line}".encode("utf-8")
    return hashlib.md5(raw).hexdigest()[:12]


def _symbols_in_range(
    symbols: List[Dict[str, Any]],
    file_path: str,
    start_line: int,
    end_line: int,
) -> List[Dict[str, Any]]:
    result = []

    for symbol in symbols:
        if symbol["file"] != file_path:
            continue

        line = symbol.get("line", 0)
        if start_line <= line <= end_line:
            result.append(symbol)

    return result


def build_chunks(
    files: List[Dict[str, Any]],
    symbols: List[Dict[str, Any]],
    max_lines: int = 120,
    overlap_lines: int = 20,
    max_chars: int = 7000,
) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []

    for file in files:
        content = file.get("content", "")
        if not content:
            continue

        lines = content.splitlines()
        if not lines:
            continue

        start = 0

        while start < len(lines):
            end = min(start + max_lines, len(lines))
            chunk_lines = lines[start:end]
            text = "\n".join(chunk_lines)

            if len(text) > max_chars:
                text = text[:max_chars]

            start_line = start + 1
            end_line = end

            chunk_symbols = _symbols_in_range(
                symbols=symbols,
                file_path=file["path"],
                start_line=start_line,
                end_line=end_line,
            )

            chunks.append(
                {
                    "id": _chunk_id(file["path"], start_line, end_line),
                    "path": file["path"],
                    "language": file["language"],
                    "start_line": start_line,
                    "end_line": end_line,
                    "symbols": chunk_symbols,
                    "text": text,
                }
            )

            if end >= len(lines):
                break

            start = end - overlap_lines
            if start < 0:
                start = end

    return chunks


def format_chunk_for_prompt(chunk: Dict[str, Any]) -> str:
    symbol_names = [
        f"{symbol['type']} {symbol['name']}"
        for symbol in chunk.get("symbols", [])
    ]

    symbols_text = ", ".join(symbol_names) if symbol_names else "None"

    return (
        f"FILE: {chunk['path']}\n"
        f"LANGUAGE: {chunk['language']}\n"
        f"LINES: {chunk['start_line']} - {chunk['end_line']}\n"
        f"SYMBOLS: {symbols_text}\n"
        f"CODE:\n{chunk['text']}"
    )
