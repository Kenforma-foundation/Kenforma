# D7 through-line sheet consume (Wave 231)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #815 leftover: authored `DimensionKind.DIAMETER`
now letters Y14.5 §1.8.2 **through-line diameter**
(opposite-rim arrows; through-axis line)
on a shop-sheet `ThroughLineDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, the two-wall
`DiameterDimension` span, chain, origin,
between extremities, or composite.

* A `ThroughLineDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `DIAMETER` paints the through-axis rail
  on a circle, with inward arrows on both
  rims and the printed diametral value.
* `declared_through_line_for` /
  `dimension_kind_of(ThroughLineDimension)`
  are that consume — the same walk
  `declared_chain_for` already uses.
  Overlay #815 letters the opposite-rim
  span via `is_through_line_diameter` /
  `through_line_from_callout`; this leftover
  matches that form on the circular rail.
* The rail path (`_resolve` / SVG emit)
  marks the group `class="through-line"`
  (`\bthrough-line\b`) so a sheet that
  drops the token is not a view of the
  declaration. Narrow-span extras are
  allowed. A `DiametralDimension` keeps
  `class="circular-dimension"` and does
  not invent this token — kind must
  match (`DIAMETRAL` is the rim leader).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  gained no field. `ThroughLineDimension`
  is a `DiametralDimension` subclass
  (the same hook `ChainDimension`
  already uses on the linear rail).
  Overlay through-line attribute wiring
  stays #815; this leftover is the sheet
  consume, not a second table.
* Overlay through-line stays #815
  (`DimensionKind.DIAMETER` /
  `is_through_line_diameter` /
  `through_line_from_callout`).
  Mark as through-line diameter stays #1319.
  `DiameterDimension` stays the two-wall
  section span. Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  This leftover is the sheet consume, not
  a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the through-line
  diameter), without a second overlay table.

Constructing a `ThroughLineDimension`
directly still works when the part has
declared no `DIAMETER` — the same
standing-down `DiametralDimension` already
does. When the part *has* done this
leftover, a `DiametralDimension` on that
face is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. A `DiameterDimension` on the
same declaration stays a view — that
class is the two-wall section span,
not this leftover. This is not a redo of
`c7960e67` chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #815 overlay, or
#1319 Mark as through-line diameter.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 231: D7 through-line
(`DimensionKind.DIAMETER` on a circle)
sheet consume — Partial D7 leftover after
chain sheet consume (`c7960e67`).
Discovery: the "no sheet class" leftover
class (ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty.
`BaselineDimension` / `OrdinateDimension`
/ `HoleCallout` / `AngularDimension`
already exist. Wave 230 named the next
unused Partial D7: parked
`DiametralDimension` through-line
B-followup. Overlay through-line furniture
shipped (#815) and Mark as through-line
diameter (#1319), but the shop-sheet
circle rail had only the #799 rim leader.
`DiameterDimension` already consumes
`DIAMETER` as the two-wall section span.
Do not invent an ASME token — the kind
is the existing `DIAMETER`. Leader-elbow /
CF hexagon / ST hexagon stay pairing
chrome.
Overlay through-line stays #815.
UI Mark-as-through-line-diameter is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
through-line furniture that path can
letter.

## Leftover name after this

The parked `DiametralDimension`
through-line B-followup is this leftover.
Pairing chrome (leader-elbow / CF hexagon /
ST hexagon) stays pairing chrome.

## What this is not

* Full D7
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 127 #815 (D7 3D through-line diameter)
* A redo of #1319 (Mark as through-line diameter)
* A redo of the two-wall `DiameterDimension` section span
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-through-line-diameter UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
