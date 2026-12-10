# D7 chain (adjacent-feature) sheet consume (Wave 230)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #834 leftover: authored `DimensionKind.CHAIN`
now letters Y14.5 §1.8.14 **chain form**
(adjacent-feature line; incremental value)
on a shop-sheet `ChainDimension`,
without redoing the 3D overlay furniture,
Mark-as chrome, origin, between extremities,
or composite.

* A `ChainDimension` that is a view of
  a `DeclaredDimension` whose kind is
  `CHAIN` paints the same offset-span
  rail `LinearDimension` already draws,
  with inward arrows on both tips and
  the incremental printed value.
* `declared_chain_for` /
  `dimension_kind_of(ChainDimension)`
  are that consume — the same walk
  `declared_origin_for` already uses.
  Overlay #834 letters the adjacent-
  feature line via `is_chain` /
  `chain_span_from_callout`; this leftover
  matches that form on the linear rail.
* The rail path (`_layout` / SVG emit)
  marks the group `class="chain"`
  (`\bchain\b`) so a sheet that drops
  the token is not a view of the
  declaration. Narrow-span extras are
  allowed. A `LinearDimension` keeps
  `class="linear-dimension"` and does
  not invent this token — kind must
  match.
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  gained no field. `ChainDimension`
  is a `LinearDimension` subclass
  (the same hook `OriginDimension`
  already uses). Overlay chain
  attribute wiring stays #834; this
  leftover is the sheet consume, not
  a second table.
* Overlay chain stays #834
  (`DimensionKind.CHAIN` /
  `is_chain` /
  `chain_span_from_callout`).
  Mark as chain form stays #1295.
  Origin stays `c7f04d1c`.
  Between extremities stay `716ac921`.
  Composite stays `d6e8273b`.
  The "no sheet class" leftover class
  is now empty. This leftover is the
  sheet consume, not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can now letter this as a
  shipped shop-sheet symbol (the chain
  form), without a second overlay table.

Constructing a `ChainDimension`
directly still works when the part has
declared no `CHAIN` — the same
standing-down `LinearDimension` already
does. When the part *has* done this
leftover, a `LinearDimension` on those
faces is not a view (`dimension_is_view_of`
requires kind match; the class token
is the sheet mark), not a silent second
table. This is not a redo of `c7f04d1c`
origin, `716ac921` between extremities,
`d6e8273b` composite, #834 overlay, or
#1295 Mark as chain form.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 230: D7 chain
(`DimensionKind.CHAIN`) sheet consume —
Partial D7 leftover after origin
sheet consume (`c7f04d1c`).
Discovery: every Linear / Diameter /
Diametral / Radial boolean flag already
letters, including named extremities
after `↔`. Overlay origin furniture
and sheet `OriginDimension` shipped
(`c7f04d1c` / #846 / #1289). Overlay
chain furniture shipped (#834) and
Mark as chain form (#1295), but the
shop-sheet rail had no `ChainDimension`
the way `dimension_kind_of` already
names `LINEAR` / `DIAMETER` /
`BASELINE` / `ORIGIN`. Wave 229 named
that leftover. `BaselineDimension`
already exists as a sheet class.
Origin already shipped (`c7f04d1c`).
Between extremities already shipped
(`716ac921`). Composite already shipped
(`d6e8273b`). Movable already shipped
(`7cfc4fe7`). Datum target already
shipped (#1501). Through-line
B-followup stays parked. Leader-elbow /
CF hexagon / ST hexagon stay pairing
chrome.
Overlay chain stays #834.
UI Mark-as-chain-form is the
pairing chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover ships the
adjacent-feature furniture that path can
letter.

## Leftover name after this

The "no sheet class" leftover class
(ORIGIN → `OriginDimension`, CHAIN →
`ChainDimension`) is empty.
`BaselineDimension` / `OrdinateDimension`
/ `HoleCallout` / `AngularDimension`
already exist. Next unused Partial D7
name: parked `DiametralDimension`
through-line B-followup. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stays pairing chrome.

## What this is not

* Full D7
* A redo of Wave 229 `c7f04d1c` (D7 origin sheet consume)
* A redo of Wave 228 `716ac921` (D7 between extremities sheet consume)
* A redo of Wave 227 `d6e8273b` (D7 composite sheet consume)
* A redo of Wave 130 #834 (D7 3D chain form)
* A redo of Wave 198 #1295 (Mark as chain form)
* A redo of Wave 132 #846 (D7 3D dimension origin)
* The sheet `DiametralDimension` through-line B-followup (parked)
* Mark-as-chain-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
