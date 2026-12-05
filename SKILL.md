---
name: academic-slide-deck
description: Turn a paper or research material (PDF/DOCX/Markdown) plus a PowerPoint template into an editable academic deck — real master/layout inheritance, claim-level slides, page-level evidence locators, speaker notes, and a rendered PDF/PNG preview with a QA report. Use for 学术汇报/组会/答辩/开题 PPT、把论文套进模板、要求“可编辑 + 可追溯 + 导出预览”的幻灯片任务. Do not use for designing a poster, a paper manuscript, or a deck with no source material to cite.
---

# Academic slide deck from paper + template

Build a deck that a researcher can open, edit, present and audit: every slide
comes from a template layout, every claim keeps a source locator, and the
exported PDF/PNG is produced by a real renderer, not by a drawing script.

## 1. When this skill applies

Use it when the input contains a paper-like source (PDF, DOCX, Markdown, TeX)
and the output must be a `.pptx` that follows a supplied template. Typical
requests: “把这篇文章做成 10 分钟组会 PPT，用这个模板”, “套用学院模板做答辩幻灯”,
“paper → slides with figure citations and speaker notes”.

Do not use it for: writing the paper itself, making a poster, or generating a
deck from scratch when no source material exists (there is nothing to map
evidence to).

## 2. Runtime contract

The evaluator places inputs and expects outputs at fixed paths:

| Path | Meaning |
|-|-|
| `/input/case.json` | case definition; schema is case-specific, never assume key names |
| `/input/task.md` | task statement (audience, time, slide count, must-include rules) |
| `/input/**` | paper, template, figures, tables, starting deck |
| `/app/work` | intermediate files (profile, digest, plan, manifest, logs) |
| `/app/output` | final deliverables, including `result.json` |

The Skill is installed at `/skills/weekly-skill`. Always locate its scripts
relative to this file, never relative to the current working directory.

## 3. Quick start (recommended)

Run the whole pipeline once; it is incremental and writes honest partial output
if a stage fails:

```bash
python /skills/weekly-skill/scripts/deck.py all \
  --case /input/case.json --input /input \
  --work /app/work --out /app/output
```

Exit codes: `0` complete, `2` partial (deck exists but render/QA incomplete),
`1` failed before a deck could be built, `3` missing python-pptx.

Then spend the remaining budget on content quality: read
`/app/work/paper_digest.md`, rewrite `/app/work/deck_plan.json` (schema in
`references/schema.md`), and re-run:

```bash
python /skills/weekly-skill/scripts/deck.py build --work /app/work --out /app/output
python /skills/weekly-skill/scripts/deck.py render --work /app/work --out /app/output
python /skills/weekly-skill/scripts/deck.py verify --work /app/work --out /app/output
python /skills/weekly-skill/scripts/deck.py result --work /app/work --out /app/output
```

Stages are independent: `inspect` needs no renderer, `build` needs no PDF, and
`render`/`verify` can be retried without rebuilding. Never delete `/app/work`:
it is the evidence trail.

## 4. What the pipeline does

1. **inspect** — walks `case.json` for paths instead of trusting key names,
   classifies the `.pptx` (template vs starting deck) by structure, extracts
   audience/duration/slide-count/language, and preserves `output_contract`
   verbatim. Output: `work/case_profile.json`.
2. **digest** — `pdftotext -layout` per page, section segmentation, caption
   extraction (with continuation lines), quantitative claims, stated
   limitations. Output: `work/paper_digest.json` and a compact
   `work/paper_digest.md` for reading.
3. **draft** — deterministic baseline plan: cover → question → method →
   results → figure → limitations → conclusion, each bullet carrying
   `p.N · Section`. Titles carry content, not only the section name: result
   pages state the finding, and method/limits/takeaway pages are labelled
   *and* qualified by the paper's own first sentence (“Method: samples were
   prepared at three concentrations …”), with that sentence removed from the
   bullets so the page does not repeat itself.
4. **build** — adds every slide through `slides.add_slide(layout)` on the
   supplied template, fits text with a recorded size ladder, places figures
   with aspect ratio preserved, writes speaker notes, and embeds the evidence
   locator in each shape's alt text.
5. **render** — LibreOffice headless first (`soffice --convert-to pdf`), then
   PowerPoint COM on Windows; then `pdftoppm` to PNG at 110 dpi.
6. **verify** — slide count, layout inheritance, notes, overflow, readable
   floor, evidence coverage, title-as-claim, **number grounding against the
   source text**, PDF page count, title/text agreement per page, font list,
   blank-page detection.
7. **result** — `result.json` with the case contract fields, per-slide
   evidence, per-slide **deviations** (trimmed/dropped text, scaled figure),
   sources with SHA-256, uncertainties and change log; plus `reproduce.md`
   (inputs with hashes, the exact command, what to check).

## 5. The one file the agent should edit: `deck_plan.json`

Everything else is mechanical. Read `paper_digest.md`, then write a plan where:

- **One slide = one claim.** The title states the finding, not the section
  name. “Key result 1”, “Introduction”, “Methods” are rejected by QA as
  generic.
- **2–4 bullets per slide**, each ≤ 160 characters, each with a locator
  (`p.4 Fig.3`, `p.2 §2.1`, `Table 2`). Bullets explain or qualify the title;
  they do not repeat it.
- **Numbers are copied verbatim** from the digest. Never round, convert units,
  or invent a value. If a number is uncertain, put it in `uncertainties`
  instead of a bullet.
- **Figures** use a real file path and the original caption; the caption text
  and the in-text figure number must agree.
