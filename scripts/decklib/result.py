"""Assemble result.json / notes.md exactly against the runtime contract."""
from __future__ import annotations

import shutil
from pathlib import Path

from .util import ensure_dir, now_iso, read_json, sha256_file, write_json


def _contract_filenames(contract):
    out = {"pptx": None, "pdf": None}
    if not isinstance(contract, dict):
        return out
    for k, v in contract.items():
        if not isinstance(v, str):
            continue
        low = v.lower()
        if low.endswith(".pptx") or low.endswith(".potx"):
            out["pptx"] = out["pptx"] or v
        elif low.endswith(".pdf"):
            out["pdf"] = out["pdf"] or v
    return out


def notes_markdown(plan, evidence_map, manifest):
    lines = [f"# Speaker notes — {plan.get('meta', {}).get('title', '')}", "",
             f"Total slides: {len(plan.get('slides', []))}  |  target: {plan.get('meta', {}).get('target_slides', '-')}  |  "
             f"duration: {plan.get('meta', {}).get('duration_min', '-')} min", ""]
    for s in evidence_map:
        lines.append(f"## Slide {s['slide']} — {s.get('title', '')}")
        lines.append("")
        if s.get("notes"):
            lines.append(s["notes"])
        else:
            lines.append("_(no notes drafted)_")
        lines.append("")
        if s.get("claims"):
            lines.append("**Evidence**")
            for c in s["claims"]:
                lines.append(f"- {c['locator']} — {c['text'][:160]}")
            lines.append("")
        if s.get("figure"):
            fig = s["figure"]
            lines.append(f"**Figure**: {fig.get('source', '')} — {fig.get('caption', '')[:200]}")
            lines.append("")
    return "\n".join(lines)


def assemble(case_profile, plan, manifest, evidence_map, qa, render_info, out_dir: Path,
             deck_name="deck.pptx"):
    out_dir = ensure_dir(out_dir)
    contract = case_profile.get("output_contract") or {}
    names = _contract_filenames(contract)

    deck = out_dir / deck_name
    if names["pptx"] and names["pptx"] != deck.name:
        target = out_dir / Path(names["pptx"]).name
        if target != deck and deck.exists():
            shutil.copy2(deck, target)
    pdf_src = Path(render_info["pdf"]) if render_info.get("pdf") else None
    if pdf_src and pdf_src.exists() and names["pdf"] and names["pdf"] != pdf_src.name:
        shutil.copy2(pdf_src, out_dir / Path(names["pdf"]).name)

    slides = []
    for s in evidence_map:
        m = manifest["slides"][s["slide"] - 1] if s["slide"] - 1 < len(manifest["slides"]) else {}
        slides.append({
            "index": s["slide"],
            "id": s.get("id"),
            "role": s.get("role"),
            "title": s.get("title"),
            "layout": m.get("layout", {}),
            "evidence": s.get("claims", []),
            "figure": s.get("figure"),
            "fit": {k: {"pt": v.get("pt"), "fits": v.get("fits")} for k, v in (m.get("fit") or {}).items() if isinstance(v, dict)},
            "notes_chars": m.get("notes_chars"),
            "deviations": m.get("deviations", []),
        })

    uncertainties = []
    if manifest.get("mode") != "template":
        uncertainties.append({"kind": "template", "detail": "no .pptx template supplied; deck built on a default presentation"})
    for w in manifest.get("warnings", []):
        uncertainties.append({"kind": "layout", "detail": w})
    if render_info.get("status") != "ok":
        uncertainties.append({"kind": "render", "detail": render_info.get("error") or f"render status {render_info.get('status')}"})
    for s in qa.get("checks", []):
        if s["status"] == "warn":
            uncertainties.append({"kind": "qa", "detail": f"{s['id']}: {s['detail']}"})
    digest_path = Path(case_profile.get("_work", ".")) / "paper_digest.json"
    digest = read_json(digest_path, default={}) or {}
    for lim in digest.get("limitations", [])[:4]:
        uncertainties.append({"kind": "source_limitation", "detail": lim.get("text"), "locator": f"p.{lim.get('page')}"})
    if not digest.get("page_count"):
        uncertainties.append({"kind": "input", "detail": "paper text could not be extracted; content relies on other inputs"})

    deliverables = {
        "deck": deck.name if deck.exists() else None,
        "pdf": Path(render_info["pdf"]).name if render_info.get("pdf") else None,
        "previews": [str(Path(p).relative_to(out_dir)).replace("\\", "/") for p in render_info.get("previews", [])],
        "notes": "notes.md",
        "evidence_map": "evidence_map.json",
        "manifest": "deck_manifest.json",
        "qa_report": "qa_report.json",
    }

    status = qa.get("status", "partial")
    if not deck.exists():
        status = "failed"
    elif manifest.get("mode") != "template" and status == "ok":
        status = "partial"
    elif render_info.get("status") != "ok" and status == "ok":
        status = "partial"

    result = {
        "case_id": case_profile.get("case_id"),
        "status": status,
        "summary": _summary(plan, qa, {**render_info, "template_mode": manifest.get("mode")}),
        "deliverables": deliverables,
        "slides": slides,
        "sources": _sources(case_profile),
        "uncertainties": uncertainties,
        "changes": _changes(case_profile, manifest),
        "runtime": {
            "renderer": render_info.get("backend"),
            "render_status": render_info.get("status"),
            "pdf_pages": render_info.get("pages"),
            "preview_dpi": render_info.get("dpi"),
            "slide_width_emu": manifest.get("slide_width"),
            "slide_height_emu": manifest.get("slide_height"),
            "template_mode": manifest.get("mode"),
            "generated_at": now_iso(),
        },
        "qa_summary": qa.get("summary"),
        "slide_count": manifest.get("slide_count"),
    }
    # Preserve every field the case declares in output_contract.
    for k, v in (contract.items() if isinstance(contract, dict) else []):
        if k not in result:
            result[k] = v

    write_json(out_dir / "result.json", result)
    (out_dir / "notes.md").write_text(notes_markdown(plan, evidence_map, manifest), encoding="utf-8")
    (out_dir / "reproduce.md").write_text(
        _reproduce_md(case_profile, manifest, qa, render_info, out_dir), encoding="utf-8")
    return result


