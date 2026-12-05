# Workflow and file contract

## Stage graph

```
/input/case.json + task.md + materials
        │
        ▼
   inspect  ──► work/case_profile.json
        │
        ▼
   digest   ──► work/paper_digest.json, work/paper_digest.md
        │
        ▼
   draft    ──► work/deck_plan.json        ◄── agent edits this
        │
        ▼
   build    ──► out/deck.pptx, out/evidence_map.json, work/deck_manifest.json
        │
        ▼
   render   ──► out/deck.pdf, out/preview/slide-NN.png, out/render.json
        │
        ▼
   verify   ──► out/qa_report.json
        │
        ▼
   result   ──► out/result.json, out/notes.md
```

Each stage reads only the artifacts of earlier stages and writes its own. If a
stage fails, earlier artifacts survive and the stage can be retried. `all` runs
the chain and writes `PARTIAL.md` when the build cannot complete.

## Case discovery

`case.json` is case-specific and its schema is not published. The inspector:

1. walks every key path and resolves string values that end in a known
   extension against the case directory and each `--input` directory;
2. scores `.pptx` candidates: template hints in the key/filename, layout count,
   number of existing slides, total text characters (a template is mostly
   empty);
3. treats a second, content-rich deck as `starting_deck`;
4. falls back to scanning the input tree when the JSON has no usable paths;
5. reads constraints by key aliases (`audience/听众`, `duration/minutes/时长`,
   `slide_count/页数`, `language/语言`) and keeps `output_contract` whole.

Ambiguity is recorded in `warnings`; it is never resolved silently.

## Budget strategy (64 requests / 900 s)

1. `all` — one command, produces a complete deck and an honest status.
2. Read `paper_digest.md` (compact) rather than the PDF.
3. Rewrite only the titles/bullets/notes that carry the argument; keep the
   rest of the draft.
4. Re-run `build → render → verify → result` (build is < 5 s for 12 slides).
5. Do not re-extract the PDF unless the digest is visibly wrong.

## File names

| File | Purpose |
|-|-|
| `case_profile.json` | normalized inputs, constraints, raw contract |
| `paper_digest.json` | pages, sections, captions, numbers, limitations |
| `paper_digest.md` | readable digest for the agent |
| `deck_plan.json` | the only content source for the build |
| `deck_manifest.json` | layout/master/placeholders/fit per slide |
| `evidence_map.json` | claims and locators per slide |
| `render.json` | backend, PDF, previews, page count |
| `qa_report.json` | checks with pass/warn/fail |
| `result.json` | deliverable contract |
| `notes.md` | speaker notes, human-readable |
| `run_log.jsonl` | stage log with timestamps |

## Output contract handling

`result.json` always contains `case_id`, `status`, `summary`, `deliverables`,
`slides`, `sources`, `uncertainties`, `changes`, `runtime`. Every field found in
the case's `output_contract` is copied in unchanged if the name is not already
used. If the contract names output files (e.g. `report.pptx`), a copy is written
under that name next to `deck.pptx`.

## Honest status

- `ok` — deck built, PDF rendered, no failing check.
- `partial` — deck built but renderer/QA incomplete, or inputs partially
  missing.
- `failed` — no deck. `PARTIAL.md` explains which stage failed and why.
