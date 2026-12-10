# D7 FCF-cell translation triangle (Wave 172)

**Status:** one FCF-cell leftover, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1081 leftover: authored `translation=` now lands
in the FCF cell on `NamedFace.tolerance`, without
claiming a new 3D dimension glyph as this slice.

* `NamedFace.tolerance(..., translation=True)` and
  `ToleranceZone(..., translation=True)` letter `▶`
  after the zone value (`|⊥|0.050 ▶|A|`, ASCII
  `|PERP|0.050(>)|A|`). MMC stays before this
  triangle (`⌀0.100 Ⓜ ▶`). `Ⓣ` / `Ⓤ` and the
  #1082 amount stay before this triangle
  (`0.050 Ⓣ Ⓤ 0.100 ▶`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay box sizes from the ASCII form
  (`0.050(>)`), same as MMC `(M)` / tangent `(T)` /
  unequally disposed `(U)`. The leftover *is* that
  wider zone cell.
* `_semantic_three` includes the flag so a sheet frame
  that drops ▶ is not a view of the declaration.
* A zone without `translation=` stays unchanged.

Mark-as-translation UI stays #1081. The 3D size/angle
overlay `▶` (`DeclaredDimension.translation`) is
supporting consume so that UI write is not a silent
flag — this leftover is the FCF cell.

`TRANSLATION_NOTE` / `TRANSLATION_SYMBOL` is the
shop-drawing ` ▶` (U+25B6). ASCII FCF is `(>)`.
The flag is `translation=`.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## Why this leftover

Planner lock for Wave 172: D7 FCF-cell translation
triangle on `NamedFace.tolerance` — the note #1081
held. Envelope Ⓔ, free state Ⓕ, projected Ⓟ,
independency Ⓘ, tangent plane Ⓣ, unequally disposed
Ⓤ, and the Ⓤ offset already letter in the FCF cell.
UI Wave 171 wrote `translation=True` onto a size or
angle and parked the FCF-cell triangle.

## What this is not

* Full D7
* A redo of Wave 171 #1082 (offset value after `Ⓤ`)
* A redo of Wave 171 #1081 (Mark-as-translation UI)
* A redo of Wave 170 #1076 (Y14.5 unequally disposed `Ⓤ`)
* A redo of Wave 169 #1070 (FCF-cell / sheet `Ⓣ`)
* A redo of Wave 168 #1062 (3D overlay `Ⓣ`)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
