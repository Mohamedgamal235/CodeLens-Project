"""
Manim scene templates for the project-overview explainer video.

Design choice: the LLM never writes Manim code directly. Executing
arbitrary LLM-generated Python would be both a correctness risk (the model
frequently gets Manim's API wrong) and a security risk (it's still code
execution on the backend). Instead the LLM only ever produces structured
JSON ("scene plan" — see video_prompt.txt / video_generator.py) selecting
one of the FIXED scene types below and filling in its data fields. This
file owns all the actual animation code; it's deterministic, reviewable,
and gives every generated video a consistent 3Blue1Brown-ish visual style
(dark background, minimal geometric shapes, clean typography) regardless
of what the LLM put in the data.

Each scene class is instantiated with two class attributes set right
before `.render()` is called (see video_generator.py):
    SceneClass.scene_data = {...}       # this scene's JSON data
    SceneClass.target_duration = 12.4   # seconds, ~= narration audio length

Setting them as class attributes (rather than passing to __init__) avoids
depending on exactly which Manim version's Scene.__init__ signature is
installed — every released version accepts a plain no-arg construction.
"""

from __future__ import annotations

from typing import Any, Dict, List

from manim import (
    Scene,
    Text,
    Rectangle,
    Circle,
    Arrow,
    VGroup,
    FadeIn,
    FadeOut,
    Write,
    Create,
    DOWN,
    UP,
    LEFT,
    RIGHT,
    ORIGIN,
    WHITE,
    BLACK,
)

# A small, consistent 3b1b-ish palette instead of Manim's full default set,
# so every scene type (and every video) looks like it belongs together.
BG_COLOR = "#0e0e12"
INK = "#ECECEC"
ACCENT = "#58C4DD"      # the familiar 3b1b blue
ACCENT_WARM = "#FFD966"
GOOD = "#83C167"
MUTED = "#8A8A99"
BOX_FILL = "#1b1b24"

HEADING_SIZE = 44
SUBHEADING_SIZE = 28
BODY_SIZE = 30
SMALL_SIZE = 22

# Manim's default frame is ~14.22 units wide at 16:9. Long LLM-generated
# headings/bullets/component names routinely exceeded that (confirmed by
# rendering real long text and checking pixel content right at the frame
# edges — text was bleeding to, and past, the border), which is both a
# correctness bug (readable content silently clipped off-screen) and what
# made scenes look unpolished. Every scene template below runs its
# text/groups through _fit_width before positioning.
FRAME_SAFE_WIDTH = 12.6


def _fit_width(mobject, max_width: float = FRAME_SAFE_WIDTH):
    if mobject.width > max_width:
        mobject.scale_to_fit_width(max_width)
    return mobject


def _safe_str(value: Any, default: str = "") -> str:
    return str(value).strip() if value is not None else default


def _safe_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


class _BaseCodeLensScene(Scene):
    """Shared helpers for every scene type. `scene_data` and
    `target_duration` are set as class attributes right before render()."""

    scene_data: Dict[str, Any] = {}
    target_duration: float = 8.0

    def _heading(self, text: str) -> Text:
        heading = Text(text or "CodeLens", font_size=HEADING_SIZE, color=ACCENT, weight="BOLD")
        _fit_width(heading, FRAME_SAFE_WIDTH)
        heading.to_edge(UP, buff=0.7)
        return heading

    def _pad_remaining(self, used_seconds: float) -> None:
        """Waits out whatever time is left so this scene's silent clip is at
        least as long as its narration audio — video_generator.py extends
        (rather than trims) any residual mismatch, but starting close
        avoids relying on that fallback for large gaps."""
        remaining = max(0.0, float(self.target_duration or 0) - used_seconds)
        if remaining > 0.05:
            self.wait(remaining)

    def construct(self) -> None:  # pragma: no cover - overridden by subclasses
        raise NotImplementedError


class TitleScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading = _safe_str(data.get("heading"), "Project Overview")
        subheading = _safe_str(data.get("subheading"))

        title = Text(heading, font_size=56, color=INK, weight="BOLD")
        _fit_width(title, FRAME_SAFE_WIDTH)
        group = VGroup(title)
        used = 1.2

        if subheading:
            sub = Text(subheading, font_size=SUBHEADING_SIZE, color=ACCENT)
            _fit_width(sub, FRAME_SAFE_WIDTH)
            sub.next_to(title, DOWN, buff=0.4)
            group = VGroup(title, sub)

        group.move_to(ORIGIN)
        self.play(FadeIn(title, shift=UP * 0.3), run_time=1.0)
        if subheading:
            self.play(Write(sub), run_time=1.0)
            used += 1.0
        self._pad_remaining(used)
        self.play(FadeOut(group), run_time=0.6)


class BulletListScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading_text = _safe_str(data.get("heading"), "Details")
        bullets = [b for b in (_safe_str(b) for b in _safe_list(data.get("bullets"))) if b][:6]
        if not bullets:
            bullets = ["No details available."]

        heading = self._heading(heading_text)
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        rows = VGroup()
        for point in bullets:
            dot = Text("•", font_size=BODY_SIZE, color=ACCENT_WARM)
            line = Text(point, font_size=BODY_SIZE, color=INK)
            line.next_to(dot, RIGHT, buff=0.25)
            row = VGroup(dot, line)
            _fit_width(row, FRAME_SAFE_WIDTH - 1.2)  # extra margin for the left indent below
            rows.add(row)

        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.42)
        rows.next_to(heading, DOWN, buff=0.6).to_edge(LEFT, buff=1.2)

        for row in rows:
            self.play(FadeIn(row, shift=RIGHT * 0.2), run_time=0.55)
            used += 0.55

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, rows)), run_time=0.6)


class ArchitectureDiagramScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading_text = _safe_str(data.get("heading"), "Architecture")
        components = [c for c in (_safe_str(c) for c in _safe_list(data.get("components"))) if c][:6]
        connections = _safe_list(data.get("connections"))[:6]

        if not components:
            components = ["Component"]

        heading = self._heading(heading_text)
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        boxes: Dict[str, VGroup] = {}
        box_group = VGroup()
        for name in components:
            label = Text(name, font_size=SMALL_SIZE, color=INK)
            _fit_width(label, 3.6)
            box = Rectangle(
                width=max(2.4, min(4.2, len(name) * 0.13 + 1.2)),
                height=0.9,
                color=ACCENT,
                fill_color=BOX_FILL,
                fill_opacity=1.0,
            )
            label.move_to(box.get_center())
            combined = VGroup(box, label)
            boxes[name] = combined
            box_group.add(combined)

        # Arrange the boxes in a simple flow line (or a 2-row grid for more
        # than 4 components) rather than trying to auto-layout a real graph
        # — clarity over precision for an explainer video.
        if len(box_group) <= 4:
            box_group.arrange(RIGHT, buff=1.0)
        else:
            box_group.arrange_in_grid(rows=2, buff=1.0)
        _fit_width(box_group, FRAME_SAFE_WIDTH)
        box_group.next_to(heading, DOWN, buff=1.0)

        for combined in box_group:
            self.play(FadeIn(combined, scale=0.9), run_time=0.4)
            used += 0.4

        arrows = VGroup()
        for conn in connections:
            if not isinstance(conn, dict):
                continue
            src = _safe_str(conn.get("from"))
            dst = _safe_str(conn.get("to"))
            if src not in boxes or dst not in boxes or src == dst:
                continue
            arrow = Arrow(
                boxes[src].get_bottom() if boxes[src].get_center()[1] <= boxes[dst].get_center()[1]
                else boxes[src].get_right(),
                boxes[dst].get_top() if boxes[src].get_center()[1] <= boxes[dst].get_center()[1]
                else boxes[dst].get_left(),
                color=ACCENT_WARM,
                buff=0.15,
                stroke_width=3,
            )
            arrows.add(arrow)
            self.play(Create(arrow), run_time=0.4)
            used += 0.4

            label_text = _safe_str(conn.get("label"))
            if label_text:
                arrow_label = Text(label_text, font_size=18, color=MUTED)
                arrow_label.next_to(arrow, UP, buff=0.08)
                self.play(FadeIn(arrow_label), run_time=0.25)
                used += 0.25

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, box_group, arrows)), run_time=0.6)


class CodeHighlightScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading_text = _safe_str(data.get("heading"), "Code")
        filename = _safe_str(data.get("filename"))
        code_text = _safe_str(data.get("code")) or "# (no code available)"
        # Keep this reasonable for one screen — an explainer beat, not a
        # full file dump.
        code_lines = code_text.splitlines()[:12]
        code_text = "\n".join(code_lines) if code_lines else code_text

        heading = self._heading(heading_text)
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        subhead_parts = VGroup()
        if filename:
            file_label = Text(filename, font_size=SMALL_SIZE, color=MUTED)
            subhead_parts.add(file_label)

        code_block = self._build_code_block(code_text)
        code_block.scale_to_fit_width(min(11.5, code_block.width))
        stack = VGroup(*subhead_parts, code_block).arrange(DOWN, buff=0.3)
        stack.next_to(heading, DOWN, buff=0.5)

        if len(subhead_parts) > 0:
            self.play(FadeIn(subhead_parts[0]), run_time=0.4)
            used += 0.4

        self.play(Create(code_block), run_time=1.4)
        used += 1.4

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, stack)), run_time=0.6)

    def _build_code_block(self, code_text: str) -> VGroup:
        """Renders a monospace, line-numbered code block. Deliberately not
        using Manim's `Code` mobject: its constructor signature has changed
        across Manim CE releases (code= vs code_string=, language handling,
        Pygments availability), so a hand-built block here renders
        identically regardless of which Manim version is installed."""
        lines = code_text.splitlines() or [""]
        rows = VGroup()
        for i, line in enumerate(lines, start=1):
            line = line if line.strip() else " "
            row_text = Text(line, font="monospace", font_size=20, color=INK)
            rows.add(row_text)
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.12)

        pad = 0.35
        bg = Rectangle(
            width=rows.width + pad * 2,
            height=rows.height + pad * 2,
            color=ACCENT,
            fill_color=BOX_FILL,
            fill_opacity=1.0,
            stroke_width=2,
        )
        rows.move_to(bg.get_center())
        return VGroup(bg, rows)


class StatsScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading_text = _safe_str(data.get("heading"), "By The Numbers")
        stats = _safe_list(data.get("stats"))[:4]
        if not stats:
            stats = [{"label": "Stat", "value": "-"}]

        heading = self._heading(heading_text)
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        cards = VGroup()
        for stat in stats:
            if not isinstance(stat, dict):
                continue
            label = _safe_str(stat.get("label"), "Stat")
            value = _safe_str(stat.get("value"), "-")
            value_text = Text(value, font_size=48, color=ACCENT_WARM, weight="BOLD")
            label_text = Text(label, font_size=SMALL_SIZE, color=MUTED)
            label_text.next_to(value_text, DOWN, buff=0.25)
            cards.add(VGroup(value_text, label_text))

        cards.arrange(RIGHT, buff=1.2)
        _fit_width(cards, FRAME_SAFE_WIDTH)
        cards.next_to(heading, DOWN, buff=1.1)

        for card in cards:
            self.play(FadeIn(card, shift=UP * 0.2), run_time=0.5)
            used += 0.5

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, cards)), run_time=0.6)


class TakeawaysScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading_text = _safe_str(data.get("heading"), "Takeaways")
        bullets = [b for b in (_safe_str(b) for b in _safe_list(data.get("bullets"))) if b][:5]
        if not bullets:
            bullets = ["Thanks for watching."]

        heading = Text(heading_text, font_size=HEADING_SIZE, color=GOOD, weight="BOLD")
        _fit_width(heading, FRAME_SAFE_WIDTH)
        heading.to_edge(UP, buff=0.8)
        self.play(Write(heading), run_time=0.8)
        used = 0.8

        rows = VGroup()
        for point in bullets:
            check = Text("✓", font_size=BODY_SIZE, color=GOOD)
            line = Text(point, font_size=BODY_SIZE, color=INK)
            line.next_to(check, RIGHT, buff=0.3)
            row = VGroup(check, line)
            _fit_width(row, FRAME_SAFE_WIDTH - 1.2)
            rows.add(row)

        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.45)
        rows.next_to(heading, DOWN, buff=0.7).to_edge(LEFT, buff=1.2)

        for row in rows:
            self.play(FadeIn(row, shift=RIGHT * 0.2), run_time=0.55)
            used += 0.55

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, rows)), run_time=0.8)


def _icon_badge(label_short: str, color=ACCENT) -> VGroup:
    """A small circular 'icon' with a short text label inside, standing in
    for a real icon glyph. Deliberately not using emoji: Manim's Text
    renders through Pango, and whether emoji glyphs render (vs. showing as
    empty boxes) depends on which system emoji font happens to be
    installed on the render host — a real risk of literally-invisible
    'icons'. A colored badge with 1-3 letters always renders."""
    circle = Circle(radius=0.5, color=color, fill_color=BOX_FILL, fill_opacity=1.0, stroke_width=3)
    label = Text(label_short.upper()[:4], font_size=18, color=color, weight="BOLD")
    _fit_width(label, 0.8)
    label.move_to(circle.get_center())
    return VGroup(circle, label)


class HardwareRequirementsScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading = self._heading(_safe_str(data.get("heading"), "Hardware Requirements"))
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        specs = [s for s in _safe_list(data.get("specs")) if isinstance(s, dict)][:4]
        if not specs:
            specs = [{"label": "Hardware", "value": "Not determined"}]

        cards = VGroup()
        for spec in specs:
            label_text_str = _safe_str(spec.get("label"), "Spec")
            value_str = _safe_str(spec.get("value"), "-")
            badge = _icon_badge(label_text_str[:3])
            value_text = Text(value_str, font_size=26, color=ACCENT_WARM, weight="BOLD")
            label_text = Text(label_text_str, font_size=SMALL_SIZE - 2, color=MUTED)
            _fit_width(value_text, 2.6)
            _fit_width(label_text, 2.6)
            value_text.next_to(badge, DOWN, buff=0.25)
            label_text.next_to(value_text, DOWN, buff=0.15)
            cards.add(VGroup(badge, value_text, label_text))

        cards.arrange(RIGHT, buff=0.9)
        _fit_width(cards, FRAME_SAFE_WIDTH)
        cards.next_to(heading, DOWN, buff=1.0)

        for card in cards:
            self.play(FadeIn(card, shift=UP * 0.2), run_time=0.5)
            used += 0.5

        notes = [n for n in (_safe_str(n) for n in _safe_list(data.get("notes"))) if n][:2]
        notes_group = VGroup()
        for note in notes:
            note_text = Text(note, font_size=SMALL_SIZE, color=MUTED)
            _fit_width(note_text, FRAME_SAFE_WIDTH)
            notes_group.add(note_text)
        if len(notes_group) > 0:
            notes_group.arrange(DOWN, buff=0.2)
            notes_group.next_to(cards, DOWN, buff=0.6)
            self.play(FadeIn(notes_group), run_time=0.5)
            used += 0.5

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, cards, notes_group)), run_time=0.6)


class DependencyTreeScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading = self._heading(_safe_str(data.get("heading"), "Dependencies"))
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        deps = [d for d in _safe_list(data.get("dependencies")) if isinstance(d, dict)][:8]
        if not deps:
            deps = [{"name": "No dependencies detected", "version": ""}]

        rows = VGroup()
        for dep in deps:
            name = _safe_str(dep.get("name"), "dependency")
            version = _safe_str(dep.get("version"))
            branch = Text("\u2514\u2500", font_size=BODY_SIZE, color=MUTED, font="monospace")
            name_text = Text(name, font_size=BODY_SIZE - 4, color=INK)
            name_text.next_to(branch, RIGHT, buff=0.2)
            row = VGroup(branch, name_text)
            if version:
                version_text = Text(version, font_size=SMALL_SIZE - 2, color=ACCENT_WARM)
                version_text.next_to(name_text, RIGHT, buff=0.3)
                row.add(version_text)
            _fit_width(row, FRAME_SAFE_WIDTH - 1.0)
            rows.add(row)

        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.28)
        rows.next_to(heading, DOWN, buff=0.6).to_edge(LEFT, buff=1.3)

        for row in rows:
            self.play(FadeIn(row, shift=RIGHT * 0.15), run_time=0.35)
            used += 0.35

        total = data.get("total_count")
        more_text = VGroup()
        if isinstance(total, int) and total > len(deps):
            more_label = Text(f"...and {total - len(deps)} more", font_size=SMALL_SIZE, color=MUTED)
            more_label.next_to(rows, DOWN, buff=0.3).align_to(rows, LEFT)
            more_text.add(more_label)
            self.play(FadeIn(more_label), run_time=0.3)
            used += 0.3

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, rows, more_text)), run_time=0.6)


