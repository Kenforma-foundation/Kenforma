#!/usr/bin/env bash
# scripts/dogfood_bracket_autodim.sh
# ===================================
# Runs `kenforma autodim` on examples/bracket.kenforma and writes the
# output to bracket_autodim_suggestions.txt for the user to inspect and
# selectively paste into drawings/bracket.kendraw.
#
# Why a separate file: autodim's stdout contains suggestion blocks plus
# import lines plus notes. Direct redirection to a .kendraw would break
# the file (autodim doesn't preserve the user's existing annotations).
# The expected workflow is: read the suggestions, paste the relevant
# blocks into bracket.kendraw before d.export(...), re-render.
#
# Run from the repo root::
#
#     bash scripts/dogfood_bracket_autodim.sh
#
# Then open bracket_autodim_suggestions.txt and copy the annotations
# you want into drawings/bracket.kendraw.

set -e

OUT="bracket_autodim_suggestions.txt"

echo "Running kenforma autodim on drawings/bracket.kendraw..."
kenforma autodim drawings/bracket.kendraw > "$OUT"
echo ""
echo "Wrote suggestions to: $OUT"
echo ""
echo "Expected counts after Arcs 1+2:"
echo "  - 1 diametral  (4× ⌀9.525)"
echo "  - 2 linear     (X=152.4, Y=101.6)         ← Arc 1 unlocked"
echo "  - 2 position   (X-edge-to-first-hole,"
echo "                  Y-edge-to-row)            ← Arc 2 unlocked"
echo "  - 3 baseline   (38.1, 76.2, 114.3)"
echo "  - 1 warning    (Z dim needs front view)"
echo ""
echo "Total: 8 intents."
echo ""
echo "Next steps:"
echo "  1. cat $OUT"
echo "  2. Paste the LinearDimension and BaselineDimension blocks you want"
echo "     into drawings/bracket.kendraw before the d.export(...) line."
echo "     (The existing DiametralDimension is already there with count=4;"
echo "     skip the diametral block from autodim — it duplicates.)"
echo "  3. kenforma draw drawings/bracket.kendraw --backend pdf"
echo "  4. Open drawings/bracket.pdf and verify the new dims appear."
