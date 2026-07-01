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


def build_slides_prompt(project: Dict[str, Any]) -> str:
    prompt_path = Path("prompts") / "slides_prompt.txt"
    template = prompt_path.read_text(encoding="utf-8")

    analysis = project.get("analysis", {})
    graph_stats = project.get("graph_stats", {})

    payload = {
        "project_name": project.get("project_name"),
        "summary_text": project.get("summary_text"),
        "languages": analysis.get("languages", {}),
        "main_modules": analysis.get("main_modules", []),
        "entry_points": analysis.get("entry_points", []),
        "dependency_files": analysis.get("dependency_files", []),
        "symbols_by_type": analysis.get("symbols_by_type", {}),
        "graph_stats": graph_stats,
        "chunks_count": len(project.get("chunks", [])),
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
            max_tokens=3000,
        )
        return parse_slides_json(raw_text), None
    except Exception as exc:
        return build_default_slides(project), f"LLM slide generation failed. Used fallback slides. Error: {exc}"


def _add_textbox(slide, left, top, width, height, text, font_size=18, bold=False, color=(30, 41, 59)):
    box = slide.shapes.add_textbox(left, top, width, height)
    text_frame = box.text_frame
    text_frame.clear()
    text_frame.word_wrap = True

    paragraph = text_frame.paragraphs[0]
    paragraph.text = text
    paragraph.font.size = Pt(font_size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = RGBColor(*color)

    return box


def _add_section(slide, heading: str, items: List[str], top: float) -> float:
    left = Inches(0.75)
    width = Inches(11.85)

    if heading:
        _add_textbox(
            slide,
            left,
            Inches(top),
            width,
            Inches(0.32),
            heading,
            font_size=17,
            bold=True,
            color=(15, 23, 42),
        )
        top += 0.36

    box = slide.shapes.add_textbox(
        left + Inches(0.15),
        Inches(top),
        width - Inches(0.2),
        Inches(1.1),
    )

    text_frame = box.text_frame
    text_frame.clear()
    text_frame.word_wrap = True

    for idx, item in enumerate(items):
        if idx == 0:
            paragraph = text_frame.paragraphs[0]
        else:
            paragraph = text_frame.add_paragraph()

        paragraph.text = str(item)
        paragraph.level = 0
        paragraph.font.size = Pt(15)
        paragraph.font.color.rgb = RGBColor(51, 65, 85)

    lines_count = max(len(items), 1)
    top += 0.30 + min(1.25, lines_count * 0.25)

    return top


def create_pptx(slides: List[Slide], project_name: str) -> Path:
    settings = get_settings()
    output_dir = settings.generated_slides_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for idx, slide_data in enumerate(slides, start=1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])

        title = f"Slide {idx} – {slide_data.get('title', 'Untitled')}"
        subtitle = slide_data.get("subtitle", "")

        _add_textbox(
            slide,
            Inches(0.6),
            Inches(0.35),
            Inches(12.2),
            Inches(0.55),
            title,
            font_size=28,
            bold=True,
            color=(15, 23, 42),
        )

        if subtitle:
            _add_textbox(
                slide,
                Inches(0.65),
                Inches(0.95),
                Inches(12),
                Inches(0.35),
                subtitle,
                font_size=16,
                bold=False,
                color=(71, 85, 105),
            )

        top = 1.45

        for section in slide_data.get("sections", [])[:4]:
            heading = section.get("heading", "")
            items = section.get("items", [])[:7]
            top = _add_section(slide, heading, items, top)
            top += 0.12

            if top > 6.35:
                break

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