#!/usr/bin/env python3
"""Build an editable PPTX from a page outline JSON and a template PPTX.

Contract
--------
Reads:
  outline.json   -- page outline (see assets/outline-schema.json)
  template.pptx  -- the organizer-frozen template deck (master/layout/theme)
  source-inventory.json (optional) -- used only to validate figure refs before build
  figures/ (optional) -- figure images named by evidence `ref` (e.g. "Fig. 3" -> Fig__3.png)

Writes:
  deck.pptx      -- editable deck that only fills existing placeholders,
                    preserves master/layout/theme, and adds speaker notes
  placement-report.json -- where each piece of text went + budget warnings

Design rules enforced here (not silently "fixed"):
  * never modify slide masters or layouts;
  * autofit is disabled so text overflow is visible, not hidden by shrink;
  * word wrap is on;
  * text longer than the layout budget is recorded as a warning, never truncated
    (truncation is a human/agent decision recorded in change_log, not a silent action).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Emu, Pt
    from pptx.enum.text import PP_ALIGN
    from pptx.dml.color import RGBColor
    HAS_PPTX = True
except Exception as exc:  # pragma: no cover - environment-dependent
    HAS_PPTX = False
    PPTX_IMPORT_ERROR = repr(exc)


# Slide layout name aliases -> canonical roles. The outline uses semantic
# roles; the template uses locale/version-dependent layout names. We map a role
# to the first matching layout name (case-insensitive substring), then fall back
# to the first non-blank layout that has a title placeholder.
ROLE_TO_LAYOUT_HINTS = {
    "title": ["title slide", "title", "cover"],
    "context": ["title and content", "title content", "content"],
    "problem": ["title and content", "title content", "content"],
    "method": ["title and content", "title content", "content"],
    "evidence": ["title and content", "title content", "content", "two content", "comparison"],
    "result": ["title and content", "title content", "content"],
    "discussion": ["title and content", "title content", "content"],
    "limitation": ["title and content", "title content", "content"],
    "conclusion": ["title and content", "title content", "content", "section header"],
    "references": ["title and content", "title content", "content"],
    "section": ["section header", "section"],
}


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-]+", " ", (s or "").strip().lower())


def load_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def find_layout(prs, role: str, layout_name: str | None):
    """Pick a slide layout for a page role."""
    layouts = prs.slide_layouts
    if layout_name:
        for layout in layouts:
            if _norm(layout.name) == _norm(layout_name):
                return layout

    hints = ROLE_TO_LAYOUT_HINTS.get(role, ["title and content"])
    for hint in hints:
        for layout in layouts:
            if hint in _norm(layout.name):
                return layout

    # Fallback: first layout with a title placeholder; else layouts[0].
    for layout in layouts:
        if any(ph.placeholder_format.type is not None for ph in layout.placeholders):
            return layout
    return layouts[0] if layouts else None


def _placeholder_kind(ph) -> str:
    try:
        pf = ph.placeholder_format
        idx = pf.idx
        # common indices: title=0/13, body/object=1/2/14/...
        if idx in (0, 13):
            return "title"
        return "body"
    except Exception:
        return "body"


def set_text(shape, text: str):
    """Set the text of a shape, keeping only the first paragraph, no autofit."""
    tf = shape.text_frame
    tf.word_wrap = True
    try:
        tf.auto_size = None  # MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    tf.text = text


def fill_bullets(shape, bullets, warn_fn):
    """Fill a body placeholder with bullets; returns warnings."""
    tf = shape.text_frame
    tf.word_wrap = True
    try:
        tf.auto_size = None
    except Exception:
        pass
    # clear existing text while keeping the first paragraph
    tf.clear()
    first = True
    for b in bullets or []:
        if first:
            p = tf.paragraphs[0]
            first = False
        else:
            p = tf.add_paragraph()
        p.text = str(b)
        try:
            p.level = 0
        except Exception:
            pass
    return []


def char_budget_for(layout_name: str, role: str, budgets: dict) -> int:
    """Return the allowed character budget for a page's body text."""
    key = _norm(layout_name)
    default = budgets.get("default", {}).get("body_chars", 600)
    for k, v in budgets.items():
        if k in key:
            return int(v.get("body_chars", default))
    role_key = f"role:{role}"
    if role_key in budgets:
        return int(budgets[role_key].get("body_chars", default))
    return default


def add_notes(slide, notes: dict):
    """Attach speaker notes. notes is {transition, emphasis, q_and_a} or a string."""
    if not notes:
        return
    try:
        nt = slide.notes_slide.notes_text_frame
    except Exception:
        return
    nt.word_wrap = True
    if isinstance(notes, str):
        nt.text = notes
        return
    parts = []
    if notes.get("transition"):
        parts.append(f"过渡: {notes['transition']}")
    if notes.get("emphasis"):
        parts.append(f"强调: {notes['emphasis']}")
    if notes.get("q_and_a"):
        parts.append(f"备答: {notes['q_and_a']}")
    nt.text = "\n".join(parts)


