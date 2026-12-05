"""Self-test: build the synthetic fixture end to end and assert the contract.

Run from anywhere:  python examples/regression.py [--keep]

It exercises the public entry point (deck.py all) on a fixture created by
make_demo.py, then checks the artefacts a reviewer would check. Exit code 0
means the pipeline still meets its own contract; 1 means a regression.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECK = HERE.parent / "scripts" / "deck.py"


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="keep the temporary run directory")
    ap.add_argument("--slides", type=int, default=9)
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="deck-regression-"))
    case, work, out = tmp / "case", tmp / "work", tmp / "out"
    try:
        r = run([sys.executable, str(HERE / "make_demo.py"), "--out", str(case)])
        if r.returncode != 0:
            print("make_demo failed:\n", r.stdout[-800:], r.stderr[-800:])
            return 1
        r = run([sys.executable, str(DECK), "all", "--case", str(case / "case.json"),
                 "--input", str(case), "--work", str(work), "--out", str(out)])
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        qa = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))

        checks = []

        def check(name, ok, detail=""):
            checks.append((name, ok, detail))

        check("exit_code", r.returncode in (0, 2), f"deck.py all exited {r.returncode}")
        check("status", result.get("status") in ("ok", "partial"), result.get("status", ""))
        check("slide_count", result.get("slide_count") == args.slides, f"{result.get('slide_count')} slides")
        check("no_failed_check", qa["summary"]["fail"] == 0, json.dumps(qa["summary"]))
        for name in ("deck.pptx", "deck.pdf", "result.json", "evidence_map.json", "notes.md"):
            check(f"file:{name}", (out / name).exists())
        check("previews", len(result["deliverables"].get("previews") or []) == args.slides,
              f"{len(result['deliverables'].get('previews') or [])} previews")
        check("notes_everywhere", all(s.get("notes_chars", 0) >= 20 for s in result["slides"]))
        by_id = {c["id"]: c["status"] for c in qa["checks"]}
        for cid in ("layout.inheritance", "evidence.coverage", "numbers.grounded", "pdf.text_agreement"):
            check(cid, by_id.get(cid) == "pass", by_id.get(cid, "missing"))
        check("template_mode", result["runtime"].get("template_mode") == "template",
              str(result["runtime"].get("template_mode")))

        width = max(len(n) for n, _, _ in checks)
        bad = 0
        for name, ok, detail in checks:
            print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {detail}")
            bad += 0 if ok else 1
        print(f"\n{len(checks) - bad}/{len(checks)} checks passed")
        return 0 if bad == 0 else 1
    finally:
        if args.keep:
            print("kept:", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
