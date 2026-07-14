import base64
import html
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

from config import get_settings
from output_parser import extract_json_text
from audio_generator import generate_audio_from_text
from project_context import build_symbol_index, build_import_relations

_SLIDES_PROMPT_PATH = Path(__file__).resolve().parent / "slides_prompt.txt"
_SLIDES_BATCH_PROMPT_PATH = Path(__file__).resolve().parent / "slides_batch_prompt.txt"

Slide = Dict[str, Any]


def _safe_project_filename(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in name)
    return safe.strip("_") or "project"


def _short_list(items: List[Any], limit: int = 10) -> List[Any]:
    return list(items or [])[:limit]


def _normalize_sections(slide: Dict[str, Any]) -> List[Dict[str, Any]]:
    sections = slide.get("sections", [])

    if isinstance(sections, list) and sections:
        cleaned_sections = []

        for section in sections:
            if not isinstance(section, dict):
                continue

            heading = str(section.get("heading", "")).strip()
            items = section.get("items", [])

            if isinstance(items, str):
                items = [items]

            if not isinstance(items, list):
                items = []

            cleaned_items = [
                str(item).strip()
                for item in items
                if str(item).strip()
            ]

            if heading or cleaned_items:
                cleaned_sections.append(
                    {
                        "heading": heading or "Details",
                        "items": cleaned_items,
                    }
                )

        if cleaned_sections:
            return cleaned_sections

    bullets = slide.get("bullets", [])

    if isinstance(bullets, str):
        bullets = [bullets]

    if not isinstance(bullets, list):
        bullets = []

    return [
        {
            "heading": "Key Points",
            "items": [
                str(item).strip()
                for item in bullets
                if str(item).strip()
            ],
        }
    ]


def build_default_slides(project: Dict[str, Any]) -> List[Slide]:
    """LLM-free fallback deck, used whenever no LLM client is available or
    an LLM call fails/is skipped.

    Every slide here must be built ONLY from this project's own real
    analysis/summary data — never generic feature descriptions of the
    analysis tool itself. An earlier version of this function described
    CodeLens's own architecture, features, and tech stack ("RAG Workflow",
    "Remote Kaggle LLM", "Qwen2.5-Coder model", "Why CodeLens Matters") in
    most of its slides — so whenever this fallback fired (LLM unavailable,
    an LLM call failing, or the empty-project guard), the user got a deck
    describing the tool instead of whatever they actually uploaded. This
    version never mentions the tool at all; it only ever reports what was
    actually detected in `project`/`analysis`.
    """
    analysis = project.get("analysis", {})
    project_name = project.get("project_name", "Project")
    summary_text = project.get("summary_text", "") or ""
    languages = analysis.get("languages", {})
    main_modules = analysis.get("main_modules", [])
    entry_points = analysis.get("entry_points", [])
    dependency_files = analysis.get("dependency_files", [])
    symbols_by_type = analysis.get("symbols_by_type", {})
    graph_stats = project.get("graph_stats", {})
    chunks = project.get("chunks", [])

    language_text = ", ".join(
        f"{name} ({count})"
        for name, count in list(languages.items())[:5]
    ) or "Not detected"

    top_language = next(iter(languages), "code")

    modules_text = [
        f"{item['module']} — {item['files']} files"
        for item in _short_list(main_modules, 8)
    ] or ["No distinct modules were detected — files may be flat or the analysis found too little structure."]

    entry_text = _short_list(entry_points, 6) or ["No clear entry point was detected in this project."]
    dependency_text = _short_list(dependency_files, 6) or ["No dependency/manifest files (e.g. requirements.txt, package.json) were detected."]

    symbol_text = [
        f"{name}: {count}"
        for name, count in list(symbols_by_type.items())[:8]
    ] or ["No classes/functions were detected by static analysis."]

    # Pull the most symbol-rich real files as concrete evidence of what
    # this project actually contains, so even the LLM-free deck names real
    # things instead of speaking only in aggregate counts.
    files_by_symbol_count = sorted(
        chunks, key=lambda c: -len(c.get("symbols", []))
    )
    notable_files = []
    for chunk in files_by_symbol_count[:6]:
        path = chunk.get("path", "")
        symbol_descriptions = []
        for s in chunk.get("symbols", [])[:4]:
            name = s.get("name", "")
            if not name:
                continue
            signature = s.get("signature", "")
            symbol_descriptions.append(f"{name}({signature})" if signature else name)
        if path and symbol_descriptions:
            notable_files.append(f"{path}: {', '.join(symbol_descriptions)}")
    if not notable_files:
        notable_files = ["No individual files with detected classes/functions to highlight."]

    total_files = analysis.get("total_files", 0)
    readable_files = analysis.get("readable_files", 0)
    total_lines = analysis.get("total_lines", 0)

    dependencies = analysis.get("dependencies", [])
    hardware_requirements = analysis.get("hardware_requirements", {})
    complexity = analysis.get("complexity", {})
    relation_issues = analysis.get("relation_issues", {})
    imports = analysis.get("imports", [])

    # Best-effort static "flow": for each real entry point, list what it
    # directly imports (from project_import_relations-equivalent raw
    # `imports`), as a starting point for how execution likely begins.
    # This is a much weaker substitute for an LLM's step-by-step
    # walkthrough, but it's still grounded entirely in real data rather
    # than invented narrative.
    imports_by_file: Dict[str, List[str]] = {}
    for imp in imports:
        f = imp.get("file", "")
        m = imp.get("module", "")
        if f and m:
            imports_by_file.setdefault(f, [])
            if m not in imports_by_file[f]:
                imports_by_file[f].append(m)

    flow_items = []
    for entry in entry_points[:5]:
        deps = imports_by_file.get(entry, [])
        if deps:
            flow_items.append(f"{entry} imports: {', '.join(deps[:6])}")
        else:
            flow_items.append(f"{entry} (no imports detected — may be a simple/standalone entry point)")
    if not flow_items:
        flow_items = ["No entry points were detected to trace a flow from."]

    slides: List[Slide] = [
        {
            "title": "Project Overview",
            "subtitle": project_name,
            "sections": [
                {
                    "heading": "At a Glance",
                    "items": [
                        f"Languages detected: {language_text}",
                        f"Total files: {total_files} ({readable_files} readable)",
                        f"Total lines of code: {total_lines}",
                        f"RAG chunks indexed: {len(chunks)}",
                    ],
                },
                {
                    "heading": "Entry Points",
                    "items": entry_text,
                },
            ],
            "presentation": (
                f"This is {project_name}, a project written mainly in {top_language}. "
                f"Static analysis found {total_files} files totaling roughly {total_lines} lines of code. "
                "The following slides walk through its structure, modules, and detected code symbols, "
                "based entirely on what was actually found in this project."
            ),
        },
        {
            "title": "Main Modules & Structure",
            "subtitle": "How the codebase is organized",
            "sections": [
                {
                    "heading": "Modules",
                    "items": modules_text,
                },
                {
                    "heading": "Dependency / Manifest Files",
                    "items": dependency_text,
                },
            ],
            "presentation": (
                f"{project_name} is organized into the modules and folders listed here, based on how its files "
                "are grouped on disk. Dependency and manifest files, when present, point to the external "
                "libraries the project relies on."
            ),
        },
        {
            "title": "Detected Symbols",
            "subtitle": "Classes, functions, and methods found by static analysis",
            "sections": [
                {
                    "heading": "Symbol Counts",
                    "items": symbol_text,
                },
                {
                    "heading": "Notable Files",
                    "items": notable_files,
                },
            ],
            "presentation": (
                f"Static analysis of {project_name} detected the classes, functions, and methods summarized here. "
                "The notable files listed are the ones with the richest set of detected symbols, and are a good "
                "starting point for exploring the codebase directly."
            ),
        },
        {
            "title": "Project Flow",
            "subtitle": "Where execution likely starts, based on entry points and imports",
            "sections": [
                {
                    "heading": "Entry Points & Their Imports",
                    "items": flow_items,
                },
            ],
            "presentation": (
                f"This is a best-effort, static view of {project_name}'s flow: for each detected entry point, "
                "the files/modules it directly imports. Without running the code, this is only a starting map, "
                "not a full step-by-step trace — but it's grounded in real import data from this project."
            ),
        },
    ]

    # Only add a graph slide if there's real graph data to report — no
    # point presenting empty/zero stats as if they were meaningful content.
    if graph_stats.get("nodes") or graph_stats.get("edges"):
        slides.append(
            {
                "title": "Dependency Graph",
                "subtitle": "How files/modules connect",
                "sections": [
                    {
                        "heading": "Graph Stats",
                        "items": [
                            f"Graph nodes: {graph_stats.get('nodes', 0)}",
                            f"Graph edges: {graph_stats.get('edges', 0)}",
                        ],
                    }
                ],
                "presentation": (
                    f"{project_name}'s files and their import relationships form a dependency graph with "
                    f"{graph_stats.get('nodes', 0)} nodes and {graph_stats.get('edges', 0)} edges, reflecting "
                    "how its modules reference one another."
                ),
            }
        )

    # Dependencies & Requirements — only add if we actually parsed some,
    # rather than presenting an empty section as if it were meaningful.
    if dependencies:
        dep_items = [
            f"{dep['name']}{(' ' + dep['version']) if dep.get('version') else ''} (from {dep['source']})"
            for dep in dependencies[:20]
        ]
        if len(dependencies) > 20:
            dep_items.append(f"...and {len(dependencies) - 20} more")
        slides.append(
            {
                "title": "Dependencies & Requirements",
                "subtitle": "Parsed from this project's manifest files",
                "sections": [{"heading": "Dependencies", "items": dep_items}],
                "presentation": (
                    f"{project_name} depends on the libraries listed here, parsed directly from its manifest "
                    "files such as requirements.txt or package.json. These are what you'd need to install to "
                    "run the project."
                ),
            }
        )

    # Hardware Requirements — always include since it always returns a
    # verdict (even "nothing heavy detected"), but keep the estimate
    # framing explicit rather than stated as fact.
    if hardware_requirements:
        hw_items = [
            f"Estimated minimum RAM: {hardware_requirements.get('estimated_min_ram_gb', '?')} GB",
            f"GPU recommended: {'Yes' if hardware_requirements.get('gpu_recommended') else 'No'}",
        ]
        hw_items.extend(hardware_requirements.get("notes", []))
        slides.append(
            {
                "title": "Hardware Requirements",
                "subtitle": "Heuristic estimate — not a guarantee",
                "sections": [{"heading": "Estimate", "items": hw_items}],
                "presentation": (
                    f"This is a heuristic estimate of what it takes to run {project_name}, based on its detected "
                    "dependencies and codebase size, not a measured benchmark. "
                    + (hardware_requirements.get("notes", [""])[0] if hardware_requirements.get("notes") else "")
                ),
            }
        )

    # Complexity — always include; it's a transparent, always-available
    # static estimate (never empty).
    if complexity:
        slides.append(
            {
                "title": "Complexity",
                "subtitle": f"Estimated level: {complexity.get('level', '?')}",
                "sections": [
                    {
                        "heading": "What Drives This Estimate",
                        "items": [
                            f"Files: {complexity.get('total_files', 0)}",
                            f"Lines of code: {complexity.get('total_lines', 0)}",
                            f"Detected symbols: {complexity.get('symbol_count', 0)}",
                            f"Modules: {complexity.get('module_count', 0)}",
                            f"Import edges: {complexity.get('import_edge_count', 0)}",
                            f"Dependencies: {complexity.get('dependency_count', 0)}",
                        ],
                    }
                ],
                "presentation": (
                    f"{project_name}'s estimated complexity is {complexity.get('level', 'unclear')}, based on "
                    f"static counts — {complexity.get('total_files', 0)} files, "
                    f"{complexity.get('total_lines', 0)} lines of code, and "
                    f"{complexity.get('symbol_count', 0)} detected symbols. This is a heuristic based on size "
                    "and structure, not a full cyclomatic-complexity analysis."
                ),
            }
        )

    # Potential Issues — only add if something real was actually detected;
    # an empty "no issues" slide adds no value and risks looking like a
    # generic filler slide.
    circular = relation_issues.get("circular_import_chains", []) if relation_issues else []
    unresolved = relation_issues.get("unresolved_internal_imports", []) if relation_issues else []
    orphaned = relation_issues.get("orphaned_files", []) if relation_issues else []

    if circular or unresolved or orphaned:
        issue_sections = []
        if circular:
            issue_sections.append({
                "heading": "Circular Imports",
                "items": circular[:10],
            })
        if unresolved:
            issue_sections.append({
                "heading": "Possibly Unresolved Internal Imports",
                "items": [f"{u['file']} imports '{u['module']}' (line {u['line']})" for u in unresolved[:10]],
            })
        if orphaned:
            issue_sections.append({
                "heading": "Orphaned Files (not imported anywhere, not an entry point)",
                "items": orphaned[:10],
            })

        slides.append(
            {
                "title": "Potential Issues",
                "subtitle": "Detected by static analysis — heuristic, not a guaranteed diagnosis",
                "sections": issue_sections,
                "presentation": (
                    f"Static analysis of {project_name} flagged some potential structural issues: "
                    + ("circular imports, " if circular else "")
                    + ("possibly unresolved internal imports, " if unresolved else "")
                    + ("orphaned files not referenced anywhere, " if orphaned else "")
                ).rstrip(", ") + (
                    ". These are heuristic findings based on static analysis, not a guaranteed "
                    "diagnosis, but worth double-checking in the actual code."
                ),
            }
        )

    # Closing slide: reuse the pipeline's own project summary text (already
    # built entirely from this project's real analysis, see
    # pipeline.build_summary_text) rather than writing new generic filler.
    summary_excerpt = "\n".join(summary_text.splitlines()[:12]) if summary_text else ""
    slides.append(
        {
            "title": "Summary",
            "subtitle": project_name,
            "sections": [
                {
                    "heading": "Project Summary",
                    "items": (summary_excerpt.splitlines() if summary_excerpt else [
                        "No additional summary text was available for this project."
                    ]),
                }
            ],
            "presentation": (
                f"In summary, {project_name} is a {top_language}-based project with {total_files} files and "
                f"{total_lines} lines of code, organized across the modules covered in this deck. This overview "
                "was generated directly from static analysis of the uploaded project."
            ),
        }
    )

    return slides


