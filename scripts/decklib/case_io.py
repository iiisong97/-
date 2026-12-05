"""Normalize an unknown /input/case.json into a stable case profile.

The organizers' cases are hidden; their schema is not published. This module
therefore never assumes key names. It walks the JSON tree, scores every string
that points at an existing file by extension and by the key path that led to
it, and keeps the raw document so that contract fields survive into result.json.
"""
from __future__ import annotations

import os
from pathlib import Path

from .util import read_json, write_json, norm_ws

DECK_EXT = {".pptx", ".potx", ".ppt"}
PAPER_EXT = {".pdf"}
DOC_EXT = {".docx", ".md", ".txt", ".tex"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".svg", ".emf", ".wmf"}
TAB_EXT = {".csv", ".tsv", ".xlsx"}

TEMPLATE_HINTS = ("template", "master", "layout", "模板", "母版", "版式", "theme", "主题")
DECK_HINTS = ("deck", "slide", "starting", "source_deck", "ppt", "演示", "汇报", "幻灯片")
PAPER_HINTS = ("paper", "article", "manuscript", "pdf", "论文", "原文", "文献")
FIGURE_HINTS = ("figure", "fig", "image", "plot", "图", "chart")


def _walk(node, path=""):
    """Yield (key_path, value) for every leaf, depth first."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, node


def _hits(haystack: str, needles) -> int:
    h = haystack.lower()
    return sum(1 for n in needles if n.lower() in h)


def _resolve(raw: str, anchors):
    p = Path(os.path.expanduser(str(raw)))
    if p.is_absolute() and p.exists():
        return p
    for a in anchors:
        cand = Path(a) / raw
        if cand.exists():
            return cand
    return None


def _score_deck(path: Path, key_path: str, info: dict) -> tuple:
    name = path.name.lower()
    key = key_path.lower()
    n_slides = info.get("slide_count", 0)
    n_layouts = info.get("layout_count", 0)
    text_chars = info.get("text_chars", 0)
    score = 0
    score += 3 * _hits(key, TEMPLATE_HINTS)
    score += 2 * _hits(name, TEMPLATE_HINTS)
    score += min(n_layouts, 12) * 0.2
    # A template is mostly empty: placeholder prompts are short.
    if n_slides <= 2:
        score += 2
    if text_chars < 400:
        score += 1.5
    score -= min(text_chars / 800.0, 4)
    return (score, n_layouts, -n_slides)


def deck_info(path: Path) -> dict:
    """Cheap structural facts about a pptx, without importing python-pptx."""
    import zipfile
    import re

    info = {"slide_count": 0, "layout_count": 0, "text_chars": 0, "error": None}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            info["slide_count"] = len([n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)])
            info["layout_count"] = len([n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)])
            chars = 0
            for n in names:
                if n.startswith("ppt/slides/slide") and n.endswith(".xml"):
                    xml = z.read(n).decode("utf-8", "ignore")
                    chars += sum(len(t) for t in re.findall(r"<a:t>(.*?)</a:t>", xml))
            info["text_chars"] = chars
    except Exception as exc:  # corrupt or not a zip
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def parse_task_md(paths):
    """Mine audience/duration/slide-count/language from the task statement.

    Only explicit numeric statements are used; nothing is inferred from file
    names or topic labels.
    """
    import re

    text = ""
    for p in paths:
        p = Path(p)
        if p.exists() and p.is_file():
            text += "\n" + p.read_text(encoding="utf-8", errors="replace")
    out = {}
    if not text:
        return out
    m = re.search(r"(\d{1,3})\s*(?:分钟|minutes?|min\b)", text, re.I)
    if m and 1 <= int(m.group(1)) <= 180:
        out["duration_min"] = float(m.group(1))
    m = re.search(r"(\d{1,2})\s*(?:页|张)\s*(?:幻灯片|PPT|slide)?", text)
    if not m:
        m = re.search(r"(\d{1,2})\s*(?:slides?|pages?)\b", text, re.I)
    if m and 3 <= int(m.group(1)) <= 40:
        out["target_slides"] = int(m.group(1))
    return out


def discover(case_json: Path, input_dirs):
    case_json = Path(case_json)
    data = read_json(case_json, default={}) or {}
    anchors = [case_json.parent] + [Path(d) for d in input_dirs]
    anchors = [a for a in anchors if a.exists()]

    files = {"deck": [], "paper": [], "image": [], "table": [], "other": []}
    seen = set()

    for key_path, value in _walk(data):
        if not isinstance(value, str) or len(value) > 500:
            continue
        low = value.lower()
        ext = Path(low).suffix
        if ext not in DECK_EXT | PAPER_EXT | DOC_EXT | IMG_EXT | TAB_EXT:
            # bare filename without extension is not trusted
            continue
        resolved = _resolve(value, anchors)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        rel_key = key_path.lower()
        if ext in DECK_EXT:
            files["deck"].append({"path": resolved, "key": key_path})
        elif ext in PAPER_EXT or (ext in DOC_EXT and _hits(rel_key, PAPER_HINTS)):
            files["paper"].append({"path": resolved, "key": key_path})
        elif ext in IMG_EXT:
            files["image"].append({"path": resolved, "key": key_path})
        elif ext in TAB_EXT:
            files["table"].append({"path": resolved, "key": key_path})
        else:
            files["other"].append({"path": resolved, "key": key_path})

    # Fallback: scan the input tree itself when case.json carries no usable paths.
    for root in anchors[1:]:
        for p in sorted(Path(root).rglob("*")):
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp in seen:
                continue
            ext = p.suffix.lower()
            if ext in DECK_EXT:
                seen.add(rp)
                files["deck"].append({"path": rp, "key": "scan"})
            elif ext == ".pdf":
                seen.add(rp)
                files["paper"].append({"path": rp, "key": "scan"})
            elif ext in IMG_EXT:
                seen.add(rp)
                files["image"].append({"path": rp, "key": "scan"})
            elif ext in TAB_EXT:
                seen.add(rp)
                files["table"].append({"path": rp, "key": "scan"})

    for item in files["deck"]:
        item["info"] = deck_info(item["path"])

    decks = sorted(
        files["deck"],
        key=lambda it: _score_deck(it["path"], it["key"], it["info"]),
        reverse=True,
    )

    template = decks[0] if decks else None
    starting = None
    for item in decks[1:]:
        if item["info"]["slide_count"] >= 3 and item["info"]["text_chars"] > 300:
            starting = item
            break

    # If a deck is explicitly labelled as a starting deck and another as template, honour it.
    for item in decks:
        key = (item["key"] + " " + item["path"].name).lower()
        if any(h in key for h in ("starting", "source_deck", "起始", "待改")):
            starting = item
            break

    papers = sorted(
        files["paper"],
        key=lambda it: (
            _hits(it["key"] + " " + it["path"].name, PAPER_HINTS),
            it["path"].stat().st_size if it["path"].exists() else 0,
        ),
        reverse=True,
    )

    figures = [it["path"] for it in files["image"] if _hits(it["key"] + " " + it["path"].name, FIGURE_HINTS)]
    figures += [it["path"] for it in files["image"] if it["path"] not in figures]
    tables = [it["path"] for it in files["table"]]

    constraints = extract_constraints(data)
    task_paths = [case_json.parent / "task.md"] + [Path(d) / "task.md" for d in input_dirs]
    for k, v in parse_task_md(task_paths).items():
        constraints.setdefault(k, v)
    contract = find_contract(data)

    profile = {
        "case_id": str(find_value(data, ("case_id", "caseId", "id")) or case_json.stem),
        "case_json": str(case_json),
        "raw_case": data,
        "template": None if not template else {
            "path": str(template["path"]),
            "key": template["key"],
            **template["info"],
        },
        "starting_deck": None if not starting else {
            "path": str(starting["path"]),
            "key": starting["key"],
            **starting["info"],
        },
        "papers": [{"path": str(p["path"]), "key": p["key"], "bytes": p["path"].stat().st_size} for p in papers],
        "figures": [str(p) for p in figures],
        "tables": [str(p) for p in tables],
        "other_files": [str(it["path"]) for it in files["other"]],
        "constraints": constraints,
        "output_contract": contract,
        "input_dirs": [str(a) for a in anchors],
        "warnings": [],
    }
    if not profile["template"]:
        profile["warnings"].append("no .pptx template found; a default 16:9 deck will be created")
    if not profile["papers"]:
        profile["warnings"].append("no paper document found; slide content must come from other inputs")
    return profile


CONSTRAINT_KEYS = {
    "audience": ("audience", "听众", "受众", "对象"),
    "duration_min": ("duration", "duration_min", "minutes", "时长", "分钟"),
    "target_slides": ("slide_count", "slides", "num_slides", "页数", "张数", "target_slides"),
    "language": ("language", "lang", "语言"),
    "occasion": ("occasion", "场合", "场景", "venue"),
    "title": ("title", "标题"),
    "must_include": ("must_include", "required", "必须包含", "必含"),
    "must_avoid": ("must_avoid", "avoid", "禁止", "不得"),
    "mode": ("mode", "task_type", "deck_mode", "模式", "任务类型"),
}


def find_value(data, names):
    for key_path, value in _walk(data):
        leaf = key_path.split(".")[-1].split("[")[0].lower()
        if leaf in names and isinstance(value, (str, int, float)):
            return value
    return None


def extract_constraints(data) -> dict:
    out = {}
    for field, aliases in CONSTRAINT_KEYS.items():
        val = find_value(data, aliases)
        if val is not None:
            out[field] = val
    if "target_slides" in out:
        try:
            out["target_slides"] = int(out["target_slides"])
        except Exception:
            out.pop("target_slides")
    if "duration_min" in out:
        try:
            out["duration_min"] = float(out["duration_min"])
        except Exception:
            out.pop("duration_min")
    return out


def find_contract(data):
    """Locate the output contract, including as a dict value (which _walk skips)."""
    names = ("output_contract", "outputcontract", "output_spec", "deliverables_contract")

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in names:
                    return v if isinstance(v, dict) else {"raw": v}
                hit = walk(v)
                if hit is not None:
                    return hit
        elif isinstance(node, list):
            for v in node:
                hit = walk(v)
                if hit is not None:
                    return hit
        return None

    return walk(data) or {}


def prepare(case_json: Path, input_dirs, work_dir: Path) -> dict:
    profile = discover(case_json, input_dirs)
    write_json(Path(work_dir) / "case_profile.json", profile)
    return profile
