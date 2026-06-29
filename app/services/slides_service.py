import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from fastapi import HTTPException
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from sqlalchemy.orm import Session

from app.services.project_brain_service import ProjectBrainService
from app.services.project_service import ProjectService


class SlidesService:
    """Generate a Gamma-style deck from the project brain.

    The important change: slides no longer rely only on graph/symbol metadata.
    When `use_llm=True`, the service first builds `project_brain.json` by sending
    all code chunks to the remote LLM in batches, then converts that understanding
    into a fixed 7-slide explanation deck.
    """

    REQUIRED_TITLES = [
        "Project Overview",
        "Main Files & Modules",
        "Architecture / Layers",
        "Data Flow",
        "Important Functions",
        "Complexity Hotspots",
        "Summary & Recommendations",
    ]

    def __init__(self):
        self.project_service = ProjectService()
        self.project_brain_service = ProjectBrainService()

    def generate_slides(
        self,
        db: Session,
        project_id: str,
        max_slides: int = 7,
        use_llm: bool = False,
        include_recommendations: bool = True,
    ) -> Dict:
        project = self.project_service.get_project(db, project_id)

        if project.analysis_status != "completed":
            self.project_service.run_analysis(db, project_id)
            project = self.project_service.get_project(db, project_id)

        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        outputs_dir.mkdir(parents=True, exist_ok=True)

        brain = self.project_brain_service.ensure_brain(
            db=db,
            project_id=project.id,
            use_llm=use_llm,
            force=use_llm,  # regenerate with fresh LLM understanding when the user explicitly asks for LLM slides
        )

        outline = self._outline_from_brain(
            project_name=project.name,
            brain=brain,
            include_recommendations=include_recommendations,
        )
        outline = outline[: max(5, min(max_slides, 7))]

        outline_path = outputs_dir / "slides_outline.json"
        pptx_path = outputs_dir / "project_explanation_deck.pptx"

        self._write_json(outline_path, outline)
        self._create_pptx(project.name, outline, pptx_path)

        return {
            "project_id": project.id,
            "status": "slides_generated_from_project_brain" if use_llm else "slides_generated",
            "total_slides": len(outline),
            "pptx_path": str(pptx_path),
            "outline_path": str(outline_path),
            "download_url": f"/api/slides/{project.id}/download",
            "outline": outline,
        }

    def get_pptx_path(self, db: Session, project_id: str) -> Path:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        pptx_path = outputs_dir / "project_explanation_deck.pptx"

        if not pptx_path.exists():
            raise HTTPException(status_code=404, detail="PPTX not found. Generate slides first.")

        return pptx_path

    def get_outline(self, db: Session, project_id: str) -> List[Dict[str, Any]]:
        project = self.project_service.get_project(db, project_id)
        outputs_dir = Path(project.outputs_path or Path(project.storage_path) / "outputs")
        outline_path = outputs_dir / "slides_outline.json"

        if not outline_path.exists():
            raise HTTPException(status_code=404, detail="Slides outline not found. Generate slides first.")

        return self._read_json(outline_path, default=[])

    def _outline_from_brain(self, project_name: str, brain: Dict[str, Any], include_recommendations: bool) -> List[Dict[str, Any]]:
        slide_plan = brain.get("slide_plan") or []
        if slide_plan:
            sanitized = self._sanitize_outline(slide_plan)
            normalized = self._normalize_required_slides(project_name, sanitized, brain, include_recommendations)
            return normalized

        deterministic = brain.get("deterministic", {})
        return self._fallback_outline(project_name, deterministic, include_recommendations)

    def _normalize_required_slides(self, project_name: str, slides: List[Dict[str, Any]], brain: Dict[str, Any], include_recommendations: bool) -> List[Dict[str, Any]]:
        by_title = {self._norm_title(s.get("title")): s for s in slides}
        fallback = self._fallback_outline(project_name, brain.get("deterministic", {}), include_recommendations)
        fallback_by_title = {self._norm_title(s.get("title")): s for s in fallback}

        result = []
        for title in self.REQUIRED_TITLES:
            key = self._norm_title(title)
            item = by_title.get(key) or fallback_by_title.get(key) or {"title": title, "bullets": ["No details generated."], "speaker_notes": ""}
            item["title"] = title
            result.append(item)

        return self._sanitize_outline(result)

    def _fallback_outline(self, project_name: str, deterministic: Dict[str, Any], include_recommendations: bool) -> List[Dict[str, Any]]:
        overview = deterministic.get("project_overview", {})
        languages = deterministic.get("languages", [])[:6]
        modules = deterministic.get("main_modules", [])[:6]
        important_symbols = deterministic.get("important_symbols", [])[:6]
        hotspots = deterministic.get("complexity_hotspots", [])[:6]

        language_text = ", ".join(f"{x.get('language')} ({x.get('count')})" for x in languages) or "No dominant language detected"
        module_bullets = [f"{m.get('module')}: {m.get('files')} files" for m in modules] or ["Single-module or flat project structure"]
        symbol_bullets = [x.get("text", str(x)) if isinstance(x, dict) else str(x) for x in important_symbols] or ["No important functions/classes detected."]
        hotspot_bullets = [x.get("text", str(x)) if isinstance(x, dict) else str(x) for x in hotspots] or ["No complexity hotspots detected."]

        recommendations = [
            "Use RAG chat to ask targeted questions and verify answers against file/line sources.",
            "Review complexity hotspots first because they are more likely to hide defects.",
            "Regenerate the project brain and slides after major code changes.",
        ] if include_recommendations else ["Use the generated deck as a lightweight project explanation."]

        return self._sanitize_outline([
            {
                "title": "Project Overview",
                "bullets": [
                    f"{project_name} was analyzed from the uploaded source code.",
                    f"Files analyzed: {overview.get('total_files', 0)}; RAG chunks generated: {overview.get('total_chunks', 0)}.",
                    f"Detected languages/framework files: {language_text}.",
                ],
                "speaker_notes": "Introduce the project scope and explain that CodeLens reads the uploaded source files, chunks the code, and uses RAG for grounded answers.",
            },
            {
                "title": "Main Files & Modules",
                "bullets": module_bullets,
                "speaker_notes": "Explain the main folders/modules found in the repository and why they matter.",
            },
            {
                "title": "Architecture / Layers",
                "bullets": [
                    "Entry candidates: " + ", ".join(deterministic.get("entry_candidates", [])[:3]) if deterministic.get("entry_candidates") else "Entry layer was not obvious from filenames.",
                    "Service candidates: " + ", ".join(deterministic.get("service_candidates", [])[:3]) if deterministic.get("service_candidates") else "Service/business layer was not obvious from filenames.",
                    "Data candidates: " + ", ".join(deterministic.get("data_candidates", [])[:3]) if deterministic.get("data_candidates") else "Data layer was not obvious from filenames.",
                ],
                "speaker_notes": "Describe likely architectural layers inferred from filenames, symbols, imports, and graph edges.",
            },
            {
                "title": "Data Flow",
                "bullets": [
                    "Execution usually starts from app/main/server/router/controller files when present.",
                    "Business logic usually flows through service/handler/manager modules.",
                    "Database or model files usually represent persistence or domain data structures.",
                ],
                "speaker_notes": "Explain the likely request/data flow and use chat for exact trace questions.",
            },
            {
                "title": "Important Functions",
                "bullets": symbol_bullets,
                "speaker_notes": "Point out important functions/classes that are large, central, or useful for a demo walkthrough.",
            },
            {
                "title": "Complexity Hotspots",
                "bullets": hotspot_bullets,
                "speaker_notes": "Explain that high-complexity functions need focused testing and possible refactoring.",
            },
            {
                "title": "Summary & Recommendations",
                "bullets": recommendations,
                "speaker_notes": "Close with practical recommendations and explain how RAG chat can be used to validate project understanding.",
            },
        ])

    def _create_pptx(self, project_name: str, outline: List[Dict], pptx_path: Path) -> None:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        for idx, slide_data in enumerate(outline):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            self._draw_slide(slide, idx, len(outline), project_name, slide_data)

        pptx_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(pptx_path))

    def _draw_slide(self, slide, idx: int, total: int, project_name: str, slide_data: Dict) -> None:
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = RGBColor(248, 250, 252)

        panel = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, Inches(0), Inches(0), Inches(2.15), Inches(7.5))
        panel.fill.solid()
        panel.fill.fore_color.rgb = RGBColor(15, 23, 42)
        panel.line.fill.background()

        badge = slide.shapes.add_textbox(Inches(0.3), Inches(0.45), Inches(1.5), Inches(0.4))
        badge_tf = badge.text_frame
        badge_tf.text = "CODELENS"
        badge_tf.paragraphs[0].runs[0].font.size = Pt(12)
        badge_tf.paragraphs[0].runs[0].font.bold = True
        badge_tf.paragraphs[0].runs[0].font.color.rgb = RGBColor(56, 189, 248)

        num = slide.shapes.add_textbox(Inches(0.3), Inches(5.85), Inches(1.5), Inches(0.6))
        num_tf = num.text_frame
        num_tf.text = f"{idx + 1:02d} / {total:02d}"
        num_tf.paragraphs[0].runs[0].font.size = Pt(18)
        num_tf.paragraphs[0].runs[0].font.bold = True
        num_tf.paragraphs[0].runs[0].font.color.rgb = RGBColor(226, 232, 240)

        title_box = slide.shapes.add_textbox(Inches(2.65), Inches(0.65), Inches(9.9), Inches(0.9))
        tf = title_box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = slide_data.get("title", "Untitled Slide")
        p.font.size = Pt(31)
        p.font.bold = True
        p.font.color.rgb = RGBColor(15, 23, 42)

        line = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.RECTANGLE, Inches(2.68), Inches(1.65), Inches(1.25), Inches(0.06))
        line.fill.solid()
        line.fill.fore_color.rgb = RGBColor(37, 99, 235)
        line.line.fill.background()

        bullets = [str(b) for b in slide_data.get("bullets", []) if str(b).strip()]
        y = 2.05
        for bullet in bullets[:6]:
            card = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE, Inches(2.65), Inches(y), Inches(9.85), Inches(0.72))
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor(255, 255, 255)
            card.line.color.rgb = RGBColor(226, 232, 240)

            dot = slide.shapes.add_shape(MSO_AUTO_SHAPE_TYPE.OVAL, Inches(2.95), Inches(y + 0.24), Inches(0.18), Inches(0.18))
            dot.fill.solid()
            dot.fill.fore_color.rgb = RGBColor(37, 99, 235)
            dot.line.fill.background()

            tb = slide.shapes.add_textbox(Inches(3.28), Inches(y + 0.14), Inches(8.7), Inches(0.42))
            btf = tb.text_frame
            btf.text = bullet[:180]
            btf.paragraphs[0].runs[0].font.size = Pt(15)
            btf.paragraphs[0].runs[0].font.color.rgb = RGBColor(30, 41, 59)
            y += 0.84

        footer = slide.shapes.add_textbox(Inches(2.65), Inches(7.02), Inches(9.8), Inches(0.28))
        ftf = footer.text_frame
        ftf.text = f"Generated from full-code RAG project brain · {project_name}"
        ftf.paragraphs[0].alignment = PP_ALIGN.RIGHT
        ftf.paragraphs[0].runs[0].font.size = Pt(9)
        ftf.paragraphs[0].runs[0].font.color.rgb = RGBColor(100, 116, 139)

        notes = slide_data.get("speaker_notes") or ""
        if notes:
            try:
                notes_tf = slide.notes_slide.notes_text_frame
                notes_tf.text = notes
            except Exception:
                pass

    def _sanitize_outline(self, outline: List[Dict]) -> List[Dict]:
        safe = []
        for item in outline:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "Untitled Slide")[:90]
            bullets = item.get("bullets") or item.get("bullet_points") or []
            if not isinstance(bullets, list):
                bullets = [str(bullets)]
            bullets = [str(b).strip()[:180] for b in bullets if str(b).strip()][:6]
            if not bullets:
                bullets = ["No slide details generated."]
            safe.append({
                "title": title,
                "bullets": bullets,
                "speaker_notes": str(item.get("speaker_notes") or "")[:900],
            })
        return safe

    def _norm_title(self, value: str | None) -> str:
        return (value or "").lower().replace("/", " ").replace("&", "and").strip()

    def _read_json(self, path: Path | str | None, default):
        if not path:
            return default
        path = Path(path)
        if not path.exists():
            return default
        try:
            with path.open("r", encoding="utf-8") as file:
                return json.load(file)
        except Exception:
            return default

    def _write_json(self, path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
