# D7 movable sheet consume (Wave 225)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1034 leftover: authored `NamedFace.datum_target(..., movable=True)`
now letters the Y14.5 §4.24 **movable-target triangle**
on a shop-sheet `DatumTarget`, without
redoing the 3D overlay furniture or
Mark-as chrome.

* `DatumTarget.of(named_face)` is a *view* of a
  `DeclaredDatumTarget` — letter, one-based
  index, area (or a point), **and movable**
  come from the part table. A movable
  declaration draws the filled equilateral
  triangle on the leader, just outside the
  divided circle, apex toward the feature.
* `as_text()` stays `(A1)` / `(A1 ⌀6.000)` —
  the triangle is the furniture, not a
  second spelling.
* A sheet that drops `movable`, or invents
  it on a fixed declaration, is not a view
  (`target_is_view_of` / `declared_datum_target_for`).
* Overlay #1034 paints the same triangle
  on the 3D presentation
  (`ROLE_MOVABLE_DATUM_TARGET` /
  `movable_datum_target_from_callout`).
  This leftover matches that form on the
  shop sheet. Side length matches the
  #756 datum-feature triangle (3.5 mm)
  so the two forms agree. Gap from the
  circle rim is the overlay's 0.5 mm.
* The rail path (`compute_datum_target_geometry`
  / SVG emit) marks the group
  `class="datum-target declared movable"`
  so a sheet that drops the triangle is
  not a view of a movable declaration.
  The class token is regex-friendly
  (`\bmovable\b`);
  narrow-span extras are allowed.
  A fixed target keeps
  `class="datum-target declared"` and
  does not invent this token.
* `DatumTarget` gained a `movable`
  field. Overlay movable stays #1034
  (`DeclaredDatumTarget.movable` /
  `PresentationCallout.datum_target_movable`
  / `is_movable_datum_target` /
  `movable_datum_target_from_callout`).
  Mark as movable datum target stays
  #1034. Composite FCF sheet consume
  stays later. This leftover is the
  sheet consume, not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the filled
  triangle on a `DatumTarget`),
  without a second overlay table.

Constructing a `DatumTarget(..., movable=True)`
directly still works when the part has
declared no targets — the same standing-down
`FeatureControlFrame(...)` already does.
When the part *has* done this leftover, an
invented or dropped triangle is a recorded
skip (`AnchorUnresolved`), not a silent
second table. This is not a redo of #1501
datum_target sheet, `b4bea396` translation
sheet, #1479 unequally disposed offset
sheet, #1034 overlay, or Mark as movable
datum target.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
triangle still marks the declared face, not a second
table.

## Why this leftover

Planner lock for Wave 225: D7 movable
(`movable`) sheet consume —
Partial D7 leftover after datum_target
sheet consume (#1501).
Overlay movable-target furniture shipped
(#1034) and Mark as movable datum target
(#1034), but the shop-sheet
`DatumTarget` did not consume
`DeclaredDatumTarget.movable` the way
`DatumTarget.of` already consumes
letter / index / area.
Datum target already shipped
(#1501). Translation ▶ already shipped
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
consume, translation sheet
consume, and datum_target sheet
consume already letter.
Overlay movable stays #1034.
UI Mark-as-movable-datum-target is the
pairing chrome, not this seat.
`CompositeFrame.of` stays a later leftover.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
movable-triangle furniture that path can
letter.

## What this is not

* Full D7
* A redo of Wave 224 #1501 (D7 datum_target sheet consume)
* A redo of Wave 223 `b4bea396` (D7 translation sheet consume)
* A redo of Wave 222 #1479 (D7 unequally_disposed_offset sheet consume)
* A redo of Wave 221 #1474 (D7 unequally_disposed sheet consume)
* A redo of Wave 163 #1034 (D7 3D movable datum target)
* A redo of Wave 161 #1023 (D7 3D datum target)
* `movable=` attribute wiring (already #1034)
* Mark-as-movable-datum-target UI (chrome sibling; do not re-do)
* Sheet `CompositeFrame` consume of `composite=`
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
