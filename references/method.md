# Design notes: what is deterministic, what is judgment

## Division of labour

| Deterministic (scripts) | Judgment (agent) |
|-|-|
| file discovery, template scoring | which claim each slide makes |
| PDF text, sections, captions, numbers | which evidence carries the argument |
| layout choice by placeholder signature | when to split or merge a slide |
| text measurement, fitting ladder | wording of titles and notes |
| image contain-fit, caption reservation | figure choice and crop |
| export, page/text/font/ink checks | whether a limitation is worth a slide |

The draft is deliberately mechanical: it proves the pipeline works and gives the
agent a correct skeleton. The agent's value is in the right-hand column, and
`title.claims` / `evidence.coverage` in the QA report show where it has not yet
done that work.

## Why the template is the base file, not a re-creation

Creating a new presentation and copying colours reproduces the *look* but not
the inheritance: slide layouts, placeholder indices, theme fonts and theme
colours live in the master/layout parts. Building inside the supplied file means
`slide.slide_layout` resolves to a layout of that file, and a reviewer can open
View → Slide Master and see the same structure. The manifest records the layout
name, master and every placeholder index used, so “inheritance really happened”
is checkable without trusting the summary.

## Why the fitting ladder is explicit

The common failure is not “text does not fit” but “text was shrunk to 8 pt until
it fit”. The ladder makes the trade-off visible: shrink to a floor, then trim,
then drop, and log which happened. The floor is a design decision (14 pt CJK /
12 pt Latin), stated once and enforced everywhere, rather than a per-slide
accident.

## Why captions are separated from body text

A figure caption is evidence about a figure. When it is left in the section
text, a summariser turns it into a bullet (“Normalised response over time …”)
that reads like a result. Excluding caption lines (and their continuation) from
section sentences keeps the two roles distinct, and the caption still reaches
the figure slide verbatim.

## Boundary of the innovation

- Layout scoring is structural, not semantic: it cannot know that a particular
  decorative layout is “the cover” if that layout has no subtitle placeholder.
- Section detection is regex-based; a paper with unnumbered headings or a
  two-column PDF may need a text export.
- The evidence map proves *where* a sentence came from, not that the sentence
  is a correct reading of the paper. That remains the agent's responsibility.
- No OCR, no figure extraction from PDFs, no equation rendering. A case that
  needs them must supply the extracted material.

## What “done” means here

A deck that opens, plays, edits, exports, and whose every slide can be traced to
a page. Not a deck that merely looks like a deck.
