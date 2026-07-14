"""
Generates a single, long, narrated 3Blue1Brown-style explainer video for a
project, covering six fixed, mandatory sections in order: Project
Overview, Hardware Requirements, Dependencies, Main Files, Functions &
Classes, and Project Flow / Real-Time Integration.

Planning design (this is deliberately NOT an LLM-JSON pipeline):

Earlier versions asked the LLM for a JSON "scene plan" per chapter. In
practice, on the Kaggle backend (hard-capped at 1024 output tokens,
sometimes slow enough to hit read timeouts on a shared/contended GPU),
that meant a real risk of every chapter's JSON getting truncated, coming
back in the wrong shape, or "succeeding" with technically-valid but empty
content — which is exactly what produced videos with generic filler
("Thanks for watching.") instead of real project information.

This version sources every section's actual content DETERMINISTICALLY
from `analysis` (already computed by analyzer.py: hardware_requirements,
dependencies, symbols, relations, entry_points, main_modules — the same
real data slides_generator.py's stats already draw from), which can never
come back malformed because nothing has to parse it. The LLM is only ever
used for short, optional, PLAIN-TEXT narration lines (never JSON) — a
call that's small enough to comfortably fit the 1024-token ceiling and
trivial to validate or fall back from if it fails.

Rendering (unchanged from before): each scene is rendered as its own
short, silent Manim clip (manim_scenes.py), narrated with TTS (reusing
audio_generator.py), and the two are muxed together with ffmpeg, then all
scene clips are concatenated into one continuous mp4. Runs entirely on
the FastAPI backend's CPU — Manim rendering doesn't need a GPU, so this
doesn't compete with the Kaggle LLM's VRAM budget.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import get_settings
from audio_generator import generate_audio_from_text

logger = logging.getLogger(__name__)

Scene = Dict[str, Any]

# Words-per-minute used to estimate a scene's target duration when no TTS
# audio could be produced for it (e.g. every backend unavailable) — a calm
# narrator's pace, matching the 3b1b style this is going for.
_NARRATION_WPM = 150
_MIN_SCENE_SECONDS = 3.5
_MAX_SCENE_SECONDS = 26.0


# Manim's `config` object is a global singleton, and Manim/Cairo rendering
# is not guaranteed thread-safe within one process. render_video() runs
# scene rendering across a thread pool (mainly to overlap CPU-bound Manim
# rendering with I/O-bound TTS calls), so every actual config-mutation +
# .render() call is serialized through this lock — only the independent
# TTS narration step runs truly concurrently.
_MANIM_RENDER_LOCK = threading.Lock()


# ── Tooling checks ──────────────────────────────────────────────────────

def _require_binary(name: str) -> None:
    if shutil.which(name) is None:
        raise RuntimeError(
            f"'{name}' was not found on PATH. Video generation needs both ffmpeg "
            "and Manim (`pip install manim`, plus the system `ffmpeg` binary) "
            "installed on the machine running the FastAPI backend."
        )


def _require_manim():
    try:
        import manim  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "The 'manim' package is not installed. Install it with `pip install manim` "
            "on the machine running the FastAPI backend (no GPU required)."
        ) from exc


# ── LLM narration helpers (plain text only — never JSON) ───────────────

def _narrate(
    llm_client: Optional[Any], instruction: str, fallback_text: str, max_words: int = 60
) -> str:
    """One short plain-text narration line. Deliberately not JSON — there's
    nothing to parse, so there's nothing to truncate-and-fail on. Falls
    back to a deterministic, still-real (just less polished) sentence if
    the LLM is unavailable, errors, times out, or returns something that
    doesn't look like narration (e.g. it echoed JSON/instructions back)."""
    if llm_client is None:
        return fallback_text
    try:
        prompt = (
            "You are narrating one short beat of an educational video about a real "
            "software project, 3Blue1Brown-style: calm, clear, spoken-style prose, "
            f"1-3 sentences. {instruction}\n\n"
            "Respond with ONLY the narration text itself — no labels, no markdown, "
            "no quotes around it, nothing else."
        )
        text = (llm_client.generate(prompt=prompt, temperature=0.3, max_tokens=200) or "").strip()
        text = text.strip('"').strip()
        if not text or text.startswith("{") or text.startswith("[") or len(text.split()) > max_words * 2:
            return fallback_text
        return text
    except Exception as exc:
        logger.warning("Narration call failed, using fallback text: %s", exc)
        return fallback_text


