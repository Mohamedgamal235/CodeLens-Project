from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import json
import time

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

from core.config import get_settings
from core.output_parser import extract_json_text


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
    analysis = project.get("analysis", {})
    project_name = project.get("project_name", "Project")
    languages = analysis.get("languages", {})
    main_modules = analysis.get("main_modules", [])
    entry_points = analysis.get("entry_points", [])
    dependency_files = analysis.get("dependency_files", [])
    symbols_by_type = analysis.get("symbols_by_type", {})
    graph_stats = project.get("graph_stats", {})

    language_text = ", ".join(
        f"{name} ({count})"
        for name, count in list(languages.items())[:5]
    ) or "Not detected"

    modules_text = [
        f"{item['module']} — {item['files']} files"
        for item in _short_list(main_modules, 6)
    ] or ["No main modules detected"]

    entry_text = _short_list(entry_points, 5) or ["No clear entry point detected"]
    dependency_text = _short_list(dependency_files, 6) or ["No dependency files detected"]

    symbol_text = [
        f"{name}: {count}"
        for name, count in list(symbols_by_type.items())[:6]
    ] or ["No symbols detected"]

    return [
        {
            "title": "Project Overview",
            "subtitle": project_name,
            "sections": [
                {
                    "heading": "Objective",
                    "items": [
                        f"{project_name} is analyzed automatically to help users understand its structure, architecture, files, and code logic."
                    ],
                },
                {
                    "heading": "Main Features",
                    "items": [
                        "ZIP project upload",
                        "GitHub repository import",
                        "Static code analysis",
                        "RAG-based project chat",
                        "Automated slide generation",
                    ],
                },
            ],
            "presentation": (
                f"{project_name} is processed by CodeLens to convert raw source code into an understandable project summary. "
                "The system scans files, detects languages, extracts classes and functions, builds searchable chunks, and uses an LLM to explain the project clearly."
            ),
        },
        {
            "title": "Problem Statement",
            "subtitle": "Challenges in Understanding Large Projects",
            "sections": [
                {
                    "heading": "Challenges",
                    "items": [
                        "Large projects contain many files and folders",
                        "Understanding architecture manually takes time",
                        "New developers may struggle to find entry points",
                        "Explaining code flow for discussion or documentation is difficult",
                    ],
                },
                {
                    "heading": "Solution",
                    "items": [
                        "CodeLens automates project scanning and explanation using static analysis and LLM-based responses."
                    ],
                },
            ],
            "presentation": (
                "Many software projects are hard to understand quickly because the logic is distributed across many files. "
                "CodeLens solves this by analyzing the project structure and generating explanations that help users understand the system faster."
            ),
        },
        {
            "title": "System Architecture",
            "subtitle": "Local Analysis with Remote LLM Generation",
            "sections": [
                {
                    "heading": "Local Streamlit App",
                    "items": [
                        "User interface",
                        "ZIP upload",
                        "GitHub import",
                        "Project summary",
                        "Graph and slides actions",
                    ],
                },
                {
                    "heading": "Local Analysis Pipeline",
                    "items": [
                        "File scanning",
                        "Symbol extraction",
                        "Code chunking",
                        "Semantic retrieval",
                        "Graph building",
                    ],
                },
                {
                    "heading": "Remote Kaggle LLM",
                    "items": [
                        "Qwen2.5-Coder model",
                        "JSON response generation",
                        "Chat and slides explanation",
                    ],
                },
            ],
            "presentation": (
                "The architecture separates lightweight local processing from heavy AI generation. "
                "The local app handles upload, analysis, retrieval, and visualization. "
                "The remote Kaggle server hosts the LLM and generates structured answers based on the retrieved context."
            ),
        },
        {
            "title": "System Workflow",
            "subtitle": "Processing Pipeline",
            "sections": [
                {
                    "heading": "Pipeline Steps",
                    "items": [
                        "User uploads a ZIP file or imports a GitHub repository",
                        "The project is extracted and scanned safely",
                        "Files, languages, classes, functions, and imports are detected",
                        "Code chunks are generated for retrieval",
                        "The user asks a question or generates slides",
                        "Relevant context is sent to the LLM",
                        "The final answer or PPTX is displayed in the UI",
                    ],
                }
            ],
            "presentation": (
                "Once the project is uploaded, CodeLens immediately runs the analysis pipeline. "
                "It extracts useful technical information, prepares the project for retrieval, and allows the user to chat with the project or generate presentation slides."
            ),
        },
        {
            "title": "Static Analysis Results",
            "subtitle": "Detected Project Structure",
            "sections": [
                {
                    "heading": "Technology Stack",
                    "items": [
                        f"Detected languages: {language_text}",
                        f"Total files analyzed: {analysis.get('total_files', 0)}",
                        f"Readable files: {analysis.get('readable_files', 0)}",
                        f"Total lines: {analysis.get('total_lines', 0)}",
                    ],
                },
                {
                    "heading": "Main Modules",
                    "items": modules_text,
                },
                {
                    "heading": "Symbols Detected",
                    "items": symbol_text,
                },
            ],
            "presentation": (
                "The analysis stage gives a technical overview of the project. "
                "It shows the detected languages, main folders, entry points, dependency files, and extracted symbols such as classes and methods."
            ),
        },
        {
            "title": "RAG Chat and Graph Understanding",
            "subtitle": "Project-Aware Question Answering",
            "sections": [
                {
                    "heading": "RAG Workflow",
                    "items": [
                        "User asks a project-related question",
                        "Semantic retrieval finds the most relevant code chunks",
                        "Only selected context is sent to the LLM",
                        "The LLM returns structured JSON",
                        "The UI displays the response as a readable explanation",
                    ],
                },
                {
                    "heading": "Graph Support",
                    "items": [
                        f"Graph nodes: {graph_stats.get('nodes', 0)}",
                        f"Graph edges: {graph_stats.get('edges', 0)}",
                        "Files, folders, symbols, and dependencies are visualized",
                    ],
                },
            ],
            "presentation": (
                "CodeLens does not send the full project to the model. "
                "Instead, it retrieves the most relevant code chunks first. "
                "This improves answer quality and makes responses more grounded in the actual code."
            ),
        },
        {
            "title": "Business Value & Conclusion",
            "subtitle": "Why CodeLens Matters",
            "sections": [
                {
                    "heading": "Benefits",
                    "items": [
                        "Speeds up project understanding",
                        "Helps prepare project documentation and presentation",
                        "Supports code explanation through chat",
                        "Visualizes project structure using graphs",
                        "Reduces manual code exploration time",
                    ],
                },
                {
                    "heading": "Conclusion",
                    "items": [
                        "CodeLens turns uploaded source code into an explainable knowledge base using static analysis, semantic retrieval, and LLM generation."
                    ],
                },
            ],
            "presentation": (
                "CodeLens helps users understand software projects faster. "
                "It combines static analysis, retrieval, graph visualization, and LLM explanation to produce a useful assistant for project discussion and documentation."
            ),
        },
    ]


