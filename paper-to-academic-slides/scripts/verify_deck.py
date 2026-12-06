#!/usr/bin/env python3
"""Verify a paper-to-slides build before final result.json is written.

Checks (each emits PASS/FAIL/WARN into the report):
  1. outline.json structural contract: one claim per page, >=1 evidence per page,
     evidence fields (kind/ref/verbatim_anchor/location/is_data/confidence).
  2. Figure/table/equation reference cross-check: every evidence `ref` must exist
     in source-inventory.json (no invented or mismatched numbers).
  3. Text-budget check: page body text length vs assets/layout-budget.json
     (falls back to placement-report.json warnings).
  4. Rendered PNG edge check (optional, needs Pillow): detect non-background pixels
     near the slide edge, a coarse proxy for overflow/clipping.

Exit code: 0 = pass, 2 = hard failure, 1 = warnings only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

KINDS = {"figure", "table", "equation", "section", "data", "page"}
CONFIDENCE = {"high", "medium", "low", "unknown"}


def load_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def ref_key(ref: str) -> str:
    """Normalize a figure/table/equation reference for cross-checking."""
    s = re.sub(r"\s+", " ", (ref or "").strip().lower())
    s = re.sub(r"\s*\.\s*", ".", s)  # "Fig. 3" == "Fig . 3"
    return s


def check_outline(outline: dict) -> list:
    issues = []
    pages = outline.get("pages")
    if not isinstance(pages, list) or not pages:
        issues.append("FAIL: outline.pages is missing or empty")
        return issues
    for i, p in enumerate(pages, 1):
        tag = f"page {i}"
        if not isinstance(p.get("claim"), str) or not p["claim"].strip():
            issues.append(f"FAIL: {tag} missing claim")
        if not isinstance(p.get("bullets"), list):
            issues.append(f"WARN: {tag} missing bullets")
        ev = p.get("evidence")
        if not isinstance(ev, list) or not ev:
            issues.append(f"FAIL: {tag} missing evidence")
            continue
        for j, e in enumerate(ev, 1):
            etag = f"{tag} evidence[{j}]"
            if e.get("kind") not in KINDS:
                issues.append(f"WARN: {etag} unknown kind '{e.get('kind')}'")
            if not isinstance(e.get("ref"), str) or not e["ref"].strip():
                issues.append(f"FAIL: {etag} missing ref")
            if not isinstance(e.get("verbatim_anchor"), str) or not e["verbatim_anchor"].strip():
                issues.append(f"WARN: {etag} missing verbatim_anchor")
            if not isinstance(e.get("location"), str) or not e["location"].strip():
                issues.append(f"WARN: {etag} missing location")
            if "is_data" not in e:
                issues.append(f"FAIL: {etag} missing is_data (must be true/false)")
            if e.get("confidence") not in CONFIDENCE:
                issues.append(f"WARN: {etag} confidence '{e.get('confidence')}' not in {CONFIDENCE}")
    return issues


def check_refs(outline: dict, inventory: dict) -> list:
    issues = []
    # Build the set of known reference keys from the source inventory.
    known = set()
    for item in inventory.get("items", []):
        ref = item.get("ref")
        if ref:
            known.add(ref_key(ref))
        # also register bare number aliases like "fig. 3" -> "fig 3"
        m = re.match(r"^(fig(?:ure)?|table|eq(?:uation)?)\.?\s*(\d+[a-z]?)$", ref_key(ref))
        if m:
            known.add(f"{m.group(1).rstrip('.')} {m.group(2)}")
    if not known:
        issues.append("WARN: source-inventory has no reference items; cannot cross-check")

    for i, p in enumerate(outline.get("pages", []), 1):
        for j, e in enumerate(p.get("evidence", []), 1):
            kind = e.get("kind", "")
            rk = ref_key(e.get("ref", ""))
            if not rk:
                continue
            # figure/table/equation numbers are the highest-risk mismatch: hard-fail.
            if kind in {"figure", "table", "equation"}:
                hit = any(rk in k or k in rk for k in known)
                if not hit:
                    issues.append(f"FAIL: page {i} evidence[{j}] ref '{e.get('ref')}' not found in source inventory")
            elif kind == "section":
                hit = any(rk in k or k in rk for k in known)
                if not hit:
                    issues.append(f"WARN: page {i} evidence[{j}] section '{e.get('ref')}' not inventoried")
            # page/data references carry location + verbatim_anchor; not number-cross-checked.
    return issues


def check_budgets(outline: dict, budgets: dict, placement: dict | None) -> list:
    issues = []
    default = budgets.get("default", {}).get("body_chars", 600)

    def budget_for(role, layout_name):
        key = re.sub(r"[\s_\-]+", " ", (layout_name or "").strip().lower())
        for k, v in budgets.items():
            if k in key:
                return int(v.get("body_chars", default))
        rk = f"role:{role}"
        if rk in budgets:
            return int(budgets[rk].get("body_chars", default))
        return default

    for i, p in enumerate(outline.get("pages", []), 1):
        body = sum(len(b) for b in p.get("bullets", []))
        role = p.get("role", "evidence")
        layout_name = p.get("layout", "")
        if body > budget_for(role, layout_name):
            issues.append(f"WARN: page {i} body {body} chars exceeds budget for role '{role}'")
    # surface placement warnings too
    if placement:
        for w in placement.get("warnings", []):
            issues.append(f"WARN(placement): {w}")
    return issues


def check_png_edges(previews_dir: Path, margin_px: int = 8, min_ratio: float = 0.005) -> list:
    issues = []
    try:
        from PIL import Image  # optional
    except Exception:
        return ["WARN: Pillow not available; skipped PNG edge check"]
    if not previews_dir or not previews_dir.is_dir():
        return ["WARN: no previews dir; skipped PNG edge check"]
    for png in sorted(previews_dir.glob("*.png")):
        try:
            im = Image.open(png).convert("RGB")
        except Exception as exc:
            issues.append(f"WARN: cannot read {png.name}: {exc}")
            continue
        w, h = im.size
        px = im.load()
        # background = corner average
        corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
        bg = tuple(sum(c[k] for c in corners) // 4 for k in range(3))

        def is_bg(rgb, tol=24):
            return all(abs(rgb[k] - bg[k]) <= tol for k in range(3))

        hits = 0
        for x in range(w):
            for y in list(range(margin_px)) + list(range(h - margin_px, h)):
                if not is_bg(px[x, y]):
                    hits += 1
        for y in range(h):
            for x in list(range(margin_px)) + list(range(w - margin_px, w)):
                if not is_bg(px[x, y]):
                    hits += 1
        ratio = hits / (w * h)
        if ratio > min_ratio:
            issues.append(f"WARN: {png.name} has {ratio:.3%} non-background pixels in edge margin (possible overflow)")
    return issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--budgets", default=None)
    ap.add_argument("--placement", default=None)
    ap.add_argument("--previews", default=None)
    ap.add_argument("--out", required=True, help="verification report JSON")
    args = ap.parse_args(argv)

    outline = load_json(Path(args.outline))
    inventory = load_json(Path(args.inventory))
    budgets = load_json(Path(args.budgets)) if args.budgets and Path(args.budgets).is_file() else {}
    placement = load_json(Path(args.placement)) if args.placement and Path(args.placement).is_file() else None

    issues = []
    issues += check_outline(outline)
    issues += check_refs(outline, inventory)
    issues += check_budgets(outline, budgets, placement)
    issues += check_png_edges(Path(args.previews) if args.previews else None)

    hard = [i for i in issues if i.startswith("FAIL")]
    warns = [i for i in issues if i.startswith("WARN")]
    report = {
        "pass": len(hard) == 0,
        "hard_failures": hard,
        "warnings": warns,
        "checks": len(issues),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if hard:
        return 2
    if warns:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
