# D7 baseline sheet consume (Wave 235)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #830 leftover: authored `DimensionKind.BASELINE`
now letters Y14.5 §1.8.15 **baseline stack**
(shared-origin level offset; extension lines;
dimension line; inward arrows; absolute printed
value) on a shop-sheet `BaselineDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, ordinate, angular, hole,
through-line, chain, origin, between
extremities, or composite.

* A `BaselineDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `BASELINE` paints the shared-origin
  stack rail, with the printed absolute value.
* `declared_baseline_for` /
  `dimension_kind_of(BaselineDimension)`
  are that consume — the same walk
  `declared_ordinate_for` already uses.
  Overlay #830 letters the stack via
  `is_baseline` / `baseline_ends_mm` /
  `assign_baseline_levels`;
  this leftover matches that form on the
  baseline rail.
* The rail path (`render` / SVG emit)
  marks the group `class="baseline"`
  (`\sbaseline\b` after `baseline-dimension`)
  so a sheet that drops the token is not
  a view of the declaration. Narrow-span
  extras are allowed. A `LinearDimension`
  keeps `class="linear-dimension"` and
  does not invent this token — kind must
  match (`LINEAR` is the offset span).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `OrdinateDimension` / `BaselineDimension`
  gained no field.
  Overlay baseline-stack attribute wiring
  stays #830; this leftover is the sheet
  consume, not a second table.
* Overlay baseline stack stays #830
  (`DimensionKind.BASELINE` /
  `is_baseline` /
  `baseline_ends_mm` /
  `assign_baseline_levels`).
  Mark as baseline form stays #1300.
  Ordinate stays `8e0d8d21`.
  Angular stays `d7cf909c`. Hole stays
  `a7636776`.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the baseline
  stack), without a second overlay table.

Constructing a `BaselineDimension`
directly still works when the part has
declared no `BASELINE` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`8e0d8d21` ordinate, `d7cf909c` angular,
`a7636776` hole, `cbbb972c` through-line,
`c7960e67` chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #830 overlay, or
#1300 Mark as baseline form.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 235: D7 baseline
(`DimensionKind.BASELINE`) sheet consume —
Partial D7 leftover after ordinate
sheet consume (`8e0d8d21`).
Discovery: the "no sheet class" leftover
class (ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty, and the parked
`DiametralDimension` through-line
B-followup shipped as Wave 231.
`HoleCallout` now consumes `HOLE`
(`a7636776`). `AngularDimension` now
consumes `ANGULAR` (`d7cf909c`).
`OrdinateDimension` now consumes
`ORDINATE` (`8e0d8d21`). Walking
unused overlay kind-forms backward from
#821 ordinate: next unused declared kind
with a shop-sheet class but no consume
walk is #830 baseline.
`BaselineDimension` already mapped
`dimension_kind_of` → `BASELINE`, but the
shop-sheet rail did not mark `class="baseline"`
the way `declared_ordinate_for` already names
ordinate on the leader. Overlay baseline
furniture shipped (#830) and Mark as
baseline form (#1300). Do not invent an
ASME token — the kind is the existing
`BASELINE`. Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stay pairing
chrome.
Overlay baseline stack stays #830.
UI Mark-as-baseline-form is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
baseline furniture that path can
letter.

## Leftover name after this

`BaselineDimension` now consumes authored
`DimensionKind.BASELINE` on the baseline
rail. Every declared `DimensionKind` with
a shop-sheet class now has a consume walk.
Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stays pairing
chrome.

## What this is not

* Full D7
* A redo of Wave 234 `8e0d8d21` (D7 ordinate sheet consume)
* A redo of Wave 233 `d7cf909c` (D7 angular sheet consume)
* A redo of Wave 232 `a7636776` (D7 hole sheet consume)
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 129 #830 (D7 3D baseline stack)
* A redo of #1300 (Mark as baseline form)
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-baseline-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
