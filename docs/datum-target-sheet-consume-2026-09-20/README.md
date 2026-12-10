# D7 datum_target sheet consume (Wave 224)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1023 leftover: authored `NamedFace.datum_target(...)`
now letters the Y14.5 §4.24 **divided circle**
on a shop-sheet `DatumTarget`, without
redoing the 3D overlay furniture or
Mark-as chrome.

* `DatumTarget.of(named_face)` is a *view* of a
  `DeclaredDatumTarget` — letter, one-based
  index, and area (or a point when `area` is
  omitted) come from the part table
  (`A1`, `A1 ⌀6.000`).
* `index=` may be omitted when the face
  declares exactly one target, and is
  required when it declares several.
* A face that declares no target is refused
  (`DatumTargetNotDeclaredError`) — a
  divided circle nobody declared would be
  a fixture invented by the drawing.
* `declared_datum_targets` /
  `sheet_declared_targets` /
  `shown_datum_targets` /
  `unshown_datum_targets` /
  `sheet_only_targets` are that consume —
  the same partition
  `declared_tolerances` /
  `shown_tolerances` already uses.
* `declared_datum_target_for` /
  `target_is_view_of` are the walk
  `declared_translation_for` /
  `frame_is_view_of` already uses.
  A sheet that drops the area, or
  disagrees on the index, is not a view.
* Overlay #1023 paints the divided
  circle on the 3D presentation
  (`ROLE_DATUM_TARGET` /
  `datum_target_from_callout`). This
  leftover matches that form on the
  shop sheet. A point target still
  letters the X and leaves the upper
  half empty; an area target still
  letters `⌀` in the upper half.
* The rail path (`compute_datum_target_geometry`
  / SVG emit) marks the group
  `class="datum-target declared"`
  so a sheet that drops the declaration
  is not a view of the part table. The
  class token is regex-friendly
  (`\bdeclared\b`);
  narrow-span extras are allowed.
* `DatumTarget` gained no `movable`
  field. Movable-triangle overlay
  stays #1034; this leftover is the
  sheet consume of letter / index /
  area, not a second declaration flag.
* Overlay datum target stays #1023
  (`DeclaredDatumTarget` /
  `PresentationCallout` /
  `is_datum_target` /
  `datum_target_from_callout`). Mark as
  datum target stays #1026. Composite
  FCF sheet consume stays later.
  This leftover is the sheet consume,
  not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (`A1` /
  `A1 ⌀6.000` on a `DatumTarget`),
  without a second overlay table or a
  new declaration flag.

Constructing a `DatumTarget(...)` directly
still works when the part has declared no
targets — the same standing-down
`FeatureControlFrame(...)` already does.
When the part *has* done this leftover, an
invented target is a recorded skip
(`AnchorUnresolved`), not a silent second
table. This is not a redo of #b4bea396
translation sheet, #1479 unequally
disposed offset sheet, #1474 unequally
disposed sheet, #1463 independency
sheet, #1023 overlay, or #1026 Mark as
datum target.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
target still marks the declared face, not a second
table.

## Why this leftover

Planner lock for Wave 224: D7 datum target
(`datum_target`) sheet consume —
Partial D7 leftover after translation
sheet consume (▶, `b4bea396`).
Overlay datum-target furniture shipped
(#1023) and Mark as datum target
(#1026), but the shop-sheet
`DatumTarget` did not consume
`DeclaredDatumTarget` the way
`FeatureControlFrame.of` already
consumes `Part.tolerances`.
Translation ▶ already shipped
(`b4bea396`). Sheet `Ⓤ` already
shipped (#1474). Sheet `Ⓤ` amount
already shipped (#1479). Independency
/ projected / free state / envelope
already letter. The FCF-cell notes,
reference parentheses, the TED box,
derived Ⓓ, unit-basis UB, average
AVG, zone MMC / LMC, diametral ⌀,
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
unequally disposed offset sheet
consume, and translation sheet
consume already letter.
Overlay datum target stays #1023.
UI Mark-as-datum-target is the pairing
chrome, not this seat.
Movable-triangle consume and
`CompositeFrame.of` stay later leftovers.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
divided-circle symbol that path can
letter.

## What this is not

* Full D7
* A redo of Wave 223 `b4bea396` (D7 translation sheet consume)
* A redo of Wave 222 #1479 (D7 unequally_disposed_offset sheet consume)
* A redo of Wave 221 #1474 (D7 unequally_disposed sheet consume)
* A redo of Wave 220 #1463 (D7 independency sheet consume)
* A redo of Wave 219 #1455 (D7 projected sheet consume)
* A redo of Wave 218 #1453 (D7 free state sheet consume)
* A redo of Wave 217 #1431 (D7 envelope sheet consume)
* A redo of Wave 161 #1023 (D7 3D datum target)
* A redo of Wave 161 #1026 (Mark as datum target)
* A redo of Wave 163 #1034 (D7 3D movable datum target)
* `datum_target=` attribute wiring (already #1023)
* Mark-as-datum-target UI (chrome sibling; do not re-do)
* Sheet `CompositeFrame` consume of `composite=`
* Movable triangle on the sheet `DatumTarget`
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
