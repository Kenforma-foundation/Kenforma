# D7 depth (↧) sheet consume (Wave 203)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #911 leftover: authored `depth=True`
now letters Y14.5 §1.8.7
**depth / deep** `↧` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `LinearDimension` that is a view of
  a `DeclaredDimension.depth=True`
  letters `↧` before the printed value
  (`↧5.000 ±0.100`).
* `declared_depth_for` is that
  consume — the same walk
  `declared_square_for` /
  `declared_controlled_radius_for` /
  `declared_spherical_for` already uses.
* Overlay #911 letters `↧` on
  `LINEAR`; this leftover matches that
  form. No space between the symbol and
  the value. The prefix sits *inside* a
  basic box or reference parentheses;
  nX stays outside (`4X ↧5.000`).
  Envelope Ⓔ / free state Ⓕ /
  projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` /
  `_format_value` / SVG emit) marks the
  group `class="depth"` so a sheet
  that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bdepth\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay depth stays #911
  (`DeclaredDimension.depth` /
  `PresentationCallout.depth` /
  `is_depth` / `DEPTH_PREFIX`). Mark as
  deep stays #914. This leftover is the
  sheet consume, not a second table.

`DIAMETER`, `DIAMETRAL`, `RADIAL`,
`ANGULAR`, `ORDINATE`, `BASELINE`,
`CHAIN`, `ORIGIN`, and `HOLE` stay
refused together with
`depth=` at declare time
(those are not a depth).
`square=True`, `spherical=True` and
`controlled_radius=True` stay refused
on the same call (`□` / `S⌀` / `SR` /
`CR` is not `↧`). This is not a redo of
#1317 square sheet, #1308 CR sheet,
#1302 spherical sheet, or #911 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 203: D7 depth
sheet consume — first unused honest sibling after
square sheet consume (#1317). Overlay
depth furniture shipped (#911) and Mark as
deep (#914), but the shop-sheet rail did
not consume it. Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, FCF-cell Ⓤ,
the FCF-cell Ⓤ amount, translation ▶, reference
parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume,
not-to-scale sheet consume, unit-basis
sheet consume, derived sheet consume,
MAX/MIN sheet consume, nX sheet
consume, ST sheet consume, arc-length
sheet consume, spherical sheet
consume, CR sheet consume, and
square sheet consume already letter.
Overlay depth stays #911. UI
Mark-as-deep is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 202 #1317 (D7 square sheet consume)
* A redo of Wave 201 #1308 (D7 CR sheet consume)
* A redo of Wave 200 #1302 (D7 spherical sheet consume)
* A redo of Wave 143 #911 (D7 3D depth / deep overlay)
* A redo of Wave 143 #914 (Mark as deep)
* Mark-as-deep UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
