# D7 spotface (SF) sheet consume (Wave 206)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #932 leftover: authored `spotface=True`
now letters Y14.5 hole-callout
**spotface** `SF` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.spotface=True`
  letters `SF` before the diameter
  (`SF⌀14.000 ±0.100`).
* A matching `DiametralDimension` letters
  the same `SF⌀`.
* `declared_spotface_for` is that
  consume — the same walk
  `declared_countersink_for` /
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #932 letters `SF` on
  `DIAMETER` / `DIAMETRAL`; this leftover
  matches that form. No space between the
  letters and the diameter. The prefix sits
  *inside* a basic box or reference
  parentheses; nX stays outside
  (`4X SF⌀14.000`). Envelope Ⓔ / free
  state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="spotface"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bspotface\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay spotface stays #932
  (`DeclaredDimension.spotface` /
  `PresentationCallout.spotface` /
  `is_spotface` / `SPOTFACE_PREFIX`).
  Mark as spotface stays #934. This
  leftover is the sheet consume, not a
  second table.

`LINEAR`, `RADIAL`, `ANGULAR`,
`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `spotface=` at declare
time (those are not a spotface).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`,
`counterbore=True` and
`countersink=True` stay refused
on the same call (`S⌀` / `SR` / `□` /
`↧` / `CR` / `⌴` / `⌵` is not `SF`).
This is not a redo of #1337 countersink
sheet, #1330 counterbore sheet,
#1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #932 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 206: D7 spotface
sheet consume — first unused honest sibling after
countersink sheet consume (#1337). Overlay
spotface furniture shipped (#932) and Mark as
spotface (#934), but the shop-sheet rail did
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
consume, and countersink sheet
consume already letter.
Overlay spotface stays #932. UI
Mark-as-spotface is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 205 #1337 (D7 countersink sheet consume)
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 146 #932 (D7 3D spotface overlay)
* A redo of Wave 146 #934 (Mark as spotface)
* Mark-as-spotface UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
