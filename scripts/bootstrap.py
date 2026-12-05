"""Check (and, when the image allows it, install) the two hard dependencies.

python-pptx is the only non-stdlib requirement for building the deck; Pillow is
used for image size and ink-coverage checks. Both are optional at inspection
time and required at build time. This script never touches the network unless
`--install` is passed explicitly.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

REQUIRED = [("pptx", "python-pptx>=0.6.21"), ("PIL", "Pillow>=9")]


def probe():
    out = {}
    for mod, spec in REQUIRED:
        try:
            m = __import__(mod)
            out[mod] = {"ok": True, "version": getattr(m, "__version__", "unknown"), "spec": spec}
        except Exception as exc:
            out[mod] = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "spec": spec}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true", help="pip install missing packages")
    ap.add_argument("--target", default=None, help="install into this directory (adds it to sys.path)")
    args = ap.parse_args()

    state = probe()
    if args.install:
        missing = [v["spec"] for k, v in state.items() if not v["ok"]]
        if missing:
            cmd = [sys.executable, "-m", "pip", "install", "--no-input", "--disable-pip-version-check"]
            if args.target:
                cmd += ["--target", args.target]
            cmd += missing
            proc = subprocess.run(cmd, capture_output=True, text=True)
            state["install"] = {"cmd": cmd, "code": proc.returncode,
                                "stderr": proc.stderr[-800:]}
            state.update(probe())
    ok = all(v["ok"] for k, v in state.items() if isinstance(v, dict) and "ok" in v)
    print(json.dumps({"ok": ok, "packages": state, "python": sys.version.split()[0]}, indent=2))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
