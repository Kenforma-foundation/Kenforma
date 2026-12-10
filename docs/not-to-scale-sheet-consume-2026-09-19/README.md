# D7 not-to-scale sheet consume (Wave 185)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #864 leftover: authored `not_to_scale=True` now
underlines Y14.5 §1.7.12 on a shop-sheet
`LinearDimension`, without redoing the 3D overlay
underline or Mark-as chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.not_to_scale=True` strokes
  a rail under the printed value.
* `declared_not_to_scale_for` is that consume —
  the same walk `declared_limit_for` already uses.
* A plus-minus band is allowed. The underline
  covers the letters; the ± glyph still letters.
* Notes sit *after* the value
  (`5.000 ±0.100 Ⓜ`). The rail sits under
  those letters, not through them (that rail
  is the #858 limit divider).
* `LinearDimension` gained no field.
* Overlay underline stays #864
  (`DeclaredDimension.not_to_scale` /
  `PresentationCallout.not_to_scale` /
  `ROLE_NOT_TO_SCALE`). This leftover is the
  sheet consume, not a second table.

`basic=True`, `reference=True`, and `limit=True`
stay refused together with `not_to_scale=True`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
underline still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 185: D7 not-to-scale sheet
consume — first unused honest sibling after FCF
unequally disposed offset (#1161). Envelope Ⓔ, free
state Ⓕ, projected Ⓟ, independency Ⓘ, tangent plane
Ⓣ, unequally disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ,
the FCF-cell Ⓤ amount, translation ▶, reference
parentheses, the TED box, derived Ⓓ, unit-basis UB,
average AVG, zone MMC / LMC, diametral ⌀,
datum-letter MMC / LMC, arrows-outside, and limit
sheet consume already letter in the FCF cell / on
the sheet. Overlay underline stays #864. UI Mark-as
not-to-scale is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 184 #1161 (D7 FCF unequally disposed offset)
* A redo of Wave 183 #1156 (D7 FCF-cell unequally disposed Ⓤ)
* A redo of Wave 171 #1082 (dimension-letter amount after Ⓤ)
* A redo of Wave 135 #864 (3D overlay underline)
* A redo of Wave 182 #1147 (limit sheet consume)
* Mark-as-not-to-scale UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
