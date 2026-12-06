#!/usr/bin/env python3
"""End-to-end orchestrator for the paper-to-academic-slides skill.

This is the single runnable entry point the evaluator (or a human) can call.
Given a paper PDF, a template PPTX, and the agent-produced intermediate files
(outline.json, source-inventory.json, case-contract.json), it runs the full
deterministic pipeline and writes every deliverable plus a run log and a
characterization/version record.

Usage:
  python reproduce.py --pdf paper.pdf --template template.pptx \
      --case-contract case-contract.json --outline outline.json \
      --inventory source-inventory.json --work /app/work --out /app/output

If outline/inventory are missing, it falls back to an auto-generated minimal
outline from the PDF seed and reports status=partial honestly (never fabricates
a scientific narrative).

Outputs (under --out):
  deck.pptx, deck.pdf, previews/*.png, evidence-map.json, result.json,
  characterization.json, run.log
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent  # the skill root (where reproduce.py lives)
SKILL_DIR = HERE


def log(fp, msg):
    line = f"[{datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}] {msg}"
    print(line)
    fp.write(line + "\n")
    fp.flush()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_step(logfp, cmd, step_name):
    log(logfp, f"STEP {step_name}: {' '.join(map(str, cmd))}")
    try:
        proc = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=600)
    except FileNotFoundError as exc:
        log(logfp, f"STEP {step_name}: FAILED (not found: {exc})")
        return 127, "", str(exc)
    except subprocess.TimeoutExpired:
        log(logfp, f"STEP {step_name}: TIMEOUT")
        return 124, "", "timeout"
    log(logfp, f"STEP {step_name}: exit={proc.returncode}")
    if proc.stdout.strip():
        log(logfp, f"  stdout: {proc.stdout.strip()[-800:]}")
    if proc.stderr.strip():
        log(logfp, f"  stderr: {proc.stderr.strip()[-800:]}")
    return proc.returncode, proc.stdout, proc.stderr


def make_fallback_outline(inventory, case_id, slide_budget):
    pages = [{
        "index": 1, "role": "title",
        "claim": "Auto-fallback title (needs agent review)",
        "bullets": [],
        "evidence": [{"kind": "page", "ref": "p.1", "verbatim_anchor": "",
                      "location": "p.1", "is_data": False, "confidence": "unknown"}],
        "speaker_notes": {"transition": "", "emphasis": "auto-fallback outline; review before use",
                          "q_and_a": ""},
    }]
    for i, item in enumerate(inventory.get("items", [])[: max(1, (slide_budget or 8) - 2)]):
        pages.append({
            "index": len(pages) + 1, "role": "evidence",
            "claim": f"Evidence from {item.get('ref', 'unknown')}",
            "bullets": [item.get("context", "")[:120]],
            "evidence": [{
                "kind": item.get("kind", "figure"),
                "ref": item.get("ref", ""),
                "verbatim_anchor": item.get("context", "")[:120],
                "location": item.get("location", ""),
                "is_data": item.get("is_data", False),
                "confidence": item.get("confidence", "unknown"),
            }],
            "speaker_notes": {"transition": "", "emphasis": "", "q_and_a": ""},
        })
    pages.append({
        "index": len(pages) + 1, "role": "conclusion",
        "claim": "Auto-fallback conclusion (needs agent review)",
        "bullets": [], "evidence": [{"kind": "page", "ref": "p.1", "verbatim_anchor": "",
                                      "location": "p.1", "is_data": False, "confidence": "unknown"}],
        "speaker_notes": {"transition": "", "emphasis": "", "q_and_a": ""},
    })
    return {"case_id": case_id, "slide_budget": slide_budget,
            "narrative": {}, "pages": pages}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--case-contract", default=None)
    ap.add_argument("--outline", default=None)
    ap.add_argument("--inventory", default=None)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-slides", type=int, default=None)
    ap.add_argument("--figures", default=None)
    args = ap.parse_args(argv)

    work = Path(args.work)
    out = Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    runlog_path = out / "run.log"
    logfp = open(runlog_path, "w", encoding="utf-8")
    changes = []
    log(logfp, "reproduce.py start")

    def load_json_or_none(p):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            return None

    contract = load_json_or_none(args.case_contract) or {}
    case_id = contract.get("case_id") or "unknown"
    slide_budget = args.max_slides or contract.get("slide_budget") or 8

    # 1) source inventory (build if absent)
    inventory = load_json_or_none(args.inventory)
    if inventory is None:
        log(logfp, "inventory missing -> running extract_pdf.py seed")
        rc, _, _ = run_step(logfp, [
            sys.executable, str(SKILL_DIR / "scripts" / "extract_pdf.py"),
            "--pdf", args.pdf, "--work", str(work),
            "--out", str(work / "source-inventory-seed.json"),
        ], "extract_pdf")
        inventory = load_json_or_none(work / "source-inventory-seed.json") or {"items": []}
        (work / "source-inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) outline (deterministic heuristic draft if absent)
    outline = load_json_or_none(args.outline)
    if outline is None:
        log(logfp, "outline missing -> running draft_outline.py (deterministic heuristic)")
        rc, _, _ = run_step(logfp, [
            sys.executable, str(SKILL_DIR / "scripts" / "draft_outline.py"),
            "--inventory", str(work / "source-inventory.json"),
            "--paper-txt", str(work / "paper.txt"),
            "--case-id", case_id,
            "--max-slides", str(slide_budget),
            "--out", str(work / "outline.json"),
        ], "draft_outline")
        outline = load_json_or_none(work / "outline.json") or make_fallback_outline(inventory, case_id, slide_budget)
        changes.append({"action": "heuristic draft outline", "reason": "agent outline absent",
                        "artifact": "outline.json"})

    # 3) build deck
    rc, _, _ = run_step(logfp, [
        sys.executable, str(SKILL_DIR / "scripts" / "build_pptx.py"),
        "--outline", str(work / "outline.json"),
        "--template", args.template,
        "--inventory", str(work / "source-inventory.json"),
        "--budgets", str(SKILL_DIR / "assets" / "layout-budget.json"),
        "--out", str(out / "deck.pptx"),
        "--report", str(work / "placement-report.json"),
    ] + (["--figures", args.figures] if args.figures else []), "build_pptx")

    # 4) render
    rc, _, _ = run_step(logfp, [
        "bash", str(SKILL_DIR / "scripts" / "render_deck.sh"),
        str(out / "deck.pptx"), str(out),
    ], "render")

    # 5) verify
    verify_ok = False
    if (work / "source-inventory.json").is_file():
        rc, _, _ = run_step(logfp, [
            sys.executable, str(SKILL_DIR / "scripts" / "verify_deck.py"),
            "--outline", str(work / "outline.json"),
            "--inventory", str(work / "source-inventory.json"),
            "--budgets", str(SKILL_DIR / "assets" / "layout-budget.json"),
            "--placement", str(work / "placement-report.json"),
            "--previews", str(out / "previews"),
            "--out", str(work / "verification-report.json"),
        ], "verify")
        verify_ok = rc == 0

    # 6) finalize result.json + evidence-map.json
    (work / "change-log.json").write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding="utf-8")
    (work / "case-contract.json").write_text(json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8")
    run_step(logfp, [
        sys.executable, str(SKILL_DIR / "scripts" / "finalize.py"),
        "--case-contract", str(work / "case-contract.json"),
        "--outline", str(work / "outline.json"),
        "--inventory", str(work / "source-inventory.json"),
        "--verification", str(work / "verification-report.json"),
        "--outputs-dir", str(out),
        "--change-log", str(work / "change-log.json"),
        "--out", str(out / "result.json"),
        "--evidence-map-out", str(out / "evidence-map.json"),
    ], "finalize")

    # 7) characterization.json (version + file records)
    def tool_version(cmd):
        try:
            return subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0][:200]
        except Exception:
            return None

    files = {}
    for f in sorted(out.rglob("*")):
        if f.is_file() and f.name != "run.log":
            files[f.relative_to(out).as_posix()] = sha256_file(f)
    characterization = {
        "case_id": case_id,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "tools": {
            "soffice": tool_version("soffice") or tool_version("libreoffice"),
            "pdftoppm": tool_version("pdftoppm"),
            "pdftotext": tool_version("pdftotext"),
        },
        "source_files": {
            "paper": {"path": args.pdf, "sha256": sha256_file(Path(args.pdf)) if Path(args.pdf).is_file() else None},
            "template": {"path": args.template, "sha256": sha256_file(Path(args.template)) if Path(args.template).is_file() else None},
        },
        "generated_files": files,
        "status": "recorded",
    }
    (out / "characterization.json").write_text(json.dumps(characterization, ensure_ascii=False, indent=2), encoding="utf-8")
    log(logfp, "characterization.json written")

    # final status readback
    result = load_json_or_none(out / "result.json") or {}
    log(logfp, f"reproduce.py done; status={result.get('status')}")
    logfp.close()

    print(json.dumps({"case_id": case_id, "status": result.get("status"),
                      "outputs": str(out), "run_log": str(runlog_path)}, ensure_ascii=False))
    return 0 if result.get("status") in ("success", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
