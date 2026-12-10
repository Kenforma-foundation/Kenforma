# D7 FCF-cell / sheet consume of tangent plane (Wave 169)

**Status:** one consume slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

The #1062 leftover: authored `tangent_plane=` now lands on
the shop sheet and in the FCF cell, without redoing the 3D
`Ⓣ` dimension overlay.

* `NamedFace.tolerance(..., tangent_plane=True)` and
  `ToleranceZone(..., tangent_plane=True)` letter `Ⓣ`
  after the zone value (`|⊥|0.050 Ⓣ|A|`, ASCII
  `|PERP|0.050(T)|A|`). MMC stays before this note
  (`⌀0.100 Ⓜ Ⓣ`).
* `FeatureControlFrame.of` / `frame_for_tolerance` pass
  that zone through — the same cell the sheet already
  draws.
* The 3D FCF overlay label uses the ASCII form
  (`0.050(T)`), same as MMC `(M)`.
* A `LinearDimension` that is a view of a
  `DeclaredDimension.tangent_plane=True` letters ` Ⓣ`
  after the printed band (`5.000 ±0.100 Ⓣ`).
* `declared_tangent_plane_for` is that consume — the
  same walk `declared_plus_minus_for` already uses.
* A plain linear / a zone without `tangent_plane=`
  stays unchanged.

The 3D dimension overlay `Ⓣ` stays #1062
(`DeclaredDimension.tangent_plane` /
`PresentationCallout.tangent_plane`). This slice is the
sheet / FCF-cell half, not a second glyph.

## Why this leftover

Planner lock for Wave 169: not a new glyph. Envelope Ⓔ,
free state Ⓕ, projected Ⓟ, independency Ⓘ, and tangent
plane Ⓣ already letter on the 3D overlay. The held
#1062 note was FCF-cell Ⓣ and sheet `LinearDimension`
consume of `tangent_plane=`.

## What this is not

* Full D7
* A redo of Wave 168 #1062 (3D overlay `Ⓣ`)
* A redo of Wave 167 #1057 (Y14.5 independency `Ⓘ`)
* Sheet consume of `independency=` / `projected=` /
  `free_state=` / `envelope=` (those stay later)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
