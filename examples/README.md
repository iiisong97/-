# Minimal example (synthetic, not an official case)

`make_demo.py` builds a **toy** fixture so the pipeline can be exercised
end-to-end without the organizers' cases:

- `materials/paper.pdf` — two-page synthetic paper (invented numbers);
- `materials/template.pptx` — a small deck with a cover and a section layout;
- `materials/figure1.png` — a matplotlib figure;
- `case.json` — template, paper, constraints (10 min, 8 slides, English) and an
  `output_contract`.

```bash
python examples/make_demo.py --out /tmp/deck-demo
python scripts/deck.py all \
  --case /tmp/deck-demo/case.json \
  --input /tmp/deck-demo \
  --work /tmp/deck-work \
  --out /tmp/deck-out
```

Illustrative console output (paths and counts vary):

```json
{"steps": [{"stage": "inspect", "exit": 0},
           {"stage": "digest", "exit": 0},
           {"stage": "draft", "exit": 0},
           {"stage": "build", "exit": 0},
           {"stage": "render", "exit": 0},
           {"stage": "verify", "exit": 0},
           {"stage": "result", "exit": 0}],
 "status": "ok",
 "summary": "9 editable slides built on the supplied template; 14 checks passed / 1 warnings / 0 failures"}
```

Files produced under `/tmp/deck-out`:

```
deck.pptx            editable, built on the template's layouts
deck.pdf             rendered export
preview/slide-01.png … slide-NN.png
notes.md             speaker notes with evidence lines
evidence_map.json    claim → locator per slide
deck_manifest.json   layout/master/placeholders/fit per slide
qa_report.json       checks with pass/warn/fail
result.json          case contract + status + uncertainties
```

The numbers in the demo paper (`92%`, `4.2 h`, `p < 0.01`) are invented for the
fixture. Do not cite them and do not present the demo output as an official
case result.

## Self-test

`regression.py` runs the same pipeline in a temporary directory and asserts the
contract (files, slide count, notes, layout inheritance, evidence coverage,
number grounding, PDF agreement):

```bash
python examples/regression.py          # 16/16 checks passed
```

Use it after changing a script: a green run means the public entry point still
produces a reviewable deck, independent of any particular paper.

## Editing the plan

```bash
# read the digest, then edit /tmp/deck-work/deck_plan.json
python scripts/deck.py build  --work /tmp/deck-work --out /tmp/deck-out
python scripts/deck.py render --work /tmp/deck-work --out /tmp/deck-out
python scripts/deck.py verify --work /tmp/deck-work --out /tmp/deck-out
python scripts/deck.py result --work /tmp/deck-work --out /tmp/deck-out
```
