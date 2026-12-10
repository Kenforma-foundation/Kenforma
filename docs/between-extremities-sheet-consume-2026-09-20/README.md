# D7 between extremities (↔ A/B) sheet consume (Wave 228)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1017 leftover: authored `between_from` / `between_to`
now letters Y14.5 §3.3.19 **named extremities**
`↔ A/B` on a shop-sheet dimension rail, without
redoing the 3D overlay note, bare `↔` consume,
or Mark-as chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension` with `between_from` /
  `between_to` letters those extremities after
  `↔` (`5.000 ±0.100 ↔ A/B`).
* A matching `DiameterDimension` letters
  the same pair after a diameter
  (`⌀8.000 ±0.100 ↔ A/B`).
* A matching `DiametralDimension` /
  `RadialDimension` letters the same
  pair.
* `declared_between_extremities_for` /
  `sheet_between_extremities_note` are
  that consume — the same walk
  `declared_between_for` already uses.
  Overlay #1017 letters `↔ A/B` via
  `between_extremities_note`; this leftover
  matches that form on the linear and
  circular rails. Leading space before the
  glyph. The pair sits *inside* a basic
  box or reference parentheses; nX stays
  outside (`4X 5.000 ↔ A/B`).
  `EQ SP` / `CF` stay before this note
  (`5.000 CF ↔ A/B`). `↻` / `◎` / `TYP`
  stay after the pair (`5.000 ↔ A/B TYP`).
  Composes with `thru=True`
  (`⌀8.000 THRU ↔ A/B`) and
  `chamfer=True` (`5.000 × 45° ↔ A/B`).
  Bare `between=True` without the pair
  stays the #1406 form (`5.000 ↔`).
  Passing the pair without
  `between=True` still letters `↔ A/B`
  — declare time implies `between=True`.
* The rail path (`_layout` /
  `_format_value` / `_resolve` / SVG
  emit) marks the group
  `class="between-extremities"`
  so a sheet that drops the pair is not
  a view of the declaration. The class
  token is regex-friendly
  (`\bbetween-extremities\b`);
  narrow-span extras are allowed.
  Bare `↔` keeps
  `class="between"` and does not
  invent this token.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field. `between_from` /
  `between_to` attribute wiring stays
  #1017; this leftover is the sheet
  consume, not a second table.
* Overlay extremities stay #1017
  (`DeclaredDimension.between_from` /
  `DeclaredDimension.between_to` /
  `PresentationCallout.between_from` /
  `is_between_extremities` /
  `between_extremities_note`).
  Mark as between A/B stays #1020.
  Bare `↔` sheet consume stays #1406.
  Composite sheet consume stays
  `d6e8273b`. This leftover is the
  sheet consume, not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the named
  extremities after `↔`),
  without a second overlay table.

Constructing a rail with a bare `↔`
still works when the part has declared
no pair — the same standing-down
`between=True` already does.
When the part *has* done this leftover,
an invented or dropped pair is a
recorded skip (`AnchorUnresolved` is
not this leftover; the class token
is), not a silent second table.
This is not a redo of `d6e8273b`
composite sheet, #1406 between sheet,
#1497 rotate attrs, #1017 overlay, or
#1020 Mark as between A/B.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
pair still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 228: D7 between
extremities (`between_from` /
`between_to`) sheet consume —
Partial D7 leftover after composite
sheet consume (`d6e8273b`) and Wave
226 #1497 rotate attrs (already on
main as `8106f37f`; not a sheet
consume, do not redo). Overlay
named-extremity furniture shipped
(#1017) and Mark as between A/B
(#1020), but the shop-sheet rail
did not consume `between_from` /
`between_to` the way
`declared_between_for` already
consumes the bare `↔`.
Composite already shipped
(`d6e8273b`). Movable already
shipped (`7cfc4fe7`). Datum target
already shipped (#1501). Translation
▶ already shipped (`b4bea396`).
Bare `↔` already shipped (#1406).
Independency / projected / free
state / envelope already letter.
The FCF-cell notes, reference
parentheses, the TED box, derived
Ⓓ, unit-basis UB, average AVG,
zone MMC / LMC, diametral ⌀,
datum-letter MMC / LMC,
arrows-outside, limit sheet consume,
not-to-scale sheet consume,
unit-basis sheet consume, derived
sheet consume, MAX/MIN sheet
consume, nX sheet consume, ST
sheet consume, arc-length sheet
consume, spherical sheet consume,
CR sheet consume, square sheet
consume, depth sheet consume,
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
unequally disposed offset sheet
consume, translation sheet
consume, datum_target sheet
consume, movable sheet consume,
and composite sheet consume
already letter.
Overlay extremities stay #1017.
UI Mark-as-between-A/B is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
`↔ A/B` furniture that path can
letter.

## What this is not

* Full D7
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 226 #1497 (`_rotate_attrs_around_axis`)
* A redo of Wave 225 `7cfc4fe7` (D7 movable sheet consume)
* A redo of Wave 224 #1501 (D7 datum_target sheet consume)
* A redo of Wave 214 #1406 (D7 between `↔` sheet consume)
* A redo of Wave 160 #1017 (D7 3D between A/B extremities)
* A redo of Wave 161 #1020 (Mark as between A/B)
* `between_from` / `between_to` attribute wiring (already #1017)
* Mark-as-between-A/B UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
