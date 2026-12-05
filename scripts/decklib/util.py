"""Shared helpers for the academic-slide-deck pipeline.

Pure standard library; no third-party imports at module load time so that
`deck.py inspect` still works in a bare Python runtime.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EMU_PER_INCH = 914400
EMU_PER_PT = 12700


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except Exception:
        return default


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def append_log(path: Path, event: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {"ts": now_iso(), **event}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd, timeout=300, cwd=None, env=None):
    """Run a command, never raising on nonzero. Returns dict."""
    try:
        proc = subprocess.run(
            [str(c) for c in cmd],
            capture_output=True,
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        return {
            "ok": proc.returncode == 0,
            "code": proc.returncode,
            "stdout": proc.stdout.decode("utf-8", "replace"),
            "stderr": proc.stderr.decode("utf-8", "replace"),
            "cmd": [str(c) for c in cmd],
        }
    except FileNotFoundError:
        return {"ok": False, "code": 127, "stdout": "", "stderr": "not found", "cmd": [str(c) for c in cmd]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": 124, "stdout": "", "stderr": "timeout", "cmd": [str(c) for c in cmd]}


COMMON_BIN_DIRS = [
    "/usr/bin", "/usr/local/bin", "/opt/libreoffice/program", "/usr/lib/libreoffice/program",
    "/snap/bin", "/Applications/LibreOffice.app/Contents/MacOS",
    r"C:\Program Files\LibreOffice\program",
    r"C:\Program Files (x86)\LibreOffice\program",
]


def find_executable(names, extra_dirs=None):
    if isinstance(names, str):
        names = [names]
    for name in names:
        hit = shutil.which(name)
        if hit:
            return hit
    dirs = list(COMMON_BIN_DIRS) + list(extra_dirs or [])
    exe_suffixes = [".exe", ".cmd", ".bat", ""] if os.name == "nt" else [""]
    for d in dirs:
        for name in names:
            for suf in exe_suffixes:
                p = Path(d) / (name + suf)
                if p.exists():
                    return str(p)
    return None


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0x3040 <= o <= 0x30FF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


_SENT_SPLIT = re.compile(r"(?<=[。！？!?])\s*|(?<=[.])\s+(?=[A-Z0-9(])")


def split_sentences(text: str):
    text = norm_ws(text)
    if not text:
        return []
    parts = [p.strip() for p in _SENT_SPLIT.split(text) if p and p.strip()]
    return [p for p in parts if len(p) > 1]


def truncate(text: str, limit: int) -> str:
    text = norm_ws(text)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    for sep in ("。", "；", ". ", "; ", "，", ", "):
        idx = cut.rfind(sep)
        if idx >= limit * 0.55:
            return cut[: idx + len(sep)].strip()
    return cut.rstrip() + "…"


def safe_rel(path, root) -> str:
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except Exception:
        return str(path)


def ensure_dir(path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def total_size(files) -> int:
    return sum(Path(f).stat().st_size for f in files if Path(f).exists())
