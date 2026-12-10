# D7 FCF-cell unequally disposed Ⓤ (Wave 183)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1074 / #1076 `udp_place` leftover: authored
`unequally_disposed=` now lands in the FCF cell on
`NamedFace.tolerance`, without redoing dimension-letter
`Ⓤ` (#1076) or the amount after `Ⓤ` (#1082).

* `NamedFace.tolerance(..., unequally_disposed=True)`
  and `ToleranceZone(..., unequally_disposed=True)`
  letter `Ⓤ` after the zone value
  (`|⌓|0.050 Ⓤ|A|`, ASCII `|PROFS|0.050(U)|A|`).
  MMC / `Ⓣ` stay before this note
  (`⌀0.100 Ⓜ Ⓣ Ⓤ`). `▶` / `Ⓓ` stay after
  (`0.050 Ⓣ Ⓤ ▶ Ⓓ`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(U)`), same as MMC `(M)` / tangent `(T)` /
  translation `(>)`. The leftover *is* that wider
  zone cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops Ⓤ is not a view of the
  declaration.
* A zone without `unequally_disposed=` stays
  unchanged.

Mark-as-unequally-disposed UI stays #1074. The 3D
size/angle overlay `Ⓤ` (`DeclaredDimension.unequally_disposed`)
stays #1076. The amount after `Ⓤ` stays #1082.
This leftover is the FCF cell.

`UNEQUALLY_DISPOSED_NOTE` / `UNEQUALLY_DISPOSED_SYMBOL`
is the shop-drawing ` Ⓤ` (U+24CA). ASCII FCF is
`(U)`. The flag is `unequally_disposed=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 183: D7 FCF-cell unequally
disposed Ⓤ on `NamedFace.tolerance` — the note
#1074 / #1076 `udp_place` held. Envelope Ⓔ, free
state Ⓕ, projected Ⓟ, independency Ⓘ, and
tangent plane Ⓣ already letter in the FCF cell.
UI Wave 170 wrote `unequally_disposed=True` onto a
size or angle and parked the FCF-cell Ⓤ.
Dimension-letter `Ⓤ` and the #1082 amount are
not this slice. Limit sheet consume stays #1147.

## What this is not

* Full D7
* A redo of Wave 182 #1147 (limit sheet consume)
* A redo of Wave 171 #1082 (offset value after `Ⓤ`)
* A redo of Wave 170 #1076 (dimension-letter `Ⓤ`)
* A redo of Wave 170 #1074 (Mark-as-unequally-disposed UI)
* A redo of Wave 169 #1070 (FCF-cell / sheet `Ⓣ`)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
