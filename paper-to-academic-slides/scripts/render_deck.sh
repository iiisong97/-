#!/usr/bin/env bash
# Render an editable PPTX to a real PDF and per-page PNG previews.
#
# Usage: bash render_deck.sh DECK.pptx OUT_DIR
#
# The organizer environment lists the tools in environment/resources.yaml.
# This script reads the tool locations from environment variables first, then
# falls back to common PATH names. Do NOT fabricate a preview: if rendering
# fails, write OUT_DIR/render-error.txt and exit non-zero so the caller can
# record an honest partial result.
set -u

DECK="${1:?usage: render_deck.sh DECK.pptx OUT_DIR}"
OUT_DIR="${2:?usage: render_deck.sh DECK.pptx OUT_DIR}"
mkdir -p "$OUT_DIR"

# Resolve tools from environment (e.g. OFFICE_RENDERER, PDF_RENDER_TOOL,
# FONT_DISCOVERY), else from PATH.
SOFFICE="${OFFICE_RENDERER:-${SOFFICE:-}}"
if [ -z "$SOFFICE" ]; then
  SOFFICE="$(command -v soffice || command -v libreoffice || true)"
fi
PDFTOPM="${PDF_RENDER_TOOL:-${PDFTOPM:-}}"
if [ -z "$PDFTOPM" ]; then
  PDFTOPM="$(command -v pdftoppm || true)"
fi
FCLIST="${FONT_DISCOVERY:-${FCLIST:-}}"
if [ -z "$FCLIST" ]; then
  FCLIST="$(command -v fc-list || true)"
fi

ERR="$OUT_DIR/render-error.txt"
rm -f "$ERR"

# 1. Fonts used by the deck (informational, helps detect substitution).
if [ -n "$FCLIST" ]; then
  "$FCLIST" : family 2>/dev/null | sort -u > "$OUT_DIR/available-fonts.txt" || true
fi

# 2. PPTX -> PDF (real export, not a screenshot).
PDF="$OUT_DIR/deck.pdf"
if [ -n "$SOFFICE" ]; then
  "$SOFFICE" --headless --convert-to pdf --outdir "$OUT_DIR" "$DECK" >"$OUT_DIR/soffice.log" 2>&1
  # soffice names the PDF after the input base name.
  if [ ! -f "$PDF" ]; then
    BASE="$(basename "$DECK" .pptx)"
    if [ -f "$OUT_DIR/$BASE.pdf" ]; then
      mv "$OUT_DIR/$BASE.pdf" "$PDF"
    fi
  fi
else
  echo "soffice/libreoffice not found; cannot render PDF" >> "$ERR"
fi

if [ ! -f "$PDF" ]; then
  echo "PDF render failed; see soffice.log" >> "$ERR"
  exit 1
fi

# 3. PDF -> PNG previews.
PREVIEWS="$OUT_DIR/previews"
mkdir -p "$PREVIEWS"
if [ -n "$PDFTOPM" ]; then
  "$PDFTOPM" -png -r 130 "$PDF" "$PREVIEWS/page" >"$OUT_DIR/pdftoppm.log" 2>&1
  # rename page-1.png -> page-01.png for stable sorting
  for f in "$PREVIEWS"/page-*.png; do
    [ -e "$f" ] || continue
    n="${f##*-}"
    n="${n%.png}"
    printf -v nn "%02d" "$((10#$n))" 2>/dev/null || nn="$n"
    mv "$f" "$PREVIEWS/page-$nn.png" 2>/dev/null || true
  done
else
  echo "pdftoppm not found; cannot render PNG previews" >> "$ERR"
fi

if [ -s "$ERR" ]; then
  echo "render completed with errors:" >&2
  cat "$ERR" >&2
  exit 1
fi
echo "rendered: $PDF and $PREVIEWS"
