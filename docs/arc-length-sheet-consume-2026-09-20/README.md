# D7 arc-length sheet consume (Wave 199)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #888 leftover: authored `arc_length=True`
now letters Y14.5 §1.8.11 **arc length**
on a shop-sheet `LinearDimension`, without
redoing the 3D overlay mark or Mark-as
chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.arc_length=True` letters
  the kind's value and paints the circular-
  segment mark above it (`5.000 ±0.100`).
* `declared_arc_length_for` is that consume —
  the same walk `declared_statistical_for` /
  `declared_places_for` / `declared_derived_for`
  already uses.
* The letters stay the kind's value. Overlay
  #888 does not add `ARC` letters; this leftover
  matches that form. The mark sits *over* the
  printed core; nX and ST stay outside that
  wrap (`4X 5.000 ±0.100 ST`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` / SVG emit)
  marks the group `class="arc-length"` so a
  sheet that drops the mark is not a view of
  the declaration. The class token is
  regex-friendly (`\barc-length\b`);
  narrow-span extras are allowed.
* `LinearDimension` gained no field.
* Overlay arc-length stays #888
  (`DeclaredDimension.arc_length` /
  `PresentationCallout.arc_length` /
  `is_arc_length` / `arc_length_mark_mm` /
  the circular-segment mark). Mark as arc
  length stays #892. This leftover is the
  sheet consume, not a second table.

`ANGULAR` stays refused together with
`arc_length=` at declare time (Y14.5 §1.8.1
letters the included angle). This is not a
redo of #1288 ST sheet, #1282 nX sheet,
or #888 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
mark still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 199: D7 arc-length
sheet consume — first unused honest sibling after
ST (statistical) sheet consume (#1288). Overlay
arc-length furniture shipped (#888) and Mark as
arc length (#892), but the shop-sheet rail did
not consume it. Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ,
the FCF-cell Ⓤ amount, translation ▶, reference
parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume,
not-to-scale sheet consume, unit-basis
sheet consume, derived sheet consume,
MAX/MIN sheet consume, nX sheet
consume, and ST sheet consume
already letter.
Overlay arc-length stays #888. UI
Mark-as-arc-length is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 198 #1288 (D7 ST / statistical sheet consume)
* A redo of Wave 197 #1282 (D7 nX / places sheet consume)
* A redo of Wave 196 #1272 (D7 MAX/MIN sheet consume)
* A redo of Wave 139 #888 (D7 3D arc-length overlay mark)
* A redo of Wave 140 #892 (Mark as arc length)
* Mark-as-arc-length UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
