# D7 FCF unequally disposed offset (Wave 184)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1156 leftover: authored `unequally_disposed_offset=`
now letters the Y14.5 **amount after Ⓤ** in the FCF
cell on `NamedFace.tolerance` / `ToleranceZone`, without
redoing glyph-only FCF Ⓤ (#1156) or the dimension-letter
amount (#1082).

* `NamedFace.tolerance(..., unequally_disposed_offset=0.1)`
  and `ToleranceZone(..., unequally_disposed_offset=0.1)`
  letter `Ⓤ 0.100` after the zone value
  (`|⌓|0.050 Ⓤ 0.100|A|`, ASCII
  `|PROFS|0.050(U)0.100|A|`). Passing the offset
  without `unequally_disposed=True` still letters `Ⓤ`
  — the leftover *is* that amount.
  `unequally_disposed=True` without an offset stays the
  #1156 glyph-only form (`|⌓|0.050 Ⓤ|A|`).
* MMC / `Ⓣ` stay before this note
  (`⌀0.100 Ⓜ Ⓣ Ⓤ 0.100`). The amount sits
  *with* the circled U. `▶` / `Ⓓ` stay after
  (`0.050 Ⓣ Ⓤ 0.100 ▶ Ⓓ`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(U)0.100`), same as glyph-only `(U)` /
  translation `(>)`. The leftover *is* that wider
  zone cell.
* `_semantic_three` includes the offset so a sheet
  frame that drops or changes the amount is not a
  view of the declaration.
* Magnitude ≥ 0 (unilateral inside is `Ⓤ 0.000`).
  A Quantity is accepted. A negative offset is
  refused. A bool is refused.

Mark-as-unequally-disposed-offset UI stays #1154. The
3D size/angle overlay amount (`DeclaredDimension.unequally_disposed_offset`)
stays #1082. Glyph-only FCF Ⓤ stays #1156. This leftover
is the FCF-cell amount.

`UNEQUALLY_DISPOSED_NOTE` / `UNEQUALLY_DISPOSED_SYMBOL`
is the shop-drawing ` Ⓤ` (U+24CA). ASCII FCF is
`(U)0.100`. The field is `unequally_disposed_offset=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 184: D7 FCF unequally disposed
offset on `ToleranceZone` — first unused honest sibling
after #1156 glyph-only FCF Ⓤ. Wave 183 locked the
circled U in the feature-control frame cell and held
this number. Dimension-letter `Ⓤ` stays #1076. The
#1082 amount on a size or angle is not this slice.
UI Wave 183 wrote `unequally_disposed_offset=` onto a
size or angle (#1154) and parked the FCF-cell amount.

## What this is not

* Full D7
* A redo of Wave 183 #1156 (glyph-only FCF Ⓤ)
* A redo of Wave 183 #1154 (Mark-as-unequally-disposed-offset UI)
* A redo of Wave 171 #1082 (dimension-letter amount after `Ⓤ`)
* A redo of Wave 170 #1076 (dimension-letter `Ⓤ`)
* A redo of Wave 170 #1074 (Mark-as-unequally-disposed UI)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
