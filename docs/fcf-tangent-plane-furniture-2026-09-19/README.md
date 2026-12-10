# D7 FCF tangent-plane furniture (Wave 186)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF tangent plane: authored
`tangent_plane=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 **tangent-plane
furniture** on the shop sheet / FCF cell, without redoing
3D size/angle `Ⓣ` (#1062) or not-to-scale sheet consume
(#1168).

* `NamedFace.tolerance(..., tangent_plane=True)` and
  `ToleranceZone(..., tangent_plane=True)` letter `Ⓣ`
  after the zone value (`|⊥|0.050 Ⓣ|A|`, ASCII
  `|PERP|0.050(T)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ Ⓣ`). `Ⓤ` / `▶` / `Ⓓ` stay after
  (`0.050 Ⓣ Ⓤ ▶ Ⓓ`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet constructs the circled T
  (`kfSymTangentPlaneAt`) after the modifier. SVG
  letters the same `TANGENT_PLANE_SYMBOL` glyph in
  the zone cell. ASCII desc stays `0.050(T)`.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(T)`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops Ⓣ is not a view of the
  declaration. `declared_fcf_tangent_plane_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_tangent_plane_of` reads the zone flag.
  `is_tangent_plane` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `tangent_plane=` stays unchanged.

Mark-as-FCF-tangent-plane UI is the chrome sibling.
Mark-as-tangent-plane on a size or angle stays #1069.
The 3D size/angle overlay `Ⓣ` (`DeclaredDimension.tangent_plane`)
stays #1062. Sheet LinearDimension consume of that
dimension flag stays #1070. This leftover is the FCF
cell furniture.

`TANGENT_PLANE_NOTE` / `TANGENT_PLANE_SYMBOL` is the
shop-drawing ` Ⓣ` (U+24C9). ASCII FCF is `(T)`. The
flag is `tangent_plane=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 186: D7 FCF tangent-plane
furniture pairing Mark as FCF tangent plane — first
unused honest sibling after not-to-scale sheet consume
(#1168). Envelope Ⓔ, free state Ⓕ, projected Ⓟ,
independency Ⓘ, dimension-letter Ⓣ, unequally
disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ, the FCF-cell
Ⓤ amount, translation ▶, reference parentheses, the
TED box, derived Ⓓ, unit-basis UB, average AVG, zone
MMC / LMC, diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume, and not-to-scale
sheet consume already letter. UI Mark-as-FCF-tangent-plane
is the pairing chrome, not this seat. Overlay size/angle
Ⓣ stays #1062.

## What this is not

* Full D7
* A redo of Wave 185 #1168 (not-to-scale sheet consume)
* A redo of Wave 169 #1070 (LinearDimension consume of dimension `tangent_plane=`)
* A redo of Wave 168 #1062 / #1068-era 3D tangent-plane notes on dimensions
* A redo of Wave 169 #1069 (Mark-as-tangent-plane UI on a size or angle)
* Mark-as-FCF-tangent-plane UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
