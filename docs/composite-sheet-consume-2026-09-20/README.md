# D7 composite sheet consume (Wave 227)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1029 leftover: authored `NamedFace.tolerance(..., composite=)`
now letters the Y14.5 **composite feature-control frame**
on a shop-sheet `CompositeFrame`, without
redoing the 3D overlay furniture or
Mark-as chrome.

* `CompositeFrame.of(named_face)` is a *view* of a
  `Tolerance` whose `composite=` is set — upper
  zone / datums and lower (tighter) zone /
  `composite_datums=` come from the part table.
* `characteristic=` may be omitted when the face
  declares exactly one composite, and is required
  when it declares several.
* A face that declares no composite is refused
  (`ToleranceNotDeclaredError`) — a stacked box
  nobody declared would be a requirement invented
  by the drawing. A single-row declaration is not
  a composite; use `FeatureControlFrame.of`.
* `frame_for_tolerance` is the shared constructor
  the overlay already uses, so the two-row box
  cannot grow a second table.
* A sheet that drops the lower zone, or invents
  a stacked box on a single-row declaration, is
  not a view (`frame_is_view_of`).
  `FeatureControlFrame.of` still matches the
  upper segment of a composite — that constructor
  stays the one-row consume.
* Overlay #1029 paints the same stacked box
  on the 3D presentation (`is_composite` /
  `fcf_layout_of` / `frame_for_tolerance`).
  This leftover matches that form on the
  shop sheet. `as_text()` stays
  `|POS|D0.500|A|B|C| // |POS|D0.100|A|`.
* The rail path (SVG emit) marks the group
  `class="feature-control-frame composite"`
  so a sheet that drops the stacked box is
  not a view of a composite declaration.
  The class token is regex-friendly
  (`\bcomposite\b`);
  narrow-span extras are allowed.
  A single-row frame keeps
  `class="feature-control-frame"` and
  does not invent this token.
* Overlay composite stays #1029
  (`Tolerance.composite` /
  `Tolerance.composite_datums` /
  `is_composite` /
  `frame_for_tolerance`).
  Mark as composite FCF stays #1031.
  `FeatureControlFrame.of` stays the
  upper segment. This leftover is the
  sheet consume, not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the stacked
  box on a `CompositeFrame`),
  without a second overlay table.

Constructing a `CompositeFrame(...)`
directly still works when the part has
declared no composite — the same standing-down
`FeatureControlFrame(...)` already does.
When the part *has* done this leftover, an
invented or dropped lower segment is a recorded
skip (`AnchorUnresolved`), not a silent
second table. This is not a redo of #1506
movable sheet, #1501 datum_target sheet,
`b4bea396` translation sheet, #1479 unequally
disposed offset sheet, #1497 rotate attrs,
#1029 overlay, or #1031 Mark as composite FCF.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
stacked box still marks the declared face, not a second
table.

## Why this leftover

Planner lock for Wave 227: D7 composite
(`composite`) sheet consume —
Partial D7 leftover after movable
sheet consume (`7cfc4fe7`) and Wave 226
#1497 rotate attrs (already on main as
`8106f37f`; not a sheet consume, do not
redo). Overlay composite furniture shipped
(#1029) and Mark as composite FCF
(#1031), but the shop-sheet
`CompositeFrame` did not consume
`Tolerance.composite` the way
`FeatureControlFrame.of` already consumes
the upper segment and `DatumTarget.of`
already consumes letter / index / area /
movable.
Movable already shipped (`7cfc4fe7`).
Datum target already shipped (#1501).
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
consume, translation sheet
consume, datum_target sheet
consume, and movable sheet
consume already letter.
Overlay composite stays #1029.
UI Mark-as-composite-FCF is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
stacked-box furniture that path can
letter.

## What this is not

* Full D7
* A redo of Wave 226 #1497 (`_rotate_attrs_around_axis`)
* A redo of Wave 225 `7cfc4fe7` (D7 movable sheet consume)
* A redo of Wave 224 #1501 (D7 datum_target sheet consume)
* A redo of Wave 223 `b4bea396` (D7 translation sheet consume)
* A redo of Wave 222 #1479 (D7 unequally_disposed_offset sheet consume)
* A redo of Wave 162 #1029 (D7 3D composite FCF)
* A redo of Wave 162 #1031 (Mark as composite FCF)
* `composite=` attribute wiring (already #1029)
* Mark-as-composite-FCF UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
