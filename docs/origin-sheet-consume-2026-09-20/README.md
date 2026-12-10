# D7 origin (○) sheet consume (Wave 229)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #846 leftover: authored `DimensionKind.ORIGIN`
now letters Y14.5 §1.8.12 **dimension origin**
(open circle in place of the origin-end
arrowhead) on a shop-sheet `OriginDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, between extremities, or
composite.

* An `OriginDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `ORIGIN` paints the same offset-span
  rail `LinearDimension` already draws,
  with an open circle at the origin-end
  tip (`from_`, the first named face)
  and one inward arrow at the feature
  end.
* `declared_origin_for` /
  `dimension_kind_of(OriginDimension)`
  are that consume — the same walk
  `declared_between_extremities_for`
  already uses. Overlay #846 letters
  the circle via `origin_circle_from_callout`;
  this leftover matches that form on
  the linear rail. Circle diameter
  matches the arrowhead length
  (overlay `ORIGIN_CIRCLE_DIAMETER_MM`).
* The rail path (`_layout` / SVG /
  PDF / TikZ / DXF emit) marks the
  group `class="origin"`
  (`\borigin\b`) so a sheet that
  drops the circle is not a view of
  the declaration. Narrow-span extras
  are allowed. A `LinearDimension`
  keeps `class="linear-dimension"`
  and does not invent this token —
  kind must match.
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  gained no field. `OriginDimension`
  is a `LinearDimension` subclass
  (the same hook `DiameterDimension`
  already uses). Overlay origin
  attribute wiring stays #846; this
  leftover is the sheet consume, not
  a second table.
* Overlay origin stays #846
  (`DimensionKind.ORIGIN` /
  `is_origin` /
  `origin_circle_from_callout`).
  Mark as origin circle stays #1289.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  `CHAIN` stays later (no sheet
  `ChainDimension` yet). This leftover
  is the sheet consume, not a second
  table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the origin
  circle), without a second overlay table.

Constructing an `OriginDimension`
directly still works when the part has
declared no `ORIGIN` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of `716ac921`
between extremities, `d6e8273b`
composite, #1497 rotate attrs, #846
overlay, or #1289 Mark as origin circle.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
circle still marks the declared origin face, not a second
table.

## Why this leftover

Planner lock for Wave 229: D7 origin
(`DimensionKind.ORIGIN`) sheet consume —
Partial D7 leftover after between
extremities sheet consume (`716ac921`).
Discovery: every Linear / Diameter /
Diametral / Radial boolean flag already
letters, including named extremities
after `↔`. Overlay origin furniture
shipped (#846) and Mark as origin
circle (#1289), but the shop-sheet rail
had no `OriginDimension` the way
`dimension_kind_of` already names
`LINEAR` / `DIAMETER` / `BASELINE`.
`CHAIN` is the same "no sheet class"
leftover class and stays later.
Between extremities already shipped
(`716ac921`). Composite already shipped
(`d6e8273b`). Movable already shipped
(`7cfc4fe7`). Datum target already
shipped (#1501). Through-line
B-followup stays parked. Leader-elbow /
CF hexagon / ST hexagon stay pairing
chrome.
Overlay origin stays #846.
UI Mark-as-origin-circle is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
origin-circle furniture that path can
letter.

## What this is not

* Full D7
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 226 #1497 (`_rotate_attrs_around_axis`)
* A redo of Wave 132 #846 (D7 3D dimension origin)
* A redo of Wave 214 #1406 (D7 between `↔` sheet consume)
* A redo of #1289 (Mark as origin circle)
* A sheet `ChainDimension` class (later leftover)
* The sheet `DiametralDimension` through-line B-followup (parked)
* Mark-as-origin-circle UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
