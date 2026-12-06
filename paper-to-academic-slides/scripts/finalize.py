#!/usr/bin/env python3
"""Assemble an honest result.json and evidence-map.json for a paper-to-slides case.

Reads the intermediate artifacts produced by the workflow and writes the final
outputs under /app/output. Never fabricates: status is derived from which files
actually exist, whether verification passed, and whether the case's
output_contract.required_artifacts are present.

Contract enforced here:
  * result.json always carries case_id, status, outputs, sources, uncertainty,
    change_log, errors;
  * every field in the case's output_contract (from case-contract.json) is
    spread into result.json's top level;
  * `required_artifacts` is checked against the files that actually exist
    (result.json / evidence-map.json are produced by this script and therefore
    always count as present); a genuinely missing artifact is recorded in
    `errors` and drives status to `partial`;
  * evidence-map.json is a page-level projection of outline evidence.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

STANDARD_FIELDS = {"case_id", "task_id", "status", "outputs", "summary",
                   "sources", "uncertainty", "change_log", "errors"}
SELF_PRODUCED = {"result.json", "evidence-map.json"}


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def discover_outputs(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    found = {}
    if (out_dir / "deck.pptx").is_file():
        found["deck_pptx"] = "deck.pptx"
    if (out_dir / "deck.pdf").is_file():
        found["deck_pdf"] = "deck.pdf"
    if (out_dir / "characterization.json").is_file():
        found["characterization"] = "characterization.json"
    if (out_dir / "run.log").is_file():
        found["run_log"] = "run.log"
    pdir = out_dir / "previews"
    if pdir.is_dir():
        previews = sorted(p.name for p in pdir.glob("*.png"))
        if previews:
            found["previews"] = [f"previews/{p}" for p in previews]
    return found


def known_artifact_names(outputs, extra_paths):
    names = set()
    for v in outputs.values():
        if isinstance(v, str):
            names.add(v)
        elif isinstance(v, list):
            names.update(v)
    for p in extra_paths:
        if p:
            names.add(Path(p).name)
    names.update(SELF_PRODUCED)
    return names


def build_evidence_map(case_id, task_id, outline):
    return {
        "case_id": case_id,
        **({"task_id": task_id} if task_id else {}),
        "pages": [
            {
                "slide_index": p.get("index"),
                "role": p.get("role"),
                "claim": p.get("claim", ""),
                "evidence": p.get("evidence", []),
            }
            for p in outline.get("pages", [])
        ],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case-contract", required=True)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--verification", default=None)
    ap.add_argument("--outputs-dir", required=True)
    ap.add_argument("--change-log", default=None)
    ap.add_argument("--out", required=True, help="result.json path")
    ap.add_argument("--evidence-map-out", required=True, help="evidence-map.json path")
    args = ap.parse_args(argv)

    contract = load_json(Path(args.case_contract), {}) or {}
    outline = load_json(Path(args.outline), {}) or {}
    inventory = load_json(Path(args.inventory), {}) or {}
    verification = load_json(Path(args.verification)) if args.verification else None
    change_log = load_json(Path(args.change_log)) if args.change_log and Path(args.change_log).is_file() else []

    case_id = contract.get("case_id") or outline.get("case_id") or "unknown"
    task_id = contract.get("task_id") or outline.get("task_id")
    output_contract = contract.get("output_contract") or {}

    outputs = discover_outputs(Path(args.outputs_dir))

    errors = []
    if not outputs.get("deck_pptx"):
        errors.append("deck.pptx missing")
    if not outputs.get("deck_pdf"):
        errors.append("deck.pdf missing (rendering failed or not run)")
    if not outputs.get("previews"):
        errors.append("no PNG previews rendered")
    if verification is not None and not verification.get("pass", False):
        errors.append("verification did not pass")

    # required_artifacts check (self-produced excluded; inputs counted by name).
    required = output_contract.get("required_artifacts") if isinstance(output_contract, dict) else None
    if isinstance(required, list):
        known = known_artifact_names(outputs, [args.outline, args.inventory, args.verification])
        for art in required:
            if not isinstance(art, str):
                continue
            if art in SELF_PRODUCED:
                continue
            if not any(art in name for name in known):
                errors.append(f"output_contract required_artifact missing: {art}")

    if not outputs.get("deck_pptx"):
        status = "failed"
    elif errors:
        status = "partial"
    else:
        status = "success"

    extra = {}
    if isinstance(output_contract, dict):
        for k, v in output_contract.items():
            if k in STANDARD_FIELDS:
                continue
            extra[k] = v

    result = {
        "case_id": case_id,
        **({"task_id": task_id} if task_id else {}),
        "status": status,
        "outputs": {
            "deck_pptx": outputs.get("deck_pptx"),
            "deck_pdf": outputs.get("deck_pdf"),
            "previews": outputs.get("previews", []),
            "characterization": outputs.get("characterization"),
            "run_log": outputs.get("run_log"),
            "evidence_map": "evidence-map.json",
            "outline": "outline.json",
            "source_inventory": "source-inventory.json",
            "verification_report": "verification-report.json",
        },
        "summary": {
            "page_count": len(outline.get("pages", [])),
            "slide_budget": contract.get("slide_budget") or outline.get("slide_budget"),
            "main_line": " -> ".join([
                outline.get("narrative", {}).get(k, "")
                for k in ("problem", "approach", "conclusion")
                if outline.get("narrative", {}).get(k)
            ]) or None,
        },
        "sources": [
            {"path": contract.get("paper_path") or inventory.get("paper_source", {}).get("path"),
             "kind": "paper", "role": "primary"},
            {"path": contract.get("template_path"),
             "kind": "template", "role": "template"},
        ],
        "uncertainty": outline.get("uncertainties", []) or [],
        "change_log": change_log,
        "errors": errors,
        **extra,
    }
    result["sources"] = [s for s in result["sources"] if s.get("path")]

    evidence_map = build_evidence_map(case_id, task_id, outline)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    em = Path(args.evidence_map_out)
    em.parent.mkdir(parents=True, exist_ok=True)
    with open(em, "w", encoding="utf-8") as fh:
        json.dump(evidence_map, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"case_id": case_id, "status": status, "errors": errors}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
