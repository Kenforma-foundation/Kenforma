# D7 square (□) sheet consume (Wave 202)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #907 leftover: authored `square=True`
now letters Y14.5 §6.3.16
**square size** `□` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.square=True`
  letters `□` before the printed value
  (`□5.000 ±0.100`).
* `declared_square_for` is that
  consume — the same walk
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #907 letters `□` on
  `LINEAR`; this leftover matches that
  form. No space between the symbol and
  the value. The prefix sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X □5.000`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="square"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bsquare\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay square stays #907
  (`DeclaredDimension.square` /
  `PresentationCallout.square` /
  `is_square` / `SQUARE_PREFIX`). Mark as
  square stays #909. This leftover is the
  sheet consume, not a second table.

`DIAMETER`, `DIAMETRAL`, `RADIAL`,
`ANGULAR`, `ORDINATE`, `BASELINE`,
`CHAIN`, `ORIGIN`, and `HOLE` stay
refused together with
`square=` at declare time
(those are not a square size).
`spherical=True` and
`controlled_radius=True` stay refused
on the same call (`S⌀` / `SR` / `CR`
is not `□`). This is not a redo of
#1308 CR sheet, #1302 spherical sheet,
or #907 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 202: D7 square
sheet consume — first unused honest sibling after
CR sheet consume (#1308). Overlay
square furniture shipped (#907) and Mark as
square (#909), but the shop-sheet rail did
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
consume, and CR sheet consume
already letter.
Overlay square stays #907. UI
Mark-as-square is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 142 #907 (D7 3D square size overlay)
* A redo of Wave 143 #909 (Mark as square)
* Mark-as-square UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
