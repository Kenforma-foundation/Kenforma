# D7 counterbore (⌴) sheet consume (Wave 204)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #918 leftover: authored `counterbore=True`
now letters Y14.5 §6.3.12
**counterbore** `⌴` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.counterbore=True`
  letters `⌴` before the diameter
  (`⌴⌀14.000 ±0.100`).
* A matching `DiametralDimension` letters
  the same `⌴⌀`.
* `declared_counterbore_for` is that
  consume — the same walk
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #918 letters `⌴` on
  `DIAMETER` / `DIAMETRAL`; this leftover
  matches that form. No space between the
  symbol and the diameter. The prefix sits
  *inside* a basic box or reference
  parentheses; nX stays outside
  (`4X ⌴⌀14.000`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="counterbore"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bcounterbore\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay counterbore stays #918
  (`DeclaredDimension.counterbore` /
  `PresentationCallout.counterbore` /
  `is_counterbore` / `COUNTERBORE_PREFIX`).
  Mark as counterbore stays #921. This
  leftover is the sheet consume, not a
  second table.

`LINEAR`, `RADIAL`, `ANGULAR`,
`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `counterbore=` at declare
time (those are not a counterbore).
`spherical=True`, `square=True`,
`depth=True` and
`controlled_radius=True` stay refused
on the same call (`S⌀` / `SR` / `□` /
`↧` / `CR` is not `⌴`). This is not a
redo of #1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #918 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 204: D7 counterbore
sheet consume — first unused honest sibling after
depth sheet consume (#1324). Overlay
counterbore furniture shipped (#918) and Mark as
counterbore (#921), but the shop-sheet rail did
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
sheet consume, spherical sheet
consume, CR sheet consume, square
sheet consume, and depth sheet
consume already letter.
Overlay counterbore stays #918. UI
Mark-as-counterbore is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 144 #918 (D7 3D counterbore overlay)
* A redo of Wave 144 #921 (Mark as counterbore)
* Mark-as-counterbore UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
