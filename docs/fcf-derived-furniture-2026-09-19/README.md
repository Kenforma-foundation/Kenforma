# D7 FCF derived furniture (Wave 187)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF derived: authored
`derived=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 **derived
furniture** on the shop sheet / FCF cell, without
redoing 3D size/angle `Ⓓ` (#1105) or FCF
tangent-plane furniture (#1174).

* `NamedFace.tolerance(..., derived=True)` and
  `ToleranceZone(..., derived=True)` letter `Ⓓ`
  after the zone value (`|⊥|0.050 Ⓓ|A|`, ASCII
  `|PERP|0.050(D)|A|`). MMC / `Ⓣ` / `Ⓤ` / `▶`
  stay before this note (`⌀0.100 Ⓜ Ⓣ Ⓤ ▶ Ⓓ`).
  `UB` / `AVG` stay after (`0.050 Ⓓ UB AVG`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet constructs the circled D
  (`kfSymDerivedAt`) after the tangent-plane note.
  SVG letters the same `DERIVED_SYMBOL` glyph in
  the zone cell. ASCII desc stays `0.050(D)`.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(D)`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops Ⓓ is not a view of the
  declaration. `declared_fcf_derived_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_derived_of` reads the zone flag.
  `is_derived` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `derived=` stays unchanged.

Mark-as-FCF-derived UI is the chrome sibling.
Mark-as-derived on a size or angle stays #1104.
The 3D size/angle overlay `Ⓓ` (`DeclaredDimension.derived`)
stays #1105. Sheet LinearDimension consume of that
dimension flag stays `declared_derived_for`. This
leftover is the FCF cell furniture.

`DERIVED_NOTE` / `DERIVED_SYMBOL` is the
shop-drawing ` Ⓓ` (U+24B9). ASCII FCF is `(D)`. The
flag is `derived=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 187: D7 FCF derived
furniture pairing Mark as FCF derived — first
unused honest sibling after FCF tangent-plane
furniture (#1174). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, dimension-letter
Ⓣ, FCF-cell Ⓣ, unequally disposed Ⓤ, the Ⓤ
offset, FCF-cell Ⓤ, the FCF-cell Ⓤ amount,
translation ▶, reference parentheses, the TED
box, dimension-letter Ⓓ, unit-basis UB, average
AVG, zone MMC / LMC, diametral ⌀, datum-letter
MMC / LMC, arrows-outside, limit sheet consume,
and not-to-scale sheet consume already letter.
UI Mark-as-FCF-derived is the pairing chrome,
not this seat. Overlay size/angle Ⓓ stays #1105.

## What this is not

* Full D7
* A redo of Wave 186 #1174 (FCF tangent-plane furniture)
* A redo of Wave 175 #1105 (derived-feature dimension furniture)
* A redo of Wave 175 #1104 (Mark-as-derived UI on a size or angle)
* Mark-as-FCF-derived UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
