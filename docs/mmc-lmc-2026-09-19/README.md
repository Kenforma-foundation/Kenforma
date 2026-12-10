# D7 MMC / LMC furniture (Wave 178)

**Status:** one furniture + FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1117 leftover sibling: authored `mmc=True` / `lmc=True`
now letters Y14.5 **MMC** `Ⓜ` / **LMC** `Ⓛ` on the 3D
overlay, in the FCF cell, and on a shop-sheet
`LinearDimension`. Mark-as-MMC/LMC UI stays the chrome
pairing — this seat does not re-do that chrome.

`mmc=True` on a declared size or angle paints the MMC
form on the 3D presentation overlay:

* `Ⓜ` after a size or angle (`5.000 Ⓜ`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; envelope `Ⓔ`,
  free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, tangent plane `Ⓣ`, unequally disposed
  `Ⓤ`, translation `▶`, derived `Ⓓ`, unit-basis
  `UB`, and average `AVG` stay before this note;
  `EQ SP` / `CF` / `↔` / `↻` / `◎` stay after this
  note; `TYP` stays after those
* composes with a plus-minus band (`5.000 ±0.100 Ⓜ`)
* composes with `places=N` (`4X 5.000 Ⓜ`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`5.000 Ⓔ Ⓜ`)
* composes with `free_state=True` (`5.000 Ⓕ Ⓜ`)
* composes with `projected=True` (`5.000 Ⓟ Ⓜ`)
* composes with `independency=True` (`5.000 Ⓘ Ⓜ`)
* composes with `tangent_plane=True` (`5.000 Ⓣ Ⓜ`)
* composes with `unequally_disposed=True` (`5.000 Ⓤ Ⓜ`)
* composes with `translation=True` (`5.000 ▶ Ⓜ`)
* composes with `derived=True` (`5.000 Ⓓ Ⓜ`)
* composes with `unit_basis=True` (`5.000 UB Ⓜ`)
* composes with `average=True` (`5.000 AVG Ⓜ`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  `translation=True`, `derived=True`,
  `unit_basis=True`, and `average=True`
  (`5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ ▶ Ⓓ UB AVG Ⓜ`)
* composes with `equally_spaced=True` (`5.000 Ⓜ EQ SP`)
* composes with `continuous_feature=True` (`5.000 Ⓜ CF`)
* composes with `between=True` (`5.000 Ⓜ ↔`)
* composes with `all_around=True` (`5.000 Ⓜ ↻`)
* composes with `all_over=True` (`5.000 Ⓜ ◎`)
* composes with `typical=True` (`5.000 Ⓜ TYP`)
* composes with `thru=True` (`⌀8.000 THRU Ⓜ`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not an
  MMC / LMC note)
* `lmc=True` is the mutually exclusive LMC sibling
  (`5.000 Ⓛ`); refused together with `mmc=True`

FCF-cell / sheet consume of the same flags:

* `NamedFace.tolerance(..., mmc=True)` and
  `ToleranceZone(..., mmc=True)` letter `Ⓜ`
  after the zone value (`|⊥|0.050 Ⓜ|A|`, ASCII
  `|PERP|0.050(M)|A|`). Average stays before this
  note (`0.050 AVG Ⓜ`). Unit basis stays before
  this note (`0.050 UB Ⓜ`).
* `lmc=True` letters `Ⓛ` / `(L)` the same way.
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(M)` / `0.050(L)`), same as tangent `(T)` /
  unequally disposed `(U)` / translation `(>)` /
  derived `(D)` / unit basis `(UB)` / average `(AVG)`.
* `_semantic_three` includes the flags so a sheet frame
  that drops Ⓜ / Ⓛ is not a view of the declaration.
* Modifier.MMC / LMC already letter this glyph after
  the value. The leftover flag does not double-letter
  when the modifier already carries that circled
  letter, and refuses a conflicting pair
  (`mmc=True` + modifier LMC, or `lmc=True` +
  modifier MMC).
* A `LinearDimension` that is a view of a
  `DeclaredDimension.mmc=True` letters
  ` Ⓜ` after the printed band (`5.000 ±0.100 Ⓜ`).
* `declared_mmc_for` / `declared_lmc_for` are that
  consume — the same walk `declared_average_for`
  already uses.
* A plain linear / a zone without `mmc=` / `lmc=`
  stays unchanged.

`MMC_NOTE` is the shop-drawing ` Ⓜ`
(U+24C2 — the same `MMC_SYMBOL` glyph SVG /
LaTeX / DXF / PDF already carry for Ⓔ / Ⓕ /
Ⓟ / AVG). `LMC_NOTE` is ` Ⓛ` (U+24C1).
The 3D suffix is that same circled letter.
The flags are `mmc=` / `lmc=`.

`LINEAR` without `mmc=` / `lmc=` stays the
offset span. `average=True` stays #1117
(`AVG`). `unit_basis=True` stays #1111
(`UB`). `derived=True` stays #1105
(`Ⓓ`). Mark-as-MMC/LMC stays the UI
chrome sibling.

The smallest honest author switch is
`DeclaredDimension.mmc` / `DeclaredDimension.lmc`
/ `PresentationCallout.mmc` /
`PresentationCallout.lmc` — the same
note-composition seam average used —
plus the FCF-cell / sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 178: D7 MMC Ⓜ / LMC Ⓛ furniture
pairing Mark as MMC/LMC — first unused honest sibling
after average AVG (#1117). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, the TED box, derived Ⓓ,
unit-basis UB, and average AVG already letter in the
FCF cell / on the sheet. Overlay circled-letter /
spelled notes stay the D7 symbol family. UI
Mark-as-MMC/LMC is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 177 #1117 (D7 average furniture)
* A redo of Wave 177 #1116 (Mark-as-average UI)
* A redo of Wave 176 #1111 (D7 unit-basis furniture)
* A redo of Wave 176 #1110 (Mark-as-unit-basis UI)
* A redo of Modifier.MMC / LMC on the existing
  `ToleranceZone.modifier` field (that glyph stays
  after the zone value; this leftover is the
  boolean sibling after AVG)
* Mark-as-MMC/LMC UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