# >>> NEW: picks the most representative real code chunks (entry points first,
# then files richest in classes/functions) so the LLM has real code to ground on.
def _select_priority_chunks(
    chunks: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    max_chunks: int = 16,         # widened from 8 so the deck reflects more of the project
) -> List[Dict[str, Any]]:
    entry_points = set(analysis.get("entry_points", []))

    def priority_key(chunk: Dict[str, Any]):
        path = chunk.get("path", "")
        symbol_count = len(chunk.get("symbols", []))
        is_entry = 0 if path in entry_points else 1
        return (is_entry, -symbol_count)

    sorted_chunks = sorted(chunks, key=priority_key)

    seen_paths = set()
    selected = []

    for chunk in sorted_chunks:
        path = chunk.get("path", "")
        if path in seen_paths and len(selected) >= max_chunks // 2:
            continue
        seen_paths.add(path)
        selected.append(chunk)
        if len(selected) >= max_chunks:
            break

    return selected


# >>> NEW: turns the selected chunks into a compact, readable text block
# that gets embedded into the payload sent to the LLM.
def _build_code_context(
    chunks: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    max_chars_per_chunk: int = 1100,  # widened from 320 — was leaving the model almost no code to work with
) -> str:
    if not chunks:
        return "No code chunks available."

    selected = _select_priority_chunks(chunks, analysis)
    parts = []

    for idx, chunk in enumerate(selected, start=1):
        path = chunk.get("path", "unknown")
        language = chunk.get("language", "unknown")
        symbols = ", ".join(
            symbol.get("name", "") for symbol in chunk.get("symbols", [])[:15]
        ) or "none"
        text = (chunk.get("text", "") or "")[:max_chars_per_chunk]

        parts.append(
            f"--- File {idx}: {path} ({language}) ---\n"
            f"Key symbols: {symbols}\n"
            f"Code excerpt:\n{text}"
        )

    return "\n\n".join(parts)


