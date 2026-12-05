"""Export the deck to PDF/PNG with a real renderer, and record which one was used.

Order: LibreOffice headless (default on the evaluation image), PowerPoint COM on
Windows, then no renderer. A missing renderer is reported honestly; it is never
faked with a hand-drawn preview.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

from .util import ensure_dir, find_executable, now_iso, run_cmd, sha256_file


def _soffice():
    return find_executable(["soffice", "soffice.exe", "libreoffice"])


def soffice_to_pdf(pptx: Path, out_dir: Path, timeout=420):
    exe = _soffice()
    if not exe:
        return {"ok": False, "backend": "libreoffice", "error": "soffice not found"}
    profile = Path(tempfile.mkdtemp(prefix="lo-profile-"))
    uri = profile.as_uri()
    cmd = [exe, f"-env:UserInstallation={uri}", "--headless", "--norestore",
           "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(out_dir), str(pptx)]
    res = run_cmd(cmd, timeout=timeout)
    pdf = Path(out_dir) / (Path(pptx).stem + ".pdf")
    if pdf.exists() and pdf.stat().st_size > 0:
        return {"ok": True, "backend": "libreoffice", "pdf": str(pdf), "cmd": res["cmd"],
                "stderr": res["stderr"][-800:]}
    return {"ok": False, "backend": "libreoffice", "error": (res["stderr"] or res["stdout"])[-800:],
            "cmd": res["cmd"]}


def powerpoint_to_pdf(pptx: Path, out_dir: Path, timeout=300):
    if os.name != "nt":
        return {"ok": False, "backend": "powerpoint-com", "error": "not Windows"}
    ps = (
        "$ErrorActionPreference='Stop';"
        "$ppt=New-Object -ComObject PowerPoint.Application;"
        f"$p=$ppt.Presentations.Open('{Path(pptx).resolve()}', $true, $false, $false);"
        f"$p.SaveAs('{str((Path(out_dir) / (Path(pptx).stem + '.pdf')).resolve())}', 32);"
        "$p.Close();$ppt.Quit();"
    )
    res = run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=timeout)
    pdf = Path(out_dir) / (Path(pptx).stem + ".pdf")
    if pdf.exists() and pdf.stat().st_size > 0:
        return {"ok": True, "backend": "powerpoint-com", "pdf": str(pdf), "stderr": res["stderr"][-500:]}
    return {"ok": False, "backend": "powerpoint-com", "error": (res["stderr"] or res["stdout"])[-800:]}


def pdf_pages(pdf: Path) -> int:
    exe = find_executable(["pdfinfo", "pdfinfo.exe"])
    if exe:
        res = run_cmd([exe, str(pdf)], timeout=60)
        m = re.search(r"Pages:\s+(\d+)", res["stdout"])
        if m:
            return int(m.group(1))
    try:
        data = Path(pdf).read_bytes()
        return len(re.findall(rb"/Type\s*/Page[^s]", data))
    except Exception:
        return 0


def pdf_fonts(pdf: Path):
    exe = find_executable(["pdffonts", "pdffonts.exe"])
    if not exe:
        return {"available": False, "fonts": []}
    res = run_cmd([exe, str(pdf)], timeout=60)
    lines = [l for l in res["stdout"].splitlines() if l.strip()]
    fonts = []
    for line in lines[2:]:
        parts = re.split(r"\s{2,}", line.strip())
        if len(parts) >= 5:
            fonts.append({"name": parts[0], "type": parts[1], "embedded": parts[-4], "subset": parts[-3]})
    return {"available": True, "fonts": fonts}


def to_png(pdf: Path, out_dir: Path, dpi=110, timeout=300):
    exe = find_executable(["pdftoppm", "pdftoppm.exe"])
    if not exe:
        return {"ok": False, "error": "pdftoppm not found", "files": []}
    ensure_dir(out_dir)
    # a shorter deck must not inherit the previous run's pages
    for old in Path(out_dir).glob("slide-*.png"):
        old.unlink()
    prefix = Path(out_dir) / "slide"
    res = run_cmd([exe, "-png", "-r", str(dpi), str(pdf), str(prefix)], timeout=timeout)
    files = sorted(Path(out_dir).glob("slide-*.png"))
    renamed = []
    for f in files:
        m = re.search(r"slide-(\d+)\.png$", f.name)
        if m:
            target = Path(out_dir) / f"slide-{int(m.group(1)):02d}.png"
            if f != target:
                if target.exists():
                    target.unlink()
                f.rename(target)
            renamed.append(str(target))
    return {"ok": bool(renamed), "files": renamed, "stderr": res["stderr"][-400:]}


def render(pptx: Path, out_dir: Path, dpi=110):
    out_dir = ensure_dir(out_dir)
    pdf_dir = out_dir
    attempts = []
    for fn in (soffice_to_pdf, powerpoint_to_pdf):
        res = fn(Path(pptx), pdf_dir)
        attempts.append({k: v for k, v in res.items() if k != "cmd"})
        if res.get("ok"):
            pdf = Path(res["pdf"])
            pages = pdf_pages(pdf)
            png = to_png(pdf, out_dir / "preview", dpi=dpi)
            return {
                "status": "ok" if png.get("ok") else "pdf_only",
                "backend": res["backend"],
                "pdf": str(pdf),
                "pdf_sha256": sha256_file(pdf),
                "pages": pages,
                "previews": png.get("files", []),
                "preview_error": png.get("error"),
                "dpi": dpi,
                "attempts": attempts,
                "rendered_at": now_iso(),
            }
    return {
        "status": "unavailable",
        "backend": None,
        "pdf": None,
        "pages": 0,
        "previews": [],
        "attempts": attempts,
        "rendered_at": now_iso(),
        "error": "no Office renderer found (LibreOffice headless or PowerPoint COM)",
    }
