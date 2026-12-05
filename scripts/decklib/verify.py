"""Post-build and post-render verification.

Every check returns a machine-readable status so that result.json can state
honestly what passed, what is a warning, and what failed. Nothing here is a
proxy for scientific correctness; it checks file integrity, inheritance,
layout fit, evidence coverage and render agreement.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import find_executable, norm_ws, now_iso, read_json, run_cmd


def _norm(s):
    return re.sub(r"[\s\W_]+", "", (s or "").lower())


def pptx_facts(pptx: Path):
    from pptx import Presentation
    prs = Presentation(str(pptx))
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        notes = ""
        try:
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            notes = ""
        texts, pics, alts = [], 0, 0
        for sh in slide.shapes:
            if getattr(sh, "has_text_frame", False):
                t = sh.text_frame.text.strip()
                if t:
                    texts.append(t)
            if sh.shape_type is not None and "PICTURE" in str(sh.shape_type):
                pics += 1
            try:
                c = sh._element.xpath(".//p:cNvPr")
                if c and c[0].get("descr"):
                    alts += 1
            except Exception:
                pass
        slides.append({
            "index": i,
            "layout": slide.slide_layout.name,
            "layout_index": list(prs.slide_layouts).index(slide.slide_layout) if slide.slide_layout in list(prs.slide_layouts) else None,
            "shapes": len(slide.shapes),
            "pictures": pics,
            "alt_texts": alts,
            "notes_chars": len(notes),
            "text_chars": sum(len(t) for t in texts),
            "first_text": texts[0][:80] if texts else "",
        })
    return {
        "slide_count": len(prs.slides),
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "slides": slides,
    }


def page_text(pdf: Path, page: int):
    exe = find_executable(["pdftotext", "pdftotext.exe"])
    if not exe:
        return ""
    res = run_cmd([exe, "-f", str(page), "-l", str(page), "-layout", "-enc", "UTF-8", str(pdf), "-"], timeout=60)
    return res["stdout"]


def ink_coverage(png: Path):
    try:
        from PIL import Image
        with Image.open(png) as im:
            im = im.convert("L")
            im.thumbnail((320, 320))
            px = list(im.getdata())
            if not px:
                return None
            dark = sum(1 for p in px if p < 245)
            return round(dark / len(px), 4)
    except Exception:
        return None


def verify(pptx: Path, pdf: Path | None, manifest: dict, evidence_map: list, plan: dict,
           previews=None, min_body_pt=12, source_text=""):
    checks = []
    facts = pptx_facts(Path(pptx))
    expected = int(manifest.get("slide_count") or len(plan.get("slides", [])))

    def add(cid, status, detail, weight="major"):
        checks.append({"id": cid, "status": status, "detail": detail, "weight": weight})

    add("pptx.opens", "pass", f"{facts['slide_count']} slides, {facts['slide_width']}x{facts['slide_height']} EMU")
    add("pptx.slide_count", "pass" if facts["slide_count"] == expected else "fail",
        f"expected {expected}, found {facts['slide_count']}")

    no_notes = [s["index"] for s in facts["slides"] if s["notes_chars"] < 20]
    add("notes.present", "pass" if not no_notes else "warn",
        "all slides have speaker notes" if not no_notes else f"short/missing notes on slides {no_notes}")

    layoutless = [s["index"] for s in facts["slides"] if s["layout_index"] is None]
    add("layout.inheritance", "pass" if not layoutless else "fail",
        "every slide resolves to a template layout" if not layoutless else f"unresolved layout on {layoutless}")

    over = [s["index"] for s in manifest.get("slides", []) if any(
        isinstance(v, dict) and v.get("overflow") for v in (s.get("fit") or {}).values())]
    add("text.no_overflow", "pass" if not over else "warn",
        "no estimated overflow" if not over else f"estimated overflow on slides {over}")

    dropped = [s["index"] for s in manifest.get("slides", []) if any(
        isinstance(v, dict) and v.get("dropped") for v in (s.get("fit") or {}).values())]
    add("text.no_silent_drop", "pass" if not dropped else "warn",
        "no bullet dropped" if not dropped else f"bullets dropped on slides {dropped} (logged)")

    sizes = []
    for s in manifest.get("slides", []):
        for k, v in (s.get("fit") or {}).items():
            if isinstance(v, dict) and k != "figure" and v.get("pt"):
                sizes.append(float(v["pt"]))
    add("text.readable_floor", "pass" if all(x >= min_body_pt for x in sizes) else "warn",
        f"minimum chosen size {min(sizes):.1f}pt" if sizes else "no text sizes recorded")

    unsupported = []
    total_claims = 0
    for s in evidence_map:
        for c in s.get("claims", []):
            total_claims += 1
            if (c.get("locator") or "unsupported") == "unsupported":
                unsupported.append(f"S{s['slide']}")
    coverage = 1.0 if total_claims == 0 else round(1 - len(unsupported) / total_claims, 3)
    add("evidence.coverage", "pass" if coverage >= 0.9 else ("warn" if coverage >= 0.6 else "fail"),
        f"{round(coverage*100)}% of {total_claims} claims carry a locator" + (f"; unsupported: {sorted(set(unsupported))}" if unsupported else ""))

    alt_missing = [s["index"] for s in facts["slides"] if s["text_chars"] > 0 and s["alt_texts"] == 0]
    add("evidence.embedded", "pass" if not alt_missing else "warn",
        "evidence locators embedded as alt text" if not alt_missing else f"no alt text on slides {alt_missing}")

    generic = re.compile(r"^(key result|result[s]?|introduction|methods?|discussion|conclusion|background|"
                         r"why this question matters|untitled|主要结果|研究背景|研究方法|结果|讨论|结论)[\s\d:：]*$", re.I)
    generic_hits = [s["index"] for s in facts["slides"] if generic.match(s["first_text"].strip())]
    add("title.claims", "pass" if not generic_hits else "warn",
        "titles read as claims, not as section labels" if not generic_hits
        else f"generic section labels on slides {generic_hits}; rewrite as claims")

    if source_text:
        src_nums = set(re.findall(r"\d+(?:[.,]\d+)?", source_text))
        bad_num = []
        for i, s in enumerate(plan.get("slides", []), start=1):
            page = " ".join([str(s.get("title", ""))] +
                            [str(b.get("text", "")) for b in s.get("bullets", []) or []])
            miss = [n for n in re.findall(r"\d+(?:[.,]\d+)?", page) if n not in src_nums]
            if miss:
                bad_num.append({"slide": i, "numbers": sorted(set(miss))[:5]})
        add("numbers.grounded", "pass" if not bad_num else "warn",
            "every number on a slide appears in the source" if not bad_num
            else f"numbers not found in source text: {bad_num}")

    if pdf and Path(pdf).exists():
        from . import render as render_mod
        pages = render_mod.pdf_pages(Path(pdf))
        add("pdf.page_count", "pass" if pages == facts["slide_count"] else "fail",
            f"PDF {pages} pages vs {facts['slide_count']} slides")
        # per-page text agreement on titles
        bad = []
        for s in facts["slides"]:
            txt = _norm(page_text(Path(pdf), s["index"]))
            key = _norm(s["first_text"])[:14]
            if key and key not in txt:
                bad.append(s["index"])
        add("pdf.text_agreement", "pass" if not bad else "warn",
            "slide titles found in matching PDF pages" if not bad else f"title not found on pages {bad}")
        fonts = render_mod.pdf_fonts(Path(pdf))
        add("pdf.fonts", "pass" if fonts.get("available") else "warn",
            f"{len(fonts.get('fonts', []))} fonts listed" if fonts.get("available") else "pdffonts unavailable")
    else:
        add("pdf.exists", "fail", "no PDF produced (renderer unavailable or export failed)")

    if previews:
        blank = []
        for p in previews:
            cov = ink_coverage(Path(p))
            if cov is not None and cov < 0.004:
                blank.append(Path(p).stem)
        add("preview.nonblank", "pass" if not blank else "warn",
            f"{len(previews)} previews checked" if not blank else f"near-blank pages: {blank}")
    else:
        add("preview.exists", "fail", "no PNG previews produced")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    return {
        "generated_at": now_iso(),
        "summary": {"pass": len(checks) - len(fails) - len(warns), "warn": len(warns), "fail": len(fails)},
        "checks": checks,
        "pptx_facts": facts,
        "status": "ok" if not fails else ("partial" if len(fails) < 3 else "failed"),
    }
