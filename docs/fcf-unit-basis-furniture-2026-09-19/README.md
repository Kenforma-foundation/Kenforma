# D7 FCF unit-basis furniture (Wave 188)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF unit-basis: authored
`unit_basis=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 **unit-basis
furniture** on the shop sheet / FCF cell, without
redoing 3D size/angle `UB` (#1111) or FCF
derived furniture (#1178).

* `NamedFace.tolerance(..., unit_basis=True)` and
  `ToleranceZone(..., unit_basis=True)` letter `UB`
  after the zone value (`|⊥|0.050 UB|A|`, ASCII
  `|PERP|0.050(UB)|A|`). MMC / `Ⓣ` / `Ⓤ` / `▶` /
  `Ⓓ` stay before this note (`⌀0.100 Ⓜ Ⓣ Ⓤ ▶ Ⓓ UB`).
  `AVG` stays after (`0.050 UB AVG`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet letters `UB` after the
  derived note. SVG letters the same
  `UNIT_BASIS_SYMBOL` in the zone cell. ASCII desc
  stays `0.050(UB)`.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(UB)`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops UB is not a view of the
  declaration. `declared_fcf_unit_basis_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_unit_basis_of` reads the zone flag.
  `is_unit_basis` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `unit_basis=` stays unchanged.

Mark-as-FCF-unit-basis UI is the chrome sibling.
Mark-as-unit-basis on a size or angle stays #1110.
The 3D size/angle overlay `UB` (`DeclaredDimension.unit_basis`)
stays #1111. Sheet LinearDimension consume of that
dimension flag stays `declared_unit_basis_for`. This
leftover is the FCF cell furniture.

`UNIT_BASIS_NOTE` / `UNIT_BASIS_SYMBOL` is the
shop-drawing ` UB` (spelled letters; no dedicated
Unicode glyph). ASCII FCF is `(UB)`. The flag is
`unit_basis=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 188: D7 FCF unit-basis
furniture pairing Mark as FCF unit-basis — first
unused honest sibling after FCF derived
furniture (#1178). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, dimension-letter
Ⓣ, FCF-cell Ⓣ, unequally disposed Ⓤ, the Ⓤ
offset, FCF-cell Ⓤ, the FCF-cell Ⓤ amount,
translation ▶, reference parentheses, the TED
box, dimension-letter Ⓓ, FCF-cell Ⓓ, unit-basis
UB (size/angle), average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume, and
not-to-scale sheet consume already letter.
UI Mark-as-FCF-unit-basis is the pairing chrome,
not this seat. Overlay size/angle UB stays #1111.

## What this is not

* Full D7
* A redo of Wave 187 #1178 (FCF derived furniture)
* A redo of Wave 176 #1111 (unit-basis dimension furniture)
* A redo of Wave 176 #1110 (Mark-as-unit-basis UI on a size or angle)
* Mark-as-FCF-unit-basis UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
