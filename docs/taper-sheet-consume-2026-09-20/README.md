# D7 taper (⌲) sheet consume (Wave 207)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #937 leftover: authored `taper=True`
now letters Y14.5 §2.13
**conical taper** `⌲` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.taper=True`
  letters `⌲` before the diameter
  (`⌲⌀16.000 ±0.100`).
* A matching `DiametralDimension` letters
  the same `⌲⌀`.
* `declared_taper_for` is that
  consume — the same walk
  `declared_spotface_for` /
  `declared_countersink_for` /
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #937 letters `⌲` on
  `DIAMETER` / `DIAMETRAL`; this leftover
  matches that form. No space between the
  symbol and the diameter. The prefix sits
  *inside* a basic box or reference
  parentheses; nX stays outside
  (`4X ⌲⌀16.000`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="taper"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\btaper\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay taper stays #937
  (`DeclaredDimension.taper` /
  `PresentationCallout.taper` /
  `is_taper` / `TAPER_PREFIX`).
  Mark as taper stays #941. This
  leftover is the sheet consume, not a
  second table.

`LINEAR`, `RADIAL`, `ANGULAR`,
`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `taper=` at declare
time (those are not a taper).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`,
`counterbore=True`, `countersink=True`
and `spotface=True` stay refused
on the same call (`S⌀` / `SR` / `□` /
`↧` / `CR` / `⌴` / `⌵` / `SF` is
not `⌲`). This is not a redo of
#1346 spotface sheet, #1337 countersink
sheet, #1330 counterbore sheet,
#1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #937 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 207: D7 taper
sheet consume — first unused honest sibling after
spotface sheet consume (#1346). Overlay
taper furniture shipped (#937) and Mark as
taper (#941), but the shop-sheet rail did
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
sheet consume, depth sheet
consume, counterbore sheet
consume, countersink sheet
consume, and spotface sheet
consume already letter.
Overlay taper stays #937. UI
Mark-as-taper is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 206 #1346 (D7 spotface sheet consume)
* A redo of Wave 205 #1337 (D7 countersink sheet consume)
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 147 #937 (D7 3D conical taper overlay)
* A redo of Wave 147 #941 (Mark as taper)
* Mark-as-taper UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
