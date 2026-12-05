# Schemas

## 1. `deck_plan.json`

The only content input to the build. Unknown keys are ignored; missing optional
keys get defaults.

```json
{
  "meta": {
    "title": "string  — deck title, used on the cover and in footers",
    "subtitle": "string (optional) — overrides the cover subtitle",
    "language": "zh | en    — controls CJK font, scaffold strings, floors",
    "audience": "string (optional)",
    "duration_min": 10,
    "target_slides": 10,
    "mode": "template | adapt (optional; adapt keeps existing slides)"
  },
  "slides": [
    {
      "id": "S1",
      "role": "cover | section | motivation | method | result | evidence | limitation | conclusion | closing",
      "layout_hint": "cover | section | title_body | two_col | image | closing",
      "title": "claim-style title",
      "subtitle": "string (cover/section only)",
      "bullets": [
        {"text": "string ≤ 160 chars", "level": 0, "evidence": "p.4 §3.2"}
      ],
      "figure": {
        "path": "figures/fig1.png",
        "caption": "verbatim caption",
        "source": "p.4 Fig.1",
        "fit": "contain"
      },
      "notes": "2–4 spoken sentences",
      "evidence": [{"claim": "string", "locator": "p.4 Fig.1"}]
    }
  ]
}
```

Rules enforced by `normalise()`:

- unknown `role` → `result`;
- more than 5 bullets → continuation slides with the same layout and the title
  suffixed `(cont.)` / `（续）`;
- bullet without `evidence` → `unsupported`;
- missing `layout_hint` → derived from the role;
- empty title → `Untitled` (QA flags it).

## 2. Role → layout mapping

| Role | Default hint | Structural requirement |
|-|-|-|
| cover | cover | title + subtitle, no body |
| section | section | title only |
| motivation / method / result / limitation / conclusion | title_body | title + exactly one body/object |
| evidence | image | title + picture (or body used for the caption) |
| closing | closing | title only |

The builder scores every layout in the template against these signatures; name
hints (`cover`, `section`, `two content`, `picture with caption`, `内容`…) only
break ties. It records the chosen layout, master and score.

## 3. `deck_manifest.json`

```json
{
  "mode": "template",
  "template_sha256": "…",
  "slide_width": 9144000,
  "slide_height": 6858000,
  "removed_existing_slides": 2,
  "slide_count": 9,
  "role_layouts": {"cover": {"index": 0, "name": "Title Slide", "master": "…", "score": 8.2}},
  "warnings": ["slide 4: long bullets trimmed to 160 chars to fit"],
  "slides": [{
    "index": 1, "role": "cover",
    "layout": {"index": 0, "name": "Title Slide", "master": "Office Theme", "score": 8.2},
    "placeholders_used": [{"idx": 0, "type": "TITLE", "text": "…"}],
    "fit": {"title": {"pt": 33.6, "fits": true, "ladder": [{"pt": 33.6, "lines": 2, "fits": true}]}},
    "figure": {"aspect_preserved": true, "effective_dpi": 210},
    "evidence": [{"locator": "p.1 title block"}],
    "notes_chars": 180
  }]
}
```

## 4. `evidence_map.json`

```json
[{"slide": 4, "id": "S4", "title": "…", "role": "result",
  "claims": [{"text": "…", "locator": "p.2 · 3. Results"}],
  "figure": null, "notes": "…"}]
```

## 5. `result.json`

```json
{
  "case_id": "…",
  "status": "ok | partial | failed",
  "summary": "9 editable slides …; 13 checks passed / 1 warning / 0 failures; rendered with libreoffice.",
  "deliverables": {"deck": "deck.pptx", "pdf": "deck.pdf",
                   "previews": ["preview/slide-01.png"], "notes": "notes.md",
                   "evidence_map": "evidence_map.json", "manifest": "deck_manifest.json",
                   "qa_report": "qa_report.json"},
  "slides": [{"index": 4, "role": "result", "title": "…",
              "layout": {"name": "Title and Content", "index": 1},
              "evidence": [{"text": "…", "locator": "p.2 §3"}],
              "figure": null, "fit": {"body": {"pt": 18, "fits": true}}}],
  "sources": [{"kind": "template", "path": "…", "sha256": "…"},
              {"kind": "paper", "path": "…", "sha256": "…"}],
  "uncertainties": [{"kind": "source_limitation", "detail": "…", "locator": "p.5"}],
  "changes": [{"action": "template_inheritance", "detail": "removed 2 existing slide(s)…"}],
  "runtime": {"renderer": "libreoffice", "pdf_pages": 9, "generated_at": "…"},
  "qa_summary": {"pass": 13, "warn": 1, "fail": 0},
  "slide_count": 9
}
```

Every field of the case's `output_contract` is copied into `result.json` when
the name is free. `case_id` comes from `case_id`, `caseId` or `id`, in that
order, falling back to the case file stem.

## 6. `qa_report.json`

```json
{"status": "ok", "summary": {"pass": 13, "warn": 1, "fail": 0},
 "checks": [{"id": "layout.inheritance", "status": "pass",
             "detail": "every slide resolves to a template layout", "weight": "major"}]}
```

Check ids: `pptx.opens`, `pptx.slide_count`, `notes.present`,
`layout.inheritance`, `text.no_overflow`, `text.no_silent_drop`,
`text.readable_floor`, `evidence.coverage`, `evidence.embedded`,
`title.claims`, `pdf.page_count`, `pdf.text_agreement`, `pdf.fonts`,
`preview.nonblank`.
