"""Deterministic text measurement and the fitting ladder.

The ladder is explicit and recorded per text box:
  1. start at the template's own size for that role;
  2. shrink in 1 pt steps down to the role's readable floor;
  3. if it still does not fit, split the content across bullets/pages upstream
     (the builder reports `needs_split` and never silently goes below the floor).
Measurement uses a real TTF when one can be resolved, otherwise a documented
per-character width model. Both are conservative for CJK.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

EMU_PER_PT = 12700
LINE_SPACING = 1.18
INSET_X_PT = 7.2   # 0.1 inch default left+right inset
INSET_Y_PT = 3.6

FONT_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts", "~/.local/share/fonts",
    "/System/Library/Fonts", "/Library/Fonts", "~/Library/Fonts",
    r"C:\Windows\Fonts",
]
FONT_CANDIDATES = {
    "cjk": ["NotoSansCJKsc-Regular.otf", "NotoSansSC-Regular.otf", "SourceHanSansSC-Regular.otf",
            "msyh.ttc", "msyh.ttf", "simhei.ttf", "PingFang.ttc", "wqy-zenhei.ttc", "NotoSansCJK-Regular.ttc"],
    "latin": ["Arial.ttf", "arial.ttf", "Calibri.ttf", "calibri.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
}


def _iter_font_files():
    for d in FONT_DIRS:
        p = Path(os.path.expanduser(d))
        if not p.exists():
            continue
        for f in p.rglob("*"):
            if f.suffix.lower() in (".ttf", ".ttc", ".otf"):
                yield f


def resolve_font(name: str | None, cjk: bool):
    """Best-effort: match a family name, else a script-appropriate default."""
    files = list(_iter_font_files())
    if name:
        key = name.replace(" ", "").lower()
        for f in files:
            if key in f.name.replace(" ", "").lower():
                return f
    for cand in FONT_CANDIDATES["cjk" if cjk else "latin"]:
        for f in files:
            if f.name.lower() == cand.lower():
                return f
    for f in files:
        if f.name.lower() in [c.lower() for c in FONT_CANDIDATES["latin"]]:
            return f
    return files[0] if files else None


class Measurer:
    def __init__(self, family=None, cjk=False):
        self.family = family
        self.cjk = cjk
        self._font_path = None
        self._pil = None
        try:
            from PIL import ImageFont  # type: ignore

            self._pil = ImageFont
        except Exception:
            self._pil = None
        if self._pil:
            self._font_path = resolve_font(family, cjk)
        self.method = "pil" if (self._pil and self._font_path) else "model"

    def char_width_em(self, ch: str) -> float:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3040 <= o <= 0x30FF or 0xAC00 <= o <= 0xD7AF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFF60:
            return 1.0
        if ch in "  \t":
            return 0.30
        if ch in "ilI.,:;'|!()[]":
            return 0.30
        if ch in "mwMW@%":
            return 0.82
        if ch.isupper():
            return 0.62
        if ch.isdigit():
            return 0.56
        return 0.52

    def text_width_pt(self, text: str, size_pt: float) -> float:
        if self._pil and self._font_path:
            try:
                font = self._pil.truetype(str(self._font_path), max(1, int(round(size_pt * 4))))
                return font.getlength(text) / 4.0
            except Exception:
                pass
        return sum(self.char_width_em(c) for c in text) * size_pt

    def wrap(self, text: str, size_pt: float, width_pt: float):
        """Greedy wrap; returns list of lines."""
        lines, line, width = [], "", 0.0
        for ch in text:
            w = self.char_width_em(ch) * size_pt if self.method == "model" else self.text_width_pt(ch, size_pt)
            if width + w > width_pt and line:
                if ch not in " " and " " in line and not self.cjk:
                    cut = line.rfind(" ")
                    lines.append(line[:cut].rstrip())
                    line = line[cut + 1:] + ch
                    width = self.text_width_pt(line, size_pt) if self.method == "pil" else sum(self.char_width_em(c) for c in line) * size_pt
                else:
                    lines.append(line.rstrip())
                    line, width = ch, w
            else:
                line += ch
                width += w
        if line.strip():
            lines.append(line.rstrip())
        return lines or [""]


def fit(text: str, box_w_emu: int, box_h_emu: int, start_pt: float, min_pt: float,
        measurer: Measurer, step_pt: float = 1.0, max_lines: int | None = None,
        avoid_orphan: bool = False):
    """Shrink from start_pt to min_pt; report the whole ladder.

    ``avoid_orphan`` prefers a slightly smaller size over a last line that holds
    a single character (the common Chinese title defect). If no size avoids it,
    the largest size that fits is used.
    """
    avail_w = max(24.0, box_w_emu / EMU_PER_PT - INSET_X_PT)
    avail_h = max(12.0, box_h_emu / EMU_PER_PT - INSET_Y_PT)
    ladder = []
    size = round(start_pt, 1)
    floor = round(min_pt, 1)
    best = None
    first_fit = None
    while size >= floor - 1e-6:
        lines = measurer.wrap(text, size, avail_w)
        need = len(lines) * size * LINE_SPACING
        ok = need <= avail_h and (max_lines is None or len(lines) <= max_lines)
        orphan = len(lines) > 1 and len(lines[-1].strip()) <= 1
        ladder.append({"pt": size, "lines": len(lines), "need_pt": round(need, 1),
                       "fits": ok, "orphan": bool(ok and orphan)})
        if ok:
            if first_fit is None:
                first_fit = ladder[-1]
            if not (avoid_orphan and orphan):
                best = ladder[-1]
                break
        size = round(size - step_pt, 1)
    if best is None:
        best = first_fit
    if best is None:
        lines = measurer.wrap(text, floor, avail_w)
        need = len(lines) * floor * LINE_SPACING
        return {
            "fits": False,
            "pt": floor,
            "lines": len(lines),
            "need_pt": round(need, 1),
            "avail_pt": round(avail_h, 1),
            "needs_split": need > avail_h * 1.25,
            "ladder": ladder,
            "method": measurer.method,
        }
    return {
        "fits": True,
        "pt": best["pt"],
        "lines": best["lines"],
        "need_pt": best["need_pt"],
        "avail_pt": round(avail_h, 1),
        "needs_split": False,
        "ladder": ladder,
        "method": measurer.method,
    }


def estimate_paragraphs(paras, box_w_emu, box_h_emu, start_pt, min_pt, measurer,
                        space_before_pt=6.0, bullet_indent_pt=0.0):
    """Fit a list of bullet levels as one block; returns chosen size and height."""
    size = round(start_pt, 1)
    floor = round(min_pt, 1)
    avail_w = max(24.0, box_w_emu / EMU_PER_PT - INSET_X_PT)
    avail_h = max(12.0, box_h_emu / EMU_PER_PT - INSET_Y_PT)
    ladder = []
    while size >= floor - 1e-6:
        total = 0.0
        detail = []
        for p in paras:
            indent = bullet_indent_pt * (p.get("level", 0) + 1)
            w = avail_w - indent
            lines = measurer.wrap(p["text"], size, w)
            h = len(lines) * size * LINE_SPACING + (space_before_pt if detail else 0)
            total += h
            detail.append({"lines": len(lines), "height": round(h, 1)})
        ok = total <= avail_h
        ladder.append({"pt": size, "need_pt": round(total, 1), "fits": ok})
        if ok:
            return {"fits": True, "pt": size, "need_pt": round(total, 1), "avail_pt": round(avail_h, 1),
                    "detail": detail, "ladder": ladder, "method": measurer.method}
        size = round(size - 1.0, 1)
    return {"fits": False, "pt": floor, "need_pt": round(total, 1), "avail_pt": round(avail_h, 1),
            "detail": detail, "ladder": ladder, "needs_split": total > avail_h * 1.2, "method": measurer.method}


def rel_luminance(hex_color: str) -> float:
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return 0.0
    vals = []
    for i in (0, 2, 4):
        c = int(hex_color[i:i + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = vals
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = rel_luminance(fg), rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)
