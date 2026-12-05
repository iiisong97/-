"""Build an editable .pptx from a plan, inside the supplied template.

Design rules enforced here:
* every slide is added through `slides.add_slide(layout)`, so the master,
  theme fonts/colours and layout placeholders are really inherited;
* text is fitted by `textfit` and the chosen size is written explicitly, with
  autofit disabled, so PowerPoint/LibreOffice do not silently shrink it further;
* pictures keep their aspect ratio (contain), never stretch;
* every text block and picture carries its source locator in its alt text, and
  every slide carries speaker notes with the evidence line.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import textfit
from .template import choose_layouts, content_box
from .util import EMU_PER_INCH, ensure_dir, now_iso, sha256_file, truncate

EMU_PER_PT = 12700


def _qn(tag):
    from pptx.oxml.ns import qn
    return qn(tag)


def _set_run(run, size_pt=None, bold=None, color=None, latin=None, ea=None, italic=None):
    from pptx.util import Pt
    if size_pt:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color:
        from pptx.dml.color import RGBColor
        run.font.color.rgb = RGBColor.from_string(color.lstrip("#"))
    if latin:
        run.font.name = latin
    if ea:
        rPr = run._r.get_or_add_rPr()
        el = rPr.find(_qn("a:ea"))
        if el is None:
            from pptx.oxml import parse_xml
            el = parse_xml(
                '<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="%s"/>' % ea
            )
            latin_el = rPr.find(_qn("a:latin"))
            if latin_el is not None:
                latin_el.addnext(el)
            else:
                rPr.append(el)
        else:
            el.set("typeface", ea)


def _alt(shape, text):
    try:
        els = shape._element.xpath(".//p:cNvPr")
        if els:
            els[0].set("descr", (text or "")[:900])
    except Exception:
        pass


def _remove(shape):
    el = shape._element
    el.getparent().remove(el)


def _ph_type(ph):
    try:
        return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0].upper()
    except Exception:
        return "UNKNOWN"


def _ph_by_type(slide, *types):
    for ph in slide.placeholders:
        if _ph_type(ph) in types:
            return ph
    return None


def _ph_list(slide, *types):
    return [ph for ph in slide.placeholders if _ph_type(ph) in types]


def _write_paragraphs(tf, paras, size_pt, bullet_marks=False, color=None, ea_font=None):
    tf.clear()
    tf.word_wrap = True
    try:
        from pptx.enum.text import MSO_AUTO_SIZE
        tf.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = min(int(item.get("level", 0)), 4)
        text = item["text"]
        if bullet_marks and not text.startswith(("•", "·", "-")):
            text = "• " + text
        run = p.add_run()
        run.text = text
        _set_run(run, size_pt=size_pt, color=color, ea=ea_font)
        p.space_before = __import__("pptx.util", fromlist=["Pt"]).Pt(6 if i else 0)
        p.line_spacing = 1.08


def _write_title(ph, text, size_pt, ea_font=None):
    tf = ph.text_frame
    tf.clear()
    tf.word_wrap = True
    try:
        from pptx.enum.text import MSO_AUTO_SIZE
        tf.auto_size = MSO_AUTO_SIZE.NONE
    except Exception:
        pass
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    _set_run(run, size_pt=size_pt, ea=ea_font)


def _textbox(slide, box, text, size_pt, color="404040", bold=False, align=None, ea_font=None, latin=None):
    from pptx.util import Emu, Pt
    tb = slide.shapes.add_textbox(Emu(int(box["left"])), Emu(int(box["top"])), Emu(int(box["width"])), Emu(int(box["height"])))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Emu(int(0.05 * EMU_PER_INCH))
    tf.margin_top = tf.margin_bottom = Emu(int(0.02 * EMU_PER_INCH))
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    _set_run(run, size_pt=size_pt, bold=bold, color=color, ea=ea_font, latin=latin)
    if align:
        from pptx.enum.text import PP_ALIGN
        p.alignment = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}[align]
    return tb


def _resolve_media(path, search_dirs):
    p = Path(path)
    if p.is_absolute() and p.exists():
        return p
    for d in search_dirs or []:
        cand = Path(d) / path
        if cand.exists():
            return cand
    return p


def _theme_fonts(template, cjk_font):
    theme = (template or {}).get("theme") or {}
    latin = theme.get("minor_latin")
    ea = theme.get("minor_ea") or cjk_font
    if latin and str(latin).startswith("+"):
        latin = None
    if ea and str(ea).startswith("+"):
        ea = cjk_font
    return latin, ea


def _choose_cjk_font():
    candidates = [
        ("Microsoft YaHei", [r"C:\Windows\Fonts\msyh.ttc"]),
        ("PingFang SC", ["/System/Library/Fonts/PingFang.ttc"]),
        ("Noto Sans CJK SC", ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]),
        ("Source Han Sans SC", ["/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf"]),
        ("WenQuanYi Zen Hei", ["/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]),
    ]
    for name, paths in candidates:
        if any(Path(p).exists() for p in paths):
            return name
    return None


def _contain_rect(img_w, img_h, box):
    if not img_w or not img_h:
        return box
    scale = min(box["width"] / img_w, box["height"] / img_h)
    w, h = int(img_w * scale), int(img_h * scale)
    return {
        "left": int(box["left"] + (box["width"] - w) / 2),
        "top": int(box["top"] + (box["height"] - h) / 2),
        "width": w,
        "height": h,
    }


def _img_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        pass
    try:
        import struct
        with open(path, "rb") as fh:
            head = fh.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
    except Exception:
        pass
    return (0, 0)


def _fit_title(text, box, start, floor, role):
    cjk = bool(re.search(r"[\u4e00-\u9fff]", text or ""))
    m = textfit.Measurer(cjk=cjk)
    if role in ("cover", "closing"):
        start = start * 1.12
    # the renderer's font is slightly wider than the measurer's; keep a margin so
    # the last line of a title does not end up as a single character
    width = int(box["width"] * (0.94 if cjk else 0.97))
    res = textfit.fit(text, width, box["height"], start, floor, m, max_lines=3,
                      avoid_orphan=True)
    if not res["fits"]:
        res["pt"] = max(floor, res["pt"] - 2)
    return res


def _fit_bullets(bullets, width, height, start, floor, cjk_font):
    text = " ".join(b["text"] for b in bullets)
    m = textfit.Measurer(cjk=bool(re.search(r"[\u4e00-\u9fff]", text)))
    return textfit.estimate_paragraphs(bullets, width, height, start, floor, m, bullet_indent_pt=14)


def _fit_with_fallback(bullets, width, height, start, floor, warnings, idx):
    """Trim then drop rather than shrink below the readable floor."""
    bullets = [dict(b) for b in bullets]
    res = _fit_bullets(bullets, width, height, start, floor, None)
    if not res["fits"]:
        changed = False
        for b in bullets:
            if len(b["text"]) > 160:
                b["text"] = truncate(b["text"], 160)
                changed = True
        if changed:
            res2 = _fit_bullets(bullets, width, height, start, floor, None)
            if res2["need_pt"] < res["need_pt"]:
                warnings.append(f"slide {idx}: long bullets trimmed to 160 chars to fit")
                res = res2
    dropped = []
    while not res["fits"] and len(bullets) > 1:
        dropped.append(bullets.pop()["text"])
        res = _fit_bullets(bullets, width, height, start, floor, None)
    if dropped:
        warnings.append(f"slide {idx}: dropped {len(dropped)} bullet(s) that did not fit at the {floor}pt floor")
        res["dropped"] = dropped
    if not res["fits"]:
        warnings.append(f"slide {idx}: content still overflows at the {floor}pt floor; needs manual split")
        res["overflow"] = True
    return bullets, res


def _evidence_text(spec, compact=False):
    items = []
    for e in spec.get("evidence", []) or []:
        loc = e.get("locator") if isinstance(e, dict) else None
        if loc:
            items.append(str(loc))
    for b in spec.get("bullets", []) or []:
        loc = b.get("evidence")
        if loc and loc != "unsupported":
            items.append(str(loc))
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    sep = "; " if compact else " | "
    return "evidence: " + sep.join(out[:8]) if out else ""


def _role_size(template, layout_index, which, default):
    try:
        layout = template["layouts"][layout_index]
        for p in layout["placeholders"]:
            if which == "title" and p["type"] in ("TITLE", "CENTER_TITLE") and p.get("sizes"):
                return float(p["sizes"][0])
            if which == "body" and p["type"] in ("BODY", "OBJECT") and p.get("sizes"):
                return float(p["sizes"][0])
    except Exception:
        pass
    return default


def _place_figure(slide, prs, figure, bodies, template, layout_index, cjk_font, used, warnings, latin=None):
    from pptx.util import Emu
    path = Path(figure["path"])
    img_w, img_h = _img_size(path)
    pic_ph = _ph_by_type(slide, "PICTURE")
    if pic_ph is not None:
        box = {"left": pic_ph.left, "top": pic_ph.top, "width": pic_ph.width, "height": pic_ph.height}
        _remove(pic_ph)
    else:
        box = content_box(template, layout_index)
        box = {"left": box["left"], "top": box["top"], "width": box["width"], "height": int(box["height"] * 0.78)}
    cap = figure.get("caption") or ""
    # Reserve vertical space for the caption before placing the picture, so a
    # long caption can never run past the slide edge.
    cap_h = 0
    if cap:
        m = textfit.Measurer(cjk=bool(re.search(r"[\u4e00-\u9fff]", cap)))
        wrapped = m.wrap(cap, 10, max(60.0, box["width"] / EMU_PER_PT - 14))
        cap_h = min(int(1.25 * EMU_PER_INCH), int((len(wrapped) * 10 * 1.25 + 8) * EMU_PER_PT))
        cap_h = max(cap_h, int(0.45 * EMU_PER_INCH))
    pic_box = dict(box)
    pic_box["height"] = max(int(box["height"] * 0.5), box["height"] - cap_h - int(0.12 * EMU_PER_INCH))
    rect = _contain_rect(img_w, img_h, pic_box)
    pic = slide.shapes.add_picture(str(path), Emu(rect["left"]), Emu(rect["top"]), Emu(rect["width"]), Emu(rect["height"]))
    _alt(pic, f"figure: {figure.get('caption', '')[:300]} | source: {figure.get('source', '')}")
    cap_top = rect["top"] + rect["height"] + int(0.06 * EMU_PER_INCH)
    cap_ph = None
    for b in bodies:
        try:
            if int(b.top or 0) > box["top"] + box["height"] * 0.45 and int(b.height or 0) > EMU_PER_INCH * 0.2:
                cap_ph = b
                break
        except Exception:
            continue
    if cap:
        if cap_ph is not None:
            cap_ph.left, cap_ph.top = box["left"], cap_top
            cap_ph.width, cap_ph.height = box["width"], cap_h
            _write_paragraphs(cap_ph.text_frame, [{"text": cap}], 10, ea_font=cjk_font)
            used.append({"idx": int(cap_ph.placeholder_format.idx), "type": "CAPTION", "text": cap[:80]})
        else:
            cap_box = {"left": box["left"], "top": cap_top, "width": box["width"], "height": cap_h}
            _textbox(slide, cap_box, cap, 10, color="595959", ea_font=cjk_font, latin=latin)
    for b in bodies:
        if b is cap_ph:
            continue
        if b._element.getparent() is not None:
            _remove(b)
    dpi = round(img_w / (rect["width"] / EMU_PER_INCH), 1) if (img_w and rect["width"]) else None
    if dpi and dpi < 96:
        warnings.append(f"figure {path.name}: effective {dpi} dpi, may look soft when projected")
    used.append({"idx": None, "type": "PICTURE", "text": path.name})
    return {
        "path": str(path), "source": figure.get("source"), "caption": cap,
        "native_px": [img_w, img_h], "placed_emu": rect, "aspect_preserved": True,
        "scale": round(rect["width"] / img_w, 4) if img_w else None, "effective_dpi": dpi,
    }


def _footer(slide, prs, idx, plan, ea_font=None, latin=None):
    from pptx.util import Emu
    w, h = prs.slide_width, prs.slide_height
    label = str(plan.get("meta", {}).get("title", ""))[:60]
    box = {"left": int(0.55 * EMU_PER_INCH), "top": int(h - 0.42 * EMU_PER_INCH),
           "width": int(w - 1.9 * EMU_PER_INCH), "height": int(0.3 * EMU_PER_INCH)}
    _textbox(slide, box, label, 9, color="595959", ea_font=ea_font, latin=latin)
    num_box = {"left": int(w - 1.05 * EMU_PER_INCH), "top": box["top"],
               "width": int(0.5 * EMU_PER_INCH), "height": box["height"]}
    _textbox(slide, num_box, str(idx), 9, color="595959", align="right", ea_font=ea_font, latin=latin)


def build(plan: dict, template: dict, out_pptx: Path, work_dir: Path, options=None):
    options = options or {}
    from pptx import Presentation
    from pptx.util import Emu

    out_pptx = Path(out_pptx)
    ensure_dir(out_pptx.parent)
    src = template.get("path")
    if src and Path(src).exists():
        prs = Presentation(str(src))
        mode = "template"
    else:
        prs = Presentation()
        prs.slide_width = Emu(int(13.333 * EMU_PER_INCH))
        prs.slide_height = Emu(int(7.5 * EMU_PER_INCH))
        mode = "default"

    removed = 0
    if not options.get("keep_existing"):
        sldIdLst = prs.slides._sldIdLst
        for sldId in list(sldIdLst):
            rId = sldId.rId
            sldIdLst.remove(sldId)
            try:
                prs.part.drop_rel(rId)
            except Exception:
                pass
            removed += 1

    if not template.get("role_layouts"):
        template["role_layouts"] = choose_layouts(template)
    roles = template["role_layouts"]

    title_sz = _role_size(template, roles.get("cover", {}).get("index", 0), "title", 30)
    body_sz = _role_size(template, roles.get("title_body", {}).get("index", 0), "body", 18)
    lang = str(plan.get("meta", {}).get("language", "")).lower()
    cjk_font = _choose_cjk_font() if lang.startswith(("zh", "cn")) else None
    latin_font, ea_font = _theme_fonts(template, cjk_font)
    title_min = max(18, min(24, title_sz * 0.62))
    body_min = 14 if cjk_font else 12

    manifest_slides, evidence_map, warnings = [], [], []

    for idx, spec in enumerate(plan.get("slides", []), start=1):
        role = spec.get("role", "title_body")
        bullets = spec.get("bullets", [])
        figure = spec.get("figure")
        if figure and figure.get("path"):
            resolved = _resolve_media(figure["path"], options.get("media_dirs"))
            if resolved.exists():
                figure = {**figure, "path": str(resolved)}
            else:
                warnings.append(f"slide {idx}: figure not found: {figure['path']}")
                # keep the caption as evidence instead of an empty slide
                if not bullets and figure.get("caption"):
                    bullets = [{"text": figure["caption"], "level": 0,
                                "evidence": figure.get("source") or "unsupported"}]
                figure = None
        layout_info = roles.get(role) or roles["title_body"]
        if role == "evidence" and not figure:
            layout_info = roles["title_body"]
        layout = prs.slide_layouts[layout_info["index"]]
        slide = prs.slides.add_slide(layout)
        used, fit_log = [], {}

        # title
        title_ph = _ph_by_type(slide, "TITLE", "CENTER_TITLE")
        title_text = spec.get("title", "")
        if title_ph is not None:
            box = {"left": title_ph.left, "top": title_ph.top, "width": title_ph.width, "height": title_ph.height}
            res = _fit_title(title_text, box, title_sz, title_min, role)
            _write_title(title_ph, title_text, res["pt"], cjk_font)
            _alt(title_ph, _evidence_text(spec))
            fit_log["title"] = res
            used.append({"idx": int(title_ph.placeholder_format.idx), "type": "TITLE", "text": title_text[:80]})
        else:
            box = {"left": int(0.6 * EMU_PER_INCH), "top": int(0.35 * EMU_PER_INCH),
                   "width": int(prs.slide_width - 1.2 * EMU_PER_INCH), "height": int(0.9 * EMU_PER_INCH)}
            res = _fit_title(title_text, box, title_sz, title_min, role)
            tb = _textbox(slide, box, title_text, res["pt"], color="1F1F1F", bold=True, ea_font=ea_font, latin=latin_font)
            _alt(tb, _evidence_text(spec))
            fit_log["title"] = res
            used.append({"idx": None, "type": "TEXTBOX_TITLE", "text": title_text[:80]})

        # subtitle
        if spec.get("subtitle"):
            sub = _ph_by_type(slide, "SUBTITLE")
            if sub is not None:
                _write_title(sub, spec["subtitle"], max(14, title_sz * 0.55), cjk_font)
                used.append({"idx": int(sub.placeholder_format.idx), "type": "SUBTITLE", "text": spec["subtitle"][:80]})
            else:
                box = {"left": int(0.6 * EMU_PER_INCH), "top": int(1.55 * EMU_PER_INCH),
                       "width": int(prs.slide_width - 1.2 * EMU_PER_INCH), "height": int(0.7 * EMU_PER_INCH)}
                _textbox(slide, box, spec["subtitle"], max(14, title_sz * 0.5), color="595959", ea_font=ea_font, latin=latin_font)
                used.append({"idx": None, "type": "TEXTBOX_SUBTITLE", "text": spec["subtitle"][:80]})

        # body or figure
        bodies = _ph_list(slide, "BODY", "OBJECT")
        if figure and figure.get("path") and Path(figure["path"]).exists():
            fit_log["figure"] = _place_figure(slide, prs, figure, bodies, template, layout_info["index"], ea_font, used, warnings, latin_font)
        elif bullets:
            if spec.get("layout_hint") == "two_col" and len(bodies) >= 2:
                half = (len(bullets) + 1) // 2
                for ph, chunk, label in zip(bodies[:2], (bullets[:half], bullets[half:]), ("body_left", "body_right")):
                    chunk, res = _fit_with_fallback(chunk, ph.width, ph.height, body_sz, body_min, warnings, idx)
                    _write_paragraphs(ph.text_frame, chunk, res["pt"], ea_font=cjk_font)
                    _alt(ph, _evidence_text(spec))
                    fit_log[label] = res
                    used.append({"idx": int(ph.placeholder_format.idx), "type": "BODY", "text": f"{len(chunk)} bullets"})
                for b in bodies[2:]:
                    if b._element.getparent() is not None:
                        _remove(b)
            elif bodies:
                ph = bodies[0]
                chunk, res = _fit_with_fallback(bullets, ph.width, ph.height, body_sz, body_min, warnings, idx)
                _write_paragraphs(ph.text_frame, chunk, res["pt"], ea_font=cjk_font)
                _alt(ph, _evidence_text(spec))
                fit_log["body"] = res
                used.append({"idx": int(ph.placeholder_format.idx), "type": "BODY", "text": f"{len(chunk)} bullets"})
                for b in bodies[1:]:
                    if b._element.getparent() is not None:
                        _remove(b)
            else:
                cb = content_box(template, layout_info["index"])
                box = {"left": cb["left"], "top": cb["top"], "width": cb["width"], "height": int(cb["height"] * 0.84)}
                tb = _textbox(slide, box, " ", 12, ea_font=ea_font, latin=latin_font)
                chunk, res = _fit_with_fallback(bullets, tb.width, tb.height, body_sz, body_min, warnings, idx)
                _write_paragraphs(tb.text_frame, chunk, res["pt"], bullet_marks=True, ea_font=cjk_font)
                _alt(tb, _evidence_text(spec))
                fit_log["body"] = res
                used.append({"idx": None, "type": "TEXTBOX_BODY", "text": f"{len(chunk)} bullets"})
        else:
            for b in bodies:
                if b._element.getparent() is not None:
                    _remove(b)

        # notes
        notes = spec.get("notes") or ""
        ev = _evidence_text(spec, compact=True)
        notes_full = notes + (f"\n\n[evidence] {ev}" if ev else "")
        try:
            slide.notes_slide.notes_text_frame.text = notes_full
        except Exception as exc:
            warnings.append(f"slide {idx}: notes could not be written ({exc})")

        if role not in ("cover", "closing"):
            _footer(slide, prs, idx, plan, ea_font, latin_font)

        # per-page deviation record: what the rendered page does not say verbatim
        deviations = []
        planned = [b["text"] for b in spec.get("bullets", [])]
        placed = [b["text"] for b in bullets]
        for old, new in zip(planned, placed):
            if old != new:
                deviations.append({"type": "bullet_trimmed", "from_chars": len(old), "to_chars": len(new)})
        if len(placed) < len(planned):
            deviations.append({"type": "bullets_dropped", "count": len(planned) - len(placed),
                               "texts": [t[:60] for t in planned[len(placed):]]})
        fig_fit = fit_log.get("figure")
        if spec.get("figure") and not fig_fit:
            deviations.append({"type": "figure_missing", "path": (spec.get("figure") or {}).get("path")})
        elif fig_fit and fig_fit.get("scale") is not None and fig_fit["scale"] < 0.99:
            deviations.append({"type": "figure_scaled", "scale": fig_fit["scale"],
                               "effective_dpi": fig_fit.get("effective_dpi")})
        for w in warnings:
            if w.startswith(f"slide {idx}: caption"):
                deviations.append({"type": "caption_adjusted", "detail": w})
                break

        manifest_slides.append({
            "index": idx,
            "id": spec.get("id"),
            "role": role,
            "title": spec.get("title"),
            "layout": {"index": layout_info["index"], "name": layout.name,
                       "master": layout_info.get("master", ""), "score": layout_info.get("score")},
            "placeholders_used": used,
            "fit": fit_log,
            "figure": fit_log.get("figure"),
            "evidence": spec.get("evidence", []),
            "notes_chars": len(notes_full),
            "deviations": deviations,
        })
        evidence_map.append({
            "slide": idx,
            "id": spec.get("id"),
            "title": spec.get("title"),
            "role": role,
            "claims": [{"text": b["text"], "locator": b.get("evidence") or "unsupported"} for b in spec.get("bullets", [])],
            "figure": spec.get("figure"),
            "notes": notes,
        })

    prs.save(str(out_pptx))

    manifest = {
        "generated_at": now_iso(),
        "mode": mode,
        "template": src,
        "template_sha256": sha256_file(Path(src)) if src and Path(src).exists() else None,
        "output": str(out_pptx),
        "output_sha256": sha256_file(out_pptx),
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "removed_existing_slides": removed,
        "slide_count": len(manifest_slides),
        "role_layouts": roles,
        "warnings": warnings,
        "slides": manifest_slides,
    }
    return manifest, evidence_map

