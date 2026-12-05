"""Command-line entry point for the academic-slide-deck skill.

Stages are idempotent and can be run separately, which keeps a failed run
recoverable: `inspect` never needs a renderer, `build` never needs a PDF, and
`render`/`verify` can be retried without rebuilding.

    python scripts/deck.py all      --case /input/case.json --input /input --work /app/work --out /app/output
    python scripts/deck.py inspect  --case ... --work ...
    python scripts/deck.py digest   --work ...
    python scripts/deck.py draft    --work ... [--slides 10]
    python scripts/deck.py build    --work ... --out ...
    python scripts/deck.py render   --out ...
    python scripts/deck.py verify   --work ... --out ...
    python scripts/deck.py result   --work ... --out ...
    python scripts/deck.py doctor
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from decklib import build as build_mod          # noqa: E402
from decklib import case_io, paper, plan as plan_mod, render as render_mod, result as result_mod, template as tpl_mod, verify as verify_mod  # noqa: E402
from decklib.util import append_log, ensure_dir, read_json, write_json  # noqa: E402

DEFAULT_INPUTS = ["/input", "input"]


def _paths(args, create_work=True, need_out=True):
    work = Path(args.work).resolve()
    out = Path(args.out).resolve()
    if create_work:
        ensure_dir(work)
    if need_out:
        ensure_dir(out)
    return work, out


def _state_load(work):
    return read_json(work / "state.json", default={}) or {}


def _state_save(work, **kw):
    st = _state_load(work)
    st.update({k: (str(v) if isinstance(v, Path) else v) for k, v in kw.items()})
    write_json(work / "state.json", st)
    return st


def _print(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    return code


def cmd_inspect(args):
    work, _ = _paths(args, need_out=False)
    inputs = args.input or [d for d in DEFAULT_INPUTS if Path(d).exists()]
    profile = case_io.prepare(Path(args.case).resolve(), inputs, work)
    _state_save(work, case=str(Path(args.case).resolve()), inputs=inputs)
    append_log(work / "run_log.jsonl", {"stage": "inspect", "case_id": profile["case_id"],
                                        "template": (profile.get("template") or {}).get("path"),
                                        "papers": [p["path"] for p in profile.get("papers", [])]})
    brief = {
        "case_id": profile["case_id"],
        "template": (profile.get("template") or {}).get("path"),
        "template_slides": (profile.get("template") or {}).get("slide_count"),
        "starting_deck": (profile.get("starting_deck") or {}).get("path"),
        "papers": [p["path"] for p in profile.get("papers", [])],
        "figures": profile.get("figures", [])[:20],
        "constraints": profile.get("constraints", {}),
        "output_contract": profile.get("output_contract", {}),
        "warnings": profile.get("warnings", []),
    }
    return _print(brief, 0 if profile.get("papers") else 2)


def cmd_digest(args):
    work, _ = _paths(args, need_out=False)
    profile = read_json(work / "case_profile.json")
    if not profile:
        return _print({"error": "run `inspect` first"}, 1)
    if not profile.get("papers"):
        write_json(work / "paper_digest.json", {"page_count": 0, "sections": [], "captions": [], "numbers": [], "limitations": []})
        (work / "paper_digest.md").write_text("# Paper digest\n\nNo paper input found.\n", encoding="utf-8")
        return _print({"error": "no paper found", "status": "partial"}, 2)
    d = paper.build(Path(profile["papers"][0]["path"]), work)
    append_log(work / "run_log.jsonl", {"stage": "digest", "pages": d["page_count"], "sections": len(d["sections"]),
                                        "captions": len(d["captions"]), "method": d["method"]})
    return _print({"pages": d["page_count"], "sections": [s["heading"] for s in d["sections"]][:25],
                   "captions": len(d["captions"]), "numbers": len(d["numbers"]),
                   "limitations": len(d["limitations"]), "method": d["method"]},
                  0 if d["page_count"] else 2)


def cmd_draft(args):
    work, _ = _paths(args, need_out=False)
    profile = read_json(work / "case_profile.json")
    digest = read_json(work / "paper_digest.json", default={}) or {}
    if not profile:
        return _print({"error": "run `inspect` first"}, 1)
    p = plan_mod.draft(digest, profile, target_slides=args.slides)
    plan_mod.save(p, work / "deck_plan.json")
    append_log(work / "run_log.jsonl", {"stage": "draft", "slides": len(p["slides"])})
    return _print({"slides": len(p["slides"]), "titles": [s["title"] for s in p["slides"]]}, 0)


def _build_options(work, args):
    profile = read_json(work / "case_profile.json") or {}
    dirs = []
    for d in [profile.get("case_json")] + [p.get("path") for p in profile.get("papers", [])] + (profile.get("input_dirs") or []):
        if d:
            dirs.append(str(Path(d).resolve().parent if Path(d).is_file() else Path(d).resolve()))
    mode = str((profile.get("constraints") or {}).get("mode", "")).lower()
    keep = bool(getattr(args, "keep_existing", False)) or mode in ("adapt", "edit", "revise", "缂栬緫", "鏀瑰啓")
    return {"keep_existing": keep, "media_dirs": dirs}


def cmd_build(args):
    work, out = _paths(args)
    profile = read_json(work / "case_profile.json")
    info = read_json(work / "template_map.json")
    plan = read_json(work / "deck_plan.json")
    if not plan:
        return _print({"error": "no deck_plan.json; run `draft` or author one"}, 1)
    if info is None:
        tpl_path = (profile or {}).get("template", {}).get("path") if profile else None
        if tpl_path and Path(tpl_path).exists():
            info = tpl_mod.inspect(Path(tpl_path))
        else:
            info = {"path": None, "layouts": _default_layouts(), "slide_width": 12192000, "slide_height": 6858000,
                    "theme": {}, "masters": [{"name": "default"}], "existing_slides": 0}
        info = tpl_mod.summarize(info, work / "template_map.json")
    ok, ver = tpl_mod.ensure_pptx()
    if not ok:
        _emit_partial(work, out, args, reason=f"python-pptx missing ({ver})")
        return _print({"error": "python-pptx missing", "detail": ver,
                       "fix": "python -m pip install python-pptx  (or run scripts/bootstrap.py)"}, 3)
    deck_path = out / args.deck_name
    manifest, emap = build_mod.build(plan, info, deck_path, work, options=_build_options(work, args))
    write_json(work / "deck_manifest.json", manifest)
    write_json(out / "evidence_map.json", emap)
    append_log(work / "run_log.jsonl", {"stage": "build", "deck": str(deck_path), "slides": manifest["slide_count"],
                                        "warnings": len(manifest["warnings"])})
    return _print({"deck": str(deck_path), "slides": manifest["slide_count"],
                   "layouts": {k: v["name"] for k, v in manifest["role_layouts"].items()},
                   "warnings": manifest["warnings"]}, 0)


def _default_layouts():
    """Layouts of python-pptx's built-in 4:3 template, remapped for 16:9 use."""
    names = ["Title Slide", "Title and Content", "Section Header", "Two Content", "Comparison",
             "Title Only", "Blank", "Content with Caption", "Picture with Caption"]
    return [{"index": i, "name": n, "master": "default", "placeholders": [], "types": [], "shape_count": 0}
            for i, n in enumerate(names)]


