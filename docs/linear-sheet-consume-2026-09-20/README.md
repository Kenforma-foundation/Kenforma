# D7 linear sheet consume (Wave 239)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #776 leftover: authored `DimensionKind.LINEAR`
now letters Y14.5 **offset-span** (extension
lines; dimension line; inward arrows; printed
length) on a shop-sheet `LinearDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, diameter, diametral, radial,
baseline, ordinate, angular, hole, through-line,
chain, origin, between extremities, or composite.

* A `LinearDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `LINEAR` paints the two-wall offset
  rail, with the printed length.
* `declared_linear_dimension_for` /
  `dimension_kind_of(LinearDimension)`
  are that consume — the same walk
  `declared_diameter_dimension_for` already uses.
  Exact `LinearDimension` only, so this leftover
  does not invent a second meaning for
  `DiameterDimension` / `OriginDimension` /
  `ChainDimension`. Overlay #776
  letters the offset span; this leftover
  matches that form on the two-wall rail
  and marks the linear kind.
* The rail path (`render` / SVG emit)
  marks the group `class="linear"`
  (`\slinear\b` after `linear-dimension`)
  when the consume walk matches, so a
  sheet that drops the token is not
  a view of the declaration. A
  standing-down `LinearDimension` keeps
  `class="linear-dimension"` and does not
  invent this token. Narrow-span extras
  are allowed. A `DiameterDimension`
  keeps `class="linear-dimension diameter"`
  and does not invent this token — kind must
  match (`DIAMETER` is the two-wall section
  span). A `ThroughLineDimension` keeps
  `class="circular-dimension through-line"`
  (`DIAMETER` on a circle is the
  opposite-rim span). A `DiametralDimension`
  keeps `class="circular-dimension diametral"`
  (`DIAMETRAL` is the rim-leader diameter).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `OrdinateDimension` / `BaselineDimension`
  gained no field.
  Overlay offset-span attribute wiring
  stays #776; this leftover is the sheet
  consume, not a second table.
* Overlay offset span stays #776.
  Mark as linear form stays #1353.
  Diameter stays `de6f6f25`.
  Diametral stays `01eb40c1`.
  Radial stays `1ccc3f73`.
  Baseline stays `1461e6ad`.
  Ordinate stays `8e0d8d21`.
  Angular stays `d7cf909c`. Hole stays
  `a7636776`.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  `DiameterDimension` stays the two-wall
  section span.
  `DiametralDimension` stays the #799
  rim-leader diameter.
  `ThroughLineDimension` stays the
  opposite-rim span.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the offset
  span), without a second overlay table.

Constructing a `LinearDimension`
directly still works when the part has
declared no `LINEAR` — the same
standing-down this class already
does. When the part *has* done this
leftover, a `DiameterDimension` or
`DiametralDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`de6f6f25` diameter, `01eb40c1` diametral,
`1ccc3f73` radial, `1461e6ad` baseline,
`8e0d8d21` ordinate, `d7cf909c` angular,
`a7636776` hole, `cbbb972c` through-line,
`c7960e67` chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #776 overlay,
#1353 Mark as linear form, or the
Wave 179 `diametral=` LINEAR prefix.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 239: D7 linear
(`DimensionKind.LINEAR` offset-span)
sheet consume — Partial D7 leftover
after diameter sheet consume (`de6f6f25`).
Discovery: every specialized declared
kind with a shop-sheet class now has a
kind-token consume walk. Walking unused
overlay kind-forms after #776: next unused
declared kind with a shop-sheet class
but no kind-token consume walk is the
offset-span `LinearDimension`.
`LinearDimension` already mapped
`dimension_kind_of` → `LINEAR`, but the
shop-sheet rail did not mark
`class="linear"` the way
`declared_diameter_dimension_for` already
names diameter on the two-wall rail.
Overlay offset-span furniture
shipped (#776) and Mark as linear
form (#1353). Do not invent an ASME
token — the kind is the existing
`LINEAR`. `DiameterDimension` stays the
two-wall section span. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stay pairing chrome.
Overlay offset span stays #776.
UI Mark-as-linear-form is the pairing
chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
offset-span furniture that path can
letter.

## Leftover name after this

`LinearDimension` now consumes authored
`DimensionKind.LINEAR` on the two-wall
rail. Every declared kind with a
shop-sheet class now has a kind-token
consume walk. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stays pairing chrome.

## What this is not

* Full D7
* A redo of Wave 238 `de6f6f25` (D7 diameter sheet consume)
* A redo of Wave 237 `01eb40c1` (D7 diametral sheet consume)
* A redo of Wave 236 `1ccc3f73` (D7 radial sheet consume)
* A redo of Wave 235 `1461e6ad` (D7 baseline sheet consume)
* A redo of Wave 234 `8e0d8d21` (D7 ordinate sheet consume)
* A redo of Wave 233 `d7cf909c` (D7 angular sheet consume)
* A redo of Wave 232 `a7636776` (D7 hole sheet consume)
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 146 #776 (D7 3D offset span)
* A redo of #1353 (Mark as linear form)
* A redo of Wave 179 (D7 diametral-zone `diametral=` LINEAR prefix)
* A redo of the `DiameterDimension` two-wall section span
* A redo of the `DiametralDimension` rim-leader diameter
* A redo of the `ThroughLineDimension` opposite-rim span
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-linear-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
