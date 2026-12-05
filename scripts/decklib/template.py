"""Template introspection and layout selection.

The deck is always built *from the supplied template* so that slides inherit its
master, theme fonts, theme colours and placeholders. Layouts are selected by
placeholder signature (not by index or by name alone), which keeps working when
the template is re-authored or localized.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .util import EMU_PER_INCH, write_json

ROLE_NEEDS = {
    "cover": [("TITLE", 3), ("CENTER_TITLE", 2), ("SUBTITLE", 4)],
    "section": [("TITLE", 3), ("CENTER_TITLE", 2)],
    "title_body": [("TITLE", 3), ("BODY", 4)],
    "two_col": [("TITLE", 3), ("BODY", 2), ("OBJECT", 1)],
    "image": [("TITLE", 3), ("PICTURE", 3), ("OBJECT", 1), ("BODY", 1)],
    "closing": [("TITLE", 3), ("CENTER_TITLE", 2)],
}
ROLE_NAME_HINTS = {
    "cover": ("title slide", "cover", "封面", "标题"),
    "section": ("section", "节", "过渡"),
    "title_body": ("content", "title and content", "内容", "正文", "bullet"),
    "two_col": ("two content", "comparison", "两栏", "双栏", "并列"),
    "image": ("picture", "image", "caption", "图片", "图表", "图文"),
    "closing": ("closing", "end", "thank", "结束", "致谢"),
}


def _ph_type_name(ph) -> str:
    try:
        return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0].upper()
    except Exception:
        return "UNKNOWN"


def _geom(shape):
    return {
        "left": int(shape.left or 0),
        "top": int(shape.top or 0),
        "width": int(shape.width or 0),
        "height": int(shape.height or 0),
    }


def _def_sizes(shape):
    """Read sz attributes from a placeholder's lstStyle, in points."""
    sizes = []
    try:
        xml = shape._element.xml
        for m in re.finditer(r'<a:defRPr[^>]*\bsz="(\d+)"', xml):
            sizes.append(round(int(m.group(1)) / 100.0, 1))
    except Exception:
        pass
    return sizes[:4]


def _theme(prs, path: Path):
    theme = {"major_latin": None, "major_ea": None, "minor_latin": None, "minor_ea": None, "accents": []}
    try:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)]
            if not names:
                return theme
            xml = z.read(sorted(names)[0]).decode("utf-8", "ignore")
            for tag, key in (("majorFont", "major"), ("minorFont", "minor")):
                block = re.search(rf"<a:{tag}>(.*?)</a:{tag}>", xml, re.S)
                if not block:
                    continue
                seg = block.group(1)
                latin = re.search(r'<a:latin typeface="([^"]*)"', seg)
                ea = re.search(r'<a:ea typeface="([^"]*)"', seg)
                theme[f"{key}_latin"] = latin.group(1) if latin else None
                theme[f"{key}_ea"] = ea.group(1) if ea else None
            theme["accents"] = re.findall(r'<a:accent\d>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"', xml)[:6]
    except Exception:
        pass
    return theme


def inspect(path: Path) -> dict:
    from pptx import Presentation  # local import: only this stage needs it

    path = Path(path)
    prs = Presentation(str(path))
    w, h = int(prs.slide_width), int(prs.slide_height)
    layouts = []
    masters = []
    for m_idx, master in enumerate(prs.slide_masters):
        m_name = master.name if hasattr(master, "name") else f"Master {m_idx + 1}"
        masters.append({"index": m_idx, "name": m_name, "layout_count": len(master.slide_layouts)})
        for layout in master.slide_layouts:
            phs = []
            for ph in layout.placeholders:
                item = {
                    "idx": int(ph.placeholder_format.idx),
                    "type": _ph_type_name(ph),
                    "name": ph.name,
                    **_geom(ph),
                    "sizes": _def_sizes(ph),
                }
                phs.append(item)
            layouts.append({
                "index": len(layouts),
                "name": layout.name,
                "master": m_name,
                "placeholders": phs,
                "types": sorted({p["type"] for p in phs}),
                "shape_count": len(layout.shapes),
            })
    fonts = set()
    for layout in prs.slide_layouts:
        for shape in layout.shapes:
            if getattr(shape, "has_text_frame", False):
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            fonts.add(r.font.name)
    return {
        "path": str(path),
        "slide_width": w,
        "slide_height": h,
        "aspect": round(w / h, 4) if h else None,
        "masters": masters,
        "layouts": layouts,
        "theme": _theme(prs, path),
        "existing_slides": len(prs.slides),
        "fonts_in_template": sorted(fonts),
        "has_notes_master": bool(getattr(prs, "notes_master", None)),
    }


