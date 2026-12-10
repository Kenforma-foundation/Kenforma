# D7 offset value after unequally disposed Ⓤ (Wave 171)

**Status:** one leftover furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1076 leftover: authored `unequally_disposed_offset=`
now letters the Y14.5 **amount after Ⓤ** on the 3D
overlay, in the FCF cell, and on a shop-sheet
`LinearDimension`.

* `DeclaredDimension.unequally_disposed_offset` is that
  number (millimetres). A Quantity is accepted.
  Passing the offset without `unequally_disposed=True`
  still letters `Ⓤ` — the leftover *is* that amount.
  `unequally_disposed=True` without an offset stays the
  #1076 glyph-only form (`5.000 Ⓤ`).
* Overlay: `5.000 Ⓤ 0.100`. The same offset-span /
  circular-leader / through-line / angular-arc furniture
  the kind already uses. The amount sits *with* the
  circled U, inside a not-to-scale underline, basic box,
  or reference parenthesis; nX stays outside; `ST` stays
  outside that wrap; `Ⓔ` / `Ⓕ` / `Ⓟ` / `Ⓘ` /
  `Ⓣ` stay before `Ⓤ`; `EQ SP` / `CF` / `↔` /
  `↻` / `◎` stay after the amount; `TYP` stays after
  those.
* FCF cell: `|⊥|0.050 Ⓤ 0.100|A|`, ASCII
  `|PERP|0.050(U)0.100|A|`. MMC and `Ⓣ` stay before
  `Ⓤ`. `_semantic_three` includes the offset so a
  sheet frame that drops or changes the amount is not a
  view of the declaration.
* Sheet `LinearDimension` consume letters
  ` Ⓤ 0.100` after the printed band
  (`5.000 ±0.100 Ⓤ 0.100`).
  `declared_unequally_disposed_offset_for` is that
  consume — the same walk
  `declared_unequally_disposed_for` already uses.
* Magnitude ≥ 0 (unilateral inside is `Ⓤ 0.000`).
  A negative offset is refused. A bool is refused.
  Allowed on `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`. Refused on `ORDINATE` /
  `BASELINE` / `CHAIN` / `ORIGIN` / `HOLE` — those
  kinds already refuse `Ⓤ`.

`UNEQUALLY_DISPOSED_NOTE` stays the shop-drawing ` Ⓤ`
(U+24CA). The leftover is the number after that glyph,
not a second symbol.

The 3D / FCF / sheet `Ⓤ` flag stays #1076
(`DeclaredDimension.unequally_disposed` /
`ToleranceZone.unequally_disposed` /
`PresentationCallout.unequally_disposed`). This slice
is the amount after the circled U.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 171: first unused honest D7
sibling after unequally disposed Ⓤ (#1076). Wave 170
held “offset value after Ⓤ”. Envelope Ⓔ, free state
Ⓕ, projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
and unequally disposed Ⓤ already letter on the 3D
overlay, in the FCF cell, and on a sheet
`LinearDimension`. The held #1076 note was the
numeric amount after the circled U.

## What this is not

* Full D7
* A redo of Wave 170 #1076 (Y14.5 unequally disposed `Ⓤ`)
* A redo of Wave 169 #1070 (FCF-cell / sheet `Ⓣ`)
* A redo of Wave 168 #1062 (3D overlay `Ⓣ`)
* A redo of Wave 167 #1057 (Y14.5 independency `Ⓘ`)
* A redo of Wave 166 #1052 (Y14.5 projected `Ⓟ`)
* A redo of Wave 165 #1046 (Y14.5 free-state `Ⓕ`)
* A redo of Wave 164 #1038 (Y14.5 §2.7.1 envelope `Ⓔ`)
* Mark-as-unequally-disposed UI (already #1074; this
  slice does not add an offset field to that dialog)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
