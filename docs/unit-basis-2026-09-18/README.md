# D7 unit-basis furniture (Wave 176)

**Status:** one furniture + FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1105 leftover sibling: authored `unit_basis=True` now
letters Y14.5 **unit-basis** `UB` on the 3D overlay,
in the FCF cell, and on a shop-sheet `LinearDimension`.
Mark-as-unit-basis UI stays the chrome pairing — this seat
does not re-do that chrome.

`unit_basis=True` on a declared size or angle paints the
unit-basis form on the 3D presentation overlay:

* `UB` after a size or angle (`5.000 UB`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; envelope `Ⓔ`,
  free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, tangent plane `Ⓣ`, unequally disposed
  `Ⓤ`, translation `▶`, and derived `Ⓓ` stay
  before this note; `EQ SP` / `CF` / `↔` / `↻` /
  `◎` stay after this note; `TYP` stays after those
* composes with a plus-minus band (`5.000 ±0.100 UB`)
* composes with `places=N` (`4X 5.000 UB`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`5.000 Ⓔ UB`)
* composes with `free_state=True` (`5.000 Ⓕ UB`)
* composes with `projected=True` (`5.000 Ⓟ UB`)
* composes with `independency=True` (`5.000 Ⓘ UB`)
* composes with `tangent_plane=True` (`5.000 Ⓣ UB`)
* composes with `unequally_disposed=True` (`5.000 Ⓤ UB`)
* composes with `translation=True` (`5.000 ▶ UB`)
* composes with `derived=True` (`5.000 Ⓓ UB`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  `translation=True`, and `derived=True`
  (`5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ ▶ Ⓓ UB`)
* composes with `equally_spaced=True` (`5.000 UB EQ SP`)
* composes with `continuous_feature=True` (`5.000 UB CF`)
* composes with `between=True` (`5.000 UB ↔`)
* composes with `all_around=True` (`5.000 UB ↻`)
* composes with `all_over=True` (`5.000 UB ◎`)
* composes with `typical=True` (`5.000 UB TYP`)
* composes with `thru=True` (`⌀8.000 THRU UB`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  unit-basis note)

FCF-cell / sheet consume of the same flag:

* `NamedFace.tolerance(..., unit_basis=True)` and
  `ToleranceZone(..., unit_basis=True)` letter `UB`
  after the zone value (`|⊥|0.050 UB|A|`, ASCII
  `|PERP|0.050(UB)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ UB`). Derived stays before this
  note (`0.050 Ⓓ UB`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(UB)`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)` /
  derived `(D)`.
* `_semantic_three` includes the flag so a sheet frame
  that drops UB is not a view of the declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.unit_basis=True` letters
  ` UB` after the printed band (`5.000 ±0.100 UB`).
* `declared_unit_basis_for` is that consume — the same
  walk `declared_derived_for` already uses.
* A plain linear / a zone without `unit_basis=`
  stays unchanged.

`UNIT_BASIS_NOTE` is the shop-drawing ` UB`
(the same `UNIT_BASIS_SYMBOL` letters SVG /
LaTeX / DXF / PDF already carry for CF / ST /
TYP / THRU / EQ SP). The 3D suffix is that same
` UB`. The flag is `unit_basis=`.

`LINEAR` without `unit_basis=` stays the
offset span. `derived=True` stays #1105
(`Ⓓ`). `basic=True` stays #1098
(TED box). `reference=True` stays #1092
(parentheses). `translation=True` stays
#1088 (`▶`). `unequally_disposed=True`
stays #1076 (`Ⓤ`). Mark-as-unit-basis
stays the UI chrome sibling.

The smallest honest author switch is
`DeclaredDimension.unit_basis` /
`PresentationCallout.unit_basis` — the same
note-composition seam derived used —
plus the FCF-cell / sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 176: D7 unit-basis furniture
pairing Mark as unit-basis — first unused honest sibling
after derived Ⓓ (#1105). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, the TED box, and derived Ⓓ
already letter in the FCF cell / on the sheet. Overlay
circled-letter / spelled notes stay the D7 symbol family.
UI Mark-as-unit-basis is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 175 #1105 (D7 derived-feature furniture)
* A redo of Wave 175 #1104 (Mark-as-derived UI)
* A redo of Wave 174 #1098 (D7 basic dimension TED box)
* A redo of Wave 174 #1097 (Mark-as-basic UI)
* A redo of Wave 173 #1092 (FCF-cell / sheet reference parentheses)
* Mark-as-unit-basis UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
