# D7 countersink (⌵) sheet consume (Wave 205)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #920 leftover: authored `countersink=True`
now letters Y14.5 §6.3.13
**countersink** `⌵` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.countersink=True`
  letters `⌵` before the diameter
  (`⌵⌀16.000 ±0.100`).
* A matching `DiametralDimension` letters
  the same `⌵⌀`.
* `declared_countersink_for` is that
  consume — the same walk
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #920 letters `⌵` on
  `DIAMETER` / `DIAMETRAL`; this leftover
  matches that form. No space between the
  symbol and the diameter. The prefix sits
  *inside* a basic box or reference
  parentheses; nX stays outside
  (`4X ⌵⌀16.000`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="countersink"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bcountersink\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay countersink stays #920
  (`DeclaredDimension.countersink` /
  `PresentationCallout.countersink` /
  `is_countersink` / `COUNTERSINK_PREFIX`).
  Mark as countersink stays #928. This
  leftover is the sheet consume, not a
  second table.

`LINEAR`, `RADIAL`, `ANGULAR`,
`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `countersink=` at declare
time (those are not a countersink).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`
and `counterbore=True` stay refused
on the same call (`S⌀` / `SR` / `□` /
`↧` / `CR` / `⌴` is not `⌵`). This is
not a redo of #1330 counterbore sheet,
#1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #920 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 205: D7 countersink
sheet consume — first unused honest sibling after
counterbore sheet consume (#1330). Overlay
countersink furniture shipped (#920) and Mark as
countersink (#928), but the shop-sheet rail did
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
consume, and counterbore sheet
consume already letter.
Overlay countersink stays #920. UI
Mark-as-countersink is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 145 #920 (D7 3D countersink overlay)
* A redo of Wave 145 #928 (Mark as countersink)
* Mark-as-countersink UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
