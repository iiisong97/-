"""Deck plan: schema, deterministic draft, and validation/normalisation.

A plan is the only place where content decisions live. The draft is a
*documented baseline* built from verbatim source sentences; the agent may edit
it, but every bullet keeps an evidence locator or is explicitly marked
`unsupported`.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import read_json, truncate, write_json

ROLES = {"cover", "section", "motivation", "method", "result", "evidence", "limitation", "conclusion", "closing"}
LAYOUT_HINT = {
    "cover": "cover",
    "section": "section",
    "motivation": "title_body",
    "method": "title_body",
    "result": "title_body",
    "evidence": "image",
    "limitation": "title_body",
    "conclusion": "title_body",
    "closing": "closing",
}


_UNIT_START = re.compile(
    r"^(?:摄氏度|℃|纳米|微米|毫米|厘米|分钟|小时|秒|毫秒|百分比|倍|个样品|个样本)")
_DANGLING_TAIL = re.compile(r"[（(<]\s*(?:p|P|n|N)?\s*[<>=≤≥]?\s*$")


def _usable_sentence(text):
    """Reject fragments created by column breaks or split statistics.

    A page break can leave a sentence that starts with a unit ("摄氏度样品的…")
    or ends mid-statistic ("…（p <"). Both read as a claim but are not one.
    """
    t = (text or "").strip()
    if not t:
        return False
    if t[0] in "，。；、）】,.;:：":
        return False
    if _UNIT_START.match(t):
        return False
    if _DANGLING_TAIL.search(t):
        return False
    return True


def _sentences(digest, keywords, limit=3):
    out = []
    for sec in digest.get("sections", []):
        head = sec["heading"].lower()
        if any(k in head for k in keywords):
            for s in sec["sentences"]:
                if 20 <= len(s) <= 220:
                    out.append({"text": s, "page": sec["page"], "section": sec["heading"]})
    return out[:limit]


def _pick_caption(digest):
    caps = digest.get("captions", [])
    for c in caps:
        if c["label"].lower().startswith(("fig", "图")):
            return c
    return caps[0] if caps else None


STRINGS = {
    "en": {
        "seminar": "Academic seminar",
        "tag_method": "Method",
        "tag_limit": "Limits",
        "tag_conclusion": "Takeaway",
        "motivation": "The question and why it matters",
        "motivation_note": "Set up the gap. Do not summarise the whole introduction; name the unresolved problem.",
        "method": "How the study was designed",
        "method_note": "Give the design decisions a listener needs in order to trust the results; skip implementation detail.",
        "result": "Key result",
        "result_note": "One claim per slide. Point at the figure or number that supports it before interpreting.",
        "evidence_note": "Read the axes and the caption, then state what the reader should conclude. Do not read every data point.",
        "limit": "Limits of the evidence",
        "limit_note": "State limitations as the authors stated them. Do not soften or invent caveats.",
        "conclusion": "What to take away",
        "conclusion_note": "Close on the claim the evidence supports, then name the next question.",
        "no_conclusion": "The source does not state an explicit conclusion; add one only after reading the discussion.",
        "cover_note": "Open with the question the paper answers, not with the paper title. State the take-away in one sentence.",
    },
    "zh": {
        "seminar": "学术汇报",
        "tag_method": "方法",
        "tag_limit": "局限",
        "tag_conclusion": "结论",
        "motivation": "研究问题与动机",
        "motivation_note": "先交代尚未解决的问题，不要复述引言全文；把听众带到缺口上。",
        "method": "研究设计与方法",
        "method_note": "只讲听众判断结果可信度所需的设计决策，省略实现细节。",
        "result": "主要结果",
        "result_note": "每页一个主张；先指向支撑它的图或数字，再作解释。",
        "evidence_note": "先读坐标轴与图注，再说明应得出什么结论；不要逐点念数据。",
        "limit": "证据的边界",
        "limit_note": "按作者原意陈述局限，不要弱化，也不要补充作者未提出的保留。",
        "conclusion": "结论与下一步",
        "conclusion_note": "落在证据支持的结论上，再点出下一个问题。",
        "no_conclusion": "材料未给出明确结论，需在正式汇报前补读讨论与结论段。",
        "cover_note": "开场先讲论文试图回答的问题，而不是念标题；用一句话给出结论。",
    },
}


def _first_clause(text):
    """Cut at a real sentence boundary; a decimal point is not a boundary."""
    return re.split(r"[。；;]|(?<=[.!?])\s+", (text or "").strip())[0].strip()


def _clip_words(text, limit, zh=False):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if not zh and " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;，；:：") + "…"


def _caption_title(cap, zh):
    label = cap.get("label", "")
    body = re.sub(r"^[\s:：.．]+", "", cap.get("text", ""))
    clause = _first_clause(body)
    limit = 42 if zh else 80
    if len(clause) > limit:
        clause = _clip_words(clause, limit, zh)
    if zh:
        return _clip_words(f"{label}｜{clause}", 64, True)
    return _clip_words(f"{label}: {clause}", 90, False)


def _remainder_after_title(sentence, title):
    """Text left after the clause that became the title, if it is substantial."""
    t = (title or "").rstrip("…").strip()
    if not t or not sentence.startswith(t):
        return None
    rest = sentence[len(t):].lstrip("，,；;、:：.。 ")
    if len(rest) < 16:
        return None
    # a remainder that starts mid-clause must still read as a sentence
    return rest[0].upper() + rest[1:] if rest[:1].islower() else rest


def _claim_title(text, zh, limit=85):
    """Turn a result sentence into a slide title that states the finding."""
    if zh:
        limit = min(limit, 42)
    t = re.sub(r"^(?:in addition|moreover|however|therefore|thus|we found that|results show that|"
               r"our results (?:show|indicate) that)\s*[,，]?\s*", "", text.strip(), flags=re.I)
    t = _first_clause(t)
    if len(t) > limit:
        # prefer a complete clause over an ellipsis
        # never cut at "but"/"whereas": dropping the contrast inverts the claim
        for sep in (", ", "，", "；"):
            idx = t.rfind(sep, 18, limit)
            if idx >= limit * 0.45:
                t = t[:idx]
                break
        else:
            cut = t[:limit]
            if not zh and " " in cut:
                cut = cut[: cut.rfind(" ")]
            t = cut.rstrip(" ,，;；") + "…"
    if not zh and t:
        t = t[0].upper() + t[1:]
    return t


def _section_title(label, sentence, zh, limit=0):
    """A section label plus what this paper actually did, from the first sentence.

    The deck keeps the conventional page type (method, limits, conclusion) but the
    title also carries the specific content, so the page is not a bare label.
    """
    limit = limit or (24 if zh else 90)
    clause = _first_clause(sentence or "")
    for sep in ("，", ", ", "；", "; "):
        if sep in clause:
            clause = clause.split(sep)[0]
            break
    clause = clause.strip(" 。.;；")
    if len(clause) > limit:
        clause = _clip_words(clause, limit, zh)
    return f"{label}：{clause}" if zh and clause else (f"{label}: {clause}" if clause else label)


def _body_after_title(items, title):
    """Drop the part of the first sentence the title already states."""
    if not items:
        return items
    rest = _remainder_after_title(items[0]["text"], title)
    if rest:
        return [{**items[0], "text": rest}] + items[1:]
    return items[1:] if len(items) > 1 else items


def draft(digest: dict, profile: dict, target_slides: int | None = None) -> dict:
    c = profile.get("constraints", {})
    target = int(target_slides or c.get("target_slides") or 9)
    target = max(5, min(target, 16))
    title = digest.get("title") or c.get("title") or "Academic report"
    audience = c.get("audience") or ""
    duration = c.get("duration_min")
    lang = str(c.get("language") or ("zh" if _is_zh(title) else "en")).lower()
    zh = lang.startswith(("zh", "cn"))
    T = STRINGS["zh" if zh else "en"]

    slides = []
    slides.append({
        "id": "S1", "role": "cover", "layout_hint": "cover",
        "title": truncate(title, 90),
        "subtitle": str(audience) if audience else T["seminar"],
        "bullets": [],
        "notes": T["cover_note"],
        "evidence": [{"claim": "paper title", "locator": "p.1 title block"}],
    })

    intro = _sentences(digest, ("introduction", "引言", "前言", "background", "背景"), 4)
    if intro:
        slides.append({
            "id": f"S{len(slides)+1}", "role": "motivation", "layout_hint": "title_body",
            "title": T["motivation"],
            "bullets": [{"text": s["text"], "level": 0, "evidence": f"p.{s['page']} · {s['section']}"} for s in intro[:3]],
            "notes": T["motivation_note"],
            "evidence": [{"claim": s["text"], "locator": f"p.{s['page']} · {s['section']}"} for s in intro[:3]],
        })

    method = _sentences(digest, ("method", "方法", "experiment", "材料", "approach", "model"), 4)
    if method:
        mt = _section_title(T["tag_method"], method[0]["text"], zh)
        mbody = _body_after_title(method[:3], mt)
        slides.append({
            "id": f"S{len(slides)+1}", "role": "method", "layout_hint": "title_body",
            "title": mt,
            "bullets": [{"text": s["text"], "level": 0, "evidence": f"p.{s['page']} · {s['section']}"} for s in mbody],
            "notes": T["method_note"],
            "evidence": [{"claim": s["text"], "locator": f"p.{s['page']} · {s['section']}"} for s in method[:3]],
        })

    results = _sentences(digest, ("result", "结果", "finding", "discussion", "讨论"), 6)
    if results:
        chunks = [results[i:i + 2] for i in range(0, len(results), 2)][:3]
        for i, chunk in enumerate(chunks, start=1):
            # a fragment (column break, split statistic) may support a bullet but
            # must not become the page title
            usable = [s for s in chunk if _usable_sentence(s["text"])]
            if usable:
                src = usable[0]
                ttl = _claim_title(src["text"], zh)
                rest = _remainder_after_title(src["text"], ttl)
                others = [s for s in chunk if s is not src]
                body = ([{**src, "text": rest}] if rest else []) + others
            else:
                ttl = T["result"] if len(chunks) == 1 else f"{T['result']} {i}"
                body = chunk
            slides.append({
                "id": f"S{len(slides)+1}", "role": "result", "layout_hint": "title_body",
                "title": ttl,
                "bullets": [{"text": s["text"], "level": 0, "evidence": f"p.{s['page']} · {s['section']}"} for s in body],
                "notes": T["result_note"],
                "evidence": [{"claim": s["text"], "locator": f"p.{s['page']} · {s['section']}"} for s in chunk],
            })

    cap = _pick_caption(digest)
    if cap:
        figs = [f for f in (profile.get("figures") or []) if Path(f).exists()]
        slides.append({
            "id": f"S{len(slides)+1}", "role": "evidence", "layout_hint": "image",
            "title": _caption_title(cap, zh),
            "bullets": [],
            "figure": {"path": figs[0] if figs else "", "caption": cap["text"],
                       "source": f"p.{cap['page']} {cap['label']}", "fit": "contain"},
            "notes": T["evidence_note"],
            "evidence": [{"claim": cap["text"], "locator": f"p.{cap['page']} {cap['label']}"}],
        })

    lim = digest.get("limitations") or []
    if lim:
        lt = _section_title(T["tag_limit"], lim[0]["text"], zh)
        lbody = _body_after_title(lim[:3], lt)
        slides.append({
            "id": f"S{len(slides)+1}", "role": "limitation", "layout_hint": "title_body",
            "title": lt,
            "bullets": [{"text": x["text"], "level": 0, "evidence": f"p.{x['page']} · {x['section']}"} for x in lbody],
            "notes": T["limit_note"],
            "evidence": [{"claim": x["text"], "locator": f"p.{x['page']} · {x['section']}"} for x in lim[:3]],
        })

    concl = _sentences(digest, ("conclusion", "结论", "总结", "summary"), 3)
    ct = _section_title(T["tag_conclusion"], concl[0]["text"], zh) if concl else T["conclusion"]
    cbody = _body_after_title(concl[:3], ct)
    slides.append({
        "id": f"S{len(slides)+1}", "role": "conclusion", "layout_hint": "title_body",
        "title": ct,
        "bullets": [{"text": s["text"], "level": 0, "evidence": f"p.{s['page']} · {s['section']}"} for s in cbody]
        or [{"text": T["no_conclusion"], "level": 0, "evidence": "unsupported"}],
        "notes": T["conclusion_note"],
        "evidence": [{"claim": s["text"], "locator": f"p.{s['page']} · {s['section']}"} for s in concl[:3]],
    })

    plan = {
        "meta": {
            "title": title,
            "language": "zh" if zh else "en",
            "audience": audience,
            "duration_min": duration,
            "target_slides": target,
            "source_digest": "paper_digest.json",
            "generator": "deterministic-draft-v1",
        },
        "slides": slides,
    }
    return normalise(plan, profile)


def _is_zh(text: str) -> bool:
    return len(re.findall(r"[\u4e00-\u9fff]", text or "")) >= max(2, len(text or "") * 0.15)


def normalise(plan: dict, profile: dict) -> dict:
    """Validate roles/fields, split oversized bullet lists, attach layout hints."""
    plan = dict(plan or {})
    plan.setdefault("meta", {})
    meta = plan["meta"]
    slides = []
    for idx, s in enumerate(plan.get("slides", []), start=1):
        role = str(s.get("role", "title_body")).lower()
        if role not in ROLES:
            role = "result"
        bullets = []
        for b in s.get("bullets", []) or []:
            if isinstance(b, str):
                b = {"text": b}
            text = str(b.get("text", "")).strip()
            if not text:
                continue
            bullets.append({
                "text": text,
                "level": int(b.get("level", 0) or 0),
                "evidence": b.get("evidence") or "unsupported",
            })
        base = {
            "id": s.get("id") or f"S{idx}",
            "role": role,
            "layout_hint": s.get("layout_hint") or LAYOUT_HINT.get(role, "title_body"),
            "title": str(s.get("title", "")).strip() or "Untitled",
            "subtitle": str(s.get("subtitle", "") or "").strip(),
            "bullets": bullets[:5],
            "notes": str(s.get("notes", "") or "").strip(),
            "evidence": s.get("evidence", []) or [],
        }
        if s.get("figure"):
            fig = dict(s["figure"])
            fig.setdefault("fit", "contain")
            base["figure"] = fig
        slides.append(base)
        # continuation slides keep the reading order and the same layout
        rest = bullets[5:]
        part = 2
        while rest:
            cont = dict(base)
            cont["id"] = f"{base['id']}-{part}"
            cont["title"] = base["title"] + (" (cont.)" if meta.get("language") != "zh" else "（续）")
            cont["bullets"] = rest[:5]
            rest = rest[5:]
            slides.append(cont)
            part += 1

    plan["slides"] = slides
    plan["meta"]["slide_count"] = len(slides)
    _fill_notes(plan["slides"], meta.get("language") == "zh")
    return plan


def _first_locator(slide):
    for e in slide.get("evidence", []) or []:
        if isinstance(e, dict) and e.get("locator"):
            return str(e["locator"]).split("·")[0].strip()
    for b in slide.get("bullets", []) or []:
        loc = b.get("evidence")
        if loc and loc != "unsupported":
            return str(loc).split("·")[0].strip()
    return ""


def _fill_notes(slides, zh):
    """Append a concrete spoken line (claim, citation, transition) to each page.

    The generic guidance in a draft stays; this adds what a speaker would
    actually say, derived from the page itself rather than from a template.
    """
    for i, s in enumerate(slides):
        title = (s.get("title") or "").strip()
        if not title:
            continue
        loc = _first_locator(s)
        nxt = (slides[i + 1].get("title") if i + 1 < len(slides) else "").strip()
        if zh:
            line = f"口播：本页结论是「{title}」。"
            if loc:
                line += f"引用位置 {loc}。"
            line += f"过渡：下一页讲「{nxt}」。" if nxt else "收尾：停在这一页，进入提问。"
        else:
            line = f"Say: the claim on this page is “{title}”. "
            if loc:
                line += f"Cite {loc}. "
            line += f"Transition: the next page covers “{nxt}”." if nxt else "Close here and invite questions."
        notes = s.get("notes", "") or ""
        if line in notes:
            continue
        if len(notes) > 500:
            s["notes"] = notes
        else:
            s["notes"] = (notes + "\n\n" + line).strip() if notes else line


def load(path: Path) -> dict:
    return read_json(path, default={}) or {}


def save(plan: dict, path: Path) -> dict:
    write_json(path, plan)
    return plan
