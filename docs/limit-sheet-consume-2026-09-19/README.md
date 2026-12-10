# D7 limit sheet consume (Wave 182)

**Status:** one sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #858 leftover: authored `limit=True` now letters
Y14.5 §1.7.5 **stacked high-low** on a shop-sheet
`LinearDimension`, without redoing the 3D overlay
dash + divider or Mark-as chrome.

* A `LinearDimension` that is a view of a
  `DeclaredDimension.limit=True` letters the
  inspected bounds as a high-low dash
  (`5.100-4.900`) instead of a ± suffix.
* `declared_limit_for` is that consume — the
  same walk `declared_arrows_outside_for`
  already uses.
* The plus-minus band *is* those bounds. A
  matching declaration without `limit=`
  keeps the #745 ± glyph.
* Notes sit *after* the stack
  (`5.100-4.900 Ⓜ`). Diametral ⌀ stays
  before the stack.
* `LinearDimension` gained no field.
* Overlay dash + divider stay #858
  (`DeclaredDimension.limit` /
  `PresentationCallout.limit` /
  `ROLE_LIMIT`). This leftover is the
  sheet consume, not a second table.

A plus-minus band is required at declare
time (those bounds *are* the limits).
`basic=True` and `reference=True` stay
refused together with `limit=True`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
stack still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 182: D7 limit sheet consume
pairing Mark as limit — first unused honest sibling
after arrows-outside (#1145). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
reference parentheses, the TED box, derived Ⓓ,
unit-basis UB, average AVG, zone MMC / LMC,
diametral ⌀, datum-letter MMC / LMC, and
arrows-outside already letter in the FCF cell /
on the sheet. Overlay high-low dash + divider
stay #858. UI Mark-as-limit is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 134 #858 (3D overlay high-low dash)
* A redo of Wave 181 #1145 (D7 arrows-outside furniture)
* A redo of Wave 181 #1142 (Mark-as-arrows-outside UI)
* A redo of the ± glyph (#745)
* Mark-as-limit UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
