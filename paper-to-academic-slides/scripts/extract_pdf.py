#!/usr/bin/env python3
"""Deterministic source-inventory seed from a paper PDF.

Reads a paper PDF and produces:
  work/paper.txt               -- pdftotext -layout text (form-feed page separators)
  work/pages/page-01.png ...   -- pdftoppm page renders
  work/source-inventory-seed.json -- auto-detected figure/table/equation refs

The seed is a starting point for the agent's source inventory; it never
fabricates numbers. Each detected reference carries the verbatim surrounding
text (context) and its page number, but `verbatim_anchor`, `is_data`, and
`confidence` still need the agent's judgement (the seed marks confidence=unknown,
is_data=null).

Tool locations: read env vars PDF_TEXT_TOOL / PDF_RENDER_TOOL / OCR_TOOL first,
then fall back to pdftotext / pdftoppm / tesseract. If a tool is missing the
step is skipped and recorded honestly in the seed's `warnings`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

FIG_RE = re.compile(r"\b(Fig(?:ure)?|Figure)\s*\.?\s*(\d{1,3}[a-zA-Z]?)", re.IGNORECASE)
TBL_RE = re.compile(r"\b(Table)\s*\.?\s*(\d{1,3}[a-zA-Z]?)", re.IGNORECASE)
EQ_RE = re.compile(r"\b(Eq(?:uation)?|Equation)\s*\.?\s*\(?(\d{1,3}[a-zA-Z]?)\)?", re.IGNORECASE)


def find_tool(*names, env_var=None):
    if env_var and os.environ.get(env_var):
        p = os.environ[env_var]
        if Path(p).exists() or shutil.which(p):
            return p
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def run(cmd, timeout=300):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def extract_text(pdf: Path, out_txt: Path, pdftotext: str | None) -> str | None:
    if not pdftotext:
        return "pdftotext not found"
    code, _, err = run([pdftotext, "-layout", str(pdf), str(out_txt)])
    if code != 0 or not out_txt.is_file():
        return f"pdftotext failed (exit {code}): {err[:300]}"
    return None


def render_pages(pdf: Path, out_dir: Path, pdftoppm: str | None, dpi: int = 150) -> str | None:
    if not pdftoppm:
        return "pdftoppm not found"
    out_dir.mkdir(parents=True, exist_ok=True)
    code, _, err = run([pdftoppm, "-png", "-r", str(dpi), str(pdf), str(out_dir / "page")])
    if code != 0:
        return f"pdftoppm failed (exit {code}): {err[:300]}"
    return None


def split_pages(text: str):
    return text.split("\f")


def detect_refs(pages):
    items = []
    for page_no, page_text in enumerate(pages, 1):
        for kind, regex in (("figure", FIG_RE), ("table", TBL_RE), ("equation", EQ_RE)):
            for m in regex.finditer(page_text):
                label = m.group(1)
                num = m.group(2)
                prefix = "Fig." if kind == "figure" else ("Table" if kind == "table" else "Eq.")
                ref = f"{prefix} {num}" if kind != "equation" else f"Eq. ({num})"
                start = max(0, m.start() - 160)
                end = min(len(page_text), m.end() + 200)
                context = " ".join(page_text[start:end].split())
                items.append({
                    "kind": kind,
                    "ref": ref,
                    "page": page_no,
                    "context": context[:600],
                    "confidence": "unknown",
                    "is_data": None,
                    "verbatim_anchor": "",
                    "location": f"p.{page_no}",
                })
    return items


def extract_figure_bboxes(pdf: Path):
    """Optional per-page image/figure bounding boxes via pdfplumber or PyMuPDF.

    Returns (bboxes, engine). If neither library is importable, returns (None, None).
    Bboxes are normalized floats: [x0, top, x1, bottom] with top=0 at page top.
    """
    try:
        import pdfplumber  # type: ignore
        bboxes = []
        with pdfplumber.open(pdf) as pdfobj:
            for pno, page in enumerate(pdfobj.pages, 1):
                for img in getattr(page, "images", []):
                    bb = img.get("bbox")
                    if bb:
                        bboxes.append({"page": pno, "bbox": [round(float(x), 1) for x in bb], "kind": "image"})
        return bboxes, "pdfplumber"
    except Exception:
        pass
    try:
        import fitz  # PyMuPDF  # type: ignore
        bboxes = []
        doc = fitz.open(pdf)
        for pno in range(len(doc)):
            page = doc[pno]
            for img in page.get_images(full=True):
                for rect in page.get_image_rects(img[0]):
                    bb = [rect.x0, rect.y0, rect.x1, rect.y1]
                    bboxes.append({"page": pno + 1, "bbox": [round(float(x), 1) for x in bb], "kind": "image"})
        doc.close()
        return bboxes, "pymupdf"
    except Exception:
        return None, None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True, help="paper PDF")
    ap.add_argument("--work", required=True, help="work directory")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--out", required=True, help="source-inventory seed JSON path")
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    pdftotext = find_tool("pdftotext", env_var="PDF_TEXT_TOOL")
    pdftoppm = find_tool("pdftoppm", env_var="PDF_RENDER_TOOL")

    warnings = []
    paper_txt = work / "paper.txt"
    err = extract_text(pdf, paper_txt, pdftotext)
    if err:
        warnings.append(err)

    pages_dir = work / "pages"
    err = render_pages(pdf, pages_dir, pdftoppm, args.dpi)
    if err:
        warnings.append(err)

    text = paper_txt.read_text(encoding="utf-8", errors="replace") if paper_txt.is_file() else ""
    pages = split_pages(text) if text else []
    items = detect_refs(pages)

    bboxes, bbox_engine = extract_figure_bboxes(pdf)
    if bbox_engine is None:
        warnings.append("no bbox engine (pdfplumber/PyMuPDF unavailable); figure bboxes skipped")

    # title heuristic: first non-empty, non-numeric, reasonably short line of page 1
    title = ""
    for line in (pages[0] if pages else "").splitlines():
        line = line.strip()
        if 4 < len(line) < 220 and not line.isdigit() and not line.lower().startswith(("abstract", "arxiv", "doi", "http")):
            title = line
            break
    if not title:
        warnings.append("could not detect paper title from page 1")

    seed = {
        "case_id": "",
        "paper_source": {
            "path": str(pdf),
            "title": title,
            "num_pages": len(pages),
            "hash": "",
        },
        "items": items,
        "figure_bboxes": bboxes,
        "bbox_engine": bbox_engine,
        "warnings": warnings,
        "note": "Auto-detected seed only. Fill verbatim_anchor/is_data/confidence and add any missing items by hand.",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(seed, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"pages": len(pages), "detected_refs": len(items), "warnings": warnings}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