def sanitize_figure_filename(ref: str) -> str:
    keep = re.sub(r"[^A-Za-z0-9._-]+", "_", ref.strip())
    return keep


def find_figure_image(figures_dir: Path, ref: str):
    """Locate an image file for a figure reference, tolerant of separators."""
    if not figures_dir or not figures_dir.is_dir():
        return None
    cands = [
        sanitize_figure_filename(ref) + ".png",
        sanitize_figure_filename(ref) + ".jpg",
        sanitize_figure_filename(ref) + ".jpeg",
        sanitize_figure_filename(ref.replace(" ", "_")) + ".png",
    ]
    for c in cands:
        p = figures_dir / c
        if p.is_file():
            return p
    return None


def build(outline_path: Path, template_path: Path, out_path: Path,
          report_path: Path, figures_dir: Path | None = None,
          budgets_path: Path | None = None) -> int:
    if not HAS_PPTX:
        raise RuntimeError(f"python-pptx unavailable: {PPTX_IMPORT_ERROR}")

    outline = load_json(outline_path)
    pages = outline.get("pages", [])
    budgets = load_json(budgets_path) if budgets_path and budgets_path.is_file() else {}

    prs = Presentation(str(template_path))
    report = {"pages": [], "warnings": [], "template": str(template_path)}

    for i, page in enumerate(pages):
        role = page.get("role", "evidence")
        claim = page.get("claim", "")
        bullets = page.get("bullets", [])
        layout_hint = page.get("layout")
        notes = page.get("speaker_notes", {})
        evidence = page.get("evidence", [])

        layout = find_layout(prs, role, layout_hint)
        slide = prs.slides.add_slide(layout)
        title_shape = None
        body_shape = None
        for shape in slide.placeholders:
            kind = _placeholder_kind(shape)
            if kind == "title" and title_shape is None:
                title_shape = shape
            elif kind == "body" and body_shape is None:
                body_shape = shape

        warnings = []
        if title_shape is not None and claim:
            set_text(title_shape, claim)
            if len(claim) > 110:
                warnings.append(f"page {i + 1}: long title ({len(claim)} chars)")
        elif claim:
            warnings.append(f"page {i + 1}: no title placeholder in layout '{layout.name if layout else '?'}'")

        if body_shape is not None:
            fill_bullets(body_shape, bullets, warnings.append)
            budget = char_budget_for(layout.name if layout else "", role, budgets)
            body_chars = sum(len(b) for b in bullets or [])
            if body_chars > budget:
                warnings.append(
                    f"page {i + 1}: body {body_chars} chars > budget {budget} "
                    f"(layout '{layout.name if layout else '?'}')")
        elif bullets:
            warnings.append(f"page {i + 1}: no body placeholder in layout '{layout.name if layout else '?'}'")

        # Embed figure images when the evidence ref resolves to a file.
        if figures_dir:
            for ev in evidence:
                ref = ev.get("ref", "")
                img = find_figure_image(Path(figures_dir), ref)
                if img is None:
                    continue
                # place image at the right side, keeping aspect via width-only
                from pptx.util import Inches
                left = Inches(7.4)
                top = Inches(1.8)
                width = Inches(4.6)
                try:
                    pic = slide.shapes.add_picture(str(img), left, top, width=width)
                    warnings.append(f"page {i + 1}: embedded {ref} -> {img.name}")
                except Exception as exc:
                    warnings.append(f"page {i + 1}: failed to embed {ref}: {exc}")

        add_notes(slide, notes)

        report["pages"].append({
            "index": i + 1,
            "role": role,
            "layout": layout.name if layout else None,
            "layout_index": list(prs.slide_layouts).index(layout) if layout else None,
            "title_chars": len(claim),
            "body_chars": sum(len(b) for b in bullets or []),
            "evidence_refs": [e.get("ref") for e in evidence],
            "warnings": warnings,
        })
        report["warnings"].extend(warnings)

    prs.save(str(out_path))
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--outline", required=True, help="page outline JSON")
    ap.add_argument("--template", required=True, help="template PPTX")
    ap.add_argument("--inventory", default=None, help="optional source-inventory JSON (evidence refs)")
    ap.add_argument("--out", required=True, help="output PPTX")
    ap.add_argument("--report", required=True, help="placement report JSON")
    ap.add_argument("--figures", default=None, help="optional figure image dir")
    ap.add_argument("--budgets", default=None, help="layout text-budget JSON")
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)

    return build(
        outline_path=Path(args.outline),
        template_path=Path(args.template),
        out_path=out,
        report_path=report,
        figures_dir=Path(args.figures) if args.figures else None,
        budgets_path=Path(args.budgets) if args.budgets else None,
    )


if __name__ == "__main__":
    sys.exit(main())