def _narrate_lines(
    llm_client: Optional[Any], instruction: str, count: int, fallback_list: List[str]
) -> List[str]:
    """Same idea as _narrate but for N short one-liners at once (e.g. one
    per file/function) — plain newline-delimited text, not JSON, so a
    slightly malformed response is still usable by just taking however
    many real lines came back instead of failing outright."""
    if llm_client is None or count == 0:
        return fallback_list[:count]
    try:
        prompt = (
            "You are writing very short one-line descriptions for an educational video "
            f"about a real software project. {instruction}\n\n"
            f"Respond with EXACTLY {count} lines, one description per line, in the same "
            "order as listed, nothing else — no numbering, no bullets, no extra "
            "commentary, no blank lines."
        )
        text = llm_client.generate(prompt=prompt, temperature=0.3, max_tokens=60 * count + 120) or ""
        lines = [line.strip(" -\t*") for line in text.strip().splitlines() if line.strip()]
        if len(lines) >= count:
            return lines[:count]
    except Exception as exc:
        logger.warning("Narration-lines call failed, using fallback text: %s", exc)
    return fallback_list[:count]


# ── Section builders: real data from `analysis`, LLM only for narration ─

def _symbol_key(symbol: Dict[str, Any]) -> str:
    return f"{symbol.get('file')}:{symbol.get('name')}:{symbol.get('line')}"


def _derive_main_files(analysis: Dict[str, Any], limit: int = 8) -> List[str]:
    """analysis['main_modules'] is a top-level-*directory* rollup (see the
    comment in _build_overview_scenes), not individual file paths, so it
    can't be used for a "main files" listing. Every symbol carries the
    real file path it was found in, which conveniently also ranks files
    by how much is actually defined in them — a good proxy for "the files
    that matter most" — so that's the real per-file source of truth."""
    counts: Counter = Counter()
    for symbol in analysis.get("symbols", []) or []:
        file_path = symbol.get("file")
        if file_path:
            counts[file_path] += 1
    if counts:
        return [path for path, _ in counts.most_common(limit)]
    entry_points = analysis.get("entry_points", []) or []
    return entry_points[:limit]


def _build_overview_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    project_name = project.get("project_name", "Project")
    languages = analysis.get("languages", {}) or {}
    total_files = analysis.get("total_files", 0) or 0
    total_lines = analysis.get("total_lines", 0) or 0
    # analysis["main_modules"] is a top-level-directory rollup — a list of
    # {"module": dirname, "files": count} dicts, NOT individual file paths
    # (that's what caused the crash: `', '.join(main_modules[:5])` on a
    # list of dicts raised "sequence item 0: expected str instance, dict
    # found", which killed this entire section, including the opening
    # title card). Pull the directory *names* out explicitly.
    module_names = [
        str(m.get("module", "")).strip()
        for m in (analysis.get("main_modules") or [])
        if isinstance(m, dict) and str(m.get("module", "")).strip()
    ][:5]
    entry_points = analysis.get("entry_points", []) or []
    top_lang = next(iter(languages), None)

    overview_narration = _narrate(
        llm_client,
        f"Introduce a project named '{project_name}'. It has {total_files} files and "
        f"{total_lines} lines of code, mostly {top_lang or 'mixed languages'}, organized into "
        f"top-level areas: {', '.join(module_names) or 'a single directory'}, with entry "
        f"points: {', '.join(entry_points[:3]) or 'none detected'}. State what kind of "
        "project this looks like and what this video will walk through.",
        fallback_text=(
            f"This video walks through {project_name}, a {top_lang or ''} project with "
            f"{total_files} files and {total_lines} lines of code."
        ).replace("  ", " "),
    )

    return [
        {
            "type": "title",
            "narration": overview_narration,
            "heading": project_name,
            "subheading": "Project Overview",
        },
        {
            "type": "bullet_list",
            "narration": "Here's what this video covers, in order.",
            "heading": "What This Video Covers",
            "bullets": [
                "Hardware requirements",
                "Dependencies",
                "Main files",
                "Functions & classes",
                "Real-time project flow",
            ],
        },
    ]