def build_slides_prompt(project: Dict[str, Any], slide_count: int = 7) -> str:
    settings = get_settings()
    template = _SLIDES_PROMPT_PATH.read_text(encoding="utf-8")

    analysis = project.get("analysis", {})
    graph_stats = project.get("graph_stats", {})
    chunks = project.get("chunks", [])

    # >>> NEW: build real code context and include it in the payload
    code_context = _build_code_context(chunks, analysis)

    payload = {
        "project_name": project.get("project_name"),
        "summary_text": project.get("summary_text"),
        "languages": analysis.get("languages", {}),
        "main_modules": analysis.get("main_modules", []),
        "entry_points": analysis.get("entry_points", []),
        "dependency_files": analysis.get("dependency_files", []),
        "symbols_by_type": analysis.get("symbols_by_type", {}),
        "graph_stats": graph_stats,
        "chunks_count": len(chunks),
        "code_context": code_context,   # >>> NEW field
        # Actual parsed dependency names/versions (from requirements.txt,
        # package.json, pyproject.toml, etc.), plus heuristic hardware and
        # complexity estimates derived from them — grounds the "Dependencies
        # & Requirements", "Hardware Requirements", and "Complexity" slides
        # in real project data instead of generic filler.
        "dependencies": analysis.get("dependencies", []),
        "hardware_requirements": analysis.get("hardware_requirements", {}),
        "complexity": analysis.get("complexity", {}),
        "relation_issues": analysis.get("relation_issues", {}),
        # Full-project ground truth (not just the sampled chunks above) so
        # the "key symbols/classes/functions" slide and the narration can
        # cover the real breadth of the project instead of only whatever
        # happened to be in the 16 sampled chunks.
        "project_symbol_index": build_symbol_index(analysis),
        "project_import_relations": build_import_relations(analysis),
    }

    payload_text = json.dumps(payload, ensure_ascii=False, indent=2)

    return (
        template.replace("{{PROJECT_PAYLOAD}}", payload_text)
        .replace("{{SLIDE_COUNT}}", str(slide_count))
    )


def _light_project_payload_text(project: Dict[str, Any]) -> str:
    """A small, cheap-to-repeat payload (no code_context/symbol index) that
    gets included in every batch prompt so each batch still has the overall
    project framing, without re-sending the full project context N times."""
    analysis = project.get("analysis", {})
    payload = {
        "project_name": project.get("project_name"),
        "summary_text": project.get("summary_text"),
        "languages": analysis.get("languages", {}),
        "main_modules": analysis.get("main_modules", []),
        "entry_points": analysis.get("entry_points", []),
        "dependency_files": analysis.get("dependency_files", []),
        "symbols_by_type": analysis.get("symbols_by_type", {}),
        "graph_stats": project.get("graph_stats", {}),
        "dependencies": analysis.get("dependencies", []),
        "hardware_requirements": analysis.get("hardware_requirements", {}),
        "complexity": analysis.get("complexity", {}),
        "relation_issues": analysis.get("relation_issues", {}),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _subset_analysis(analysis: Dict[str, Any], paths: set) -> Dict[str, Any]:
    return {
        "symbols": [s for s in analysis.get("symbols", []) if s.get("file") in paths],
        "imports": [i for i in analysis.get("imports", []) if i.get("file") in paths],
    }


def build_slides_prompt_batch(
    project: Dict[str, Any],
    batch_chunks: List[Dict[str, Any]],
    batch_paths: set,
    analysis: Dict[str, Any],
    slide_count: int,
    batch_role: str,
    project_payload_text: str,
) -> str:
    """Prompt for one slide batch: full-deck context stays lightweight and
    constant, while the code/symbol detail is scoped to only the files
    assigned to this batch so the model has room to go deep on them."""
    template = _SLIDES_BATCH_PROMPT_PATH.read_text(encoding="utf-8")

    batch_analysis = _subset_analysis(analysis, batch_paths)
    focus_payload = {
        "files_in_this_batch": sorted(batch_paths),
        "code_context": _build_code_context(batch_chunks, batch_analysis, max_chars_per_chunk=1400),
        "symbol_index": build_symbol_index(batch_analysis, max_files=40),
        "import_relations": build_import_relations(batch_analysis),
    }
    focus_text = json.dumps(focus_payload, ensure_ascii=False, indent=2)

    return (
        template.replace("{{BATCH_ROLE}}", batch_role)
        .replace("{{SLIDE_COUNT}}", str(slide_count))
        .replace("{{PROJECT_PAYLOAD}}", project_payload_text)
        .replace("{{BATCH_FOCUS}}", focus_text)
    )


def parse_slides_json(raw_text: str, max_slides: Optional[int] = None) -> List[Slide]:
    if not raw_text or not raw_text.strip():
        # This is what used to surface as the cryptic
        # "Expecting value: line 1 column 1 (char 0)" — Python's message
        # for handing an empty string to json.loads(). That happened
        # whenever the LLM call itself returned empty text (a bug in
        # kaggle_client.py's response parsing, since fixed) — but raising
        # a specific, clear error here means ANY future cause of empty
        # LLM output (a different backend, a genuinely empty completion,
        # etc.) fails with an understandable message instead of this one.
        raise ValueError("The language model returned an empty response (no text at all).")

    json_text = extract_json_text(raw_text)

    if not json_text or not json_text.strip():
        raise ValueError(
            "Could not find a JSON object in the model's response. First 200 chars of what it "
            f"actually returned: {raw_text.strip()[:200]!r}"
        )

    try:
        data = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"The model's response wasn't valid JSON ({exc}). This usually means the response "
            "was truncated (try a larger max_tokens) or the model didn't follow the requested "
            f"format. First 200 chars of what it returned: {raw_text.strip()[:200]!r}"
        ) from exc

    if not isinstance(data, dict) or "slides" not in data:
        raise ValueError("Model response does not contain a slides array.")

    slides = data["slides"]

    if not isinstance(slides, list) or not slides:
        raise ValueError("Slides array is empty or invalid.")

    cleaned = []

    for slide in slides:
        if not isinstance(slide, dict):
            continue

        title = str(slide.get("title", "Untitled Slide")).strip()
        subtitle = str(slide.get("subtitle", "")).strip()
        presentation = str(slide.get("presentation", "")).strip()
        sections = _normalize_sections(slide)

        cleaned.append(
            {
                "title": title,
                "subtitle": subtitle,
                "sections": sections,
                "presentation": presentation,
            }
        )

    if not cleaned:
        raise ValueError("No valid slides were parsed.")

    if max_slides is not None:
        return cleaned[:max_slides]
    return cleaned


