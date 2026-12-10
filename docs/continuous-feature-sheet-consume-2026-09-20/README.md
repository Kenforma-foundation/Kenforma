# D7 CF (continuous_feature) sheet consume (Wave 213)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #975 leftover: authored `continuous_feature=True`
now letters Y14.5 §2.7.5
**continuous feature** `CF` on a
shop-sheet dimension rail, without
redoing the 3D overlay note, the CF
hexagon, or Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.continuous_feature=True`
  letters `CF` after the printed value
  (`5.000 ±0.100 CF`).
* A matching `DiameterDimension` letters
  the same `CF` after a diameter
  (`⌀8.000 ±0.100 CF`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `CF`.
* `declared_continuous_feature_for` is
  that consume — the same walk
  `declared_equally_spaced_for` /
  `declared_typical_for` /
  `declared_thru_for` /
  `declared_chamfer_for` already uses.
* Overlay #975 letters `CF` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`; this leftover
  matches that form on the linear and
  circular rails. Leading space before
  the letters. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 CF`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after the band; ST stays
  after `CF`. `EQ SP` stays before this
  note (`5.000 EQ SP CF`). `TYP` stays
  after this note (`5.000 CF TYP`).
  Composes with `thru=True`
  (`⌀8.000 THRU CF`) and
  `chamfer=True` (`5.000 × 45° CF`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="continuous-feature"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly
  (`\bcontinuous-feature\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay continuous feature stays #975
  (`DeclaredDimension.continuous_feature` /
  `PresentationCallout.continuous_feature` /
  `is_continuous_feature` /
  `CONTINUOUS_FEATURE_NOTE`). Mark as
  CF stays #977. The hexagonal enclosure
  around `CF` stays Wave 159
  (`continuous_feature_hexagon_from_callout`).
  This leftover is the sheet consume,
  not a second table.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `continuous_feature=` at
declare time (those are not a
continuous-feature note). This is not a
redo of #1389 EQ SP sheet, #1383 TYP
sheet, #1377 THRU sheet, #975 overlay,
or #977 Mark as CF.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 213: D7 CF
(`continuous_feature`) sheet consume —
Partial D7 leftover after EQ SP sheet
consume (#1389). Overlay continuous-
feature furniture shipped (#975)
and Mark as CF (#977), but the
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
consume, and EQ SP sheet
consume already letter.
Overlay continuous feature stays #975.
UI Mark-as-CF is the pairing
chrome, not this seat. The CF hexagon
is Wave 159, not this seat.

## What this is not

* Full D7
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
* A redo of Wave 153 #975 (D7 3D continuous feature overlay)
* A redo of Wave 153 #977 (Mark as CF)
* A redo of Wave 159 (CF hexagon furniture)
* Mark-as-CF UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