def _build_hardware_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    hw = analysis.get("hardware_requirements", {}) or {}
    ram = hw.get("estimated_min_ram_gb", "?")
    gpu_recommended = bool(hw.get("gpu_recommended"))
    gpu_text = "Recommended" if gpu_recommended else "Not required"
    notes = [n for n in (str(n).strip() for n in hw.get("notes", []) or []) if n][:2]
    gpu_deps = hw.get("gpu_related_dependencies", []) or []
    service_deps = hw.get("external_service_dependencies", []) or []

    narration = _narrate(
        llm_client,
        f"Explain this project's estimated hardware needs: about {ram}GB RAM minimum, GPU "
        f"{gpu_text.lower()}. Relevant notes: {'; '.join(notes)[:250]}",
        fallback_text=(
            f"This project needs roughly {ram} GB of RAM, and a GPU is {gpu_text.lower()}."
            + (f" {notes[0]}" if notes else "")
        ),
    )

    specs = [
        {"label": "Min RAM", "value": f"{ram} GB"},
        {"label": "GPU", "value": gpu_text},
        {"label": "GPU Deps", "value": str(len(gpu_deps))},
        {"label": "External Services", "value": str(len(service_deps))},
    ]

    return [{
        "type": "hardware_requirements",
        "narration": narration,
        "heading": "Hardware Requirements",
        "specs": specs,
        "notes": notes,
    }]


def _paginate(items: List[Any], page_size: int, max_pages: int) -> List[List[Any]]:
    """Splits a list into pages instead of hard-truncating it. Used for
    the "documentation-style, nothing left out" sections (Dependencies,
    Main Files, Functions & Classes) — a project with 40 dependencies
    should show all 40 across a few scenes, not silently drop 30 of them
    behind a fixed top-10 cutoff. max_pages still bounds runaway video
    length for very large projects; anything beyond that is summarized as
    a remaining count instead of silently vanishing."""
    pages = [items[i:i + page_size] for i in range(0, len(items), page_size)]
    return pages[:max_pages] or [[]]


def _build_dependency_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    deps = analysis.get("dependencies", []) or []
    pages = _paginate(deps, page_size=8, max_pages=4)
    total_shown = sum(len(p) for p in pages)

    scenes: List[Scene] = []
    for i, page in enumerate(pages):
        dep_items = [
            {"name": d.get("name", "?"), "version": d.get("version", "") or "", "source": d.get("source", "")}
            for d in page
        ]
        if not dep_items:
            dep_items = [{"name": "No dependencies detected", "version": "", "source": ""}]

        heading = "Dependencies" if len(pages) == 1 else f"Dependencies ({i + 1}/{len(pages)})"
        narration = (
            _narrate(
                llm_client,
                f"Describe this group of the project's dependencies at a high level: "
                f"{', '.join(d.get('name', '') for d in page[:8])}.",
                fallback_text=f"This project relies on {len(deps)} external dependencies." if deps
                else "No dependency manifest (like requirements.txt or package.json) was detected.",
            )
            if i == 0 else
            f"Here are more of this project's dependencies: {', '.join(d.get('name', '') for d in page[:8])}."
        )

        scenes.append({
            "type": "dependency_tree",
            "narration": narration,
            "heading": heading,
            "dependencies": dep_items,
            # Only the last shown page gets a "+N more" hint, and only if
            # pagination itself had to cut off real remaining items.
            "total_count": len(deps) if (i == len(pages) - 1 and len(deps) > total_shown) else None,
        })

    return scenes


