# D7 FCF reference furniture (Wave 190)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF reference: authored
`reference=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 §1.7.6 **reference
parentheses** on the shop sheet / FCF cell, without
redoing 3D size/angle parentheses (#1092) or FCF
average furniture (#1190).

* `NamedFace.tolerance(..., reference=True)` and
  `ToleranceZone(..., reference=True)` wrap the zone
  value (`|⊥|(0.050)|A|`, ASCII `|PERP|(0.050)|A|`).
  MMC / `Ⓣ` / `Ⓤ` / `▶` / `Ⓓ` / `UB` / `AVG`
  stay *inside* the wrap (`(⌀0.100 Ⓜ Ⓣ Ⓤ ▶ Ⓓ UB AVG)`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet wraps the zone runs in
  `(` `)`. SVG letters the same parentheses in the
  zone cell. ASCII desc stays `(0.050)`.
* The 3D FCF overlay box sizes from the ASCII form
  (`(0.050)`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops the parentheses is not a view of
  the declaration. `declared_fcf_reference_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_reference_of` reads the zone flag.
  `is_reference` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `reference=` stays unchanged.

Mark-as-FCF-reference UI is the chrome sibling.
Mark-as-reference on a size or angle stays #1091.
The 3D size/angle overlay parentheses
(`DeclaredDimension.reference`) stay #852 / #1092.
Sheet LinearDimension consume of that dimension
flag stays `declared_reference_for`. This leftover
is the FCF cell furniture.

`(` `)` is the shop-drawing wrap (Y14.5 §1.7.6).
ASCII FCF is the same pair. The flag is
`reference=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
parentheses still mark the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 190: D7 FCF reference
furniture pairing Mark as FCF reference — first
unused honest sibling after FCF average
furniture (#1190). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, dimension-letter
Ⓣ, FCF-cell Ⓣ, unequally disposed Ⓤ, the Ⓤ
offset, FCF-cell Ⓤ, the FCF-cell Ⓤ amount,
translation ▶, dimension-letter reference
parentheses, the TED box, dimension-letter Ⓓ,
FCF-cell Ⓓ, unit-basis UB (size/angle), FCF-cell
UB, average AVG (size/angle), FCF-cell AVG, zone
MMC / LMC, diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume, and
not-to-scale sheet consume already letter. UI
Mark-as-FCF-reference is the pairing chrome,
not this seat. Overlay size/angle parentheses
stay #1092.

## What this is not

* Full D7
* A redo of Wave 189 #1190 (FCF average furniture)
* A redo of Wave 173 #1092 (reference dimension parentheses)
* A redo of Wave 173 #1091 (Mark-as-reference UI on a size or angle)
* Mark-as-FCF-reference UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
