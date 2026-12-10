# D7 hole-callout LH furniture (Wave 192)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

Partial D7 pairing with the Kernel left-hand thread
stamp. When a tapped `Part.hole` / hole-callout
feature carries `thread_hand='left'` (or
`hand='left'`), the sheet letters **LH** after the
thread spec in Y14.6 style. Right-hand is the
default and is omitted.

* Tapped through: `M8 LH THRU`
* Tapped blind: `M8x1 LH ↧ 12.0`
* Count prefix stays in front: `4× M8 LH THRU`
* `thread_hand='left'` is the Kernel stamp
  (alongside `thread_spec`)
* `hand='left'` is the feature-param alias
* `left_handed=True` is the boolean alias the
  Kernel first slice also accepts
* `thread_hand='right'` / `hand='right'` /
  missing / `left_handed=False` stay `M8 THRU`
  — no LH letters
* A spec that already ends in ` LH` or `-LH`
  is not double-lettered
* A simple / counterbore / countersink /
  spotface / taper callout does not pick up a
  leaked thread-hand stamp (Y14.6 LH is a
  thread designation)
* SVG / LaTeX / DXF / PDF all letter `LH` the
  same way `THRU` / `SF` already travel through
  `glyph_for`
* The 3D hole-callout stack reads the same
  `format_hole_callout` line, so a stamped
  left-hand tap paints `M8 LH THRU` on the
  overlay without a second formatter

`LH_TEXT` is the shop-drawing `LH` (spelled
letters; no dedicated Unicode glyph). The stamp
is `thread_hand=` / `hand=`.

The shipped `drawings/hole_plate.kendraw` tap
stays `M8 THRU` (default right-hand). Kernel
authoring of `hand=` / `.kenforma` round-trip /
invalid refuse is the Kernel sibling, not this
seat. Hole-dialog / emit toggle is the chrome
sibling. Helical LH geometry is not this slice.

## Why this leftover

Planner lock for Wave 192: Drawings seat D7
hole-callout LH furniture — pairing the Kernel
LH thread stamp queued in ROADMAP (Andrew
2026-09-19, #1211). Hole Wizard type / size /
thread stamps already letter (#650 / #808).
Y14.6 requires the letters `LH` when the thread
is left; right-hand needs no mark. UI follow
and STEP cosmetic-thread hand are later.

## What this is not

* Full D7
* A redo of Wave 191 #1202 (D7 FCF basic furniture)
* A redo of #650 / #808 hole-callout type / size / thread
* Kernel `hand=` / `thread_hand` authoring and
  `.kenforma` round-trip (Kernel sibling)
* Hole dialog / emit toggle (chrome sibling)
* Helical left-hand geometry
* DualBrep / CADFS
* A Decision 9 change