def plan_slide_count(analysis: Dict[str, Any], requested: Optional[int] = None) -> int:
    """Decides how many slides the deck should have.

    If the person asked for a specific count, honor it (clamped to a sane
    1-100 range). Otherwise, scale automatically with how much project
    there actually is to talk about, so a tiny script doesn't get padded
    out to 100 near-empty slides and a large codebase isn't squeezed into 7.
    """
    if requested is not None and requested > 0:
        return max(3, min(100, int(requested)))

    total_files = analysis.get("total_files", 0) or 0
    symbol_count = len(analysis.get("symbols", []) or [])
    module_count = len(analysis.get("main_modules", []) or [])

    auto = 7 + (total_files // 4) + (symbol_count // 15) + (module_count // 2)
    return max(5, min(100, auto))


def _distribute_counts(total: int, num_parts: int) -> List[int]:
    """Splits `total` slides across `num_parts` batches as evenly as
    possible, e.g. (17, 3) -> [6, 6, 5]."""
    base, remainder = divmod(total, num_parts)
    return [base + (1 if i < remainder else 0) for i in range(num_parts)]


def _group_chunks_by_module(
    chunks: List[Dict[str, Any]],
    analysis: Dict[str, Any],
) -> Dict[str, List[Dict[str, Any]]]:
    """Groups chunks by their top-level path segment (roughly matching
    "main_modules") so each slide batch can be handed a coherent slice of
    the project instead of an arbitrary random sample."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for chunk in chunks:
        path = chunk.get("path", "") or "unknown"
        top = path.split("/")[0] if "/" in path else "root"
        groups.setdefault(top, []).append(chunk)
    return groups


def _assign_groups_to_batches(
    groups: Dict[str, List[Dict[str, Any]]],
    num_batches: int,
) -> Tuple[List[List[Dict[str, Any]]], List[List[str]]]:
    """Greedily bin-packs module groups across batches, always adding a
    group to whichever batch currently has the fewest chunks, so batches
    stay roughly balanced in size while keeping each module's files
    together in one batch rather than splitting them randomly."""
    batches: List[List[Dict[str, Any]]] = [[] for _ in range(num_batches)]
    batch_modules: List[List[str]] = [[] for _ in range(num_batches)]
    batch_sizes = [0] * num_batches

    for module, module_chunks in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        idx = batch_sizes.index(min(batch_sizes))
        batches[idx].extend(module_chunks)
        batch_modules[idx].append(module)
        batch_sizes[idx] += len(module_chunks)

    return batches, batch_modules


def _batch_role_text(
    batch_index: int,
    total_batches: int,
    modules_in_batch: List[str],
    other_modules: List[str],
    has_relation_issues: bool = False,
) -> str:
    """Builds the per-batch instructions.

    `other_modules` (modules assigned to every OTHER batch) is known
    upfront from the module->batch assignment, so batches no longer need
    to run in sequence and see each other's *generated* titles to avoid
    overlap — they just stay inside their own assigned modules. This lets
    every batch's LLM call run concurrently instead of one-at-a-time,
    which is what made large (e.g. 100-slide) decks slow enough to trip
    client-side timeouts.
    """
    position = batch_index + 1
    modules_text = ", ".join(modules_in_batch) or "the remaining project files"
    other_text = ", ".join(other_modules) or "none — this batch covers the whole project"

    if position == 1:
        return (
            f"This is batch 1 of {total_batches}. Open the deck: start with a project "
            "overview slide, a problem-it-solves slide, and a \"Project Flow\" / \"How It "
            "Works End-to-End\" slide (a step-by-step walkthrough of a typical use case, "
            "citing specific real entry points/functions/files in sequence from the "
            "PROJECT PAYLOAD's entry_points/project_import_relations — not this batch's "
            "files specifically, the whole project's flow). Then begin covering these "
            f"modules/files in depth: {modules_text}. Do not add a takeaways/conclusion "
            "slide yet — a later batch will close the deck. Other batches are covering "
            f"these modules, so do not spend slides on them here: {other_text}."
        )

    if position == total_batches:
        issues_instruction = (
            " Also include a \"Potential Issues\" slide reporting the PROJECT PAYLOAD's "
            "\"relation_issues\" specifically by name (the actual circular import chains, "
            "unresolved internal imports, and/or orphaned files it lists) — do not soften "
            "or omit them."
            if has_relation_issues else
            " The PROJECT PAYLOAD's \"relation_issues\" lists are all empty, so do NOT add a "
            "\"Potential Issues\" slide — there's nothing real to report there."
        )
        return (
            f"This is the FINAL batch ({position} of {total_batches}). First cover these "
            f"modules/files in depth: {modules_text}. Then, before the very last slide, "
            "include three whole-project slides built from the PROJECT PAYLOAD (not this "
            "batch's files): a \"Dependencies & Requirements\" slide from its "
            "\"dependencies\" field, a \"Hardware Requirements\" slide from its "
            "\"hardware_requirements\" field (state the estimate plainly as an estimate), "
            "and a \"Complexity\" slide from its \"complexity\" field (report the level and "
            f"the real counts behind it).{issues_instruction} Finally, end the deck with a "
            "takeaways/conclusion slide. Other batches already cover these modules, so do "
            f"not repeat them here: {other_text}."
        )

    return (
        f"This is batch {position} of {total_batches}, a middle section of a larger deck. "
        f"Cover these modules/files in depth: {modules_text}. Do not add an overview or "
        "takeaways slide here — just deep-dive content for this batch's files. Other "
        f"batches already cover these modules, so do not repeat them here: {other_text}."
    )


def _build_batch_fallback_slides(
    batch_chunks: List[Dict[str, Any]],
    modules_in_batch: List[str],
    slide_count: int,
    batch_label: str,
) -> List[Slide]:
    """LLM-free fallback for a SINGLE FAILED BATCH, scoped only to that
    batch's own files/symbols.

    Previously, a failing batch fell back to `build_default_slides(project)`
    — the whole-project generic overview deck. That's fine if only one
    batch ever fails, but the moment TWO OR MORE batches fail (e.g. every
    batch failing because the LLM backend is down/OOMing), every one of
    them calls build_default_slides() independently and gets the exact
    same fixed content back, truncated to that batch's slide count — so
    the deck ends up with the same generic slides repeated once per failed
    batch. This function instead builds slides purely from the files this
    specific batch was assigned, so two different failed batches produce
    two different (batch-specific) fallbacks instead of duplicates.
    """
    file_entries = []
    for chunk in batch_chunks:
        path = chunk.get("path", "")
        symbol_names = [s.get("name", "") for s in chunk.get("symbols", []) if s.get("name")]
        if path:
            file_entries.append((path, symbol_names))

    modules_label = ", ".join(modules_in_batch) if modules_in_batch else "this part of the project"

    if not file_entries:
        return [{
            "title": f"{batch_label} (Content Unavailable)",
            "subtitle": "The language model could not generate this section",
            "sections": [{
                "heading": "Note",
                "items": [
                    f"No file data was available for {modules_label} to build a fallback summary from."
                ],
            }],
            "presentation": (
                f"This section of the deck, covering {modules_label}, could not be generated because the "
                "language model call failed, and no file data was available to build a fallback summary either."
            ),
        }]

    n_slides = max(1, min(slide_count, len(file_entries)))
    buckets: List[List[Any]] = [[] for _ in range(n_slides)]
    for idx, entry in enumerate(file_entries):
        buckets[idx % n_slides].append(entry)

    slides: List[Slide] = []
    for si, bucket in enumerate(buckets):
        items = []
        for path, symbol_names in bucket:
            if symbol_names:
                items.append(f"{path}: {', '.join(symbol_names[:6])}")
            else:
                items.append(f"{path} (no symbols detected)")
        title = f"{batch_label} — Files" + (f" ({si + 1}/{n_slides})" if n_slides > 1 else "")
        slides.append({
            "title": title,
            "subtitle": "Fallback content — detailed explanation unavailable for this section",
            "sections": [{"heading": "Files & Detected Symbols", "items": items}],
            "presentation": (
                f"This part of the deck covers files in {modules_label}. A detailed explanation from the "
                "language model was unavailable for this section, so this slide instead lists the actual "
                "files and detected symbols found by static analysis."
            ),
        })

    return slides[:slide_count] if slide_count else slides


_STRICT_JSON_RETRY_PREFIX = (
    "Your previous response for this exact request was not valid JSON, so it was "
    "discarded. Respond again, following the instructions below. Output ONLY the "
    "raw JSON object — the very first character of your reply must be '{' and the "
    "very last character must be '}'. Do not include any explanation, commentary, "
    "or markdown code fences.\n\n"
)


def _slide_has_real_content(slide: Slide) -> bool:
    """Same defensive check added to video_generator.py: a batch can come
    back as technically-valid JSON (right shape, no parse error) but with
    the actual content fields empty — e.g. a title and nothing else — which
    used to render as a mostly-blank slide slipping through silently
    instead of triggering a retry."""
    title = str(slide.get("title") or "").strip()
    sections = slide.get("sections") or []
    presentation = str(slide.get("presentation") or "").strip()
    has_section_content = isinstance(sections, list) and any(
        str(s).strip() for s in sections
    )
    return bool(title) and (has_section_content or len(presentation) >= 15)


def _generate_slides_json(
    llm_client: Any,
    prompt: str,
    temperature: float,
    max_tokens: int,
    max_slides: int,
) -> List[Slide]:
    """Calls the LLM and parses its response as a slides JSON payload,
    retrying once with a stricter, lower-temperature prompt if the first
    reply fails to parse (e.g. the model answered in prose instead of
    JSON) OR parses fine but comes back essentially content-free (see
    _slide_has_real_content). A single bad generation used to sink an
    entire batch straight to fallback content; most of the time a second
    attempt — especially one that explicitly calls out the previous
    failure — succeeds."""
    raw_text = llm_client.generate(prompt=prompt, temperature=temperature, max_tokens=max_tokens)
    try:
        slides = parse_slides_json(raw_text, max_slides=max_slides)
        if not all(_slide_has_real_content(s) for s in slides):
            raise ValueError("Parsed slides had little to no real content (looked like generic filler).")
        return slides
    except ValueError:
        retry_prompt = _STRICT_JSON_RETRY_PREFIX + prompt
        raw_text = llm_client.generate(prompt=retry_prompt, temperature=0.0, max_tokens=max_tokens)
        # Not re-validating richness after this retry is deliberate — see
        # the identical tradeoff explained in video_generator.py's
        # _generate_scene_plan_json.
        return parse_slides_json(raw_text, max_slides=max_slides)


def generate_slides(
    project: Dict[str, Any],
    llm_client: Optional[Any] = None,
    requested_slide_count: Optional[int] = None,
    progress_callback: Optional[Any] = None,
) -> Tuple[List[Slide], Optional[str]]:
    """Generates the deck's slide content.

    For small decks (<= 8 slides) this makes a single LLM call, same as
    before. For larger decks (up to 100 slides) the project's files are
    split across multiple batches — each a separate, smaller LLM call
    focused on a different slice of the project — and the results are
    stitched together. This keeps every individual call small and
    reliable instead of asking a model to emit dozens of detailed slides
    in one huge response (which tends to get truncated or malformed).

    `progress_callback(completed_batches, total_batches)`, if given, is
    invoked after each batch so a caller (e.g. a background job) can
    report progress for a long-running generation.
    """
    analysis = project.get("analysis", {})
    target_count = plan_slide_count(analysis, requested_slide_count)

    has_any_project_data = bool(project.get("chunks")) or bool(analysis.get("symbols"))
    if not has_any_project_data:
        # No chunks and no detected symbols anywhere in the project — the
        # scan/analysis step likely didn't find real source files. Calling
        # the LLM with essentially nothing to ground it in risks it filling
        # the gap by describing generic code-analysis concepts (or, worse,
        # its own system instructions) instead of admitting there's no real
        # project data to work from. build_default_slides still uses the
        # actual project_name, so the deck stays honestly attributed even
        # though it can only report "nothing detected" for each section.
        slides = build_default_slides(project)
        if progress_callback:
            progress_callback(1, 1)
        return slides, (
            "No code chunks or symbols were found for this project (the scan/analysis "
            "step may not have found readable source files) — used a minimal fallback "
            "deck instead of calling the LLM."
        )

    if llm_client is None:
        slides = build_default_slides(project)
        if progress_callback:
            progress_callback(1, 1)
        return slides, (
            f"LLM client was not provided. Used {len(slides)} fallback slides "
            f"instead of the requested {target_count}."
        )

    # Small decks: keep the original single-call path, just with a
    # dynamic slide count instead of a hardcoded 7 — EXCEPT on the Kaggle
    # backend. This threshold used to be a flat 8 regardless of provider,
    # which meant the single most common case (the UI's own default of 7
    # slides) always took this single-call path and asked for 7 fully
    # detailed slides (title+sections+narration each) in ONE JSON
    # response — comfortably exceeding the Kaggle backend's hard 1024
    # output-token ceiling every time. That's what was actually behind
    # "takes forever and produces no output": every attempt truncated,
    # failed to parse, retried (same size — same failure), and finally
    # fell back to a placeholder deck after burning through however many
    # slow round-trips a token-capped model needed to get there. On
    # Kaggle this now always goes through the batched path below instead,
    # which is provider-aware and already caps itself at one slide per
    # call there.
    settings = get_settings()
    small_deck_limit = 1 if settings.llm_provider == "kaggle" else 8

    if target_count <= small_deck_limit:
        try:
            prompt = build_slides_prompt(project, slide_count=target_count)
            slides = _generate_slides_json(
                llm_client,
                prompt,
                temperature=0.2,
                max_tokens=min(8000, 900 + target_count * 550),
                max_slides=target_count,
            )
            if progress_callback:
                progress_callback(1, 1)
            return slides, None
        except Exception as exc:
            slides = build_default_slides(project)
            if progress_callback:
                progress_callback(1, 1)
            return slides, f"LLM slide generation failed. Used fallback slides. Error: {exc}"

    # Larger decks: batch generation across the project's modules/files.
    #
    # Each batch is an independent LLM call scoped to its own files/modules
    # (see _batch_role_text: the set of "other" modules is known upfront,
    # so batches don't need to see each other's output to avoid overlap).
    # That independence means the calls can run concurrently instead of
    # strictly one-after-another — for a 100-slide deck that can be ~17
    # sequential LLM round-trips, which is what was pushing total
    # generation time past client-side request timeouts. Running a bounded
    # number of them in parallel cuts wall-clock time roughly by the
    # worker count while still bounding concurrent load on the LLM backend.
    # The Kaggle backend hard-caps generation at 1024 output tokens
    # regardless of what max_tokens is requested (see CodeLens_Kaggle_
    # Backend.ipynb, MAX_ALLOWED_TOKENS) — the same constraint that
    # forced video_generator.py down to one scene per LLM call. A batch of
    # 6 slides (each with a title, bullets, narration, and speaker notes)
    # reliably needs far more than 1024 tokens of JSON, so on Kaggle every
    # batch was routinely getting truncated mid-response, failing to
    # parse, retrying (still 6 slides — same failure), and falling back to
    # placeholder content — which is what surfaced as "took forever and
    # produced no real output." One slide per call comfortably fits.
    # Providers without that ceiling can still batch more per call for
    # speed.
    slides_per_batch = 1 if settings.llm_provider == "kaggle" else 6
    num_batches = max(1, -(-target_count // slides_per_batch))  # ceil division
    per_batch_counts = _distribute_counts(target_count, num_batches)

    chunks = project.get("chunks", [])
    groups = _group_chunks_by_module(chunks, analysis)
    batches_chunks, batches_modules = _assign_groups_to_batches(groups, num_batches)
    project_payload_text = _light_project_payload_text(project)

    relation_issues = analysis.get("relation_issues", {}) or {}
    has_relation_issues = bool(
        relation_issues.get("circular_import_chains")
        or relation_issues.get("unresolved_internal_imports")
        or relation_issues.get("orphaned_files")
    )

    def _run_batch(i: int) -> Tuple[int, List[Slide], Optional[str]]:
        slide_count = per_batch_counts[i]
        batch_chunks = batches_chunks[i] or chunks[:8]
        batch_paths = {c.get("path", "") for c in batch_chunks if c.get("path")}
        other_modules = [
            m for j, mods in enumerate(batches_modules) if j != i for m in mods
        ]
        role = _batch_role_text(i, num_batches, batches_modules[i], other_modules, has_relation_issues)

        try:
            prompt = build_slides_prompt_batch(
                project,
                batch_chunks,
                batch_paths,
                analysis,
                slide_count,
                role,
                project_payload_text,
            )
            batch_slides = _generate_slides_json(
                llm_client,
                prompt,
                temperature=0.2,
                max_tokens=min(6000, 700 + slide_count * 550),
                max_slides=slide_count,
            )
            return i, batch_slides, None
        except Exception as exc:
            batch_label = f"Part {i + 1} of {num_batches}"
            batch_slides = _build_batch_fallback_slides(
                batch_chunks, batches_modules[i], slide_count, batch_label
            )
            return i, batch_slides, f"Batch {i + 1}/{num_batches} failed, used fallback content ({exc})."

    results: List[Optional[Tuple[List[Slide], Optional[str]]]] = [None] * num_batches
    # Cap concurrency to what the LLM backend can actually handle. A
    # single-GPU Kaggle model server has almost no spare VRAM (the 7B model
    # weights alone nearly fill it), so firing 5 batches at once used to
    # blow up with "CUDA out of memory" — each concurrent generate() call
    # needs its own KV-cache on top of weights that already occupy the
    # whole GPU. `settings.kaggle_max_concurrent_batches` (default 1 for
    # Kaggle) keeps batches queued safely; other providers can raise it.
    backend_cap = (
        settings.kaggle_max_concurrent_batches
        if settings.llm_provider == "kaggle"
        else 5
    )
    max_workers = max(1, min(backend_cap, num_batches))

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_run_batch, i): i for i in range(num_batches)}
        for future in as_completed(futures):
            i, batch_slides, batch_warning = future.result()
            results[i] = (batch_slides, batch_warning)
            if progress_callback:
                completed = sum(1 for r in results if r is not None)
                progress_callback(completed, num_batches)

    all_slides: List[Slide] = []
    warnings: List[str] = []
    seen_titles: Dict[str, int] = {}
    batch_failure_count = sum(1 for _, batch_warning in results if batch_warning)

    if results and batch_failure_count == len(results):
        # Every single batch's LLM call failed. Stitching together several
        # batch-scoped fallbacks here would just be a deck of "files in
        # this part of the project" slides with zero actual explanation
        # anywhere — strictly worse than the richer whole-project overview
        # deck, and with no real LLM content in the mix there's no
        # duplication risk in using it once for the whole thing.
        slides = build_default_slides(project)
        if progress_callback:
            progress_callback(num_batches, num_batches)
        return slides, (
            f"The language model failed for all {num_batches} batches — used a single whole-project "
            f"overview deck instead. Last error: {results[-1][1]}"
        )

    for batch_slides, batch_warning in results:  # already in original batch order
        if batch_warning:
            warnings.append(batch_warning)
        for slide in batch_slides:
            title = str(slide.get("title", "")).strip()
            if title:
                # De-duplicate titles across batches now that batches no
                # longer coordinate on titles at generation time.
                count = seen_titles.get(title.lower(), 0)
                seen_titles[title.lower()] = count + 1
                if count > 0:
                    slide = dict(slide)
                    slide["title"] = f"{title} (cont. {count + 1})"
            all_slides.append(slide)

    if not all_slides:
        return build_default_slides(project), "All slide batches failed. Used fallback slides."

    warning = "; ".join(warnings) if warnings else None
    return all_slides[:target_count], warning


# ---------------------------------------------------------------------------
# Visual theme — a "Gamma-style" professional palette: an indigo/violet ->
# cyan gradient identity, generous whitespace, colored accent chips per
# section, and consistent card-like structure across every slide.
# ---------------------------------------------------------------------------
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn

THEME = {
    "primary": RGBColor(0x63, 0x66, 0xF1),        # indigo
    "primary_dark": RGBColor(0x4F, 0x46, 0xE5),
    "accent": RGBColor(0x06, 0xB6, 0xD4),          # cyan
    "dark_text": RGBColor(0x0F, 0x17, 0x2A),       # slate-900
    "muted_text": RGBColor(0x47, 0x55, 0x69),      # slate-600
    "light_muted": RGBColor(0x94, 0xA3, 0xB8),     # slate-400
    "surface": RGBColor(0xFF, 0xFF, 0xFF),
    "surface_alt": RGBColor(0xF8, 0xFA, 0xFC),     # slate-50
    "card_border": RGBColor(0xE2, 0xE8, 0xF0),     # slate-200
    "dark_panel": RGBColor(0x0F, 0x17, 0x2A),      # slate-900 (title slide bg)
}

SECTION_PALETTE = [
    RGBColor(0x63, 0x66, 0xF1),  # indigo
    RGBColor(0x06, 0xB6, 0xD4),  # cyan
    RGBColor(0xF5, 0x9E, 0x0B),  # amber
    RGBColor(0x10, 0xB9, 0x81),  # emerald
]


def _set_gradient(shape, start_rgb: RGBColor, end_rgb: RGBColor, angle: float = 45.0) -> None:
    fill = shape.fill
    fill.gradient()
    stops = fill.gradient_stops
    stops[0].position = 0.0
    stops[0].color.rgb = start_rgb
    stops[1].position = 1.0
    stops[1].color.rgb = end_rgb
    try:
        fill.gradient_angle = angle
    except Exception:
        pass


def _add_rect(slide, left, top, width, height, color: RGBColor, shape_type=MSO_SHAPE.RECTANGLE, line=False):
    shape = slide.shapes.add_shape(shape_type, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    if line:
        shape.line.color.rgb = color
        shape.line.width = Pt(0.5)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _add_textbox(slide, left, top, width, height, text, font_size=18, bold=False,
                  color=(30, 41, 59), align=PP_ALIGN.LEFT, font_name="Calibri", italic=False):
    box = slide.shapes.add_textbox(left, top, width, height)
    text_frame = box.text_frame
    text_frame.clear()
    text_frame.word_wrap = True

    paragraph = text_frame.paragraphs[0]
    paragraph.alignment = align
    paragraph.text = text
    paragraph.font.size = Pt(font_size)
    paragraph.font.bold = bold
    paragraph.font.italic = italic
    paragraph.font.name = font_name
    if isinstance(color, RGBColor):
        paragraph.font.color.rgb = color
    else:
        paragraph.font.color.rgb = RGBColor(*color)

    return box


def _add_section_card(slide, heading: str, items: List[str], top: float, accent: RGBColor) -> float:
    """Renders one section as a Gamma-style card: a small colored heading
    chip followed by cleanly bulleted items with matching colored markers."""

    left = Inches(0.85)
    width = Inches(11.6)

    if heading:
        chip_width = Inches(min(3.4, 0.55 + 0.11 * len(heading)))
        chip = _add_rect(
            slide, left, Inches(top), chip_width, Inches(0.32),
            accent, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
        )
        try:
            chip.adjustments[0] = 0.5
        except Exception:
            pass
        tf = chip.text_frame
        tf.word_wrap = False
        tf.margin_left = Pt(10)
        tf.margin_right = Pt(10)
        tf.margin_top = Pt(2)
        tf.margin_bottom = Pt(2)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.text = heading.upper()
        p.font.size = Pt(11.5)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        p.font.name = "Calibri"
        top += 0.46

    box = slide.shapes.add_textbox(left, Inches(top), width, Inches(1.4))
    text_frame = box.text_frame
    text_frame.clear()
    text_frame.word_wrap = True

    for idx, item in enumerate(items):
        paragraph = text_frame.paragraphs[0] if idx == 0 else text_frame.add_paragraph()
        paragraph.space_after = Pt(6)

        bullet_run = paragraph.add_run()
        bullet_run.text = "\u25B8  "
        bullet_run.font.size = Pt(14)
        bullet_run.font.bold = True
        bullet_run.font.color.rgb = accent

        text_run = paragraph.add_run()
        text_run.text = str(item)
        text_run.font.size = Pt(14.5)
        text_run.font.color.rgb = THEME["muted_text"]
        text_run.font.name = "Calibri"

    lines_count = max(len(items), 1)
    top += 0.28 + min(1.35, lines_count * 0.30)

    return top


def _add_footer(slide, page_number: int, total_pages: int, project_name: str, slide_width) -> None:
    # Thin rule above the footer.
    _add_rect(slide, Inches(0.6), Inches(7.05), slide_width - Inches(1.2), Pt(1.1), THEME["card_border"])

    _add_textbox(
        slide, Inches(0.6), Inches(7.1), Inches(6), Inches(0.3),
        project_name, font_size=10, color=THEME["light_muted"], font_name="Calibri",
    )

    badge = _add_rect(
        slide, slide_width - Inches(1.1), Inches(7.02), Inches(0.5), Inches(0.32),
        THEME["primary"], shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
    )
    try:
        badge.adjustments[0] = 0.5
    except Exception:
        pass
    tf = badge.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.text = f"{page_number:02d}/{total_pages:02d}"
    p.font.size = Pt(10)
    p.font.bold = True
    p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


def _apply_shape_alpha(shape, alpha_percent: int) -> None:
    """Best-effort transparency for a solid-filled autoshape (pptx has no
    high-level alpha API), used for the soft decorative circles."""
    try:
        solid_fill = shape.fill._xPr.find(qn('a:solidFill'))
        color_el = solid_fill.find(qn('a:srgbClr'))
        alpha_el = color_el.makeelement(qn('a:alpha'), {'val': str(alpha_percent * 1000)})
        color_el.append(alpha_el)
    except Exception:
        pass


def _build_title_slide(
    prs,
    slide_data: Slide,
    project_name: str,
    slide_width,
    slide_height,
    generated_audio_paths: List[Path],
    run_id: str = "",
    generate_audio: bool = True,
) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    bg = _add_rect(slide, 0, 0, slide_width, slide_height, THEME["dark_panel"])
    _set_gradient(bg, RGBColor(0x1E, 0x1B, 0x4B), RGBColor(0x0B, 0x25, 0x36), angle=115.0)

    # Decorative floating accent shapes for depth, Gamma-style.
    circle1 = _add_rect(
        slide, slide_width - Inches(3.6), Inches(-1.6), Inches(5.4), Inches(5.4),
        THEME["accent"], shape_type=MSO_SHAPE.OVAL,
    )
    _apply_shape_alpha(circle1, 18)

    circle2 = _add_rect(
        slide, Inches(-2.0), slide_height - Inches(2.6), Inches(4.6), Inches(4.6),
        THEME["primary"], shape_type=MSO_SHAPE.OVAL,
    )
    _apply_shape_alpha(circle2, 22)

    # Small kicker pill.
    pill = _add_rect(
        slide, Inches(0.9), Inches(1.55), Inches(2.15), Inches(0.4),
        THEME["accent"], shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
    )
    try:
        pill.adjustments[0] = 0.5
    except Exception:
        pass
    tf = pill.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.text = "GENERATED BY CODELENS"
    p.font.size = Pt(10.5)
    p.font.bold = True
    p.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    _add_textbox(
        slide, Inches(0.85), Inches(2.25), Inches(10.5), Inches(2.0),
        slide_data.get("title", project_name), font_size=44, bold=True,
        color=RGBColor(0xFF, 0xFF, 0xFF), font_name="Calibri",
    )

    _add_rect(slide, Inches(0.9), Inches(3.35), Inches(0.9), Pt(4), THEME["accent"])

    subtitle = slide_data.get("subtitle", project_name)
    _add_textbox(
        slide, Inches(0.9), Inches(3.55), Inches(9.5), Inches(0.6),
        subtitle, font_size=19, color=RGBColor(0xCB, 0xD5, 0xE1), font_name="Calibri",
    )

    presentation = slide_data.get("presentation", "")
    if presentation:
        notes = slide.notes_slide.notes_text_frame
        notes.text = presentation
        if generate_audio:
            audio_filename = f"{_safe_project_filename(project_name)}_{run_id}_slide_title_audio.mp3"
            audio_path = generate_audio_from_text(presentation, audio_filename)
            generated_audio_paths.append(audio_path)


def _build_deck_narration(slides: List[Slide], max_chars: Optional[int] = None) -> str:
    """Builds narration for the WHOLE deck (previously only the first 4 of
    up to 7 slides were narrated at all, and the result was hard-truncated
    at 1400 characters — usually mid-sentence — which is why narration
    always felt thin and incomplete).

    `max_chars` scales with deck size by default (roughly 500 chars per
    slide, i.e. ~90-110 spoken words) so a 100-slide deck's narration isn't
    capped at the same length as a 7-slide deck's. audio_generator now
    synthesizes narration in multiple chunks and concatenates them, so
    there's no need to keep this artificially short to fit one TTS call."""
    if max_chars is None:
        max_chars = min(60000, max(6000, 500 * len(slides)))
    parts = []
    for slide in slides:
        title = str(slide.get("title", "")).strip()
        presentation = str(slide.get("presentation", "")).strip()
        if title and presentation:
            parts.append(f"{title}. {presentation}")
        elif title:
            parts.append(title)

    full_text = " ".join(parts)
    if len(full_text) <= max_chars:
        return full_text

    # Trim to the last full sentence within the budget rather than cutting
    # off mid-word/mid-sentence.
    truncated = full_text[:max_chars]
    last_period = truncated.rfind(". ")
    if last_period > max_chars * 0.6:
        return truncated[: last_period + 1]
    return truncated.rstrip() + "..."


def _encode_audio_for_html(audio_path: Optional[Path]) -> Optional[str]:
    if not audio_path or not audio_path.exists():
        return None

    suffix = audio_path.suffix.lower()
    mime_type = "audio/mpeg" if suffix == ".mp3" else "audio/wav" if suffix == ".wav" else "audio/plain"
    encoded = base64.b64encode(audio_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _build_html_deck(
    slides: List[Slide], project_name: str, audio_path: Optional[Path] = None, run_id: str = ""
) -> Path:
    settings = get_settings()
    output_dir = settings.generated_slides_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _safe_project_filename(project_name)
    suffix = f"_{run_id}" if run_id else ""
    output_path = output_dir / f"{safe_name}{suffix}_deck.html"

    audio_data_uri = _encode_audio_for_html(audio_path)
    slide_cards = []
    for idx, slide_data in enumerate(slides, start=1):
        sections_markup = []
        for section in slide_data.get("sections", [])[:4]:
            heading = html.escape(str(section.get("heading", "")))
            items = section.get("items", [])[:5]
            item_markup = "".join(
                f"<li>{html.escape(str(item))}</li>" for item in items
            )
            sections_markup.append(
                f"<div class='card'><h3>{heading}</h3><ul>{item_markup}</ul></div>"
            )

        subtitle = html.escape(str(slide_data.get("subtitle", "")))
        title = html.escape(str(slide_data.get("title", "Untitled")))
        presentation = html.escape(str(slide_data.get("presentation", "")))
        slide_cards.append(
            f"""
            <section class='slide'>
              <div class='slide-number'>{idx}/{len(slides)}</div>
              <div class='hero'>
                <div class='eyebrow'>CodeLens presentation</div>
                <h1>{title}</h1>
                <p>{subtitle}</p>
              </div>
              <div class='cards'>{''.join(sections_markup)}</div>
              <div class='speaker-note'>{presentation}</div>
            </section>
            """
        )

    audio_player = ""
    if audio_data_uri:
        audio_player = (
            "<div class='audio-bar'>"
            "<strong>Narration</strong>"
            f"<audio controls preload='metadata'><source src='{audio_data_uri}' type='audio/mpeg'></audio>"
            "</div>"
        )

    html_content = f"""<!DOCTYPE html>
<html lang='en'>
<head>
  <meta charset='utf-8' />
  <meta name='viewport' content='width=device-width, initial-scale=1' />
  <title>{html.escape(project_name)} Deck</title>
  <style>
    :root {{ --bg: #07111f; --panel: #111c31; --accent: #4f46e5; --accent-2: #06b6d4; --text: #e5eefc; --muted: #8ca1bf; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: 'Segoe UI', Arial, sans-serif; background: linear-gradient(135deg, var(--bg), #16253d); color: var(--text); }}
    .deck {{ min-height: 100vh; padding: 24px; }}
    .toolbar {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; padding: 12px 16px; background: rgba(17,28,49,0.9); border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; }}
    .toolbar .title {{ font-weight: 700; }}
    .toolbar .hint {{ color: var(--muted); font-size: 0.95rem; }}
    .slides {{ display: grid; gap: 16px; }}
    .slide {{ background: linear-gradient(135deg, rgba(17,28,49,0.96), rgba(20,36,60,0.95)); border: 1px solid rgba(255,255,255,0.08); border-radius: 24px; padding: 26px 28px; min-height: 78vh; display: flex; flex-direction: column; gap: 18px; box-shadow: 0 16px 40px rgba(0,0,0,0.28); animation: fadeIn 0.5s ease; }}
    .slide-number {{ align-self: flex-end; color: var(--muted); font-size: 0.95rem; }}
    .hero {{ display: grid; gap: 8px; }}
    .eyebrow {{ color: var(--accent-2); font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase; font-size: 0.8rem; }}
    h1 {{ margin: 0; font-size: 2.1rem; }}
    .hero p {{ margin: 0; color: var(--muted); font-size: 1.06rem; max-width: 860px; }}
    .cards {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); }}
    .card {{ background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 14px 16px; }}
    .card h3 {{ margin: 0 0 8px; font-size: 1rem; color: #fff; }}
    .card ul {{ margin: 0; padding-left: 18px; color: var(--muted); display: grid; gap: 6px; }}
    .speaker-note {{ margin-top: auto; padding: 14px 16px; border-radius: 14px; background: rgba(4, 180, 212, 0.12); border: 1px solid rgba(6,182,212,0.28); color: #dceeff; line-height: 1.55; }}
    .audio-bar {{ margin-top: 10px; display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 14px; background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); }}
    audio {{ width: min(320px, 70vw); }}
    @keyframes fadeIn {{ from {{ opacity: 0; transform: translateY(8px); }} to {{ opacity: 1; transform: translateY(0); }} }}
  </style>
</head>
<body>
  <div class='deck'>
    <div class='toolbar'>
      <div class='title'>{html.escape(project_name)} · Animated Deck</div>
      <div class='hint'>Use ← and → to move between slides</div>
    </div>
    {audio_player}
    <div class='slides'>
      {''.join(slide_cards)}
    </div>
  </div>
  <script>
    const slides = Array.from(document.querySelectorAll('.slide'));
    let index = 0;
    const update = () => slides.forEach((slide, i) => {{ slide.style.display = i === index ? 'flex' : 'none'; }});
    update();
    document.addEventListener('keydown', (event) => {{
      if (event.key === 'ArrowRight' || event.key === 'PageDown' || event.key === ' ') {{ event.preventDefault(); index = Math.min(index + 1, slides.length - 1); update(); }}
      if (event.key === 'ArrowLeft' || event.key === 'PageUp') {{ event.preventDefault(); index = Math.max(index - 1, 0); update(); }}
    }});
  </script>
</body>
</html>"""

    output_path.write_text(html_content, encoding="utf-8")
    return output_path


def create_pdf_deck(slides: List[Slide], project_name: str, project_id: Optional[str] = None, run_id: str = "") -> Path:
    """Renders the same slide content as a PDF — one page per slide, with
    title/subtitle, bulleted sections, and the narration text shown as
    readable "Narration" text (since a PDF can't play audio, this keeps
    the narration content accessible for readers who want the PPTX/HTML
    deck's audio track in text form, or who just prefer PDF's universal,
    no-PowerPoint-needed viewing).
    """
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, ListFlowable, ListItem
    from reportlab.lib.colors import HexColor

    settings = get_settings()
    output_dir = settings.generated_slides_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _safe_project_filename(project_name)
    suffix = f"_{run_id}" if run_id else ""
    output_path = output_dir / f"{safe_name}{suffix}_deck.pdf"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DeckTitle", parent=styles["Title"], textColor=HexColor("#4F46E5"), alignment=TA_LEFT, fontSize=26,
    )
    subtitle_style = ParagraphStyle(
        "DeckSubtitle", parent=styles["Normal"], textColor=HexColor("#475569"), fontSize=13, spaceAfter=14,
    )
    heading_style = ParagraphStyle(
        "SectionHeading", parent=styles["Heading2"], textColor=HexColor("#0F172A"), fontSize=13, spaceBefore=10, spaceAfter=4,
    )
    bullet_style = ParagraphStyle("Bullet", parent=styles["Normal"], fontSize=11, leading=15)
    narration_style = ParagraphStyle(
        "Narration", parent=styles["Normal"], textColor=HexColor("#475569"), fontSize=10, leading=14,
        spaceBefore=12, italic=True,
    )
    footer_style = ParagraphStyle("Footer", parent=styles["Normal"], textColor=HexColor("#94A3B8"), fontSize=9)

    doc = SimpleDocTemplate(
        str(output_path), pagesize=letter,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.75 * inch, bottomMargin=0.75 * inch,
    )
    story: List[Any] = []

    def esc(text: str) -> str:
        return html.escape(str(text))

    for idx, slide_data in enumerate(slides, start=1):
        title = slide_data.get("title", "")
        subtitle = slide_data.get("subtitle", "")

        story.append(Paragraph(esc(title), title_style))
        if subtitle:
            story.append(Paragraph(esc(subtitle), subtitle_style))

        for section in slide_data.get("sections", []) or []:
            heading = section.get("heading", "")
            items = section.get("items", []) or []
            if heading:
                story.append(Paragraph(esc(heading), heading_style))
            if items:
                story.append(
                    ListFlowable(
                        [ListItem(Paragraph(esc(item), bullet_style)) for item in items],
                        bulletType="bullet",
                        leftIndent=18,
                    )
                )

        presentation = slide_data.get("presentation", "")
        if presentation:
            story.append(Paragraph(f"Narration: {esc(presentation)}", narration_style))

        story.append(Paragraph(f"{esc(project_name)}  •  Slide {idx}/{len(slides)}", footer_style))
        if idx < len(slides):
            story.append(PageBreak())

    doc.build(story)
    return output_path


def create_pptx(
    slides: List[Slide],
    project_name: str,
    generate_audio: bool = True,
    project_id: Optional[str] = None,
) -> Tuple[Path, Optional[Path], Path]:
    settings = get_settings()
    output_dir = settings.generated_slides_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide_width, slide_height = prs.slide_width, prs.slide_height
    total_pages = len(slides)
    generated_audio_paths = []

    # Every filename this call produces (pptx/html/audio) is namespaced with
    # this run_id. Previously, audio filenames were derived from
    # `project_name` ALONE with no project_id or timestamp — so two
    # different uploads that happened to share a name (e.g. both zips named
    # "app.zip" / "backend.zip") would write to the SAME audio file path,
    # and if the second project's audio generation failed, the stale file
    # from the FIRST (different) project would still be sitting at that
    # path and get served as if it belonged to the current project. A
    # unique run_id per call closes that off entirely.
    run_id = f"{project_id or 'anon'}_{int(time.time() * 1000)}"
    safe_name = _safe_project_filename(project_name)

    for idx, slide_data in enumerate(slides, start=1):
        if idx == 1:
            _build_title_slide(
                prs, slide_data, project_name, slide_width, slide_height,
                generated_audio_paths, run_id=run_id, generate_audio=generate_audio,
            )
            continue

        slide = prs.slides.add_slide(prs.slide_layouts[6])

        # Base surface + subtle top gradient rule (brand identity strip).
        _add_rect(slide, 0, 0, slide_width, slide_height, THEME["surface"])
        top_rule = _add_rect(slide, 0, 0, slide_width, Pt(6), THEME["primary"])
        _set_gradient(top_rule, THEME["primary"], THEME["accent"], angle=0.0)

        # Left accent bar for visual rhythm.
        _add_rect(slide, 0, Pt(6), Inches(0.16), slide_height - Pt(6), THEME["accent"])

        title = slide_data.get("title", "Untitled")
        subtitle = slide_data.get("subtitle", "")

        # Small numbered kicker.
        kicker = _add_rect(
            slide, Inches(0.85), Inches(0.4), Inches(0.55), Inches(0.42),
            THEME["primary"], shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
        )
        try:
            kicker.adjustments[0] = 0.35
        except Exception:
            pass
        tf = kicker.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        p.text = f"{idx - 1:02d}"
        p.font.size = Pt(15)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        _add_textbox(
            slide, Inches(1.6), Inches(0.32), Inches(10.6), Inches(0.55),
            title, font_size=26, bold=True, color=THEME["dark_text"], font_name="Calibri",
        )

        if subtitle:
            _add_textbox(
                slide, Inches(1.62), Inches(0.86), Inches(10.6), Inches(0.35),
                subtitle, font_size=14.5, color=THEME["light_muted"],
                font_name="Calibri", italic=True,
            )

        top = 1.5

        sections = slide_data.get("sections", [])[:4]
        for section_idx, section in enumerate(sections):
            heading = section.get("heading", "")
            items = section.get("items", [])[:7]
            accent = SECTION_PALETTE[section_idx % len(SECTION_PALETTE)]
            top = _add_section_card(slide, heading, items, top, accent)
            top += 0.14

            if top > 6.55:
                break

        _add_footer(slide, idx, total_pages, project_name, slide_width)

        presentation = slide_data.get("presentation", "")
        if presentation:
            notes = slide.notes_slide.notes_text_frame
            notes.text = presentation

    audio_path: Optional[Path] = None
    if generate_audio:
        narration_text = _build_deck_narration(slides)
        if narration_text:
            audio_filename = f"{safe_name}_{run_id}_deck_narration.mp3"
            audio_path = generate_audio_from_text(narration_text, audio_filename)
            generated_audio_paths.append(audio_path)

    filename = f"{safe_name}_{run_id}_slides.pptx"
    output_path = output_dir / filename
    prs.save(output_path)
    html_path = _build_html_deck(slides, project_name, audio_path=audio_path, run_id=run_id)
    # Return the exact deck-narration audio path (may be None if audio
    # generation was skipped/failed) rather than the full
    # generated_audio_paths list, which also contains the short per-slide-
    # title narration clip and would be ambiguous for a caller that just
    # wants "the deck's audio file".
    return output_path, audio_path, html_path


def format_slides_markdown(slides: List[Slide]) -> str:
    parts = []

    for idx, slide in enumerate(slides, start=1):
        parts.append(f"## Slide {idx} – {slide.get('title', 'Untitled')}")

        subtitle = slide.get("subtitle", "")
        if subtitle:
            parts.append(subtitle)

        for section in slide.get("sections", []):
            heading = section.get("heading", "")
            items = section.get("items", [])

            if heading:
                parts.append(f"\n### {heading}")

            for item in items:
                parts.append(f"- {item}")

        presentation = slide.get("presentation", "")

        if presentation:
            parts.append("\n**Presentation:**")
            parts.append(presentation)

        parts.append("")

    return "\n".join(parts).strip()