# >>> NEW: picks the most representative real code chunks (entry points first,
# then files richest in classes/functions) so the LLM has real code to ground on.
def _select_priority_chunks(
    chunks: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    max_chunks: int = 14,          # >>> TOKEN KNOB #1: how many files/chunks go into the prompt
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
    max_chars_per_chunk: int = 700,   # >>> TOKEN KNOB #2: how much code per file is included
) -> str:
    if not chunks:
        return "No code chunks available."

    selected = _select_priority_chunks(chunks, analysis)
    parts = []

    for idx, chunk in enumerate(selected, start=1):
        path = chunk.get("path", "unknown")
        language = chunk.get("language", "unknown")
        symbols = ", ".join(
            symbol.get("name", "") for symbol in chunk.get("symbols", [])[:8]
        ) or "none"
        text = (chunk.get("text", "") or "")[:max_chars_per_chunk]

        parts.append(
            f"--- File {idx}: {path} ({language}) ---\n"
            f"Key symbols: {symbols}\n"
            f"Code excerpt:\n{text}"
        )

    return "\n\n".join(parts)


def build_slides_prompt(project: Dict[str, Any]) -> str:
    prompt_path = Path("prompts") / "slides_prompt.txt"
    template = prompt_path.read_text(encoding="utf-8")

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
    }

    payload_text = json.dumps(payload, ensure_ascii=False, indent=2)

    return template.replace("{{PROJECT_PAYLOAD}}", payload_text)


def parse_slides_json(raw_text: str) -> List[Slide]:
    json_text = extract_json_text(raw_text)
    data = json.loads(json_text)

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

    return cleaned[:7]


def generate_slides(project: Dict[str, Any], llm_client: Optional[Any] = None) -> Tuple[List[Slide], Optional[str]]:
    if llm_client is None:
        return build_default_slides(project), "LLM client was not provided. Used fallback slides."

    try:
        prompt = build_slides_prompt(project)
        raw_text = llm_client.generate(
            prompt=prompt,
            temperature=0.2,
            max_tokens=4500,   
        )
        return parse_slides_json(raw_text), None
    except Exception as exc:
        return build_default_slides(project), f"LLM slide generation failed. Used fallback slides. Error: {exc}"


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


def _build_title_slide(prs, slide_data: Slide, project_name: str, slide_width, slide_height) -> None:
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


def create_pptx(slides: List[Slide], project_name: str) -> Path:
    settings = get_settings()
    output_dir = settings.generated_slides_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide_width, slide_height = prs.slide_width, prs.slide_height

    total_pages = len(slides)

    for idx, slide_data in enumerate(slides, start=1):
        if idx == 1:
            _build_title_slide(prs, slide_data, project_name, slide_width, slide_height)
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

    filename = f"{_safe_project_filename(project_name)}_slides_{int(time.time())}.pptx"
    output_path = output_dir / filename
    prs.save(output_path)

    return output_path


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