def cmd_render(args):
    _, out = _paths(args, create_work=False)
    deck = out / args.deck_name
    if not deck.exists():
        return _print({"error": f"deck not found: {deck}"}, 1)
    info = render_mod.render(deck, out, dpi=args.dpi)
    write_json(out / "render.json", info)
    append_log(out / "run_log.jsonl", {"stage": "render", "status": info.get("status"), "backend": info.get("backend")})
    return _print({k: info.get(k) for k in ("status", "backend", "pdf", "pages", "previews", "error")},
                  0 if info.get("status") == "ok" else 2)


def _source_text(work):
    d = read_json(Path(work) / "paper_digest.json", default={}) or {}
    parts = []
    for sec in d.get("sections", []) or []:
        parts.extend(sec.get("sentences", []) or [])
    for c in d.get("captions", []) or []:
        parts.append(c.get("text", "") or "")
    return "\n".join(parts)


def cmd_verify(args):
    work, out = _paths(args, create_work=False)
    profile = read_json(work / "case_profile.json") or {}
    manifest = read_json(work / "deck_manifest.json") or {}
    emap = read_json(out / "evidence_map.json", default=[]) or []
    plan = read_json(work / "deck_plan.json") or {}
    rinfo = read_json(out / "render.json", default={}) or {}
    deck = out / (rinfo.get("deck") or args.deck_name)
    if not deck.exists():
        deck = out / args.deck_name
    qa = verify_mod.verify(deck, Path(rinfo["pdf"]) if rinfo.get("pdf") else None, manifest, emap, plan,
                           previews=rinfo.get("previews", []), source_text=_source_text(work))
    write_json(out / "qa_report.json", qa)
    append_log(work / "run_log.jsonl", {"stage": "verify", "status": qa["status"], **qa["summary"]})
    return _print({"status": qa["status"], "summary": qa["summary"],
                   "checks": [{"id": c["id"], "status": c["status"]} for c in qa["checks"]]},
                  0 if qa["status"] == "ok" else 2)


