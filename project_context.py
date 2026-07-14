"""
Project-wide context helpers used by slides_generator.py to give the LLM
ground truth about the WHOLE analyzed project (not just the handful of
sampled code chunks), so slide/narration content can name real
classes/functions and describe real file-to-file dependencies instead of
speaking generically.

Both functions consume the `analysis` dict produced by analyzer.py:
    analysis["symbols"] -> [{"name", "type", "file", "line", "language"}, ...]
    analysis["imports"] -> [{"file", "module", "line"}, ...]
"""

from typing import Any, Dict, List, Optional


def build_symbol_index(
    analysis: Dict[str, Any],
    max_files: Optional[int] = None,
    max_symbols_per_file: int = 40,
) -> Dict[str, List[Dict[str, Any]]]:
    """Groups every detected class/function/method by the file it's
    defined in, e.g.:

        {
          "chat_engine.py": [
            {"name": "answer_question", "type": "function", "line": 79, "signature": "project, question, chunks"},
            ...
          ],
          ...
        }

    If `max_files` is given, keeps only the files with the most symbols
    (the ones most worth talking about), so a very large project doesn't
    blow up the prompt payload.
    """
    symbols = analysis.get("symbols", []) or []

    by_file: Dict[str, List[Dict[str, Any]]] = {}
    for symbol in symbols:
        file_path = symbol.get("file", "")
        if not file_path:
            continue
        by_file.setdefault(file_path, []).append(
            {
                "name": symbol.get("name", ""),
                "type": symbol.get("type", ""),
                "line": symbol.get("line", 0),
                # The real parameter list as written (e.g. "self, request,
                # timeout=30"), when detected — this is what lets slides/
                # chat describe a symbol's actual DECLARATION instead of
                # just its bare name.
                "signature": symbol.get("signature", ""),
                # Base classes it extends/implements, when detected.
                "bases": symbol.get("bases", []),
            }
        )

    if max_files is not None and len(by_file) > max_files:
        ranked_files = sorted(by_file.items(), key=lambda kv: -len(kv[1]))[:max_files]
        by_file = dict(ranked_files)

    return {
        file_path: entries[:max_symbols_per_file]
        for file_path, entries in by_file.items()
    }


def build_import_relations(
    analysis: Dict[str, Any],
    max_files: Optional[int] = None,
    max_modules_per_file: int = 25,
) -> Dict[str, List[str]]:
    """Groups the (deduplicated) modules each file imports, e.g.:

        {
          "main.py": ["config", "pipeline", "chat_engine", "slides_generator"],
          ...
        }

    This is what lets slide/narration content describe real dependencies
    between files (e.g. "main.py imports config, pipeline, and
    chat_engine") instead of vague claims about "the system's modules."
    """
    imports = analysis.get("imports", []) or []

    by_file: Dict[str, List[str]] = {}
    seen: Dict[str, set] = {}

    for imp in imports:
        file_path = imp.get("file", "")
        module = imp.get("module", "")
        if not file_path or not module:
            continue

        seen_modules = seen.setdefault(file_path, set())
        if module in seen_modules:
            continue
        seen_modules.add(module)
        by_file.setdefault(file_path, []).append(module)

    if max_files is not None and len(by_file) > max_files:
        ranked_files = sorted(by_file.items(), key=lambda kv: -len(kv[1]))[:max_files]
        by_file = dict(ranked_files)

    return {
        file_path: modules[:max_modules_per_file]
        for file_path, modules in by_file.items()
    }
