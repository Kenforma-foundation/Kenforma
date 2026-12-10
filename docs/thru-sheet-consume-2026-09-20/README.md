# D7 THRU sheet consume (Wave 210)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #955 leftover: authored `thru=True`
now letters Y14.5 hole-callout
**THRU** on a
shop-sheet dimension rail, without
redoing the 3D overlay note or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.thru=True`
  letters `THRU` after the printed
  diameter (`⌀8.000 ±0.100 THRU`).
* A matching `DiametralDimension` letters
  the same `THRU`.
* `declared_thru_for` is that
  consume — the same walk
  `declared_chamfer_for` /
  `declared_slope_for` /
  `declared_taper_for` /
  `declared_spotface_for` /
  `declared_countersink_for` /
  `declared_counterbore_for` /
  `declared_depth_for` /
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #955 letters `THRU` on
  `DIAMETER` / `DIAMETRAL`; this leftover
  matches that form. Leading space before
  the letters. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X ⌀8.000 THRU`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group `class="thru"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly (`\bthru\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay thru stays #955
  (`DeclaredDimension.thru` /
  `PresentationCallout.thru` /
  `is_thru` / `THRU_NOTE`). Mark as
  thru stays #960. This leftover is the
  sheet consume, not a second table.

`LINEAR`, `RADIAL`, `ANGULAR`,
`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `thru=` at declare
time (those are not a thru).
`spherical=True`, `square=True`,
`depth=True`, `controlled_radius=True`,
`counterbore=True`, `countersink=True`,
`spotface=True`, `taper=True`,
`slope=True` and `chamfer=True` stay
refused on the same call (`S⌀` / `SR`
/ `□` / `↧` / `CR` / `⌴` / `⌵` / `SF`
/ `⌲` / `⌓` / `× 45°` is not `THRU`).
This is not a redo of #1371 chamfer
sheet, #1361 slope sheet, #1352 taper
sheet, #1346 spotface sheet, #955
overlay, or #960 Mark as thru.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 210: D7 THRU
sheet consume — first unused honest sibling after
chamfer sheet consume (#1371). Overlay
thru furniture shipped (#955) and Mark as
thru (#960), but the shop-sheet rail did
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
consume, slope sheet
consume, and chamfer sheet
consume already letter.
Overlay thru stays #955. UI
Mark-as-thru is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 209 #1371 (D7 chamfer sheet consume)
* A redo of Wave 208 #1361 (D7 slope sheet consume)
* A redo of Wave 207 #1352 (D7 taper sheet consume)
* A redo of Wave 206 #1346 (D7 spotface sheet consume)
* A redo of Wave 205 #1337 (D7 countersink sheet consume)
* A redo of Wave 204 #1330 (D7 counterbore sheet consume)
* A redo of Wave 203 #1324 (D7 depth sheet consume)
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 150 #955 (D7 3D thru overlay)
* A redo of Wave 150 #960 (Mark as thru)
* Mark-as-thru UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
