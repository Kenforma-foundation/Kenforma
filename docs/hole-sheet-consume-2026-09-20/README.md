# D7 hole sheet consume (Wave 232)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #808 leftover: authored `DimensionKind.HOLE`
now letters the Y14.5 **hole-callout stack**
(rim arrow + wizard `format_hole_callout` line)
on a shop-sheet `HoleCallout`,
without redoing the 3D overlay furniture,
Mark-as chrome, through-line, chain, origin,
between extremities, or composite.

* A `HoleCallout` that is a view of
  a `DeclaredDimension` whose kind is
  `HOLE` paints the circular rim-leader
  rail, with the wizard stack instead
  of a ± diametral band.
* `declared_hole_for` /
  `dimension_kind_of(HoleCallout)`
  are that consume — the same walk
  `declared_through_line_for` already uses.
  Overlay #808 letters the stack via
  `is_hole_callout` /
  `format_hole_callout`; this leftover
  matches that form on the circular rail.
* The rail path (`_resolve` / SVG emit)
  marks the group `class="hole"`
  (`\bhole\b`) so a sheet that
  drops the token is not a view of the
  declaration. Narrow-span extras are
  allowed. A `DiametralDimension` keeps
  `class="circular-dimension"` and does
  not invent this token — kind must
  match (`DIAMETRAL` is the rim leader).
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `HoleCallout` gained no field.
  Overlay hole-callout attribute wiring
  stays #808; this leftover is the sheet
  consume, not a second table.
* Overlay hole-callout stays #808
  (`DimensionKind.HOLE` /
  `is_hole_callout` /
  `format_hole_callout`).
  Mark as hole callout stays #1325.
  `ThroughLineDimension` stays the
  opposite-rim `DIAMETER` span.
  Through-line stays `cbbb972c`.
  Chain stays `c7960e67`.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  A `HOLE` without `Part.hole` wizard
  metadata stays the overlay axis
  leader rather than inventing a
  stack from a bare cylinder.
  This leftover is the sheet consume,
  not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the hole
  callout), without a second overlay table.

Constructing a `HoleCallout`
directly still works when the part has
declared no `HOLE` — the same
standing-down `DiametralDimension` already
does when given a params dict. When the
part *has* done this leftover, a
`DiametralDimension` on that face is
not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of
`cbbb972c` through-line, `c7960e67`
chain, `c7f04d1c` origin,
`716ac921` between extremities,
`d6e8273b` composite, #808 overlay, or
#1325 Mark as hole callout.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 232: D7 hole
(`DimensionKind.HOLE`) sheet consume —
Partial D7 leftover after through-line
sheet consume (`cbbb972c`).
Discovery: the "no sheet class" leftover
class (ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty, and the parked
`DiametralDimension` through-line
B-followup shipped as Wave 231.
`BaselineDimension` / `OrdinateDimension`
/ `AngularDimension` already exist.
`HoleCallout` already mapped
`dimension_kind_of` → `HOLE`, but the
shop-sheet rail did not mark `class="hole"`
the way `declared_through_line_for`
already names through-line on a circle.
Overlay hole-callout furniture shipped
(#808) and Mark as hole callout (#1325).
Do not invent an ASME token — the kind
is the existing `HOLE`. A bare cylinder
still does not invent a wizard stack.
Leader-elbow / CF hexagon / ST hexagon
stay pairing chrome.
Overlay hole-callout stays #808.
UI Mark-as-hole-callout is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
hole-callout furniture that path can
letter.

## Leftover name after this

`HoleCallout` now consumes authored
`DimensionKind.HOLE` on the circular
rail. Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stays pairing
chrome.

## What this is not

* Full D7
* A redo of Wave 231 `cbbb972c` (D7 through-line sheet consume)
* A redo of Wave 230 `c7960e67` (D7 chain sheet consume)
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 126 #808 (D7 3D hole-callout stack)
* A redo of #1325 (Mark as hole callout)
* A redo of #650 (`HoleCallout` wizard letters)
* Inventing a stack from a bare cylinder (overlay axis leader stays)
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-hole-callout UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
