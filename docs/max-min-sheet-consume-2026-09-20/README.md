# D7 MAX/MIN sheet consume (Wave 196)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #869 leftover: authored `maximum=True` /
`minimum=True` now letters Y14.5 §5.5
**single-limit** `MAX` / `MIN` on a shop-sheet
`LinearDimension`, without redoing the 3D overlay
suffix or Mark-as chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.maximum=True` letters
  ` MAX` after the printed value
  (`5.000 MAX`).
* A `LinearDimension` that is a view of a
  `DeclaredDimension.minimum=True` letters
  ` MIN` after the printed value
  (`5.000 MIN`).
* `declared_maximum_for` / `declared_minimum_for`
  are that consume — the same walk
  `declared_derived_for` / `declared_unit_basis_for`
  already uses.
* A plus-minus band is refused at declare
  time (the unspecified limit is zero or
  infinity). The rail drops the ± glyph.
  The note sits *after* the nominal
  (`5.000 MAX`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / derived Ⓓ / unit-basis UB /
  average AVG / MMC Ⓜ / LMC Ⓛ stay after
  this note.
* The rail path (`_layout` / SVG emit)
  marks the group `class="maximum"` or
  `class="minimum"` so a sheet that drops
  MAX/MIN is not a view of the declaration.
* `LinearDimension` gained no field.
* Overlay MAX/MIN stays #869
  (`DeclaredDimension.maximum` /
  `DeclaredDimension.minimum` /
  `PresentationCallout.maximum` /
  `PresentationCallout.minimum` /
  `is_maximum` / `is_minimum`). This leftover
  is the sheet consume, not a second table.

A plus-minus band, `basic=True`,
`reference=True`, `limit=True` (stacked
high-low), `not_to_scale=True`, and
`statistical=True` stay refused together
with `maximum=` / `minimum=` at declare
time. Both flags together stay refused.
This is not a redo of #1147 limit sheet
(stacked high-low).

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
suffix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 196: D7 MAX/MIN sheet
consume — first unused honest sibling after
derived sheet consume (#1250). Overlay MAX/MIN
furniture shipped (#869) and Mark as MAX/MIN
(#875) but the shop-sheet rail did not consume
it. Envelope Ⓔ, free state Ⓕ, projected Ⓟ,
independency Ⓘ, tangent plane Ⓣ, unequally
disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ, the
FCF-cell Ⓤ amount, translation ▶, reference
parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume,
not-to-scale sheet consume, unit-basis
sheet consume, and derived sheet consume
already letter.
Overlay MAX/MIN stays #869. UI Mark-as-MAX/MIN
is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 195 #1250 (D7 derived sheet consume)
* A redo of Wave 194 #1236 (D7 unit-basis sheet consume)
* A redo of Wave 182 #1147 (D7 limit sheet consume — stacked high-low)
* A redo of Wave 136 #869 (D7 3D single-limit furniture / overlay MAX/MIN)
* A redo of Wave 136 #875 (Mark as MAX/MIN)
* Mark-as-MAX/MIN UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
