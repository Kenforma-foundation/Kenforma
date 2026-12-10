# D7 spherical (S⌀/SR) sheet consume (Wave 200)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #894 leftover: authored `spherical=True`
now letters Y14.5 §1.8.1 / §1.8.2.5
**spherical size** `S⌀` / `SR` on a
shop-sheet dimension rail, without
redoing the 3D overlay prefix or Mark-as
chrome.

* A `DiameterDimension` that is a view of
  a `DeclaredDimension.spherical=True`
  letters `S⌀` in place of `⌀`
  (`S⌀9.000 ±0.100`).
* A matching `DiametralDimension` letters
  the same `S⌀`. A matching
  `RadialDimension` letters `SR` in place
  of `R`.
* `declared_spherical_for` is that consume —
  the same walk `declared_arc_length_for` /
  `declared_statistical_for` already uses.
* Overlay #894 letters `S⌀` on
  `DIAMETER` / `DIAMETRAL` and `SR` on
  `RADIAL`; this leftover matches that
  form. The prefix sits *inside* a basic
  box or reference parentheses; nX stays
  outside (`4X S⌀9.000`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ / ST stay after the band.
* The rail path (`_layout` / SVG emit)
  marks the group `class="spherical"` so a
  sheet that drops the prefix is not a view of
  the declaration. The class token is
  regex-friendly (`\bspherical\b`);
  narrow-span extras are allowed.
* `LinearDimension` / `DiameterDimension` /
  `DiametralDimension` / `RadialDimension`
  gained no field.
* Overlay spherical stays #894
  (`DeclaredDimension.spherical` /
  `PresentationCallout.spherical` /
  `is_spherical` / `SPHERICAL_DIAMETER_PREFIX` /
  `SPHERICAL_RADIUS_PREFIX`). Mark as
  spherical stays #898. This leftover is the
  sheet consume, not a second table.

`LINEAR`, `ANGULAR`, `ORDINATE`,
`BASELINE`, `CHAIN`, `ORIGIN`, and
`HOLE` stay refused together with
`spherical=` at declare time (those are
not a spherical size). This is not a
redo of #1294 arc-length sheet, #1288
ST sheet, or #894 overlay.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 200: D7 spherical
sheet consume — first unused honest sibling after
arc-length sheet consume (#1294). Overlay
spherical furniture shipped (#894) and Mark as
spherical (#898), but the shop-sheet rail did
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
consume, ST sheet consume, and
arc-length sheet consume
already letter.
Overlay spherical stays #894. UI
Mark-as-spherical is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 199 #1294 (D7 arc-length sheet consume)
* A redo of Wave 198 #1288 (D7 ST / statistical sheet consume)
* A redo of Wave 197 #1282 (D7 nX / places sheet consume)
* A redo of Wave 140 #894 (D7 3D spherical size overlay)
* A redo of Wave 141 #898 (Mark as spherical)
* Mark-as-spherical UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