def _build_file_structure_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    entry_points = set(analysis.get("entry_points", []) or [])
    all_files = _derive_main_files(analysis, limit=32)
    pages = _paginate(all_files, page_size=8, max_pages=4)

    symbol_counts: Counter = Counter()
    for symbol in analysis.get("symbols", []) or []:
        if symbol.get("file"):
            symbol_counts[symbol["file"]] += 1

    scenes: List[Scene] = []
    for i, page in enumerate(pages):
        fallback_descs = [
            f"{symbol_counts.get(p, 0)} function(s)/class(es)" if symbol_counts.get(p) else "Project file"
            for p in page
        ]
        descs = _narrate_lines(
            llm_client,
            "In under 10 words each, describe the likely purpose of these project files based on "
            f"their paths: {', '.join(page)}.",
            len(page),
            fallback_descs,
        )

        files_data = [
            {"path": path, "description": desc, "is_entry": path in entry_points}
            for path, desc in zip(page, descs)
        ]
        if not files_data:
            files_data = [{"path": "No main files detected", "description": "", "is_entry": False}]

        heading = "Main Files" if len(pages) == 1 else f"Main Files ({i + 1}/{len(pages)})"
        narration = (
            f"Here are the project's main files: {', '.join(page[:5]) or 'none detected'}."
            if i == 0 else
            f"Here are more of the project's files: {', '.join(page[:5])}."
        )

        scenes.append({
            "type": "file_structure",
            "narration": narration,
            "heading": heading,
            "files": files_data,
        })

    return scenes


def _find_code_snippet_for_symbol(
    chunks: List[Dict[str, Any]], symbol: Dict[str, Any], max_lines: int = 12
) -> Optional[str]:
    """Finds the real source text for a symbol by locating the chunk that
    covers its definition line and slicing from there — this is actual
    project code, never LLM-invented, which is what makes a code_highlight
    scene trustworthy documentation rather than a plausible-looking guess."""
    file_path = symbol.get("file")
    line = symbol.get("line", 0) or 0
    for chunk in chunks:
        if chunk.get("path") != file_path:
            continue
        start_line = chunk.get("start_line", 1)
        end_line = chunk.get("end_line", start_line)
        if start_line <= line <= end_line:
            lines = (chunk.get("text") or "").splitlines()
            offset = max(0, line - start_line)
            snippet = "\n".join(lines[offset:offset + max_lines]).strip()
            if snippet:
                return snippet
    return None


