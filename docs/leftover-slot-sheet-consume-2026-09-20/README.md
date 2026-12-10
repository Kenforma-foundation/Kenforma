# D7 leftover-slot sheet consume (Wave 240)

**Status:** closed 2026-09-25. `D7_SPECIALIZED_KIND_NEXT_LEFTOVER` and `declared_leftover_slot_for` were removed with the dead leftover chain (#2545, #2547, #2568, #2587). Index: `docs/leftovers/d7-closed.md`.
**Seat:** 3 (Drawings).
**STATUS.md:** D7 row closed 2026-09-25 with those PR numbers.

## What shipped

The empty leftover-slot after Wave 239
`linear` (`9d50d231`): every specialized
declared kind with a shop-sheet class
already has a kind-token consume walk.
This leftover documents that empty slot
without inventing an ASME token, a
`DimensionKind`, or a shop-sheet class.

* `D7_SPECIALIZED_KIND_NEXT_LEFTOVER`
  was `None`. It is not in `kenforma/`
  (checked 2026-09-25). There was no next
  unused declared kind with a shop-sheet
  class.
* `declared_leftover_slot_for` was
  removed in #2545. `declared_linear_dimension_for`
  is still the linear consume. Exact leftover-slot
  only: this leftover did not invent
  a second meaning for
  `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` /
  `ThroughLineDimension`. Overlay
  pairing chrome stays pairing chrome.
* The rail path (`render` / SVG emit)
  was described as marking `class="leftover-slot"`
  (`\bleftover-slot\b`) when the
  consume walk matched. The walker was
  removed (#2545). A search of `kenforma/drawing`
  on 2026-09-25 finds `leftover-slot` in comments,
  not as an emitted class token. A sheet that
  letters LINEAR / DIAMETER /
  DIAMETRAL / RADIAL / ANGULAR /
  ORDINATE / BASELINE / CHAIN /
  ORIGIN / HOLE does not invent this
  token. A standing-down
  `LinearDimension` keeps
  `class="linear-dimension"` and does
  not invent this token.
* `LinearDimension` / `DiameterDimension`
  / `DiametralDimension` / `RadialDimension`
  / `OrdinateDimension` / `BaselineDimension`
  gained no field.
  Overlay pairing chrome stays pairing
  chrome; this leftover is the empty-slot
  document, not a second table.
* Overlay offset span stays #776.
  Mark as linear form stays #1353.
  Linear stays `9d50d231`.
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
  Pairing chrome (leader-elbow / CF
  hexagon / ST hexagon) stays pairing
  chrome.
  This leftover is the empty-slot
  document, not a second table.
* Decision 4′ install→sketch→boolean→drawing
  ~1h docs path can still letter every
  specialized kind that already ships.
  It does not invent a leftover-slot
  symbol.

Constructing a `LinearDimension`
directly still works when the part has
declared no `LINEAR` — the same
standing-down this class already
does. When the part *has* done the
Wave 239 leftover, a leftover-slot
token is not a view
(`declared_leftover_slot_for` was
removed; it is not in `kenforma/`). This is not a redo of
`9d50d231` linear, `de6f6f25` diameter,
`01eb40c1` diametral, `1ccc3f73` radial,
`1461e6ad` baseline, `8e0d8d21` ordinate,
`d7cf909c` angular, `a7636776` hole,
`cbbb972c` through-line, `c7960e67` chain,
`c7f04d1c` origin, `716ac921` between
extremities, `d6e8273b` composite, #776
overlay, #1353 Mark as linear form, or
the Wave 179 `diametral=` LINEAR prefix.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
rail still marks the declared faces, not a second
table.

## Why this leftover

The lock below is the Wave 240 record. The sentinel and walker it names were removed on 2026-09-25.

Planner lock for Wave 240: D7 leftover-slot
sheet consume — Partial D7 leftover
after linear sheet consume (`9d50d231`).
Discovery: every specialized declared
kind with a shop-sheet class now has a
kind-token consume walk. Walking unused
overlay kind-forms after #776: no unused
declared kind with a shop-sheet class
remains. Pairing chrome (leader-elbow /
CF hexagon / ST hexagon) stays pairing
chrome. Do not invent an ASME token —
there is no leftover-slot
`DimensionKind`. `LinearDimension` stays
the offset-span consume. Pairing chrome
stays pairing chrome.
Overlay offset span stays #776.
UI Mark-as-linear-form is the pairing
chrome, not this seat.
Decision 4′ is the
install→sketch→boolean→drawing ~1h
docs path; this leftover documents
the empty slot that path must not
invent a symbol for.

## Leftover name after this

Recorded at the wave. Not a claim that the removed walker still exists.

The specialized-kind table is empty.
Every declared kind with a
shop-sheet class now has a kind-token
consume walk. Pairing chrome
(leader-elbow / CF hexagon / ST hexagon)
stays pairing chrome.

## What this is not

* Full D7
* A redo of Wave 239 `9d50d231` (D7 linear sheet consume)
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
* An invented ASME token or `DimensionKind`
* Leader-elbow / CF hexagon / ST hexagon (pairing chrome)
* Mark-as-linear-form UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
