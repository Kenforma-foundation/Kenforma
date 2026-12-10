# D7 3D / sheet unequally disposed (Wave 170)

**Status:** one furniture + consume slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1070 leftover sibling: authored `unequally_disposed=`
now letters Y14.5 **Ⓤ** on the 3D overlay, in the FCF
cell, and on a shop-sheet `LinearDimension`.

`unequally_disposed=True` on a declared size or angle
paints the unequally-disposed form on the 3D
presentation overlay:

* `Ⓤ` after a size or angle (`5.000 Ⓤ`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; envelope `Ⓔ`,
  free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, and tangent plane `Ⓣ` stay before this
  note; `EQ SP` / `CF` / `↔` / `↻` / `◎` stay
  after this note; `TYP` stays after those
* composes with a plus-minus band (`5.000 ±0.100 Ⓤ`)
* composes with `places=N` (`4X 5.000 Ⓤ`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`5.000 Ⓔ Ⓤ`)
* composes with `free_state=True` (`5.000 Ⓕ Ⓤ`)
* composes with `projected=True` (`5.000 Ⓟ Ⓤ`)
* composes with `independency=True` (`5.000 Ⓘ Ⓤ`)
* composes with `tangent_plane=True` (`5.000 Ⓣ Ⓤ`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`, and
  `tangent_plane=True`
  (`5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ`)
* composes with `equally_spaced=True` (`5.000 Ⓤ EQ SP`)
* composes with `continuous_feature=True` (`5.000 Ⓤ CF`)
* composes with `between=True` (`5.000 Ⓤ ↔`)
* composes with `all_around=True` (`5.000 Ⓤ ↻`)
* composes with `all_over=True` (`5.000 Ⓤ ◎`)
* composes with `typical=True` (`5.000 Ⓤ TYP`)
* composes with `thru=True` (`⌀8.000 THRU Ⓤ`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not an
  unequally-disposed note)

FCF-cell / sheet consume of the same flag:

* `NamedFace.tolerance(..., unequally_disposed=True)` and
  `ToleranceZone(..., unequally_disposed=True)` letter `Ⓤ`
  after the zone value (`|⊥|0.050 Ⓤ|A|`, ASCII
  `|PERP|0.050(U)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ Ⓤ`). Tangent plane stays before this
  note (`0.050 Ⓣ Ⓤ`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* `_semantic_three` includes the flag so a sheet frame
  that drops Ⓤ is not a view of the declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.unequally_disposed=True` letters
  ` Ⓤ` after the printed band (`5.000 ±0.100 Ⓤ`).
* `declared_unequally_disposed_for` is that consume —
  the same walk `declared_tangent_plane_for` already
  uses.
* A plain linear / a zone without `unequally_disposed=`
  stays unchanged.

`UNEQUALLY_DISPOSED_NOTE` is the shop-drawing ` Ⓤ`
(U+24CA — the same `UNEQUALLY_DISPOSED_SYMBOL` glyph SVG /
LaTeX / DXF / PDF already carry for Ⓔ / Ⓕ /
Ⓟ / Ⓘ / Ⓣ / ◎ / ↻ / ↔). The 3D suffix is
that same ` Ⓤ`. The flag is `unequally_disposed=`.
The offset value after `Ⓤ` is not this slice.

`LINEAR` without `unequally_disposed=` stays the
offset span. `tangent_plane=True` stays
#1062 / #1070 (`Ⓣ`). `independency=True` stays
#1057 (`Ⓘ`). `projected=True` stays
#1052 (`Ⓟ`). `free_state=True` stays
#1046 (`Ⓕ`). `envelope=True` stays
#1038 (`Ⓔ`).

The smallest honest author switch is
`DeclaredDimension.unequally_disposed` /
`PresentationCallout.unequally_disposed` — the same
note-composition seam tangent plane used — plus the
FCF-cell / sheet consume #1070 parked as the extra
Ⓤ sibling off that branch.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 170: first unused honest D7
draughting after FCF-cell / sheet `tangent_plane=`
consume (#1070). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, and tangent plane Ⓣ
already letter on the 3D overlay; #1070 consumed Ⓣ
in the FCF cell and on a sheet `LinearDimension`.
The extra Ⓤ sibling was off that branch.

## What this is not

* Full D7
* A redo of Wave 169 #1070 (FCF-cell / sheet `Ⓣ`)
* A redo of Wave 168 #1062 (3D overlay `Ⓣ`)
* A redo of Wave 167 #1057 (Y14.5 independency `Ⓘ`)
* A redo of Wave 166 #1052 (Y14.5 projected `Ⓟ`)
* A redo of Wave 165 #1046 (Y14.5 free-state `Ⓕ`)
* A redo of Wave 164 #1038 (Y14.5 §2.7.1 envelope `Ⓔ`)
* The offset value after `Ⓤ` (still later)
* Mark-as-unequally-disposed UI (still later)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