def _build_functions_classes_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    symbols = [s for s in analysis.get("symbols", []) or [] if s.get("type") in ("function", "class", "method")]
    relations = analysis.get("relations", []) or []

    degree: Counter = Counter()
    for r in relations:
        degree[r.get("source")] += 1
        degree[r.get("target")] += 1

    symbols_sorted = sorted(symbols, key=lambda s: -degree.get(_symbol_key(s), 0))
    # Cover far more than a top-6 sample (documentation-style: nothing
    # important left out) while still bounding runaway video length for
    # projects with hundreds of functions/classes.
    ranked_symbols = symbols_sorted or symbols
    top_symbols = ranked_symbols[:24]

    if not top_symbols:
        return [{
            "type": "bullet_list",
            "narration": "No functions or classes were detected in this project.",
            "heading": "Key Functions & Classes",
            "bullets": ["No functions/classes were detected."],
        }]

    scenes: List[Scene] = []
    pages = _paginate(top_symbols, page_size=6, max_pages=4)
    for i, page in enumerate(pages):
        names = [s.get("name", "?") for s in page]
        fallback_descs = [f"{s.get('type', 'symbol').title()} in {Path(s.get('file', '')).name}" for s in page]
        descs = _narrate_lines(
            llm_client,
            f"In under 10 words each, describe what these functions/classes likely do: {', '.join(names)}.",
            len(page),
            fallback_descs,
        )
        bullets = [f"{name}: {desc}" for name, desc in zip(names, descs)]
        heading = "Key Functions & Classes" if len(pages) == 1 else f"Key Functions & Classes ({i + 1}/{len(pages)})"
        narration = (
            f"Here are the project's key functions and classes: {', '.join(names[:4])}."
            if i == 0 else
            f"Here are more of the project's functions and classes: {', '.join(names[:4])}."
        )
        scenes.append({
            "type": "bullet_list",
            "narration": narration,
            "heading": heading,
            "bullets": bullets,
        })

    # Show the real source of the most-connected symbols — actual project
    # code, not a description of it — for genuine documentation depth
    # rather than just a list of names. Capped at 2 to keep this section's
    # runtime reasonable even for large projects.
    chunks = project.get("chunks", []) or []
    for top_symbol in top_symbols[:2]:
        snippet = _find_code_snippet_for_symbol(chunks, top_symbol)
        if not snippet:
            continue
        scenes.append({
            "type": "code_highlight",
            "narration": _narrate(
                llm_client,
                f"Briefly explain in 1-2 sentences what the {top_symbol.get('type', 'symbol')} "
                f"'{top_symbol.get('name')}' does, based on this real code:\n{snippet[:600]}",
                fallback_text=f"Here's the real implementation of {top_symbol.get('name')}.",
            ),
            "heading": f"Inside: {top_symbol.get('name', 'this symbol')}",
            "filename": top_symbol.get("file", ""),
            "language": (
                next((c.get("language") for c in chunks if c.get("path") == top_symbol.get("file")), "")
            ),
            "code": snippet,
        })

    # The relationship diagram itself stays capped much lower than the
    # bullet coverage above — a box-and-arrow diagram with 24 nodes would
    # be unreadable no matter how much width-clamping is applied, so this
    # uses only the most-connected handful for a diagram that's actually
    # legible.
    diagram_symbols = ranked_symbols[:8]
    names = [s.get("name", "?") for s in diagram_symbols]
    key_to_name = {_symbol_key(s): s.get("name", "?") for s in diagram_symbols}
    connections = []
    for r in relations:
        src, dst, rtype = r.get("source"), r.get("target"), r.get("type", "")
        if src in key_to_name and dst in key_to_name and src != dst:
            connections.append({"from": key_to_name[src], "to": key_to_name[dst], "label": rtype})

    if connections:
        scenes.append({
            "type": "architecture_diagram",
            "narration": "Here's how they relate to and call each other.",
            "heading": "Function & Class Relationships",
            "components": names,
            "connections": connections[:6],
        })

    return scenes


def _build_flow_scenes(project: Dict[str, Any], analysis: Dict[str, Any], llm_client) -> List[Scene]:
    entry_points = analysis.get("entry_points", []) or []
    call_relations = [r for r in analysis.get("relations", []) or [] if r.get("type") == "calls"]
    symbols_by_key = {_symbol_key(s): s for s in analysis.get("symbols", []) or []}

    call_map: Dict[str, List[str]] = {}
    for r in call_relations:
        call_map.setdefault(r.get("source"), []).append(r.get("target"))

    seeds = [k for k in symbols_by_key if symbols_by_key[k].get("file") in entry_points] or list(symbols_by_key)[:2]

    visited: set = set()
    order: List[str] = []
    queue = list(seeds[:2])
    while queue and len(order) < 6:
        node = queue.pop(0)
        if node in visited or node not in symbols_by_key:
            continue
        visited.add(node)
        order.append(node)
        queue.extend(call_map.get(node, [])[:2])

    step_names = [symbols_by_key[k].get("name", "?") for k in order]
    if not step_names:
        step_names = [Path(p).name for p in entry_points[:5]] or ["No clear execution flow was detected"]

    project_name = project.get("project_name", "the project")
    narration = _narrate(
        llm_client,
        f"Describe how {project_name} executes at runtime, roughly in this order: "
        f"{' then '.join(step_names)}. Mention that this is the real call sequence detected "
        "in the project's own code.",
        fallback_text=(
            f"Here's roughly how {project_name} executes at runtime, starting from "
            f"{step_names[0]}."
        ),
    )

    return [{
        "type": "sequence_flow",
        "narration": narration,
        "heading": "Project Flow & Integration",
        "steps": step_names,
    }]


