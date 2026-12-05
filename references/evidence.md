# Evidence mapping

## Principle

A slide claim either points at a source location or is marked unsupported. The
map is written three times, so a reviewer can check it without opening the
paper:

1. `out/evidence_map.json` — machine-readable, per slide;
2. each shape's alt text (`p:cNvPr@descr`) — survives editing and copying;
3. speaker notes end with `[evidence] p.N · Section; p.M Fig.K`.

## Locator grammar

```
p.<page>                         page only
p.<page> §<section heading>      page and section
p.<page> Fig.<n>                 figure on that page
p.<page> Table <n>               table on that page
unsupported                      no source found
```

Page numbers refer to the PDF as supplied (1-based). Section headings are
copied verbatim from the digest, so a reviewer can search the PDF text.

## Claim rules

- **Verbatim facts.** Numbers, units, sample sizes, p-values and effect sizes
  are copied exactly. `92%` is not `about 90%`; `p < 0.01` is not `significant`.
- **One claim per slide.** The title carries the claim; bullets carry the
  conditions, the comparison and the caveat.
- **No title inversion.** Never truncate a sentence at “but/whereas/while”:
  dropping the contrast turns “structureless below 8 h but biased above” into
  the opposite claim. The title cutter only breaks at commas and semicolons.
- **Captions are evidence, not body text.** Caption lines are excluded from
  section sentences and kept in `captions`, so a figure caption never becomes a
  bullet.
- **Unsupported content.** If the digest has no conclusion, the draft inserts
  an explicit “no explicit conclusion in the source” bullet with
  `unsupported`; QA reports coverage below 100%.

## What QA measures

`evidence.coverage` = claims with a locator / all claims. `≥ 0.9` passes,
`0.6–0.9` warns, below `0.6` fails. `evidence.embedded` checks that every text
slide carries at least one alt text.

## Uncertainty policy

`result.json.uncertainties` collects, with kinds:

- `source_limitation` — the authors' own stated limitations (verbatim);
- `layout` — fit adjustments, dropped bullets, missing placeholders;
- `render` — no renderer, PDF mismatch;
- `qa` — every warning;
- `input` — missing paper text or figure files.

An uncertainty is a statement about the evidence, not a disclaimer. It must
name the affected slide or claim; “results may vary” is not acceptable.

## Review walk-through

1. Open `evidence_map.json`; for each slide read `claims[].locator`.
2. Search the PDF for the quoted fragment; the page number must match.
3. Open `deck.pptx`; select a text box → Alt Text shows the same locator.
4. Open the notes pane; the last line is the evidence line.
5. Compare the claim with the source sentence; if the slide overstates it, edit
   the plan, not the JSON.