AUX_TYPES = {"DATE", "FOOTER", "SLIDE_NUMBER", "HEADER"}


def score_layout(layout: dict, role: str) -> float:
    """Structural score: placeholder signature first, name hints only as a tie-break."""
    types = [t for t in layout["types"] if t not in AUX_TYPES]
    tset = set(types)
    has_title = bool(tset & {"TITLE", "CENTER_TITLE"})
    content = [t for t in types if t in ("BODY", "OBJECT", "PICTURE", "CHART", "TABLE")]
    n_content = len(content)
    name = layout["name"].lower()
    score = 0.0

    if not has_title:
        return -10.0
    score += 3.0

    if role == "cover":
        score += 4.0 if "SUBTITLE" in tset else 0.0
        score -= 3.0 * n_content
        score += 1.0 if n_content == 0 else 0.0
        score += 1.2 if any(h in name for h in ("title slide", "cover", "封面")) else 0.0
    elif role == "closing":
        score -= 3.0 * n_content
        score += 2.0 if "SUBTITLE" not in tset else -1.0
        score += 1.5 if any(h in name for h in ("closing", "end", "thank", "结束", "致谢", "title only")) else 0.0
    elif role == "section":
        score -= 2.0 * n_content
        score += 1.5 if any(h in name for h in ("section", "节", "过渡")) else 0.0
        score += 1.0 if "SUBTITLE" not in tset else 0.0
        score += 0.5 if n_content == 0 else 0.0
    elif role == "two_col":
        score += 4.0 if n_content == 2 else (-2.0 if n_content < 2 else 1.0)
        score += 1.2 if any(h in name for h in ("two content", "comparison", "两栏", "双栏", "并列")) else 0.0
    elif role == "image":
        score += 4.0 if "PICTURE" in tset else 0.0
        score += 1.0 if n_content <= 2 else 0.0
        score += 1.2 if any(h in name for h in ("picture", "image", "图片", "图表", "图文")) else 0.0
    else:  # title_body and content roles
        score += 4.0 if n_content == 1 else (-3.0 if n_content == 0 else -2.0 * (n_content - 1))
        score += 1.5 if any(h in name for h in ("title and content", "content", "内容", "正文", "bullet")) else 0.0
        score -= 2.0 if "PICTURE" in tset else 0.0

    if "vertical" in name or "竖排" in name:
        score -= 8.0
    if "blank" in name or "空白" in name:
        score -= 6.0
    if any(h in name for h in ("section header", "节标题")) and role not in ("section",):
        score -= 2.5
    if not layout["placeholders"]:
        score -= 3.0
    return score


def choose_layouts(template: dict):
    """Return best layout index per role plus the ranked alternatives."""
    roles = {}
    for role in ROLE_NEEDS:
        ranked = sorted(
            ((score_layout(l, role), l["index"], l) for l in template["layouts"]),
            key=lambda x: (x[0], -x[1]),
            reverse=True,
        )
        best = ranked[0]
        roles[role] = {
            "index": best[1],
            "name": best[2]["name"],
            "master": best[2].get("master", ""),
            "score": round(best[0], 2),
            "types": best[2]["types"],
            "alternatives": [{"index": i, "name": l["name"], "score": round(s, 2)} for s, i, l in ranked[1:4]],
        }
    return roles


def content_box(template: dict, layout_index: int):
    """Largest non-title placeholder, or a safe margin box."""
    layout = template["layouts"][layout_index]
    boxes = [p for p in layout["placeholders"] if p["type"] not in ("TITLE", "CENTER_TITLE", "SUBTITLE", "DATE", "FOOTER", "SLIDE_NUMBER", "HEADER")]
    boxes = [b for b in boxes if b["width"] > EMU_PER_INCH and b["height"] > EMU_PER_INCH * 0.4]
    if boxes:
        b = max(boxes, key=lambda x: x["width"] * x["height"])
        return {k: b[k] for k in ("left", "top", "width", "height")}
    w, h = template["slide_width"], template["slide_height"]
    m = int(0.55 * EMU_PER_INCH)
    return {"left": m, "top": int(h * 0.26), "width": w - 2 * m, "height": int(h * 0.60)}


def summarize(template: dict, path_out: Path):
    roles = choose_layouts(template)
    out = {**template, "role_layouts": roles}
    write_json(path_out, out)
    return out


def ensure_pptx():
    try:
        import pptx  # noqa: F401
        return True, getattr(pptx, "__version__", "unknown")
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