_SECTION_BUILDERS: List[Tuple[str, Any]] = [
    ("Project Overview", _build_overview_scenes),
    ("Hardware Requirements", _build_hardware_scenes),
    ("Dependencies", _build_dependency_scenes),
    ("Main Files", _build_file_structure_scenes),
    ("Functions & Classes", _build_functions_classes_scenes),
    ("Project Flow & Integration", _build_flow_scenes),
]


def generate_video_plan(
    project: Dict[str, Any],
    llm_client: Optional[Any] = None,
    requested_scene_count: Optional[int] = None,  # kept for API compatibility; sections are fixed
    progress_callback: Optional[Any] = None,
) -> Tuple[List[Scene], Optional[str]]:
    """Builds the six mandatory sections in order (Project Overview,
    Hardware Requirements, Dependencies, Main Files, Functions & Classes,
    Project Flow & Integration), each sourced deterministically from
    `analysis` with optional short LLM narration. `progress_callback
    (completed_sections, total_sections)`.

    Every section builder is independently wrapped in try/except: one
    section's failure (e.g. a narration call erroring) can't take down the
    rest of the plan — it's skipped with a warning instead, matching the
    per-scene failure isolation already in render_video().
    """
    analysis = project.get("analysis", {})
    total = len(_SECTION_BUILDERS)
    all_scenes: List[Scene] = []
    warnings: List[str] = []

    for i, (section_name, builder) in enumerate(_SECTION_BUILDERS):
        try:
            section_scenes = builder(project, analysis, llm_client)
        except Exception as exc:
            logger.warning("Video section '%s' failed, skipping it: %s", section_name, exc)
            warnings.append(f"Section '{section_name}' failed: {exc}")
            section_scenes = []

        all_scenes.extend(section_scenes)
        if progress_callback:
            progress_callback(i + 1, total)

    if not all_scenes:
        # Every single section builder failed (very unlikely — they only
        # touch already-computed `analysis` fields, not the network) —
        # fall back to a minimal but still real, project-named video
        # rather than an empty one.
        project_name = project.get("project_name", "Project")
        all_scenes = [
            {"type": "title", "narration": f"This is a quick overview of {project_name}.",
             "heading": project_name, "subheading": "Project Overview"},
            {"type": "takeaways", "narration": "That wraps up this overview.",
             "heading": "Takeaways", "bullets": [f"{project_name} was analyzed automatically from its own source code."]},
        ]
        warnings.append("All sections failed — used a minimal fallback plan.")

    warning_text = " ".join(warnings) if warnings else None
    return all_scenes, warning_text


# ── Rendering: Manim scene -> silent clip, TTS -> narration, mux ───────

def _estimate_duration_seconds(narration: str) -> float:
    word_count = len((narration or "").split())
    seconds = (word_count / _NARRATION_WPM) * 60.0
    return max(_MIN_SCENE_SECONDS, min(_MAX_SCENE_SECONDS, seconds or _MIN_SCENE_SECONDS))


def _ffprobe_duration_seconds(path: Path) -> Optional[float]:
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path),
            ],
            capture_output=True, text=True, timeout=30, check=True,
        )
        return float(result.stdout.strip())
    except Exception as exc:
        logger.warning("ffprobe failed for %s: %s", path, exc)
        return None


