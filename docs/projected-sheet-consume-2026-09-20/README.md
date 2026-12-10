# D7 projected (Ⓟ) sheet consume (Wave 219)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1052 leftover: authored `projected=True`
now letters Y14.5 circled-P
**projected tolerance zone** `Ⓟ` on a
shop-sheet dimension rail, without
redoing the 3D overlay note or
Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.projected=True`
  letters `Ⓟ` after the printed value
  (`5.000 ±0.100 Ⓟ`).
* A matching `DiameterDimension` letters
  the same `Ⓟ` after a diameter
  (`⌀8.000 ±0.100 Ⓟ`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `Ⓟ`.
* `declared_projected_for` is
  that consume — the same walk
  `declared_free_state_for` /
  `declared_envelope_for` /
  `declared_all_over_for` /
  `declared_all_around_for` /
  `declared_between_for` /
  `declared_continuous_feature_for` /
  `declared_equally_spaced_for` /
  `declared_typical_for` /
  `declared_thru_for` /
  `declared_chamfer_for` already uses.
* Overlay #1052 letters `Ⓟ` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`; this leftover
  matches that form on the linear and
  circular rails. Leading space before
  the glyph. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 Ⓟ`).
  Independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / `EQ SP` / `CF` / `↔` /
  `↻` / `◎` stay after this note
  (`5.000 Ⓟ ◎`). Envelope Ⓔ /
  free state Ⓕ /
  `THRU` / `× 45°` / `MAX` / `MIN`
  stay before this note
  (`5.000 Ⓕ Ⓟ`, `⌀8.000 THRU Ⓟ`).
  `TYP` stays after this note
  (`5.000 Ⓟ TYP`). Composes with
  `free_state=True` (`5.000 Ⓕ Ⓟ`),
  `envelope=True` (`5.000 Ⓔ Ⓟ`),
  `thru=True` (`⌀8.000 THRU Ⓟ`) and
  `chamfer=True` (`5.000 × 45° Ⓟ`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="projected"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly
  (`\bprojected\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field. `projected=`
  attribute wiring stays #1052; this
  leftover is the sheet consume, not a
  second declaration flag.
* Overlay projected stays #1052
  (`DeclaredDimension.projected` /
  `PresentationCallout.projected` /
  `is_projected` /
  `PROJECTED_NOTE`). Mark as
  projected stays #1055. Named
  extremities after `↔`
  (`between_from` / `between_to`)
  stay Wave 160. This leftover is
  the sheet consume, not a second
  table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (`Ⓟ` on a
  size rail), without a second overlay
  table or a new declaration flag.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `projected=` at
declare time (those are not a
projected-zone note). This is not a
redo of #1453 free state sheet, #1431
envelope sheet, #1422 all over sheet,
#1413 all around sheet, #1406 between
sheet, #1052 overlay, or #1055
Mark as projected.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 219: D7 projected
(`projected`) sheet consume —
Partial D7 leftover after free state sheet
consume (#1453). Overlay projected
furniture shipped (#1052)
and Mark as projected (#1055), but the
shop-sheet rail did not consume it.
Independency Ⓘ, tangent plane Ⓣ,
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
consume, all around sheet
consume, all over sheet
consume, envelope sheet
consume, and free state sheet
consume already letter.
Overlay projected stays #1052.
UI Mark-as-projected is the pairing
chrome, not this seat. Named
extremities A/B are Wave 160, not
this seat. Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
`Ⓟ` symbol that path can letter.

## What this is not

* Full D7
* A redo of Wave 218 #1453 (D7 free state sheet consume)
* A redo of Wave 217 #1431 (D7 envelope sheet consume)
* A redo of Wave 216 #1422 (D7 all over sheet consume)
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
* A redo of Wave 166 #1052 (D7 3D projected overlay)
* A redo of Wave 166 #1055 (Mark as projected)
* A redo of Wave 165 #1046 (D7 3D free state overlay)
* A redo of Wave 166 #1049 (Mark as free state)
* A redo of Wave 164 #1038 (D7 3D envelope overlay)
* A redo of Wave 164 #1044 (Mark as envelope)
* A redo of Wave 160 #1017 (D7 3D between A/B extremities)
* `projected=` attribute wiring (already #1052)
* Mark-as-projected UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
