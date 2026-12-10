# D7 diametral zone furniture (Wave 179)

**Status:** one furniture + FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1123 leftover sibling: authored `diametral=True`
now letters Y14.5 **diametral zone** `⌀` on the 3D
overlay, in the FCF cell, and on a shop-sheet
`LinearDimension`. Mark-as-diametral UI stays the chrome
pairing — this seat does not re-do that chrome.

`diametral=True` on a declared size or angle paints the
diametral-zone form on the 3D presentation overlay:

* `⌀` before a size or angle (`⌀5.000`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the prefix sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
  (`4X ⌀5.000`); `ST` stays outside that wrap; envelope
  `Ⓔ`, free-state `Ⓕ`, projected `Ⓟ`, independency
  `Ⓘ`, tangent plane `Ⓣ`, unequally disposed
  `Ⓤ`, translation `▶`, derived `Ⓓ`, unit-basis
  `UB`, average `AVG`, MMC `Ⓜ`, and LMC `Ⓛ` stay
  after this prefix; `EQ SP` / `CF` / `↔` / `↻` /
  `◎` stay after those notes; `TYP` stays after those
* composes with a plus-minus band (`⌀5.000 ±0.100`)
* composes with `places=N` (`4X ⌀5.000`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True` (`⌀5.000 Ⓔ`)
* composes with `free_state=True` (`⌀5.000 Ⓕ`)
* composes with `projected=True` (`⌀5.000 Ⓟ`)
* composes with `independency=True` (`⌀5.000 Ⓘ`)
* composes with `tangent_plane=True` (`⌀5.000 Ⓣ`)
* composes with `unequally_disposed=True` (`⌀5.000 Ⓤ`)
* composes with `translation=True` (`⌀5.000 ▶`)
* composes with `derived=True` (`⌀5.000 Ⓓ`)
* composes with `unit_basis=True` (`⌀5.000 UB`)
* composes with `average=True` (`⌀5.000 AVG`)
* composes with `mmc=True` (`⌀5.000 Ⓜ`)
* composes with `lmc=True` (`⌀5.000 Ⓛ`)
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  `translation=True`, `derived=True`,
  `unit_basis=True`, `average=True`, and
  `mmc=True`
  (`⌀5.000 Ⓔ Ⓕ Ⓟ Ⓘ Ⓣ Ⓤ ▶ Ⓓ UB AVG Ⓜ`)
* composes with `equally_spaced=True` (`⌀5.000 EQ SP`)
* composes with `continuous_feature=True` (`⌀5.000 CF`)
* composes with `between=True` (`⌀5.000 ↔`)
* composes with `all_around=True` (`⌀5.000 ↻`)
* composes with `all_over=True` (`⌀5.000 ◎`)
* composes with `typical=True` (`⌀5.000 TYP`)
* composes with `thru=True` (`⌀8.000 THRU`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  diametral zone)
* `DIAMETER` / `DIAMETRAL` already letter this
  prefix; the flag does not double-letter

FCF-cell / sheet consume of the same flag:

* `NamedFace.tolerance(..., diametral=True)` and
  `ToleranceZone(..., diametral=True)` letter `⌀`
  before the zone value (`|⏤|⌀0.100|`, ASCII
  `|STR|D0.100|`). MMC stays after this prefix
  (`⌀0.100 Ⓜ`). Average stays after this
  prefix (`⌀0.100 AVG`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`D0.100`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)` /
  derived `(D)` / unit basis `(UB)` / average `(AVG)`.
* `_semantic_three` already includes the flag so a
  sheet frame that drops ⌀ is not a view of the
  declaration.
* `ToleranceZone.diametral` is the D5 field. The
  leftover does not add a second boolean, and does
  not double-letter when the zone is already
  diametral.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.diametral=True` letters
  `⌀` before the printed band (`⌀5.000 ±0.100`).
* `declared_diametral_for` is that consume — the
  same walk `declared_lmc_for` already uses.
* A plain linear / a zone without `diametral=`
  stays unchanged.

The overlay prefix is `CIRCULAR_DIAMETER_PREFIX`
(U+2300 — the same `DIAMETER_SYMBOL` glyph SVG /
LaTeX / DXF / PDF already carry for circular
leaders). The flag is `diametral=`.

`LINEAR` without `diametral=` stays the
offset span. `mmc=True` / `lmc=True` stay
#1123 (`Ⓜ` / `Ⓛ`). `average=True` stays
#1117 (`AVG`). Mark-as-diametral stays the UI
chrome sibling.

The smallest honest author switch is
`DeclaredDimension.diametral` /
`PresentationCallout.diametral` /
`NamedFace.tolerance(..., diametral=True)` —
the same note-composition seam MMC used —
plus the FCF-cell / sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 179: D7 diametral zone ⌀ furniture
pairing Mark as diametral — first unused honest sibling
after MMC Ⓜ / LMC Ⓛ (#1123). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, and MMC / LMC already
letter in the FCF cell / on the sheet. Overlay
circled-letter / spelled notes stay the D7 symbol
family. UI Mark-as-diametral is the pairing chrome,
not this seat.

## What this is not

* Full D7
* A redo of Wave 178 #1123 (D7 MMC/LMC furniture)
* A redo of Wave 178 #1122 (Mark-as-MMC/LMC UI)
* A redo of Wave 177 #1117 (D7 average furniture)
* A redo of Wave 177 #1116 (Mark-as-average UI)
* A redo of `ToleranceZone.diametral` / `DimensionKind.DIAMETRAL`
  (that glyph stays the circular-leader / FCF prefix; this
  leftover is the boolean sibling after MMC that letters
  ⌀ on a LINEAR size and wires `NamedFace.tolerance(...,
  diametral=True)`)
* Mark-as-diametral UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
