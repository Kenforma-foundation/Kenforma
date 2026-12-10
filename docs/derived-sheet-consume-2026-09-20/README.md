# D7 derived sheet consume (Wave 195)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1105 leftover: authored `derived=True` now
letters Y14.5 **derived-feature** `Ⓓ` on a shop-sheet
`LinearDimension`, without redoing the 3D overlay
note or Mark-as chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.derived=True` letters
  ` Ⓓ` after the printed band
  (`5.000 ±0.100 Ⓓ`).
* `declared_derived_for` is that consume —
  the same walk `declared_unit_basis_for` /
  `declared_average_for` already uses.
* A plus-minus band is allowed. The note
  sits *after* the value
  (`5.000 ±0.100 Ⓓ`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ stay before this note;
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after.
* The rail path (`_layout` / SVG emit)
  marks the group `class="derived"` so a
  sheet that drops Ⓓ is not a view of
  the declaration.
* `LinearDimension` gained no field.
* Overlay Ⓓ stays #1105
  (`DeclaredDimension.derived` /
  `PresentationCallout.derived` /
  `is_derived`). This leftover is the
  sheet consume, not a second table.

A location stack or a hole stays refused
at declare time (those kinds are not a
derived-feature note). FCF-cell `Ⓓ` stays #1178.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 195: D7 derived sheet
consume — first unused honest sibling after
unit-basis sheet consume (#1236). Derived
furniture shipped (#1105) but the shop-sheet
rail did not consume it. Envelope Ⓔ, free
state Ⓕ, projected Ⓟ, independency Ⓘ, tangent
plane Ⓣ, unequally disposed Ⓤ, the Ⓤ offset,
FCF-cell Ⓤ, the FCF-cell Ⓤ amount, translation
▶, reference parentheses, the TED box, derived
overlay Ⓓ, unit-basis UB, average AVG, zone
MMC / LMC, diametral ⌀, datum-letter MMC /
LMC, arrows-outside, limit sheet consume,
not-to-scale sheet consume, and unit-basis
sheet consume already letter.
Overlay Ⓓ stays #1105. UI Mark-as-derived
is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 194 #1236 (D7 unit-basis sheet consume)
* A redo of Wave 185 #1168 (not-to-scale sheet consume)
* A redo of Wave 175 #1105 (D7 derived-feature furniture / overlay Ⓓ)
* A redo of Wave 187 #1178 (FCF derived furniture)
* Mark-as-derived UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