def _summary(plan, qa, render_info):
    meta = plan.get("meta", {})
    basis = "on the supplied template" if render_info.get("template_mode", "template") == "template" else "on a default presentation (no template supplied)"
    parts = [
        f"{len(plan.get('slides', []))} editable slides built {basis}",
        f"{qa.get('summary', {}).get('pass', 0)} checks passed / {qa.get('summary', {}).get('warn', 0)} warnings / {qa.get('summary', {}).get('fail', 0)} failures",
    ]
    if render_info.get("status") == "ok":
        parts.append(f"rendered with {render_info.get('backend')}")
    else:
        parts.append("render unavailable")
    return "; ".join(parts) + "."


def _reproduce_md(case_profile, manifest, qa, render_info, out_dir):
    """A short record that lets someone else re-run this exact case."""
    import platform

    lines = ["# Reproduce this deck", ""]
    lines.append(f"- case id: `{case_profile.get('case_id')}`")
    lines.append(f"- generated: {now_iso()}")
    lines.append(f"- template mode: `{manifest.get('mode')}`")
    lines.append(f"- slides: {manifest.get('slide_count')}")
    lines.append(f"- renderer: `{render_info.get('backend')}` ({render_info.get('status')})")
    lines.append(f"- python: {platform.python_version()} on {platform.system()}")
    lines += ["", "## Sources", ""]
    for s in _sources(case_profile):
        lines.append(f"- {s['kind']}: `{s['path']}` sha256 `{(s.get('sha256') or '')[:16]}`")
    dirs = list(dict.fromkeys(case_profile.get("input_dirs") or []))
    inputs = " ".join(f"--input {d}" for d in dirs)
    lines += ["", "## Commands", "", "```bash",
              "python /skills/weekly-skill/scripts/deck.py all \\",
              f"  --case {case_profile.get('case_json')} {inputs} \\",
              f"  --work <work> --out {out_dir}", "```", ""]
    lines += ["## What to check", ""]
    for c in qa.get("checks", []):
        lines.append(f"- `{c['id']}`: {c['status']} — {c['detail']}")
    lines += ["", "A second run from the same inputs should reproduce the same slide count,",
              "the same layout choice per slide and the same QA statuses; the PDF is a",
              "rendering of the pptx, not a separate artefact."]
    return "\n".join(lines) + "\n"


def _sources(case_profile):
    src = []
    t = case_profile.get("template")
    if t:
        src.append({"kind": "template", "path": t["path"], "sha256": sha256_file(Path(t["path"])) if Path(t["path"]).exists() else None})
    for p in case_profile.get("papers", []):
        src.append({"kind": "paper", "path": p["path"], "sha256": sha256_file(Path(p["path"])) if Path(p["path"]).exists() else None})
    for f in case_profile.get("figures", []):
        src.append({"kind": "figure", "path": f, "sha256": sha256_file(Path(f)) if Path(f).exists() else None})
    return src


def _changes(case_profile, manifest):
    changes = [
        {"action": "template_inheritance", "detail": f"removed {manifest.get('removed_existing_slides', 0)} existing slide(s); every new slide added through a template layout"},
        {"action": "evidence_embedding", "detail": "source locators written into alt text and speaker notes"},
    ]
    for w in manifest.get("warnings", []):
        changes.append({"action": "fit_adjustment", "detail": w})
    return changes
