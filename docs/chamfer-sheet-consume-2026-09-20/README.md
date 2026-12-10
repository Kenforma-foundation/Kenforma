# D7 chamfer (× 45°) sheet consume (Wave 209)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #950 leftover: authored `chamfer=True`
now letters Y14.5 §4.5.16.1
**chamfer** `× 45°` on a
shop-sheet dimension rail, without
redoing the 3D overlay note or Mark-as
chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.chamfer=True`
  letters `× 45°` after the printed value
  (`5.000 ±0.100 × 45°`).
* `declared_chamfer_for` is that
  consume — the same walk
  `declared_slope_for` /
  `declared_taper_for` /
  `declared_spotface_for` /
  `declared_countersink_for` /
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #950 letters `× 45°` on
  `LINEAR`; this leftover matches that
  form. Leading space before the times
  glyph. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 × 45°`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="chamfer"` so a sheet
  that drops the note is not a view of
  the declaration. The class token is
  regex-friendly (`\bchamfer\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay chamfer stays #950
  (`DeclaredDimension.chamfer` /
  `PresentationCallout.chamfer` /
  `is_chamfer` / `CHAMFER_NOTE`). Mark as
  chamfer stays #952. This leftover is the
  sheet consume, not a second table.

`DIAMETER`, `DIAMETRAL`, `RADIAL`,
`ANGULAR`, `ORDINATE`, `BASELINE`,
`CHAIN`, `ORIGIN`, and `HOLE` stay
refused together with
`chamfer=` at declare time
(those are not a chamfer).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`,
`counterbore=True`, `countersink=True`,
`spotface=True`, `taper=True` and
`slope=True` stay refused on the same
call (`S⌀` / `SR` / `□` / `↧` / `CR` /
`⌴` / `⌵` / `SF` / `⌲` / `⌓` is not
`× 45°`). This is not a redo of #1361
slope sheet, #1352 taper sheet, #1346
spotface sheet, #1337 countersink
sheet, #1330 counterbore sheet,
#1324 depth sheet, #1317 square
sheet, #1308 CR sheet, #1302 spherical
sheet, or #950 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 209: D7 chamfer
sheet consume — first unused honest sibling after
slope sheet consume (#1361). Overlay
chamfer furniture shipped (#950) and Mark as
chamfer (#952), but the shop-sheet rail did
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
consume, taper sheet
consume, and slope sheet
consume already letter.
Overlay chamfer stays #950. UI
Mark-as-chamfer is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 208 #1361 (D7 slope sheet consume)
* A redo of Wave 207 #1352 (D7 taper sheet consume)
* A redo of Wave 206 #1346 (D7 spotface sheet consume)
* A redo of Wave 205 #1337 (D7 countersink sheet consume)
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 149 #950 (D7 3D chamfer overlay)
* A redo of Wave 150 #952 (Mark as chamfer)
* Mark-as-chamfer UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
