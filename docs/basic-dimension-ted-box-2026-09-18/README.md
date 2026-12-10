# D7 basic dimension TED box (Wave 174)

**Status:** one FCF-cell / sheet leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1092 leftover: authored `basic=True` now letters
Y14.5 §1.3.23 **theoretically exact** box in the FCF
cell and on a shop-sheet `LinearDimension`, without
redoing the 3D size-dim overlay or Mark-as chrome.

* `NamedFace.tolerance(..., basic=True)` and
  `ToleranceZone(..., basic=True)` wrap the zone
  value (`|⊥|[0.050]|A|`, ASCII `|PERP|[0.050]|A|`).
  MMC / `Ⓣ` / `Ⓤ` / the #1082 amount / `▶` stay
  *inside* the wrap (`[⌀0.100 Ⓜ ▶]`, ASCII
  `[D0.100(M)(>)]`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`[0.050]`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)` / translation `(>)` /
  reference parentheses. The leftover *is* that
  wider zone cell.
* `_semantic_three` includes the flag so a sheet frame
  that drops the box is not a view of the declaration.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.basic=True` wraps the printed
  band (`[5.000 ±0.100]`). Notes sit *inside*.
  `declared_basic_for` is that consume — the same
  walk `declared_reference_for` already uses.
* Refused together with `reference=True` (theoretically
  exact boxes the value; reference parentheses it).
* A zone / linear without `basic=` stays unchanged.

Overlay size-dim box strokes stay #841
(`DeclaredDimension.basic` /
`PresentationCallout.basic` / `ROLE_BASIC_BOX`
rectangle). A tolerance is never those overlay
strokes — the FCF leftover is the cell wrap. Mark-as
basic stays the UI chrome sibling.

`basic=` is the flag. The wrap is ASCII / Unicode
`[` `]` — the same Y14.5 §1.3.23 pair a shop
drawing letters around a TED.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
box still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 174: D7 basic dimension TED box
pairing — first unused honest sibling after reference
parentheses (#1092). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, tangent plane Ⓣ,
unequally disposed Ⓤ, the Ⓤ offset, translation ▶,
and reference parentheses already letter in the FCF
cell. Overlay TED box on a size dim stays #841. UI
Mark-as-basic is the pairing chrome, not this seat.

## What this is not

* Full D7
* A redo of Wave 131 #841 (3D overlay size-dim TED box)
* A redo of Wave 173 #1092 (FCF-cell / sheet reference parentheses)
* A redo of Wave 173 #1091 (Mark-as-reference UI)
* A redo of Wave 172 #1088 (FCF-cell translation triangle)
* A redo of Wave 171 #1082 (offset value after `Ⓤ`)
* Mark-as-basic UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