def cmd_result(args):
    work, out = _paths(args, create_work=False)
    profile = read_json(work / "case_profile.json") or {}
    profile["_work"] = str(work)
    manifest = read_json(work / "deck_manifest.json") or {}
    emap = read_json(out / "evidence_map.json", default=[]) or []
    plan = read_json(work / "deck_plan.json") or {}
    qa = read_json(out / "qa_report.json", default={"status": "partial", "checks": [], "summary": {}}) or {}
    rinfo = read_json(out / "render.json", default={}) or {}
    res = result_mod.assemble(profile, plan, manifest, emap, qa, rinfo, out, deck_name=args.deck_name)
    append_log(work / "run_log.jsonl", {"stage": "result", "status": res["status"]})
    return _print({"result": str(out / "result.json"), "status": res["status"], "summary": res["summary"]},
                  0 if res["status"] == "ok" else 2)


def cmd_all(args):
    work, out = _paths(args)
    steps = []

    def step(name, fn):
        try:
            rc = fn()
        except Exception as exc:
            rc = 1
            steps.append({"stage": name, "exit": rc, "error": f"{type(exc).__name__}: {exc}"})
            return rc
        steps.append({"stage": name, "exit": rc})
        return rc

    if step("inspect", lambda: cmd_inspect_quiet(args, work)) != 0:
        _emit_partial(work, out, args)
        return _print({"steps": steps, "status": "failed", "error": "inspect found neither a template nor a paper"}, 1)

    step("digest", lambda: cmd_digest_quiet(args, work))
    step("draft", lambda: _draft_quiet(args, work))
    if step("build", lambda: _build_quiet(args, work, out)) != 0:
        _emit_partial(work, out, args, reason=steps[-1].get("error") or "deck build failed")
        return _print({"steps": steps, "status": "partial"}, 2)
    step("render", lambda: _render_quiet(args, out))
    step("verify", lambda: _verify_quiet(args, work, out))
    step("result", lambda: _result_quiet(args, work, out))
    res = read_json(out / "result.json", default={}) or {}
    return _print({"steps": steps, "status": res.get("status"),
                   "result": str(out / "result.json"),
                   "summary": res.get("summary")},
                  0 if res.get("status") == "ok" else 2)


def _draft_quiet(args, work):
    profile = read_json(work / "case_profile.json") or {}
    digest = read_json(work / "paper_digest.json", default={}) or {}
    plan_mod.save(plan_mod.draft(digest, profile, args.slides), work / "deck_plan.json")
    return 0


# quiet wrappers reuse the same code without printing JSON
def cmd_inspect_quiet(args, work):
    inputs = args.input or [d for d in DEFAULT_INPUTS if Path(d).exists()]
    profile = case_io.prepare(Path(args.case).resolve(), inputs, work)
    _state_save(work, case=str(Path(args.case).resolve()), inputs=inputs)
    if not profile.get("template") and not profile.get("papers"):
        return 1
    if profile.get("template"):
        try:
            info = tpl_mod.inspect(Path(profile["template"]["path"]))
            tpl_mod.summarize(info, work / "template_map.json")
        except Exception as exc:
            # inspection must not depend on python-pptx: digest/build can still run
            profile.setdefault("warnings", []).append(f"template inspection failed: {type(exc).__name__}: {exc}")
            write_json(work / "case_profile.json", profile)
    return 0


def cmd_digest_quiet(args, work):
    profile = read_json(work / "case_profile.json") or {}
    if profile.get("papers"):
        paper.build(Path(profile["papers"][0]["path"]), work)
    else:
        write_json(work / "paper_digest.json", {"page_count": 0, "sections": [], "captions": [], "numbers": [], "limitations": []})
        (work / "paper_digest.md").write_text("# Paper digest\n\nNo paper input found.\n", encoding="utf-8")
    return 0


def _build_quiet(args, work, out):
    ok, ver = tpl_mod.ensure_pptx()
    if not ok:
        raise RuntimeError(f"python-pptx missing: {ver}")
    info = read_json(work / "template_map.json")
    plan = read_json(work / "deck_plan.json")
    if not plan:
        return 1
    if info is None:
        info = {"path": None, "layouts": _default_layouts(), "slide_width": 12192000, "slide_height": 6858000,
                "theme": {}, "masters": [{"name": "default"}], "existing_slides": 0}
        info = tpl_mod.summarize(info, work / "template_map.json")
    deck_path = out / args.deck_name
    manifest, emap = build_mod.build(plan, info, deck_path, work, options=_build_options(work, args))
    write_json(work / "deck_manifest.json", manifest)
    write_json(out / "evidence_map.json", emap)
    return 0


