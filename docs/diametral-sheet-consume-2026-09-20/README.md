# D7 diametral sheet consume (Wave 237)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #799 leftover: authored `DimensionKind.DIAMETRAL`
now letters Y14.5 §1.8.2 **circular-leader
diameter** (rim arrow; `⌀` prefix; printed
diameter) on a shop-sheet `DiametralDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, radial, baseline, ordinate,
angular, hole, through-line, chain, origin,
between extremities, or composite.

* A `DiametralDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `DIAMETRAL` paints the rim-leader
  diameter rail, with the printed diameter.
* `declared_diametral_dimension_for` /
  `dimension_kind_of(DiametralDimension)`
  are that consume — the same walk
  `declared_radial_for` already uses.
  Named apart from `declared_diametral_for`
  (the Wave 179 `diametral=` LINEAR prefix)
  so this leftover does not invent a second
  meaning for that walk. Overlay #799
  letters the leader via the circular-leader
  form (`⌀` prefix); this leftover matches
  that form on the diametral rail.
* The rail path (`render` / SVG emit)
  marks the group `class="diametral"`
  (`\sdiametral\b` after `circular-dimension`)
  so a sheet that drops the token is not
  a view of the declaration. Narrow-span
  extras are allowed. A `RadialDimension`
  keeps `class="circular-dimension radial"`
  and does not invent this token — kind must
  match (`RADIAL` is the rim-leader
  radius). A `ThroughLineDimension` keeps
  `class="circular-dimension through-line"`
  (`DIAMETER` is the opposite-rim span).
  A `LinearDimension` keeps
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
  (`DimensionKind.DIAMETRAL` /
  circular-leader `⌀` prefix).
  Mark as diametral form stays #1348.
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
  `RadialDimension` stays the #799
  rim-leader radius.
  `DiameterDimension` stays the two-wall
  section span.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the circular-
  leader diameter), without a second overlay table.

Constructing a `DiametralDimension`
directly still works when the part has
declared no `DIAMETRAL` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` or
`RadialDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`1ccc3f73` radial, `1461e6ad` baseline,
`8e0d8d21` ordinate, `d7cf909c` angular,
`a7636776` hole, `cbbb972c` through-line,
`c7960e67` chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #799 overlay,
#1348 Mark as diametral form, or the
Wave 179 `diametral=` LINEAR prefix.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 237: D7 diametral
(`DimensionKind.DIAMETRAL`) sheet consume —
Partial D7 leftover after radial
sheet consume (`1ccc3f73`).
Discovery: every specialized declared
kind with a shop-sheet class
(ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`, through-line
`DIAMETER` → `ThroughLineDimension`,
HOLE → `HoleCallout`, ANGULAR →
`AngularDimension`, ORDINATE →
`OrdinateDimension`, BASELINE →
`BaselineDimension`, RADIAL →
`RadialDimension`) now has a consume
walk. Walking unused overlay kind-forms
from #799 circular leader: next unused
declared kind with a shop-sheet class
but no kind-token consume walk is
#799 diametral. `DiametralDimension`
already mapped `dimension_kind_of` →
`DIAMETRAL`, but the shop-sheet rail
did not mark `class="diametral"` the way
`declared_radial_for` already names
radial on the rail. Overlay circular
leader furniture shipped (#799) and
Mark as diametral form (#1348). Do not
invent an ASME token — the kind is the
existing `DIAMETRAL`. `RadialDimension`
stays the rim-leader radius.
`DiameterDimension` stays the two-wall
section span. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stay pairing chrome.
Overlay circular leader stays #799.
UI Mark-as-diametral-form is the pairing
chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
diametral furniture that path can
letter.

## Leftover name after this

`DiametralDimension` now consumes authored
`DimensionKind.DIAMETRAL` on the circular
rail. Every #799 circular-leader kind-form
(`RADIAL` / `DIAMETRAL`) now has a
kind-token consume walk.
`DiameterDimension` stays the two-wall
section span. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stays pairing chrome.

## What this is not

* Full D7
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
* A redo of Wave 179 (D7 diametral-zone `diametral=` LINEAR prefix)
* A redo of Wave 124 #799 (D7 3D circular leader)
* A redo of #1348 (Mark as diametral form)
* A redo of the two-wall `DiameterDimension` section span
* A redo of the `RadialDimension` rim-leader radius
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-diametral-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
