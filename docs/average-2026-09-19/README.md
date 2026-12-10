# D7 average furniture (Wave 177)

**Status:** one furniture + FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1111 leftover sibling: authored `average=True` now
letters Y14.5 **average** `AVG` on the 3D overlay,
in the FCF cell, and on a shop-sheet `LinearDimension`.
Mark-as-average UI stays the chrome pairing — this seat
does not re-do that chrome.

`average=True` on a declared size or angle paints the
average form on the 3D presentation overlay:

* `AVG` after a size or angle (`5.000 AVG`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; envelope `Ⓔ`,
  free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, tangent plane `Ⓣ`, unequally disposed
  `Ⓤ`, translation `▶`, derived `Ⓓ`, and
  unit-basis `UB` stay before this note; `EQ SP` /
  `CF` / `↔` / `↻` / `◎` stay after this note;
  `TYP` stays after those
* composes with a plus-minus band (`5.000 ±0.100 AVG`)
* composes with `places=N` (`4X 5.000 AVG`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`5.000 Ⓔ AVG`)
* composes with `free_state=True` (`5.000 Ⓕ AVG`)
* composes with `projected=True` (`5.000 Ⓟ AVG`)
* composes with `independency=True` (`5.000 Ⓘ AVG`)
* composes with `tangent_plane=True` (`5.000 Ⓣ AVG`)
* composes with `unequally_disposed=True` (`5.000 Ⓤ AVG`)
* composes with `translation=True` (`5.000 ▶ AVG`)
* composes with `derived=True` (`5.000 Ⓓ AVG`)
* composes with `unit_basis=True` (`5.000 UB AVG`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  `translation=True`, `derived=True`, and
  `unit_basis=True`
  (`5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ ▶ Ⓓ UB AVG`)
* composes with `equally_spaced=True` (`5.000 AVG EQ SP`)
* composes with `continuous_feature=True` (`5.000 AVG CF`)
* composes with `between=True` (`5.000 AVG ↔`)
* composes with `all_around=True` (`5.000 AVG ↻`)
* composes with `all_over=True` (`5.000 AVG ◎`)
* composes with `typical=True` (`5.000 AVG TYP`)
* composes with `thru=True` (`⌀8.000 THRU AVG`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not an
  average note)

FCF-cell / sheet consume of the same flag:

* `NamedFace.tolerance(..., average=True)` and
  `ToleranceZone(..., average=True)` letter `AVG`
  after the zone value (`|⊥|0.050 AVG|A|`, ASCII
  `|PERP|0.050(AVG)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ AVG`). Unit basis stays before this
  note (`0.050 UB AVG`). Derived stays before this
  note (`0.050 Ⓓ AVG`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(AVG)`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)` /
  derived `(D)` / unit basis `(UB)`.
* `_semantic_three` includes the flag so a sheet frame
  that drops AVG is not a view of the declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.average=True` letters
  ` AVG` after the printed band (`5.000 ±0.100 AVG`).
* `declared_average_for` is that consume — the same
  walk `declared_unit_basis_for` already uses.
* A plain linear / a zone without `average=`
  stays unchanged.

`AVERAGE_NOTE` is the shop-drawing ` AVG`
(the same `AVERAGE_SYMBOL` letters SVG /
LaTeX / DXF / PDF already carry for CF / ST /
TYP / THRU / EQ SP / UB). The 3D suffix is that
same ` AVG`. The flag is `average=`.

`LINEAR` without `average=` stays the
offset span. `unit_basis=True` stays #1111
(`UB`). `derived=True` stays #1105
(`Ⓓ`). `basic=True` stays #1098
(TED box). `reference=True` stays #1092
(parentheses). `translation=True` stays
#1088 (`▶`). `unequally_disposed=True`
stays #1076 (`Ⓤ`). Mark-as-average
stays the UI chrome sibling.

The smallest honest author switch is
`DeclaredDimension.average` /
`PresentationCallout.average` — the same
note-composition seam unit-basis used —
plus the FCF-cell / sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 177: D7 average furniture
pairing Mark as average — first unused honest sibling
after unit-basis UB (#1111). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, the TED box, derived Ⓓ, and
unit-basis UB already letter in the FCF cell / on the
sheet. Overlay circled-letter / spelled notes stay the
D7 symbol family. UI Mark-as-average is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 176 #1111 (D7 unit-basis furniture)
* A redo of Wave 176 #1110 (Mark-as-unit-basis UI)
* A redo of Wave 175 #1105 (D7 derived-feature furniture)
* A redo of Wave 175 #1104 (Mark-as-derived UI)
* A redo of Wave 174 #1098 (D7 basic dimension TED box)
* A redo of Wave 174 #1097 (Mark-as-basic UI)
* Mark-as-average UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
