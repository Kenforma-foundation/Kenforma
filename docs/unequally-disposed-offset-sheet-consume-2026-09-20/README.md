# D7 unequally_disposed_offset sheet consume (Wave 222)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1082 leftover: authored `unequally_disposed_offset=`
now letters the Y14.5 **amount after Ⓤ**
on a shop-sheet dimension rail, without
redoing the 3D overlay amount or
Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.unequally_disposed_offset=`
  letters that number after `Ⓤ`
  (`5.000 ±0.100 Ⓤ 0.100`).
* A matching `DiameterDimension` letters
  the same amount after a diameter
  (`⌀8.000 ±0.100 Ⓤ 0.100`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  amount.
* `declared_unequally_disposed_offset_for` /
  `sheet_unequally_disposed_offset_note`
  are that consume — the same walk
  `declared_unequally_disposed_for` /
  `declared_independency_for` /
  `declared_projected_for` /
  `declared_free_state_for` /
  `declared_envelope_for` already uses.
* Overlay #1082 letters `Ⓤ 0.100` on
  `LINEAR` / `RADIAL` / `DIAMETER` /
  `DIAMETRAL` / `ANGULAR`. This leftover
  matches that form on the linear and
  circular rails. Leading space before
  the number. The amount sits *with*
  the circled U, inside a basic box or
  reference parentheses; nX stays
  outside (`4X 5.000 Ⓤ 0.100`).
  Translation ▶ / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / `EQ SP` / `CF` / `↔` /
  `↻` / `◎` stay after this note
  (`5.000 Ⓤ 0.100 ▶`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ /
  independency Ⓘ / tangent plane Ⓣ /
  `THRU` / `× 45°` / `MAX` / `MIN`
  stay before `Ⓤ`
  (`5.000 Ⓘ Ⓤ 0.100`,
  `⌀8.000 THRU Ⓤ 0.100`).
  `TYP` stays after this note
  (`5.000 Ⓤ 0.100 TYP`). Passing
  the offset without
  `unequally_disposed=True` still
  letters `Ⓤ` — the leftover *is*
  that amount. Glyph-only
  `unequally_disposed=True` stays
  the #1474 form (`5.000 Ⓤ`).
  Magnitude ≥ 0 (unilateral inside
  is `Ⓤ 0.000`).
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="unequally-disposed-offset"`
  so a sheet that drops the amount is
  not a view of the declaration. The
  class token is regex-friendly
  (`\bunequally-disposed-offset\b`);
  narrow-span extras are allowed.
  Glyph-only `Ⓤ` keeps
  `class="unequally-disposed"` and
  does not invent this token.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field. `unequally_disposed_offset=`
  attribute wiring stays #1082; this
  leftover is the sheet consume, not a
  second declaration flag.
* Overlay offset stays #1082
  (`DeclaredDimension.unequally_disposed_offset` /
  `PresentationCallout.unequally_disposed_offset` /
  `UNEQUALLY_DISPOSED_OFFSET_PRECISION`).
  Overlay unequally disposed `Ⓤ` stays
  #1076. Mark as unequally disposed
  offset stays #1154. Sheet `Ⓤ`
  consume stays #1474. This leftover
  is the sheet consume, not a second
  table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet amount (`Ⓤ 0.100`
  on a size rail), without a second
  overlay table or a new declaration
  flag.

`ORDINATE`, `BASELINE`, `CHAIN`,
`ORIGIN`, and `HOLE` stay refused
together with `unequally_disposed=`
at declare time (those are not an
unequally-disposed note). This is not a
redo of #1474 unequally disposed sheet,
#1463 independency sheet, #1082 overlay
offset, #1076 overlay Ⓤ, or #1154
Mark as unequally disposed offset.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 222: D7 unequally
disposed offset (`unequally_disposed_offset`)
sheet consume — Partial D7 leftover after
unequally disposed sheet consume (#1474).
Overlay offset furniture shipped (#1082)
and Mark as unequally disposed offset
(#1154), but the circular rails and SVG
class token did not consume the amount
the way unequally disposed / independency
/ projected already do. Sheet `Ⓤ`
already shipped (#1474). The FCF-cell Ⓤ,
the FCF-cell Ⓤ amount, translation ▶,
reference parentheses, the TED box,
derived Ⓓ, unit-basis UB, average AVG,
zone MMC / LMC, diametral ⌀,
datum-letter MMC / LMC, arrows-outside,
limit sheet consume, not-to-scale sheet
consume, unit-basis sheet consume,
derived sheet consume, MAX/MIN sheet
consume, nX sheet consume, ST sheet
consume, arc-length sheet consume,
spherical sheet consume, CR sheet
consume, square sheet consume, depth
sheet consume, counterbore sheet
consume, countersink sheet consume,
spotface sheet consume, taper sheet
consume, slope sheet consume, chamfer
sheet consume, THRU sheet consume, TYP
sheet consume, EQ SP sheet consume, CF
sheet consume, between sheet consume,
all around sheet consume, all over
sheet consume, envelope sheet consume,
free state sheet consume, projected
sheet consume, independency sheet
consume, and unequally disposed sheet
consume already letter.
Overlay offset stays #1082.
UI Mark-as-unequally-disposed-offset is
the pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
amount that path can letter after `Ⓤ`.

## What this is not

* Full D7
* A redo of Wave 221 #1474 (D7 unequally_disposed sheet consume)
* A redo of Wave 220 #1463 (D7 independency sheet consume)
* A redo of Wave 219 #1455 (D7 projected sheet consume)
* A redo of Wave 218 #1453 (D7 free state sheet consume)
* A redo of Wave 217 #1431 (D7 envelope sheet consume)
* A redo of Wave 171 #1082 (D7 overlay amount after Ⓤ)
* A redo of Wave 170 #1076 (D7 3D unequally disposed overlay)
* A redo of Wave 170 #1074 (Mark as unequally disposed)
* A redo of Wave 183 #1154 (Mark as unequally disposed offset)
* A redo of Wave 184 #1161 (D7 FCF unequally disposed offset)
* `unequally_disposed_offset=` attribute wiring (already #1082)
* Mark-as-unequally-disposed-offset UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
