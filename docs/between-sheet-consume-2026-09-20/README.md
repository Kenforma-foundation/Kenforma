# D7 between (↔) sheet consume (Wave 214)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #980 leftover: authored `between=True`
now letters Y14.5 §3.3.19
**between** `↔` on a
shop-sheet dimension rail, without
redoing the 3D overlay note, named
extremities, or Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.between=True`
  letters `↔` after the printed value
  (`5.000 ±0.100 ↔`).
* A matching `DiameterDimension` letters
  the same `↔` after a diameter
  (`⌀8.000 ±0.100 ↔`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `↔`.
* `declared_between_for` is
  that consume — the same walk
  `declared_continuous_feature_for` /
  `declared_equally_spaced_for` /
  `declared_typical_for` /
  `declared_thru_for` /
  `declared_chamfer_for` already uses.
* Overlay #980 letters `↔` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`; this leftover
  matches that form on the linear and
  circular rails. Leading space before
  the glyph. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 ↔`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after the band; ST stays
  after `↔`. `EQ SP` / `CF` stay before
  this note (`5.000 CF ↔`). `TYP` stays
  after this note (`5.000 ↔ TYP`).
  Composes with `thru=True`
  (`⌀8.000 THRU ↔`) and
  `chamfer=True` (`5.000 × 45° ↔`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="between"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly
  (`\bbetween\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay between stays #980
  (`DeclaredDimension.between` /
  `PresentationCallout.between` /
  `is_between` /
  `BETWEEN_NOTE`). Mark as
  between stays #983. Named
  extremities after the symbol
  (`between_from` / `between_to`,
  `5.000 ↔ A/B`) stay Wave 160.
  This leftover is the sheet consume,
  not a second table.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `between=` at
declare time (those are not a
between note). This is not a
redo of #1400 CF sheet, #1389 EQ SP
sheet, #1383 TYP sheet, #980 overlay,
or #983 Mark as between.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 214: D7 between
(`between`) sheet consume —
Partial D7 leftover after CF sheet
consume (#1400). Overlay between
furniture shipped (#980)
and Mark as between (#983), but the
shop-sheet rail did not consume it.
Envelope Ⓔ, free state Ⓕ,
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
consume, THRU sheet
consume, TYP sheet
consume, EQ SP sheet
consume, and CF sheet
consume already letter.
Overlay between stays #980.
UI Mark-as-between is the pairing
chrome, not this seat. Named
extremities A/B are Wave 160, not
this seat.

## What this is not

* Full D7
* A redo of Wave 213 #1400 (D7 CF sheet consume)
* A redo of Wave 212 #1389 (D7 EQ SP sheet consume)
* A redo of Wave 211 #1383 (D7 TYP sheet consume)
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
* A redo of Wave 154 #980 (D7 3D between overlay)
* A redo of Wave 154 #983 (Mark as between)
* A redo of Wave 160 #1017 (D7 3D between A/B extremities)
* Mark-as-between UI (chrome sibling; do not re-do)
* A sheet `↔ A/B` consume of `between_from` / `between_to`
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
