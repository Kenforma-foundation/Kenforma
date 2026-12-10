# D7 angular sheet consume (Wave 233)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #806 leftover: authored `DimensionKind.ANGULAR`
now letters Y14.5 §1.8.1 **angular arc**
(vertex + rays + tessellated arc + tangent
arrows) on a shop-sheet `AngularDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, hole, through-line, chain,
origin, between extremities, or composite.

* An `AngularDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `ANGULAR` paints the two-plane arc rail,
  with the printed degree value.
* `declared_angular_for` /
  `dimension_kind_of(AngularDimension)`
  are that consume — the same walk
  `declared_hole_for` already uses.
  Overlay #806 letters the arc via
  `is_angular_kind` / `is_angular_arc` /
  `angular_arc_from_callout`; this leftover
  matches that form on the angular rail.
* The rail path (`_compute` / SVG emit)
  marks the group `class="angular"`
  (`\sangular\b` after `angular-dimension`)
  so a sheet that drops the token is not
  a view of the declaration. Narrow-span
  extras are allowed. A `LinearDimension`
  keeps `class="linear-dimension"` and
  does not invent this token — kind must
  match (`LINEAR` is the offset span).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `AngularDimension` gained no field.
  Overlay angular-arc attribute wiring
  stays #806; this leftover is the sheet
  consume, not a second table.
* Overlay angular-arc stays #806
  (`DimensionKind.ANGULAR` /
  `is_angular_kind` / `is_angular_arc` /
  `angular_arc_from_callout`).
  Mark as angular arc stays #1331.
  Parallel faces omit the overlay arc
  rather than inventing a chord — same
  as #806. Hole stays `a7636776`.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the angular
  arc), without a second overlay table.

Constructing an `AngularDimension`
directly still works when the part has
declared no `ANGULAR` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`a7636776` hole, `cbbb972c` through-line,
`c7960e67` chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #806 overlay, or
#1331 Mark as angular arc.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 233: D7 angular
(`DimensionKind.ANGULAR`) sheet consume —
Partial D7 leftover after hole
sheet consume (`a7636776`).
Discovery: the "no sheet class" leftover
class (ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty, and the parked
`DiametralDimension` through-line
B-followup shipped as Wave 231.
`HoleCallout` now consumes `HOLE`
(`a7636776`). Walking unused overlay
kind-forms backward from #808 hole:
next is #806 angular-arc.
`AngularDimension` already mapped
`dimension_kind_of` → `ANGULAR`, but the
shop-sheet rail did not mark `class="angular"`
the way `declared_hole_for` already names
hole on a circle. Overlay angular-arc
furniture shipped (#806) and Mark as
angular arc (#1331). Do not invent an
ASME token — the kind is the existing
`ANGULAR`. Parallel faces still omit the
overlay arc rather than invent a chord.
`BaselineDimension` / `OrdinateDimension`
already exist as datum-relative sheet
classes. Leader-elbow / CF hexagon /
ST hexagon stay pairing chrome.
Overlay angular-arc stays #806.
UI Mark-as-angular-arc is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
angular-arc furniture that path can
letter.

## Leftover name after this

`AngularDimension` now consumes authored
`DimensionKind.ANGULAR` on the angular
rail. Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stays pairing
chrome.

## What this is not

* Full D7
* A redo of Wave 232 `a7636776` (D7 hole sheet consume)
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 125 #806 (D7 3D angular arc)
* A redo of #1331 (Mark as angular arc)
* Inventing a chord from parallel faces (overlay omit stays)
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-angular-arc UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
