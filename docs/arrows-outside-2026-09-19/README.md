# D7 arrows-outside furniture (Wave 181)

**Status:** one furniture + overlay / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1135 leftover sibling: authored `arrows_outside=True`
now letters the Y14.5 §1.7.2 / §1.7.6 **arrows-outside**
form on the 3D overlay and on a shop-sheet
`LinearDimension`. Mark-as-arrows-outside UI stays the
chrome pairing — this seat does not re-do that chrome.

`arrows_outside=True` on a declared size or angle paints
the outside form on the 3D presentation overlay:

* tips stay on the extension; bodies sit past them,
  pointing in
* the dimension line becomes two outer stubs
* the value sits past the nearer end on a leader
* the same offset-span / through-line furniture the
  kind already uses
* automatic narrow-span (#792) still fires when the
  printed value is wider than the span — this leftover
  is the author switch for a span that would otherwise
  stay inside
* composes with a plus-minus band
* composes with `places=N`
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `envelope=True`, `free_state=True`,
  `projected=True`, `independency=True`,
  `tangent_plane=True`, `unequally_disposed=True`,
  `translation=True`, `derived=True`,
  `unit_basis=True`, `average=True`,
  `mmc=True`, `lmc=True`, `diametral=True`
* composes with `equally_spaced=True`,
  `continuous_feature=True`, `between=True`,
  `all_around=True`, `all_over=True`,
  `typical=True`, `thru=True`
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those already refuse
  the outside switch)

Sheet consume of the same flag:

* A `LinearDimension` that is a view of a
  `DeclaredDimension.arrows_outside=True` forces
  the same outside geometry even when the printed
  value fits the span.
* `declared_arrows_outside_for` is that consume —
  the same walk `declared_diametral_for` already
  uses.
* `LinearDimension` gained no field. Automatic
  narrow-span still fires from the printed string
  against the drawn span.
* A plain linear without `arrows_outside=`
  stays the automatic switch.

The smallest honest author switch is
`DeclaredDimension.arrows_outside` /
`PresentationCallout.arrows_outside` — the same
note-composition seam diametral used — plus the
sheet consume.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
form still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 181: D7 arrows-outside furniture
pairing Mark as arrows outside — first unused honest
sibling after datum-letter MMC / LMC (#1135). Envelope Ⓔ,
free state Ⓕ, projected Ⓟ, independency Ⓘ, tangent
plane Ⓣ, unequally disposed Ⓤ, the Ⓤ offset,
translation ▶, reference parentheses, the TED box,
derived Ⓓ, unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, and datum-letter MMC / LMC already letter
in the FCF cell / on the sheet. Overlay circled-letter
notes stay the D7 symbol family. Automatic narrow-span
stays #792. UI Mark-as-arrows-outside is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 180 #1135 (D7 datum-letter MMC/LMC furniture)
* A redo of Wave 180 #1133 (Mark-as-datum-MMC/LMC UI)
* A redo of Wave 179 #1131 (D7 diametral zone furniture)
* A redo of Wave 179 #1128 (Mark-as-diametral UI)
* A redo of the automatic narrow-span 3D form (#792) or
  the sheet automatic switch (#487)
* Mark-as-arrows-outside UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
