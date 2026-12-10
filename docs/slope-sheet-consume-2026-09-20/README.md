# D7 slope (⌓) sheet consume (Wave 208)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #942 leftover: authored `slope=True`
now letters Y14.5 §2.14
**slope** `⌓` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.slope=True`
  letters `⌓` before the printed value
  (`⌓5.000 ±0.100`).
* `declared_slope_for` is that
  consume — the same walk
  `declared_taper_for` /
  `declared_spotface_for` /
  `declared_countersink_for` /
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #942 letters `⌓` on
  `LINEAR`; this leftover matches that
  form. No space between the symbol and
  the value. The prefix sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X ⌓5.000`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="slope"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bslope\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay slope stays #942
  (`DeclaredDimension.slope` /
  `PresentationCallout.slope` /
  `is_slope` / `SLOPE_PREFIX`). Mark as
  slope stays #948. This leftover is the
  sheet consume, not a second table.

`DIAMETER`, `DIAMETRAL`, `RADIAL`,
`ANGULAR`, `ORDINATE`, `BASELINE`,
`CHAIN`, `ORIGIN`, and `HOLE` stay
refused together with
`slope=` at declare time
(those are not a slope).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`,
`counterbore=True`, `countersink=True`,
`spotface=True` and `taper=True` stay
refused on the same call (`S⌀` / `SR`
/ `□` / `↧` / `CR` / `⌴` / `⌵` /
`SF` / `⌲` is not `⌓`). This is not a
redo of #1352 taper sheet, #1346
spotface sheet, #1337 countersink
sheet, #1330 counterbore sheet,
#1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #942 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 208: D7 slope
sheet consume — first unused honest sibling after
taper sheet consume (#1352). Overlay
slope furniture shipped (#942) and Mark as
slope (#948), but the shop-sheet rail did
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
consume, spotface sheet
consume, and taper sheet
consume already letter.
Overlay slope stays #942. UI
Mark-as-slope is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 207 #1352 (D7 taper sheet consume)
* A redo of Wave 206 #1346 (D7 spotface sheet consume)
* A redo of Wave 205 #1337 (D7 countersink sheet consume)
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 148 #942 (D7 3D slope overlay)
* A redo of Wave 148 #948 (Mark as slope)
* Mark-as-slope UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