class FileStructureScene(_BaseCodeLensScene):
    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading = self._heading(_safe_str(data.get("heading"), "Main Files"))
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        files = [f for f in _safe_list(data.get("files")) if isinstance(f, dict)][:8]
        if not files:
            files = [{"path": "No files detected", "description": "", "is_entry": False}]

        rows = VGroup()
        for f in files:
            path = _safe_str(f.get("path"), "file")
            desc = _safe_str(f.get("description"))
            is_entry = bool(f.get("is_entry"))
            marker_color = ACCENT_WARM if is_entry else ACCENT
            marker = Text("\u25b8", font_size=BODY_SIZE - 2, color=marker_color)
            path_text = Text(path, font="monospace", font_size=20, color=INK)
            path_text.next_to(marker, RIGHT, buff=0.2)
            line = VGroup(marker, path_text)
            if desc:
                desc_text = Text(f"\u2014 {desc}", font_size=SMALL_SIZE - 2, color=MUTED)
                desc_text.next_to(path_text, RIGHT, buff=0.3)
                line.add(desc_text)
            _fit_width(line, FRAME_SAFE_WIDTH - 1.0)
            rows.add(line)

        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.3)
        rows.next_to(heading, DOWN, buff=0.6).to_edge(LEFT, buff=1.1)

        for row in rows:
            self.play(FadeIn(row, shift=RIGHT * 0.15), run_time=0.4)
            used += 0.4

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, rows)), run_time=0.6)


class SequenceFlowScene(_BaseCodeLensScene):
    """Numbered steps revealed and highlighted in order, with connecting
    arrows — conveys 'this runs, then this, then this' rather than the
    all-at-once relationship view ArchitectureDiagramScene gives."""

    def construct(self) -> None:
        self.camera.background_color = BG_COLOR
        data = self.scene_data
        heading = self._heading(_safe_str(data.get("heading"), "Project Flow"))
        self.play(FadeIn(heading, shift=DOWN * 0.2), run_time=0.6)
        used = 0.6

        steps = [s for s in (_safe_str(s) for s in _safe_list(data.get("steps"))) if s][:6]
        if not steps:
            steps = ["No clear execution flow was detected"]

        nodes = VGroup()
        for i, step in enumerate(steps, start=1):
            circle = Circle(radius=0.38, color=ACCENT, fill_color=BOX_FILL, fill_opacity=1.0, stroke_width=3)
            number = Text(str(i), font_size=22, color=ACCENT, weight="BOLD")
            number.move_to(circle.get_center())
            label = Text(step, font_size=18, color=INK)
            _fit_width(label, 2.0)
            label.next_to(circle, DOWN, buff=0.2)
            nodes.add(VGroup(circle, number, label))

        nodes.arrange(RIGHT, buff=0.9)
        _fit_width(nodes, FRAME_SAFE_WIDTH)
        nodes.next_to(heading, DOWN, buff=1.2)

        arrows = VGroup()
        for i in range(len(nodes) - 1):
            arrow = Arrow(
                nodes[i][0].get_right(), nodes[i + 1][0].get_left(),
                color=ACCENT_WARM, buff=0.1, stroke_width=3,
            )
            arrows.add(arrow)

        # Sequential reveal + a brief highlight pulse per step, to suggest
        # "this step runs now" rather than showing the whole graph at once.
        for i, node in enumerate(nodes):
            self.play(FadeIn(node, scale=0.85), run_time=0.4)
            used += 0.4
            if i < len(arrows):
                self.play(Create(arrows[i]), run_time=0.3)
                used += 0.3
            circle = node[0]
            self.play(circle.animate.set_stroke(color=ACCENT_WARM, width=6), run_time=0.2)
            self.play(circle.animate.set_stroke(color=ACCENT, width=3), run_time=0.2)
            used += 0.4

        self._pad_remaining(used)
        self.play(FadeOut(VGroup(heading, nodes, arrows)), run_time=0.6)


SCENE_TYPE_MAP = {
    "title": TitleScene,
    "bullet_list": BulletListScene,
    "architecture_diagram": ArchitectureDiagramScene,
    "code_highlight": CodeHighlightScene,
    "stats": StatsScene,
    "takeaways": TakeawaysScene,
    "hardware_requirements": HardwareRequirementsScene,
    "dependency_tree": DependencyTreeScene,
    "file_structure": FileStructureScene,
    "sequence_flow": SequenceFlowScene,
}


def scene_class_for_type(scene_type: str):
    """Returns the Manim Scene subclass for a scene-plan `type` string,
    falling back to BulletListScene for anything unrecognized (e.g. if the
    LLM invents a type despite instructions) rather than failing the whole
    chapter over one bad scene."""
    return SCENE_TYPE_MAP.get(_safe_str(scene_type).lower(), BulletListScene)
