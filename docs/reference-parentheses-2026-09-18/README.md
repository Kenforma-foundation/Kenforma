# D7 reference parentheses (Wave 173)

**Status:** one FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1088 leftover: authored `reference=True` now letters
Y14.5 §1.7.6 **parentheses** in the FCF cell and on a
shop-sheet `LinearDimension`, without redoing the 3D
size-dim overlay or Mark-as chrome.

* `NamedFace.tolerance(..., reference=True)` and
  `ToleranceZone(..., reference=True)` wrap the zone
  value (`|⊥|(0.050)|A|`, ASCII `|PERP|(0.050)|A|`).
  MMC / `Ⓣ` / `Ⓤ` / the #1082 amount / `▶` stay
  *inside* the wrap (`(⌀0.100 Ⓜ ▶)`, ASCII
  `(D0.100(M)(>))`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`(0.050)`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)`. The
  leftover *is* that wider zone cell.
* `_semantic_three` includes the flag so a sheet frame
  that drops the parentheses is not a view of the
  declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.reference=True` wraps the printed
  band (`(5.000 ±0.100)`). Notes sit *inside*.
  `declared_reference_for` is that consume — the same
  walk `declared_translation_for` already uses.
* A zone / linear without `reference=` stays unchanged.

Overlay size-dim parentheses stay #852
(`DeclaredDimension.reference` /
`PresentationCallout.reference` / `ROLE_REFERENCE`
paren strokes). A tolerance is never those overlay
strokes — the FCF leftover is the cell wrap. Mark-as
reference stays the UI chrome sibling.

`reference=` is the flag. The wrap is ASCII / Unicode
`(` `)` — the same Y14.5 §1.7.6 pair the size-dim
overlay already letters.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
parentheses still mark the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 173: D7 reference parentheses on
size / FCF — first unused honest sibling after FCF-cell
translation triangle (#1088). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, and translation ▶
already letter in the FCF cell. Overlay parentheses on a
size dim stay #852. UI Mark-as-reference is the pairing
chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 133 #852 (3D overlay size-dim parentheses)
* A redo of Wave 172 #1088 (FCF-cell translation triangle)
* A redo of Wave 172 #1085 / #1081 (Mark-as-translation UI)
* A redo of Wave 171 #1082 (offset value after `Ⓤ`)
* A redo of Wave 170 #1076 (Y14.5 unequally disposed `Ⓤ`)
* Mark-as-reference UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
