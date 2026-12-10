# D7 FCF average furniture (Wave 189)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF average: authored
`average=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 **average
furniture** on the shop sheet / FCF cell, without
redoing 3D size/angle `AVG` (#1117) or FCF
unit-basis furniture (#1185).

* `NamedFace.tolerance(..., average=True)` and
  `ToleranceZone(..., average=True)` letter `AVG`
  after the zone value (`|⊥|0.050 AVG|A|`, ASCII
  `|PERP|0.050(AVG)|A|`). MMC / `Ⓣ` / `Ⓤ` / `▶` /
  `Ⓓ` / `UB` stay before this note (`⌀0.100 Ⓜ Ⓣ Ⓤ ▶ Ⓓ UB AVG`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet letters `AVG` after the
  unit-basis note. SVG letters the same
  `AVERAGE_SYMBOL` in the zone cell. ASCII desc
  stays `0.050(AVG)`.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(AVG)`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops AVG is not a view of the
  declaration. `declared_fcf_average_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_average_of` reads the zone flag.
  `is_average` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `average=` stays unchanged.

Mark-as-FCF-average UI is the chrome sibling.
Mark-as-average on a size or angle stays #1116.
The 3D size/angle overlay `AVG` (`DeclaredDimension.average`)
stays #1117. Sheet LinearDimension consume of that
dimension flag stays `declared_average_for`. This
leftover is the FCF cell furniture.

`AVERAGE_NOTE` / `AVERAGE_SYMBOL` is the
shop-drawing ` AVG` (spelled letters; no dedicated
Unicode glyph). ASCII FCF is `(AVG)`. The flag is
`average=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 189: D7 FCF average
furniture pairing Mark as FCF average — first
unused honest sibling after FCF unit-basis
furniture (#1185). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, dimension-letter
Ⓣ, FCF-cell Ⓣ, unequally disposed Ⓤ, the Ⓤ
offset, FCF-cell Ⓤ, the FCF-cell Ⓤ amount,
translation ▶, reference parentheses, the TED
box, dimension-letter Ⓓ, FCF-cell Ⓓ, unit-basis
UB (size/angle), FCF-cell UB, average AVG
(size/angle), zone MMC / LMC, diametral ⌀,
datum-letter MMC / LMC, arrows-outside, limit
sheet consume, and not-to-scale sheet consume
already letter. UI Mark-as-FCF-average is the
pairing chrome, not this seat. Overlay size/angle
AVG stays #1117.

## What this is not

* Full D7
* A redo of Wave 188 #1185 (FCF unit-basis furniture)
* A redo of Wave 177 #1117 (average dimension furniture)
* A redo of Wave 177 #1116 (Mark-as-average UI on a size or angle)
* Mark-as-FCF-average UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
