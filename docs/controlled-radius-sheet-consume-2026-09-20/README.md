# D7 CR (controlled radius) sheet consume (Wave 201)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #899 leftover: authored `controlled_radius=True`
now letters Y14.5 §1.8.2.1
**controlled radius** `CR` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `RadialDimension` that is a view of
  a `DeclaredDimension.controlled_radius=True`
  letters `CR` in place of `R`
  (`CR4.500 ±0.100`).
* `declared_controlled_radius_for` is that
  consume — the same walk
  `declared_spherical_for` /
  `declared_arc_length_for` already uses.
* Overlay #899 letters `CR` on
  `RADIAL`; this leftover matches that
  form. The prefix sits *inside* a basic
  box or reference parentheses; nX stays
  outside (`4X CR4.500`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` / `_resolve` /
  SVG emit) marks the group
  `class="controlled-radius"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bcontrolled-radius\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay CR stays #899
  (`DeclaredDimension.controlled_radius` /
  `PresentationCallout.controlled_radius` /
  `is_controlled_radius` /
  `CONTROLLED_RADIUS_PREFIX`). Mark as
  CR stays #905. This leftover is the
  sheet consume, not a second table.

`DIAMETER`, `DIAMETRAL`, `LINEAR`,
`ANGULAR`, `ORDINATE`, `BASELINE`,
`CHAIN`, `ORIGIN`, and `HOLE` stay
refused together with
`controlled_radius=` at declare time
(those are not a controlled radius).
`spherical=True` stays refused on the
same call (`SR` is not `CR`). This is
not a redo of #1302 spherical sheet,
#1294 arc-length sheet, or #899 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 201: D7 CR
sheet consume — first unused honest sibling after
spherical sheet consume (#1302). Overlay
CR furniture shipped (#899) and Mark as
CR (#905), but the shop-sheet rail did
not consume it. Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ,
the FCF-cell Ⓤ amount, translation ▶, reference
parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume,
not-to-scale sheet consume, unit-basis
sheet consume, derived sheet consume,
MAX/MIN sheet consume, nX sheet
consume, ST sheet consume, arc-length
sheet consume, and spherical sheet
consume already letter.
Overlay CR stays #899. UI
Mark-as-CR is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 199 #1294 (D7 arc-length sheet consume)
* A redo of Wave 198 #1288 (D7 ST / statistical sheet consume)
* A redo of Wave 141 #899 (D7 3D controlled radius overlay)
* A redo of Wave 142 #905 (Mark as CR)
* Mark-as-CR UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