def _render_scene_clip(scene: Scene, target_duration: float, work_dir: Path) -> Path:
    """Renders one scene to a silent .mp4 using Manim's Python API. Uses a
    dedicated media dir per scene and searches for the resulting mp4 rather
    than hardcoding manim's output-folder layout, since that layout has
    changed across Manim CE versions.

    Runs under _MANIM_RENDER_LOCK: manim.config is a global singleton and
    Manim/Cairo rendering isn't guaranteed thread-safe, so only one scene
    actually renders at a time even though callers may invoke this from a
    thread pool. A fresh subclass is created per call (rather than mutating
    class attributes on the shared TitleScene/BulletListScene/etc. classes)
    so there's no window where two concurrent calls could clobber each
    other's scene_data even for the same scene type.
    """
    from manim import config as manim_config
    import manim_scenes

    base_cls = manim_scenes.scene_class_for_type(scene.get("type"))
    render_cls = type(f"{base_cls.__name__}_Render", (base_cls,), {
        "scene_data": scene,
        "target_duration": target_duration,
    })

    media_dir = work_dir / f"media_{uuid.uuid4().hex[:8]}"
    media_dir.mkdir(parents=True, exist_ok=True)
    output_stem = "scene"

    with _MANIM_RENDER_LOCK:
        manim_config.media_dir = str(media_dir)
        manim_config.pixel_width = 1920
        manim_config.pixel_height = 1080
        manim_config.frame_rate = 30
        manim_config.output_file = output_stem
        manim_config.disable_caching = True
        manim_config.verbosity = "ERROR"
        manim_config.write_to_movie = True
        manim_config.save_last_frame = False
        manim_config.background_color = "#0e0e12"

        instance = render_cls()
        instance.render()

    candidates = list(media_dir.rglob(f"{output_stem}.mp4"))
    if not candidates:
        candidates = list(media_dir.rglob("*.mp4"))
    if not candidates:
        raise RuntimeError(f"Manim did not produce an mp4 for scene type '{scene.get('type')}'.")
    return candidates[0]


def _make_silent_audio(duration: float, output_path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo",
            "-t", str(max(0.1, duration)), "-q:a", "9", str(output_path),
        ],
        capture_output=True, check=True, timeout=60,
    )


def _mux_scene(video_path: Path, audio_path: Path, audio_duration: float, output_path: Path) -> None:
    """Pads the (silent) video clip with a cloned last frame if it's
    shorter than the narration audio, then muxes video+audio together,
    trimmed to the audio's length. This keeps narration from getting cut
    off without needing per-word animation timing."""
    video_duration = _ffprobe_duration_seconds(video_path) or 0.0
    pad_seconds = max(0.0, audio_duration - video_duration + 0.3)

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-i", str(audio_path),
            "-filter_complex", f"[0:v]tpad=stop_mode=clone:stop_duration={pad_seconds}[v]",
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-c:a", "aac", "-shortest",
            "-movflags", "+faststart",
            str(output_path),
        ],
        capture_output=True, check=True, timeout=180,
    )


def _render_and_narrate_scene(scene: Scene, index: int, work_dir: Path, audio_dir: Path) -> Path:
    narration = scene.get("narration") or ""

    audio_path: Optional[Path] = None
    audio_duration: Optional[float] = None
    try:
        candidate = generate_audio_from_text(narration, f"scene_{index:03d}", output_dir=audio_dir)
        if candidate.suffix.lower() != ".txt":
            audio_path = candidate
            audio_duration = _ffprobe_duration_seconds(audio_path)
    except Exception as exc:
        logger.warning("Narration audio failed for scene %s: %s", index, exc)

    if audio_duration is None:
        audio_duration = _estimate_duration_seconds(narration)

    if audio_path is None:
        audio_path = audio_dir / f"scene_{index:03d}_silent.mp3"
        _make_silent_audio(audio_duration, audio_path)

    silent_clip = _render_scene_clip(scene, target_duration=audio_duration, work_dir=work_dir)

    final_clip = work_dir / f"final_{index:03d}.mp4"
    _mux_scene(silent_clip, audio_path, audio_duration, final_clip)
    return final_clip


def _concatenate_clips(clip_paths: List[Path], output_path: Path, work_dir: Path) -> None:
    list_file = work_dir / "concat_list.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in clip_paths), encoding="utf-8"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart", str(output_path),
        ],
        capture_output=True, check=True, timeout=1800,
    )


# ── Top-level orchestration ─────────────────────────────────────────────

