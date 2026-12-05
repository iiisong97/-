# Typography, fitting and colour

## Type scale derived from the template

The builder does not invent a scale. It reads the first `sz` value declared in
the layout's title and body placeholders (`a:defRPr@sz`) and uses it as the
starting size. When a layout declares nothing, the defaults are:

| Role | 16:9 start | 4:3 start | Floor |
|-|-|-|-|
| Cover title | template title × 1.12 | same | 18 pt |
| Content title | template title | same | 18 pt |
| Body | template body | same | 14 pt (CJK) / 12 pt (Latin) |
| Caption | 10–11 pt | same | 10 pt |
| Footer / page | 9 pt | same | 9 pt |

Floors exist because a deck that shrinks to 8 pt is not readable in a room.
The floor is a hard stop: content is trimmed or split instead.

## Fitting ladder (recorded per text box)

1. Measure at the start size with a real TTF when one resolves (Pillow), else
   with a documented per-character width model (CJK = 1.0 em, lower-case Latin
   ≈ 0.52 em, digits ≈ 0.56 em, spaces = 0.30 em).
2. If it does not fit, reduce in 1 pt steps to the floor.
3. If it still does not fit: trim bullets longer than 160 characters to the
   last clause boundary; then drop the last bullet.
4. Every step is written to `deck_manifest.json` under `fit`, and every drop to
   `warnings`, which becomes an uncertainty in `result.json`.

Autofit is disabled (`a:noAutofit`) so PowerPoint and LibreOffice cannot
silently shrink text after the fact. The chosen size is explicit.

## Line and paragraph spacing

- Line spacing 1.08, paragraph space-before 6 pt (first paragraph 0).
- Title: up to 3 lines; body: no artificial limit, only the box.
- Text boxes use 0.05 in left/right insets and 0.02 in top/bottom — matching
  the default placeholder insets closely enough that mixed placeholder/textbox
  pages align.

## CJK + Latin

- Latin and East-Asian typefaces are set separately (`a:latin`, `a:ea`).
- The theme's `majorFont`/`minorFont` are preserved. An explicit `a:ea` is
  written only when the theme has no `ea` typeface and the deck language is
  Chinese, using the first installed family among Microsoft YaHei, PingFang SC,
  Noto Sans CJK SC, Source Han Sans SC, WenQuanYi Zen Hei.
- Mixed strings such as `4.2 h（95% CI 2.5–3.1）` keep the Latin run in the
  Latin face and the parentheses in the East-Asian face.
- Do not justify CJK body text; left alignment avoids rivers at 18 pt.

## Colour and contrast

- Text colour is inherited from the layout. Only footer (595959), caption
  (595959) and fallback title (1F1F1F) are set explicitly.
- `qa_report.json` records the fonts found in the PDF. Contrast is checked
  implicitly by the palette: 595959 on white is ≈ 7:1, 7F7F7F would be ≈ 4:1
  and is therefore not used.
- Accent colours are not applied by the builder; the template's own accents
  remain in charge. This keeps a re-themed template consistent.

## Figure sizing

- `contain`: scale = min(box_w / img_w, box_h / img_h), then centre. Never
  stretch; the manifest records `aspect_preserved: true`.
- Effective DPI = native pixels / placed inches. Below 96 dpi the slide is
  flagged: it will look soft when projected.
- The caption area is reserved *before* placing the image, so a long caption
  cannot push the figure off the slide.
- Captions use the layout's caption placeholder when one exists below the
  picture; otherwise a text box aligned to the picture's left edge.
