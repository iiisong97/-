#!/usr/bin/env bash
# Thin entry wrapper: reproduce the deck end-to-end.
# Usage: bash run.sh --pdf paper.pdf --template template.pptx --work /app/work --out /app/output [--case-contract case-contract.json] [--outline outline.json] [--inventory source-inventory.json] [--max-slides N]
set -u
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python "$SKILL_DIR/reproduce.py" "$@"
