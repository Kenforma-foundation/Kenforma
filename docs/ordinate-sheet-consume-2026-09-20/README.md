# D7 ordinate sheet consume (Wave 234)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #821 leftover: authored `DimensionKind.ORDINATE`
now letters Y14.5 §1.8.16 **ordinate form**
(short perpendicular leader from the
feature; no arrowhead; absolute printed
value) on a shop-sheet `OrdinateDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, angular, hole, through-line,
chain, origin, between extremities, or
composite.

* An `OrdinateDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `ORDINATE` paints the feature-leader
  rail, with the printed absolute value.
* `declared_ordinate_for` /
  `dimension_kind_of(OrdinateDimension)`
  are that consume — the same walk
  `declared_angular_for` already uses.
  Overlay #821 letters the leader via
  `is_ordinate` / `ordinate_leader_from_callout`;
  this leftover matches that form on the
  ordinate rail.
* The rail path (`render` / SVG emit)
  marks the group `class="ordinate"`
  (`\sordinate\b` after `ordinate-dimension`)
  so a sheet that drops the token is not
  a view of the declaration. Narrow-span
  extras are allowed. A `LinearDimension`
  keeps `class="linear-dimension"` and
  does not invent this token — kind must
  match (`LINEAR` is the offset span).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `OrdinateDimension` gained no field.
  Overlay ordinate-form attribute wiring
  stays #821; this leftover is the sheet
  consume, not a second table.
* Overlay ordinate form stays #821
  (`DimensionKind.ORDINATE` /
  `is_ordinate` /
  `ordinate_leader_from_callout` /
  `ordinate_ends_mm`).
  Mark as ordinate form stays #1309.
  `BASELINE` stays the shared-origin
  stack (#830 / #1300). Angular stays
  `d7cf909c`. Hole stays `a7636776`.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the ordinate
  leader), without a second overlay table.

Constructing an `OrdinateDimension`
directly still works when the part has
declared no `ORDINATE` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`d7cf909c` angular, `a7636776` hole,
`cbbb972c` through-line, `c7960e67`
chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #821 overlay, or
#1309 Mark as ordinate form.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 234: D7 ordinate
(`DimensionKind.ORDINATE`) sheet consume —
Partial D7 leftover after angular
sheet consume (`d7cf909c`).
Discovery: the "no sheet class" leftover
class (ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty, and the parked
`DiametralDimension` through-line
B-followup shipped as Wave 231.
`HoleCallout` now consumes `HOLE`
(`a7636776`). `AngularDimension` now
consumes `ANGULAR` (`d7cf909c`). Walking
unused overlay kind-forms backward from
#806 angular-arc: #799 circular leader
already letters as `DiametralDimension` /
`RadialDimension` (`class="circular-dimension"`).
Next unused declared kind with a shop-sheet
class but no consume walk is #821 ordinate.
`OrdinateDimension` already mapped
`dimension_kind_of` → `ORDINATE`, but the
shop-sheet rail did not mark `class="ordinate"`
the way `declared_angular_for` already names
angular on the arc. Overlay ordinate
furniture shipped (#821) and Mark as
ordinate form (#1309). Do not invent an
ASME token — the kind is the existing
`ORDINATE`. `BASELINE` stays later (same
datum-relative pair; #830 / #1300).
Leader-elbow / CF hexagon / ST hexagon
stay pairing chrome.
Overlay ordinate form stays #821.
UI Mark-as-ordinate-form is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
ordinate furniture that path can
letter.

## Leftover name after this

`OrdinateDimension` now consumes authored
`DimensionKind.ORDINATE` on the ordinate
rail. `BASELINE` stays the shared-origin
stack. Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stays pairing
chrome.

## What this is not

* Full D7
* A redo of Wave 233 `d7cf909c` (D7 angular sheet consume)
* A redo of Wave 232 `a7636776` (D7 hole sheet consume)
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 128 #821 (D7 3D ordinate form)
* A redo of #1309 (Mark as ordinate form)
* Baseline stack (#830 / #1300; later leftover)
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-ordinate-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
