# Troubleshooting

Diagnose with `python scripts/deck.py doctor` first; it prints every tool path
and whether python-pptx imports.

## Exit codes

| Code | Meaning | Next step |
|-|-|-|
| 0 | stage complete | continue |
| 1 | stage failed (bad input, unreadable file) | read the JSON `error` and `traceback` tail |
| 2 | partial (no paper, no PDF, QA warn) | inspect `qa_report.json`, `PARTIAL.md` |
| 3 | python-pptx missing | `python scripts/bootstrap.py --install`, rebuild |

## Input problems

**`no .pptx template found`** — the deck is built on a default 16:9
presentation and `result.status` becomes `partial`. If the case contains a
starting deck with a non-standard extension, pass it via `--input`; the
inspector scans for `.pptx/.potx/.ppt`.

**`no paper document found`** — the plan is scaffold-only. Check that the PDF
is not inside a nested archive; `--input` can point at the extracted folder.

**`paper text could not be extracted`** — scanned PDF. The image has no OCR by
default; supply a text export (`.md`/`.txt`) next to the PDF and re-run
`inspect`.

**Wrong template chosen** — two decks scored similarly. Check
`case_profile.json` → `template.key`; an explicit key containing `template`
wins. Rename the file or add a `template` key pointing at the right path.

## Build problems

**`python-pptx missing`** — install offline if possible:
`pip install --no-index --find-links /wheels python-pptx`. Otherwise the
pipeline writes `PARTIAL.md` and leaves the plan and digest intact.

**Slide inherits the wrong layout** — inspect `role_layouts` in
`deck_manifest.json`. If the template has unusual placeholder types (e.g. all
content typed `OBJECT`), the scorer still matches `OBJECT` as body. A layout
with a picture placeholder is never chosen for a text slide.

**Text overflows after editing the plan** — the build trims at 160 characters
and then drops the last bullet, logging both. Split the slide instead: two
claims → two slides. Do not lower the floor; 12 pt Latin / 14 pt Chinese is the
minimum for projection.

**Chinese shows as boxes** — no CJK font is installed. Install Noto Sans CJK SC
or set the theme's `ea` typeface to an installed family; rebuild. The build
records the chosen family in `role_layouts`/manifest only when it sets one.

**Figure stretched** — it cannot be: the builder computes a contain rectangle
from native pixels. If it looks wrong, the source image itself is distorted;
check `native_px` in the manifest.

**Figure missing** — `figure.path` was relative and not found. Pass `--input`
with the folder that contains it; the builder searches the case directory, the
paper directory and every `--input` directory.

## Render problems

**`soffice not found`** — install LibreOffice, or run on Windows with
PowerPoint installed (COM fallback). Without either, `render.status` is
`unavailable` and the result is `partial`; the deck is still editable.

**`convert-to pdf` returns 0 but no PDF** — usually a locked user profile. The
builder already uses a private `UserInstallation`; if it persists, delete
`/tmp/lo-profile-*` and retry.

**PDF pages ≠ slides** — a corrupt slide part. Rebuild after removing
`__pycache__`; if it persists, check `pptx.opens` in the QA report.

**Fonts substituted** — see `rendering.md`. Record the substitution in the
plan's uncertainties rather than claiming exact fidelity.

## QA problems

**`title.claims` warn** — titles read as section labels. Rewrite them as
findings (“The slow tail is not explained by the model”), not “Results”.

**`evidence.coverage` below 0.9** — bullets lack locators. Read the digest and
attach `p.N §Section`; if a claim is your own inference, mark it `unsupported`
and say so in the notes.

**`preview.nonblank` warn** — a slide has almost no ink. Usually an empty
section slide or a lost picture; open the PNG.
