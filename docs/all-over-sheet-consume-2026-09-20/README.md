# D7 all over (◎) sheet consume (Wave 216)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #991 leftover: authored `all_over=True`
now letters Y14.5 §3.3.18
**all over** `◎` on a
shop-sheet dimension rail, without
redoing the 3D overlay note, the
leader-elbow double circle, or Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.all_over=True`
  letters `◎` after the printed value
  (`5.000 ±0.100 ◎`).
* A matching `DiameterDimension` letters
  the same `◎` after a diameter
  (`⌀8.000 ±0.100 ◎`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `◎`.
* `declared_all_over_for` is
  that consume — the same walk
  `declared_all_around_for` /
  `declared_between_for` /
  `declared_continuous_feature_for` /
  `declared_equally_spaced_for` /
  `declared_typical_for` /
  `declared_thru_for` /
  `declared_chamfer_for` already uses.
* Overlay #991 letters `◎` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`; this leftover
  matches that form on the linear and
  circular rails. Leading space before
  the glyph. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 ◎`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after the band; ST stays
  after `◎`. `EQ SP` / `CF` / `↔` /
  `↻` stay before this note
  (`5.000 ↻ ◎`).
  `TYP` stays after this note
  (`5.000 ◎ TYP`). Composes with
  `thru=True` (`⌀8.000 THRU ◎`) and
  `chamfer=True` (`5.000 × 45° ◎`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="all-over"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly
  (`\ball-over\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay all over stays #991
  (`DeclaredDimension.all_over` /
  `PresentationCallout.all_over` /
  `is_all_over` /
  `ALL_OVER_NOTE`). Mark as
  all over stays #996. The
  double circle on the leader elbow
  stays Wave 158
  (`leader_elbow_double_from_callout`).
  Named extremities after `↔`
  (`between_from` / `between_to`)
  stay Wave 160. This leftover is
  the sheet consume, not a second
  table.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `all_over=` at
declare time (those are not an
all-over note). This is not a
redo of #1413 all around sheet, #1406
between sheet, #1400 CF sheet, #991
overlay, or #996 Mark as all over.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 216: D7 all over
(`all_over`) sheet consume —
Partial D7 leftover after all around sheet
consume (#1413). Overlay all over
furniture shipped (#991)
and Mark as all over (#996), but the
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
consume, CF sheet
consume, between sheet
consume, and all around sheet
consume already letter.
Overlay all over stays #991.
UI Mark-as-all-over is the pairing
chrome, not this seat. The
leader-elbow double circle is Wave 158,
not this seat. Named extremities
A/B are Wave 160, not this seat.

## What this is not

* Full D7
* A redo of Wave 215 #1413 (D7 all around sheet consume)
* A redo of Wave 214 #1406 (D7 between sheet consume)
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
* A redo of Wave 156 #991 (D7 3D all over overlay)
* A redo of Wave 156 #996 (Mark as all over)
* A redo of Wave 158 (leader-elbow double circle)
* A redo of Wave 157 (leader-elbow circle)
* A redo of Wave 160 #1017 (D7 3D between A/B extremities)
* Mark-as-all-over UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
