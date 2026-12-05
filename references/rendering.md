# Rendering and export checks

## Backends (in order)

1. **LibreOffice headless** — the expected backend on the evaluation image.

   ```bash
   soffice -env:UserInstallation=file:///tmp/lo-profile \
           --headless --norestore \
           --convert-to pdf:impress_pdf_Export --outdir OUT deck.pptx
   ```

   A private `UserInstallation` prevents conflicts with a running LibreOffice.
   Timeout: 420 s.

2. **PowerPoint COM** (Windows only) — `Presentations.Open(..., ReadOnly)` then
   `SaveAs(path, 32)` (ppSaveAsPDF). Used when LibreOffice is absent.

3. **None** — `render.status = "unavailable"`, `result.status = "partial"`.
   The PDF is not faked and no “preview” is drawn from shape geometry.

PNG previews: `pdftoppm -png -r 110`, renamed to `slide-01.png …` so the order
is stable.

## What is verified after export

| Check | Method | Failure meaning |
|-|-|-|
| `pdf.page_count` | `pdfinfo` or `/Type /Page` scan | slides missing from export |
| `pdf.text_agreement` | first 14 characters of each slide title must appear in the same PDF page's text | title clipped or page order shifted |
| `pdf.fonts` | `pdffonts` list | font substitution; embed the missing family |
| `preview.nonblank` | ink coverage of each PNG; `< 0.4 %` is near-blank | empty slide or failed render |
| `pptx.opens` | reopen with python-pptx | corrupt package |
| `layout.inheritance` | every slide resolves a template layout | slide built outside the template |

`pdftotext` is used with `-layout` and `-enc UTF-8`, one page at a time, so a
long PDF does not exhaust memory.

## Font substitution

`pdffonts` reports each embedded font with its type and whether it is embedded.
When a theme family is absent, LibreOffice substitutes a metric-compatible
face; the text may reflow by a few percent. The manifest records the requested
families and the QA report the delivered ones. Remedies, in order:

1. install the template's family in the image;
2. switch the theme to an installed family and rebuild (the template is still
   used, only the theme font changes — record this in `changes`);
3. accept the substitution and state it in `uncertainties`.

## Known renderer differences

- LibreOffice may place bullet glyphs slightly differently from PowerPoint;
  positions are checked by ink coverage, not by pixel equality.
- PowerPoint COM ignores `--headless` semantics and may keep a hidden window;
  the process is closed with `$ppt.Quit()`.
- CJK line breaking differs between renderers; titles are allowed 3 lines so a
  one-character overflow does not clip.
