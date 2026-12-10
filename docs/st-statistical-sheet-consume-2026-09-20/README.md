# D7 ST (statistical) sheet consume (Wave 198)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #883 leftover: authored `statistical=True`
now letters Y14.5 §2.17 **statistical
tolerancing** `ST` on a shop-sheet
`LinearDimension`, without redoing the 3D
overlay hexagon or Mark-as chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.statistical=True` letters
  ` ST` after the plus-minus band
  (`5.000 ±0.100 ST`).
* `declared_statistical_for` is that consume —
  the same walk `declared_places_for` /
  `declared_derived_for` / `declared_maximum_for`
  already uses.
* A plus-minus band is required at declare
  time (those bounds *are* the statistical
  tolerance). The letters sit *after* the
  band (`5.000 ±0.100 ST`). Envelope Ⓔ /
  free state Ⓕ / projected Ⓟ / independency Ⓘ /
  tangent plane Ⓣ / unequally disposed Ⓤ /
  translation ▶ / MAX / MIN / derived Ⓓ /
  unit-basis UB / average AVG / MMC Ⓜ /
  LMC Ⓛ stay after the band; `ST` sits after
  those notes, matching overlay #883. The
  letters sit *outside* a places prefix
  (`4X 5.000 ±0.100 ST`).
* The rail path (`_layout` / SVG emit)
  marks the group `class="statistical"` so a
  sheet that drops ST is not a view of
  the declaration. The class token is
  regex-friendly (`\bstatistical\b`);
  narrow-span extras are allowed.
* `LinearDimension` gained no field.
* Overlay ST stays #883
  (`DeclaredDimension.statistical` /
  `PresentationCallout.statistical` /
  `is_statistical` / `STATISTICAL_SUFFIX` /
  the elongated hexagon). Mark as ST stays
  #887; ST hexagon stays #1285. This leftover
  is the sheet consume, not a second table.

`basic=True`, `reference=True`,
`maximum=True`, and `minimum=True` stay
refused together with `statistical=` at
declare time. A declaration without a
plus-minus band is also refused. This is
not a redo of #1282 nX sheet, #1250
derived sheet, or #1272 MAX/MIN sheet.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
suffix still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 198: D7 ST (statistical)
sheet consume — first unused honest sibling after
nX (places) sheet consume (#1282). Overlay ST
furniture shipped (#883), Mark as ST (#887), and
ST hexagon (#1285), but the shop-sheet rail did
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
MAX/MIN sheet consume, and nX sheet
consume already letter.
Overlay ST stays #883. UI Mark-as-ST /
ST hexagon is the pairing chrome, not
this seat.

## What this is not

* Full D7
* A redo of Wave 197 #1282 (D7 nX / places sheet consume)
* A redo of Wave 196 #1272 (D7 MAX/MIN sheet consume)
* A redo of Wave 195 #1250 (D7 derived sheet consume)
* A redo of Wave 138 #883 (D7 3D statistical overlay / ST hexagon)
* A redo of Wave 138 #887 (Mark as ST)
* A redo of Wave 197 #1285 (Mark as ST hexagon)
* Mark-as-ST / ST-hexagon UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
