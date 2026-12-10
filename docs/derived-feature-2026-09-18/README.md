# D7 derived-feature furniture (Wave 175)

**Status:** one furniture + FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1098 leftover sibling: authored `derived=True` now
letters Y14.5 **derived-feature** `Ⓓ` on the 3D overlay,
in the FCF cell, and on a shop-sheet `LinearDimension`.
Mark-as-derived UI stays the chrome pairing — this seat
does not re-do that chrome.

`derived=True` on a declared size or angle paints the
derived-feature form on the 3D presentation overlay:

* `Ⓓ` after a size or angle (`5.000 Ⓓ`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; envelope `Ⓔ`,
  free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, tangent plane `Ⓣ`, unequally disposed
  `Ⓤ`, and translation `▶` stay before this
  note; `EQ SP` / `CF` / `↔` / `↻` / `◎` stay
  after this note; `TYP` stays after those
* composes with a plus-minus band (`5.000 ±0.100 Ⓓ`)
* composes with `places=N` (`4X 5.000 Ⓓ`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`5.000 Ⓔ Ⓓ`)
* composes with `free_state=True` (`5.000 Ⓕ Ⓓ`)
* composes with `projected=True` (`5.000 Ⓟ Ⓓ`)
* composes with `independency=True` (`5.000 Ⓘ Ⓓ`)
* composes with `tangent_plane=True` (`5.000 Ⓣ Ⓓ`)
* composes with `unequally_disposed=True` (`5.000 Ⓤ Ⓓ`)
* composes with `translation=True` (`5.000 ▶ Ⓓ`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  and `translation=True`
  (`5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ ▶ Ⓓ`)
* composes with `equally_spaced=True` (`5.000 Ⓓ EQ SP`)
* composes with `continuous_feature=True` (`5.000 Ⓓ CF`)
* composes with `between=True` (`5.000 Ⓓ ↔`)
* composes with `all_around=True` (`5.000 Ⓓ ↻`)
* composes with `all_over=True` (`5.000 Ⓓ ◎`)
* composes with `typical=True` (`5.000 Ⓓ TYP`)
* composes with `thru=True` (`⌀8.000 THRU Ⓓ`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  derived-feature note)

FCF-cell / sheet consume of the same flag:

* `NamedFace.tolerance(..., derived=True)` and
  `ToleranceZone(..., derived=True)` letter `Ⓓ`
  after the zone value (`|⊥|0.050 Ⓓ|A|`, ASCII
  `|PERP|0.050(D)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ Ⓓ`). Translation stays before this
  note (`0.050 ▶ Ⓓ`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(D)`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)`.
* `_semantic_three` includes the flag so a sheet frame
  that drops Ⓓ is not a view of the declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.derived=True` letters
  ` Ⓓ` after the printed band (`5.000 ±0.100 Ⓓ`).
* `declared_derived_for` is that consume — the same
  walk `declared_translation_for` already uses.
* A plain linear / a zone without `derived=`
  stays unchanged.

`DERIVED_NOTE` is the shop-drawing ` Ⓓ`
(U+24B9 — the same `DERIVED_SYMBOL` glyph SVG /
LaTeX / DXF / PDF already carry for Ⓔ / Ⓕ /
Ⓟ / Ⓘ / Ⓣ / Ⓤ / ▶ / ◎ / ↻ / ↔). The
3D suffix is that same ` Ⓓ`. The flag is
`derived=`.

`LINEAR` without `derived=` stays the
offset span. `basic=True` stays #1098
(TED box). `reference=True` stays #1092
(parentheses). `translation=True` stays
#1088 (`▶`). `unequally_disposed=True`
stays #1076 (`Ⓤ`). Mark-as-derived
stays the UI chrome sibling.

The smallest honest author switch is
`DeclaredDimension.derived` /
`PresentationCallout.derived` — the same
note-composition seam translation used —
plus the FCF-cell / sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 175: D7 derived-feature furniture
pairing Mark as derived — first unused honest sibling
after TED box (#1098). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, and the TED box already letter
in the FCF cell / on the sheet. Overlay circled-letter
notes stay the D7 symbol family. UI Mark-as-derived is
the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 174 #1098 (D7 basic dimension TED box)
* A redo of Wave 174 #1097 (Mark-as-basic UI)
* A redo of Wave 173 #1092 (FCF-cell / sheet reference parentheses)
* A redo of Wave 173 #1091 (Mark-as-reference UI)
* A redo of Wave 172 #1088 (FCF-cell translation triangle)
* Mark-as-derived UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