- **Notes** are 2–4 spoken sentences: what to say, what to point at, and the
  transition. The build appends the evidence locators automatically.
- **Limitations** are the authors' own words, not softened and not extended.

Full schema and a worked example: `references/schema.md`.

## 6. Template rules

- The deck is always built **inside** the supplied file; its master, theme
  fonts, theme colours and placeholders are inherited. Existing sample slides
  are removed (their relationships are dropped too), unless the case declares
  an adapt/edit mode or `--keep-existing` is passed.
- Layouts are chosen by placeholder signature, not by index or name alone:
  cover needs title+subtitle, content needs exactly one body, image needs a
  picture placeholder, two-column needs two bodies. Name hints only break
  ties. The chosen layout, its master and every placeholder index are recorded
  in `deck_manifest.json`.
- A missing placeholder is replaced by a text box placed on the layout's
  content box; the deviation is recorded.
- Theme fonts are preserved. An explicit East-Asian font is written only when
  the theme has no `ea` typeface and the plan language is Chinese.
- If the template slide size does not match its layout geometry, the deck still
  uses the template; the mismatch is reported, never silently “fixed”.

## 7. Failure handling

| Symptom | What the pipeline does | What you should do |
|-|-|-|
| `python-pptx` missing | build exits `3`, writes `PARTIAL.md` | `python scripts/bootstrap.py --install`, then rebuild |
| no template found | builds on a default 16:9 presentation, warns | report it; do not claim template compliance |
| template unreadable | build fails with the exception | inspect the file; fall back to the starting deck if present |
| no paper text | digest has `page_count: 0`, plan uses placeholders | mark status `partial`; do not invent content |
| figure path missing | figure slide becomes caption-only, warns | keep the caption, report the missing figure |
| caption longer than the box | caption area is reserved before the image; 10 pt floor | shorten the caption only if it is not verbatim evidence |
| text overflows | shrink to the readable floor (14 pt zh / 12 pt en), then trim, then drop the last bullet — every step logged | split the slide in the plan |
| no renderer | `render.status = unavailable`, `result.status = partial` | export manually; never substitute a fake preview |
| font substitution | reported from `pdffonts` when available | switch to a theme font that exists in the image |

## 8. Self-check before you finish

1. `qa_report.json` has no `fail`; read every `warn`. `numbers.grounded` must
   pass: a number that is not in `paper_digest.json` was invented or came from
   a different source.
2. `result.json.status` is `ok` or an honest `partial` with reasons.
3. Open the first, a result and the figure page in `preview/`; check title
   wrapping, bullet overflow, figure aspect and caption completeness.
4. `evidence_map.json`: every claim has a locator or `unsupported`.
5. `deck_manifest.json`: every slide lists a layout and master from the
   template, and every `deviations` entry has a reason a reader can check.
6. `notes.md`: notes exist for every slide, state the claim, cite the locator
   and name the next page.
7. `reproduce.md`: a second person can rebuild the same deck from the listed
   inputs and command.

## 9. Dependencies

- Python ≥ 3.9, `python-pptx` ≥ 0.6.21 (build), Pillow (image size/ink check).
- poppler: `pdftotext`, `pdftoppm`, optionally `pdfinfo`/`pdffonts`/`pdfimages`.
- A renderer: LibreOffice (`soffice`) preferred; PowerPoint COM on Windows.
- Fonts: the template's theme fonts. For Chinese, a CJK family such as
  Noto Sans CJK SC / Source Han Sans SC / Microsoft YaHei.

Run `python scripts/deck.py doctor` to print what is present. Nothing is
installed silently; `bootstrap.py --install` is explicit.

Verified in this build with Python 3.11.5, python-pptx 1.0.2, the Poppler
binaries bundled with the Bohrium runtime (`pdftotext`, `pdftoppm`), and
PowerPoint 16 COM as the renderer; LibreOffice is the expected renderer on the
evaluation image and is used first when present.

## 10. Minimal example (illustrative, not an official case)

`examples/make_demo.py` generates a **synthetic** two-page paper, a small
template and a figure, then:

```bash
python examples/make_demo.py --out /tmp/deck-demo
python scripts/deck.py all --case /tmp/deck-demo/case.json \
  --input /tmp/deck-demo --work /tmp/deck-work --out /tmp/deck-out
```

Expected shape of the result (values are illustrative):

```json
{
  "case_id": "demo-synthetic-001",
  "status": "ok",
  "deliverables": {"deck": "deck.pptx", "pdf": "deck.pdf",
                   "previews": ["preview/slide-01.png"], "notes": "notes.md",
                   "evidence_map": "evidence_map.json"},
  "slides": [{"index": 4, "title": "The treated group reached 92% of plateau at 4.2 h",
              "evidence": [{"locator": "p.2 · 3. Results"}]}]
}
```

The demo's numbers are invented for the fixture and must never be cited as a
real result. `python examples/regression.py` rebuilds that fixture and asserts
the contract in 16 checks; run it after modifying a script.

## 11. Limits

- Section and caption detection is heuristic; two-column PDFs and scanned
  pages may need `--input` pointing at a text export.
- The draft is a baseline, not a substitute for reading the paper; the agent
  must correct titles and select the figures that carry the argument.
- Figure extraction from PDFs is not performed; figures must be supplied as
  files by the case (the caption still becomes an evidence slide).
- Technical checks do not certify scientific correctness.

Deeper notes: `references/workflow.md`, `references/typography.md`,
`references/evidence.md`, `references/rendering.md`, `references/schema.md`,
`references/troubleshooting.md`, `references/method.md`.