def render_video(
    scenes: List[Scene],
    project_name: str,
    output_dir: Optional[Path] = None,
    project_id: Optional[str] = None,
    progress_callback: Optional[Any] = None,
) -> Tuple[Path, Optional[str]]:
    """Renders every scene (Manim clip + TTS narration, muxed) and
    concatenates them into one continuous mp4.

    `progress_callback(completed_scenes, total_scenes)`, if given, is
    invoked after each scene finishes rendering. Returns (video_path,
    warning) — warning is non-None if some (but not all) scenes had to be
    skipped, so failures are visible instead of silently producing a
    shorter video than requested.
    """
    _require_manim()
    _require_binary("ffmpeg")
    _require_binary("ffprobe")

    settings = get_settings()
    base_dir = output_dir or (settings.data_dir / "generated_videos")
    base_dir.mkdir(parents=True, exist_ok=True)

    safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in project_name).strip("_") or "project"
    run_id = project_id or uuid.uuid4().hex[:8]
    final_path = base_dir / f"{safe_name}_{run_id}_video.mp4"

    with tempfile.TemporaryDirectory(prefix="codelens_video_") as tmp:
        work_dir = Path(tmp)
        audio_dir = work_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)

        # Rendering is CPU-bound (Manim) and I/O-bound (TTS calls) but has
        # no GPU-memory contention concern like the LLM batches do, so it's
        # safe to parallelize more aggressively — still bounded to avoid
        # oversubscribing CPU cores on smaller backend hosts.
        clip_paths: List[Optional[Path]] = [None] * len(scenes)
        scene_warnings: List[str] = []
        completed = 0
        with ThreadPoolExecutor(max_workers=min(4, max(1, len(scenes)))) as executor:
            futures = {
                executor.submit(_render_and_narrate_scene, scene, i, work_dir, audio_dir): i
                for i, scene in enumerate(scenes)
            }
            for future in as_completed(futures):
                i = futures[future]
                try:
                    clip_paths[i] = future.result()
                except Exception as exc:
                    # A single scene failing (bad LLM data, a transient TTS
                    # hiccup, a Manim edge case) used to raise straight out
                    # of this loop and abort the ENTIRE video — losing every
                    # other scene that rendered fine. Skip just this scene
                    # instead; render_video still assembles whatever did
                    # succeed, and only fails outright if every scene did.
                    logger.warning("Scene %s ('%s') failed to render, skipping it: %s", i, scenes[i].get("type"), exc)
                    scene_warnings.append(f"Scene {i + 1} ({scenes[i].get('type', '?')}) failed: {exc}")
                completed += 1
                if progress_callback:
                    progress_callback(completed, len(scenes))

        ordered_clips = [p for p in clip_paths if p is not None]
        if not ordered_clips:
            raise RuntimeError(
                "No scenes rendered successfully — cannot assemble a video. "
                + " ".join(scene_warnings)
            )

        _concatenate_clips(ordered_clips, final_path, work_dir)

    warning_text = None
    if scene_warnings:
        warning_text = (
            f"{len(scene_warnings)}/{len(scenes)} scene(s) failed and were skipped: "
            + " ".join(scene_warnings)
        )
    return final_path, warning_text


def generate_project_video(
    project: Dict[str, Any],
    llm_client: Optional[Any] = None,
    requested_scene_count: Optional[int] = None,
    project_id: Optional[str] = None,
    plan_progress_callback: Optional[Any] = None,
    render_progress_callback: Optional[Any] = None,
) -> Tuple[Path, Optional[str]]:
    """End-to-end: plan the scene list with the LLM, then render it."""
    scenes, plan_warning = generate_video_plan(
        project, llm_client, requested_scene_count, progress_callback=plan_progress_callback
    )
    video_path, render_warning = render_video(
        scenes,
        project.get("project_name", "Project"),
        project_id=project_id,
        progress_callback=render_progress_callback,
    )
    combined_warning = " ".join(w for w in (plan_warning, render_warning) if w) or None
    return video_path, combined_warning