def _render_quiet(args, out):
    info = render_mod.render(out / args.deck_name, out, dpi=args.dpi)
    info["deck"] = args.deck_name
    write_json(out / "render.json", info)
    return 0


def _verify_quiet(args, work, out):
    profile = read_json(work / "case_profile.json") or {}
    manifest = read_json(work / "deck_manifest.json") or {}
    emap = read_json(out / "evidence_map.json", default=[]) or []
    plan = read_json(work / "deck_plan.json") or {}
    rinfo = read_json(out / "render.json", default={}) or {}
    qa = verify_mod.verify(out / args.deck_name, Path(rinfo["pdf"]) if rinfo.get("pdf") else None,
                           manifest, emap, plan, previews=rinfo.get("previews", []),
                           source_text=_source_text(work))
    write_json(out / "qa_report.json", qa)
    return 0


def _result_quiet(args, work, out):
    profile = read_json(work / "case_profile.json") or {}
    profile["_work"] = str(work)
    manifest = read_json(work / "deck_manifest.json") or {}
    emap = read_json(out / "evidence_map.json", default=[]) or []
    plan = read_json(work / "deck_plan.json") or {}
    qa = read_json(out / "qa_report.json", default={"status": "partial", "checks": [], "summary": {}}) or {}
    rinfo = read_json(out / "render.json", default={}) or {}
    result_mod.assemble(profile, plan, manifest, emap, qa, rinfo, out, deck_name=args.deck_name)
    return 0


def _emit_partial(work, out, args, reason=None):
    plan = read_json(work / "deck_plan.json") or {}
    reason = reason or "deck build failed"
    (out / "PARTIAL.md").write_text(
        "# Partial result\n\n"
        f"The editable deck could not be built: {reason}.\n\n"
        "The plan, evidence map and paper digest are intact.\n"
        f"- plan: {work / 'deck_plan.json'}\n- digest: {work / 'paper_digest.md'}\n"
        "- fix: check `python scripts/deck.py doctor` and the build error above.\n",
        encoding="utf-8")
    write_json(out / "result.json", {
        "case_id": (read_json(work / "case_profile.json") or {}).get("case_id"),
        "status": "partial",
        "summary": f"Deck build failed: {reason}.",
        "deliverables": {"deck": None, "plan": str(work / "deck_plan.json")},
        "uncertainties": [{"kind": "build", "detail": reason}],
    })


def cmd_doctor(args):
    ok, ver = tpl_mod.ensure_pptx()
    exe = {
        "python": sys.version.split()[0],
        "pdftotext": render_mod.find_executable(["pdftotext", "pdftotext.exe"]),
        "pdftoppm": render_mod.find_executable(["pdftoppm", "pdftoppm.exe"]),
        "pdfinfo": render_mod.find_executable(["pdfinfo", "pdfinfo.exe"]),
        "pdffonts": render_mod.find_executable(["pdffonts", "pdffonts.exe"]),
        "soffice": render_mod.find_executable(["soffice", "soffice.exe", "libreoffice"]),
        "python-pptx": ver if ok else None,
    }
    cjk = build_mod._choose_cjk_font()
    return _print({"tools": exe, "cjk_font": cjk,
                   "ready": bool(ok and exe["pdftotext"]),
                   "render_ready": bool(exe["soffice"])}, 0 if ok else 2)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="deck.py", description="Editable academic deck from a paper + template")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, need_case=False):
        if need_case:
            p.add_argument("--case", default="/input/case.json")
        p.add_argument("--input", action="append", help="extra input directory (repeatable)")
        p.add_argument("--work", default="/app/work")
        p.add_argument("--out", default="/app/output")
        p.add_argument("--deck-name", default="deck.pptx")
        p.add_argument("--dpi", type=int, default=110)
        p.add_argument("--slides", type=int, default=None)
        p.add_argument("--keep-existing", action="store_true")

    for name in ("inspect", "digest", "draft", "build", "render", "verify", "result", "all"):
        p = sub.add_parser(name)
        common(p, need_case=(name in ("inspect", "all")))
    sub.add_parser("doctor")

    args = ap.parse_args(argv)
    fn = {
        "inspect": cmd_inspect, "digest": cmd_digest, "draft": cmd_draft, "build": cmd_build,
        "render": cmd_render, "verify": cmd_verify, "result": cmd_result, "all": cmd_all,
        "doctor": cmd_doctor,
    }[args.cmd]
    try:
        return fn(args)
    except Exception as exc:
        import traceback
        tb = traceback.format_exc()
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}", "traceback": tb.splitlines()[-6:]}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())


