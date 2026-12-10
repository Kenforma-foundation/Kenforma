# D7 radial sheet consume (Wave 236)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #799 leftover: authored `DimensionKind.RADIAL`
now letters Y14.5 §1.8.2 **circular-leader
radius** (rim arrow; `R` prefix; printed
radius) on a shop-sheet `RadialDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, baseline, ordinate, angular,
hole, through-line, chain, origin, between
extremities, or composite.

* A `RadialDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `RADIAL` paints the rim-leader
  radius rail, with the printed radius.
* `declared_radial_for` /
  `dimension_kind_of(RadialDimension)`
  are that consume — the same walk
  `declared_baseline_for` already uses.
  Overlay #799 letters the leader via
  the circular-leader form (`R` prefix);
  this leftover matches that form on the
  radial rail.
* The rail path (`render` / SVG emit)
  marks the group `class="radial"`
  (`\sradial\b` after `circular-dimension`)
  so a sheet that drops the token is not
  a view of the declaration. Narrow-span
  extras are allowed. A `DiametralDimension`
  keeps `class="circular-dimension"` and
  does not invent this token — kind must
  match (`DIAMETRAL` is the rim-leader
  diameter). A `LinearDimension` keeps
  `class="linear-dimension"` (`LINEAR`
  is the offset span).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `OrdinateDimension` / `BaselineDimension`
  gained no field.
  Overlay circular-leader attribute wiring
  stays #799; this leftover is the sheet
  consume, not a second table.
* Overlay circular leader stays #799
  (`DimensionKind.RADIAL` /
  circular-leader `R` prefix).
  Mark as radial stays #1339.
  Baseline stays `1461e6ad`.
  Ordinate stays `8e0d8d21`.
  Angular stays `d7cf909c`. Hole stays
  `a7636776`.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  `DiametralDimension` stays the #799
  rim-leader diameter.
  `DiameterDimension` stays the two-wall
  section span.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the circular-
  leader radius), without a second overlay table.

Constructing a `RadialDimension`
directly still works when the part has
declared no `RADIAL` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` or
`DiametralDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`1461e6ad` baseline, `8e0d8d21` ordinate,
`d7cf909c` angular, `a7636776` hole,
`cbbb972c` through-line, `c7960e67`
chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #799 overlay, or
#1339 Mark as radial.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 236: D7 radial
(`DimensionKind.RADIAL`) sheet consume —
Partial D7 leftover after baseline
sheet consume (`1461e6ad`).
Discovery: every specialized declared
kind with a shop-sheet class
(ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`, through-line
`DIAMETER` → `ThroughLineDimension`,
HOLE → `HoleCallout`, ANGULAR →
`AngularDimension`, ORDINATE →
`OrdinateDimension`, BASELINE →
`BaselineDimension`) now has a consume
walk. Walking unused overlay kind-forms
from #799 circular leader: next unused
declared kind with a shop-sheet class
but no kind-token consume walk is
#799 radial. `RadialDimension` already
mapped `dimension_kind_of` → `RADIAL`,
but the shop-sheet rail did not mark
`class="radial"` the way
`declared_baseline_for` already names
baseline on the stack. Overlay circular
leader furniture shipped (#799) and
Mark as radial (#1339). Do not invent
an ASME token — the kind is the existing
`RADIAL`. `DiametralDimension` stays
the rim-leader diameter. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stay pairing chrome.
Overlay circular leader stays #799.
UI Mark-as-radial is the pairing
chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
radial furniture that path can
letter.

## Leftover name after this

`RadialDimension` now consumes authored
`DimensionKind.RADIAL` on the circular
rail. `DiametralDimension` stays the
#799 rim-leader diameter. Pairing
chrome (leader-elbow / CF hexagon /
ST hexagon) stays pairing chrome.

## What this is not

* Full D7
* A redo of Wave 235 `1461e6ad` (D7 baseline sheet consume)
* A redo of Wave 234 `8e0d8d21` (D7 ordinate sheet consume)
* A redo of Wave 233 `d7cf909c` (D7 angular sheet consume)
* A redo of Wave 232 `a7636776` (D7 hole sheet consume)
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 124 #799 (D7 3D circular leader)
* A redo of #1339 (Mark as radial)
* A redo of the two-wall `DiameterDimension` section span
* A redo of the `DiametralDimension` rim-leader diameter
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-radial UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
