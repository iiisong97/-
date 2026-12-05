"""Paper ingestion: page text, sections, captions, quantitative claims, digest.

Only poppler (`pdftotext`) is required. If it is missing, PyMuPDF is used when
importable, then a plain-text fallback. Every extracted item keeps its page
number so that a slide claim can be traced back to a locator.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import find_executable, norm_ws, read_json, run_cmd, split_sentences, truncate, write_json

HEADING_PATTERNS = [
    r"^(?:\d{1,2}(?:\.\d{1,2}){0,3})[\.\s、]\s*\S{2,60}$",
    r"^(?:abstract|摘要)$",
    r"^(?:introduction|引言|前言|背景)$",
    r"^(?:related work|background|相关工作|研究现状)$",
    r"^(?:methods?|methodology|materials and methods|方法|材料与方法|实验方法)$",
    r"^(?:results?|findings|结果|实验结果)$",
    r"^(?:discussion|讨论)$",
    r"^(?:conclusions?|concluding remarks|结论|总结)$",
    r"^(?:limitations?|局限|局限性)$",
    r"^(?:references|bibliography|参考文献)$",
    r"^(?:acknowledg\w*|致谢)$",
    r"^(?:supplementary|附录|补充材料)$",
]
HEADING_RE = [re.compile(p, re.I) for p in HEADING_PATTERNS]

CAPTION_RE = re.compile(
    r"^\s*(fig(?:ure)?\.?\s*[0-9]+[a-z]?|table\s*[0-9]+[a-z]?|图\s*[0-9]+|表\s*[0-9]+)\s*[:：\.]?\s*(.+)$",
    re.I,
)
NUMBER_RE = re.compile(
    r"(?<![\w.])("
    r"\d+(?:\.\d+)?\s?%"
    r"|\d+(?:\.\d+)?\s?(?:‰|mg|g|kg|µg|μg|mL|ml|L|µM|μM|mM|nM|nm|µm|μm|mm|cm|km|m|ms|min|h|s|"
    r"°C|K|Pa|kPa|MPa|GPa|eV|keV|MeV|Hz|kHz|MHz|GHz|bp|kb|Da|kDa|rpm|r\.p\.m\.)"
    r"|n\s*=\s*\d+"
    r"|p\s*[<>=]\s*0?\.\d+"
    r"|R\s*2\s*=\s*0?\.\d+"
    r")"
)
STOP_SECTIONS = {"references", "bibliography", "参考文献", "acknowledgments", "acknowledgements", "致谢", "supplementary", "附录"}

LIMIT_WORDS = ("limitation", "limited", "caveat", "future work", "further work", "remains unclear",
               "局限", "不足", "尚需", "有待", "未来工作", "未能", "不确定性")


def _pdftotext():
    return find_executable(["pdftotext", "pdftotext.exe"])


def _docx_text_stdlib(path: Path):
    """Read word/document.xml without python-docx (no extra dependency)."""
    import html
    import zipfile

    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception:
        return ""
    xml = xml.replace("</w:p>", "\n").replace("<w:br/>", "\n").replace("<w:tab/>", " ")
    xml = re.sub(r"<w:tab/>", " ", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(text)


def extract_pages(path: Path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        exe = _pdftotext()
        if exe:
            res = run_cmd([exe, "-layout", "-enc", "UTF-8", str(path), "-"], timeout=180)
            if res["ok"] is not False and res["stdout"].strip():
                pages = [p for p in res["stdout"].split("\f")]
                if pages and not pages[-1].strip():
                    pages.pop()
                return {"kind": "pdf", "method": "pdftotext -layout", "pages": pages}
            last = res.get("stderr", "")
        else:
            last = "pdftotext not found"
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(path))
            pages = [page.get_text("text") for page in doc]
            return {"kind": "pdf", "method": "pymupdf", "pages": pages}
        except Exception:
            pass
        return {"kind": "pdf", "method": "unavailable", "pages": [], "error": last}
    if ext == ".docx":
        try:
            import docx  # type: ignore

            d = docx.Document(str(path))
            text = "\n".join(p.text for p in d.paragraphs)
            return {"kind": "docx", "method": "python-docx", "pages": [text]}
        except Exception as exc:
            fallback = _docx_text_stdlib(path)
            if fallback.strip():
                return {"kind": "docx", "method": "zipfile+xml", "pages": [fallback]}
            return {"kind": "docx", "method": "unavailable", "pages": [], "error": str(exc)}
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"kind": ext.lstrip(".") or "text", "method": "plain read", "pages": [text]}


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def guess_title(pages):
    if not pages:
        return ""
    lines = [_clean_line(l) for l in pages[0].splitlines()]
    lines = [l for l in lines if l]
    for line in lines[:12]:
        low = line.lower()
        if 8 <= len(line) <= 180 and not low.startswith(("http", "doi", "www")) and not re.fullmatch(r"[\d\W]+", line):
            if sum(ch.isalpha() for ch in line) >= 6 or any("\u4e00" <= ch <= "\u9fff" for ch in line):
                return line
    return lines[0] if lines else ""


def find_sections(pages):
    sections = []
    current = {"heading": "Front matter", "page": 1, "lines": []}
    for pno, page in enumerate(pages, start=1):
        skip_caption_cont = False
        for raw in page.splitlines():
            line = _clean_line(raw)
            if not line:
                continue
            if skip_caption_cont:
                skip_caption_cont = not line.endswith((".", "。", "!", "?", "！", "？"))
                continue
            if len(line) <= 90 and any(rx.match(line) for rx in HEADING_RE):
                if current["lines"] or current["heading"] != "Front matter":
                    sections.append(current)
                current = {"heading": line, "page": pno, "lines": []}
                if line.lower().strip(" .:0123456789") in STOP_SECTIONS:
                    sections.append(current)
                    return sections
            elif CAPTION_RE.match(line):
                # captions are evidence anchors, not body sentences; skip their
                # continuation lines as well
                skip_caption_cont = not line.endswith((".", "。", "!", "?", "！", "？"))
                continue
            else:
                current["lines"].append(line)
    if current["lines"]:
        sections.append(current)
    for s in sections:
        s["text"] = norm_ws(" ".join(s.pop("lines")))
    return sections


def find_captions(pages):
    caps = []
    for pno, page in enumerate(pages, start=1):
        lines = [_clean_line(l) for l in page.splitlines() if _clean_line(l)]
        for i, line in enumerate(lines):
            m = CAPTION_RE.match(line)
            if not m:
                continue
            label = _clean_line(m.group(1))
            body = m.group(2).strip()
            # A caption that does not end a sentence continues on the next line(s);
            # join them so the evidence text is not silently cut in half.
            joins = 0
            while (joins < 2 and i + 1 + joins < len(lines)
                   and not CAPTION_RE.match(lines[i + 1 + joins])
                   and not body.rstrip().endswith((".", "。", "!", "?", "！", "？"))):
                body = f"{body} {lines[i + 1 + joins]}".strip()
                joins += 1
            caps.append({"label": label, "text": truncate(body, 320), "page": pno})
    return caps


def find_numbers(pages, limit=60):
    out, seen = [], set()
    for pno, page in enumerate(pages, start=1):
        for sent in split_sentences(page):
            for m in NUMBER_RE.finditer(sent):
                value = norm_ws(m.group(1))
                key = (value, pno)
                if key in seen or len(value) > 24:
                    continue
                seen.add(key)
                out.append({"value": value, "page": pno, "context": truncate(sent, 220)})
                if len(out) >= limit:
                    return out
    return out


def find_limitations(sections):
    out = []
    # A dedicated limitations section is authoritative: keep its sentences verbatim.
    for s in sections:
        if re.search(r"limitation|局限|不足|caveat", s["heading"], re.I):
            for sent in split_sentences(s["text"]):
                if len(sent) > 12:
                    out.append({"text": truncate(sent, 260), "page": s["page"], "section": s["heading"]})
    for s in sections:
        for sent in split_sentences(s["text"]):
            low = sent.lower()
            if any(w in low for w in LIMIT_WORDS):
                out.append({"text": truncate(sent, 260), "page": s["page"], "section": s["heading"]})
    # de-duplicate
    uniq, seen = [], set()
    for item in out:
        k = item["text"][:80]
        if k not in seen:
            seen.add(k)
            uniq.append(item)
    return uniq[:8]


def digest(paper_path: Path) -> dict:
    paper_path = Path(paper_path)
    ext = extract_pages(paper_path)
    pages = ext["pages"]
    sections = find_sections(pages)
    captions = find_captions(pages)
    numbers = find_numbers(pages)
    limitations = find_limitations(sections)
    title = guess_title(pages)
    abstract = ""
    for s in sections:
        if s["heading"].lower().strip(" .:0123456789") in ("abstract", "摘要", "summary"):
            abstract = truncate(s["text"], 1400)
            break
    if not abstract and sections:
        abstract = truncate(sections[min(1, len(sections) - 1)]["text"], 900)
    return {
        "source": str(paper_path),
        "kind": ext["kind"],
        "method": ext["method"],
        "error": ext.get("error"),
        "page_count": len(pages),
        "title": title,
        "abstract": abstract,
        "sections": [
            {
                "heading": s["heading"],
                "page": s["page"],
                "chars": len(s["text"]),
                "sentences": [truncate(x, 300) for x in split_sentences(s["text"])[:14]],
            }
            for s in sections if s["text"]
        ],
        "captions": captions,
        "numbers": numbers,
        "limitations": limitations,
    }


def digest_markdown(d: dict, limit_chars=7000) -> str:
    lines = [f"# Paper digest — {Path(d['source']).name}", ""]
    lines.append(f"- pages: {d['page_count']}  |  extraction: {d['method']}  |  title guess: {d['title']}")
    if d.get("error"):
        lines.append(f"- WARNING: {d['error']}")
    lines.append("")
    if d["abstract"]:
        lines += ["## Abstract (verbatim extract)", d["abstract"], ""]
    lines += ["## Sections (heading | page | first sentences)"]
    for s in d["sections"]:
        if s["heading"].lower().strip(" .:0123456789") in STOP_SECTIONS:
            continue
        lines.append(f"### {s['heading']} — p.{s['page']}")
        for sent in s["sentences"][:8]:
            lines.append(f"- {sent}")
        lines.append("")
    if d["captions"]:
        lines += ["## Figure / table captions (verbatim)"]
        for c in d["captions"]:
            lines.append(f"- p.{c['page']} {c['label']}: {c['text']}")
        lines.append("")
    if d["numbers"]:
        lines += ["## Quantitative claims (verify before use)"]
        for n in d["numbers"][:30]:
            lines.append(f"- p.{n['page']} `{n['value']}` — {n['context']}")
        lines.append("")
    if d["limitations"]:
        lines += ["## Stated limitations / uncertainty"]
        for l in d["limitations"]:
            lines.append(f"- p.{l['page']} ({l['section']}) {l['text']}")
        lines.append("")
    text = "\n".join(lines)
    if len(text) > limit_chars:
        text = text[:limit_chars].rsplit("\n", 1)[0] + "\n\n[digest truncated; read paper_digest.json for the rest]\n"
    return text


def build(paper_path: Path, work_dir: Path) -> dict:
    d = digest(paper_path)
    write_json(Path(work_dir) / "paper_digest.json", d)
    (Path(work_dir) / "paper_digest.md").write_text(digest_markdown(d), encoding="utf-8")
    return d
