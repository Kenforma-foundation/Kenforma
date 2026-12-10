# D7 FCF basic furniture (Wave 191)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The leftover pairing Mark as FCF basic: authored
`basic=True` on `NamedFace.tolerance` /
`ToleranceZone` now emits the Y14.5 §1.3.23 **TED
box** on the shop sheet / FCF cell, without
redoing 3D size/angle box strokes (#841 / #1098)
or FCF reference furniture (#1196).

* `NamedFace.tolerance(..., basic=True)` and
  `ToleranceZone(..., basic=True)` wrap the zone
  value (`|⊥|[0.050]|A|`, ASCII `|PERP|[0.050]|A|`).
  MMC / `Ⓣ` / `Ⓤ` / `▶` / `Ⓓ` / `UB` / `AVG`
  stay *inside* the wrap (`[⌀0.100 Ⓜ Ⓣ Ⓤ ▶ Ⓓ UB AVG]`).
* `FeatureControlFrame.of` / `frame_for_tolerance`
  pass that zone through — the same cell the sheet
  already draws.
* The released TikZ sheet wraps the zone runs in
  `[` `]`. SVG letters the same brackets in the
  zone cell. ASCII desc stays `[0.050]`.
* The 3D FCF overlay box sizes from the ASCII form
  (`[0.050]`). The leftover *is* that wider zone
  cell.
* `_semantic_three` includes the flag so a sheet
  frame that drops the TED box is not a view of
  the declaration. `declared_fcf_basic_for` is
  that consume — the same match `shown_tolerances`
  already uses.
* `fcf_basic_of` reads the zone flag.
  `is_basic` stays the size/angle overlay
  note and stays False on an FCF callout.
* A zone without `basic=` stays unchanged.
* `basic=` and `reference=` stay refused
  together (box vs parentheses).

Mark-as-FCF-basic UI is the chrome sibling.
Mark-as-basic on a size or angle stays #1097.
The 3D size/angle overlay TED box
(`DeclaredDimension.basic`) stays #841 / #1098.
Sheet LinearDimension consume of that dimension
flag stays `declared_basic_for`. This leftover
is the FCF cell furniture.

`[` `]` is the shop-drawing wrap (Y14.5 §1.3.23).
ASCII FCF is the same pair. The flag is
`basic=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
brackets still mark the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 191: D7 FCF basic
furniture pairing Mark as FCF basic — first
unused honest sibling after FCF reference
furniture (#1196). Envelope Ⓔ, free state Ⓕ,
projected Ⓟ, independency Ⓘ, dimension-letter
Ⓣ, FCF-cell Ⓣ, unequally disposed Ⓤ, the Ⓤ
offset, FCF-cell Ⓤ, the FCF-cell Ⓤ amount,
translation ▶, dimension-letter reference
parentheses, FCF-cell parentheses, the
dimension TED box, dimension-letter Ⓓ,
FCF-cell Ⓓ, unit-basis UB (size/angle), FCF-cell
UB, average AVG (size/angle), FCF-cell AVG, zone
MMC / LMC, diametral ⌀, datum-letter MMC / LMC,
arrows-outside, limit sheet consume, and
not-to-scale sheet consume already letter. UI
Mark-as-FCF-basic is the pairing chrome,
not this seat. Overlay size/angle TED box
stays #841 / #1098.

## What this is not

* Full D7
* A redo of Wave 190 #1196 (FCF reference furniture)
* A redo of Wave 174 #1098 (basic dimension TED box)
* A redo of Wave 131 #841 (3D overlay TED box)
* A redo of Wave 174 #1097 (Mark-as-basic UI on a size or angle)
* Mark-as-FCF-basic UI (chrome sibling; do not re-do)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
