# D7 TYP (typical) sheet consume (Wave 211)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #961 leftover: authored `typical=True`
now letters Y14.5 §1.8.13
**typical** `TYP` on a
shop-sheet dimension rail, without
redoing the 3D overlay note or Mark-as
chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.typical=True`
  letters `TYP` after the printed value
  (`5.000 ±0.100 TYP`).
* A matching `DiameterDimension` letters
  the same `TYP` after a diameter
  (`⌀8.000 ±0.100 TYP`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `TYP`.
* `declared_typical_for` is that
  consume — the same walk
  `declared_thru_for` /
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
* Overlay #961 letters `TYP` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`; this leftover
  matches that form on the linear and
  circular rails. Leading space before
  the letters. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 TYP`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after the band; ST stays
  after `TYP`. Composes with
  `thru=True` (`⌀8.000 THRU TYP`) and
  `chamfer=True` (`5.000 × 45° TYP`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group `class="typical"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly (`\btypical\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay typical stays #961
  (`DeclaredDimension.typical` /
  `PresentationCallout.typical` /
  `is_typical` / `TYPICAL_NOTE`). Mark as
  TYP stays #965. This leftover is the
  sheet consume, not a second table.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `typical=` at declare
time (those are not a typical-feature
note). This is not a redo of #1377
THRU sheet, #1371 chamfer sheet,
#961 overlay, or #965 Mark as TYP.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 211: D7 TYP
sheet consume — first unused honest sibling after
THRU sheet consume (#1377). Overlay
typical furniture shipped (#961) and Mark as
TYP (#965), but the shop-sheet rail did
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
consume, chamfer sheet
consume, and THRU sheet
consume already letter.
Overlay typical stays #961. UI
Mark-as-TYP is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 210 #1377 (D7 THRU sheet consume)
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
* A redo of Wave 151 #961 (D7 3D typical overlay)
* A redo of Wave 152 #965 (Mark as TYP)
* Mark-as-TYP UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
