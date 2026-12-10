# D7 translation (▶) sheet consume (Wave 223)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1081 leftover: authored `translation=True`
now letters Y14.5 **translation** `▶`
on a shop-sheet dimension rail, without
redoing the 3D overlay note or
Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.translation=True`
  letters `▶` after the printed value
  (`5.000 ±0.100 ▶`).
* A matching `DiameterDimension` letters
  the same `▶` after a diameter
  (`⌀8.000 ±0.100 ▶`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  `▶`.
* `declared_translation_for` /
  `sheet_translation_note` are
  that consume — the same walk
  `declared_unequally_disposed_for` /
  `declared_independency_for` /
  `declared_projected_for` /
  `declared_free_state_for` /
  `declared_envelope_for` already uses.
* Overlay #1081 letters `▶` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR` (a size or
  angle; the datum feature may
  translate). This leftover matches
  that form on the linear and
  circular rails. Leading space before
  the glyph. The note sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X 5.000 ▶`).
  Derived Ⓓ / unit-basis UB /
  average AVG / MMC Ⓜ / LMC Ⓛ /
  `EQ SP` / `CF` / `↔` / `↻` / `◎`
  stay after this note
  (`5.000 ▶ Ⓓ`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ /
  independency Ⓘ / tangent plane Ⓣ /
  unequally disposed Ⓤ / `THRU` /
  `× 45°` / `MAX` / `MIN` stay
  before this note
  (`5.000 Ⓤ ▶`, `⌀8.000 THRU ▶`).
  `TYP` stays after this note
  (`5.000 ▶ TYP`). Composes with
  `unequally_disposed=True`
  (`5.000 Ⓤ ▶`),
  `unequally_disposed_offset=`
  (`5.000 Ⓤ 0.100 ▶`),
  `independency=True` (`5.000 Ⓘ ▶`),
  `thru=True` (`⌀8.000 THRU ▶`) and
  `chamfer=True` (`5.000 × 45° ▶`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="translation"`
  so a sheet that drops the note is not
  a view of the declaration. The class
  token is regex-friendly
  (`\btranslation\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field. `translation=`
  attribute wiring stays #1081; this
  leftover is the sheet consume, not a
  second declaration flag.
* Overlay translation stays #1081
  (`DeclaredDimension.translation` /
  `PresentationCallout.translation` /
  `TRANSLATION_NOTE`). Mark as
  translation stays #1081. FCF-cell
  `▶` stays #1088. Sheet `Ⓤ`
  consume stays #1474. Sheet `Ⓤ`
  amount stays #1479. This leftover
  is the sheet consume, not a second
  table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (`▶` on a
  size rail), without a second overlay
  table or a new declaration flag.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `translation=` at
declare time (those are not a
translation note). This is not a
redo of #1479 unequally disposed
offset sheet, #1474 unequally
disposed sheet, #1463 independency
sheet, #1081 overlay / Mark as
translation, or #1088 FCF-cell ▶.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 223: D7 translation
(`translation`) sheet consume —
Partial D7 leftover after unequally
disposed offset sheet consume (#1479).
Overlay translation furniture shipped
(#1081) and Mark as translation
(#1081), but the circular rails and
SVG class token did not consume it
the way unequally disposed /
independency / projected already do.
Sheet `Ⓤ` already shipped (#1474).
Sheet `Ⓤ` amount already shipped
(#1479). The FCF-cell ▶, reference
parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone
MMC / LMC, diametral ⌀,
datum-letter MMC / LMC, arrows-outside,
limit sheet consume, not-to-scale
sheet consume, unit-basis sheet
consume, derived sheet consume,
MAX/MIN sheet consume, nX sheet
consume, ST sheet consume, arc-length
sheet consume, spherical sheet
consume, CR sheet consume, square
sheet consume, depth sheet consume,
counterbore sheet consume,
countersink sheet consume, spotface
sheet consume, taper sheet consume,
slope sheet consume, chamfer sheet
consume, THRU sheet consume, TYP
sheet consume, EQ SP sheet consume,
CF sheet consume, between sheet
consume, all around sheet consume,
all over sheet consume, envelope
sheet consume, free state sheet
consume, projected sheet consume,
independency sheet consume,
unequally disposed sheet consume,
and unequally disposed offset sheet
consume already letter.
Overlay translation stays #1081.
UI Mark-as-translation is the pairing
chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
`▶` symbol that path can letter.

## What this is not

* Full D7
* A redo of Wave 222 #1479 (D7 unequally_disposed_offset sheet consume)
* A redo of Wave 221 #1474 (D7 unequally_disposed sheet consume)
* A redo of Wave 220 #1463 (D7 independency sheet consume)
* A redo of Wave 219 #1455 (D7 projected sheet consume)
* A redo of Wave 218 #1453 (D7 free state sheet consume)
* A redo of Wave 217 #1431 (D7 envelope sheet consume)
* A redo of Wave 171 #1081 (Mark as translation / overlay ▶)
* A redo of Wave 172 #1088 (D7 FCF-cell translation triangle)
* `translation=` attribute wiring (already #1081)
* Mark-as-translation UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
