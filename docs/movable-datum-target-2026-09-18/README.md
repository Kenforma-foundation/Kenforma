# D7 3D movable datum target (Wave 163)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`NamedFace.datum_target(..., movable=True)` on a face that
already carries `as_datum` now paints the Y14.5 §4.24
**movable datum-target triangle** on the 3D presentation
overlay:

* the #1023 divided circle is unchanged (`A1`, or `A1 ⌀6.000`)
* a filled equilateral triangle sits on the leader, just
  outside the circle, apex toward the feature
* side length matches the #756 datum-feature triangle
  (3.5 mm) so the two forms agree
* a fixed target (`movable=False`, the default) stays #1023
* the boxed datum letter stays #756
* `as_text()` stays `A1` — the triangle is the furniture
* datums → targets → tolerances → dimensions — the same
  prefix `Drawing.presentation_placements` walks

```python
part.named_face('Boss1.top').as_datum('A')
part.named_face('Boss1.top').datum_target(1, movable=True)
part.named_face('Boss1.top').datum_target(2, area=6.0, movable=True)
```

`DeclaredDatumTarget.movable` is the part-scoped fact.
`is_movable_datum_target` is the overlay predicate.
`movable_datum_target_from_callout` / `world_movable_datum_target`
is that furniture (`ROLE_MOVABLE_DATUM_TARGET`).

SI millimetre furniture; overlay still converts to metres
at paint time. `.present_at` keeps the author's attach.

## What this is not

* Full D7
* A redo of Wave 162 #1029 (Y14.5 composite FCF)
* A redo of Wave 161 #1023 (Y14.5 §4.24 datum target)
* A redo of Wave 160 #1017 (Y14.5 §3.3.19 between A/B extremities)
* A redo of Wave 159 #1009 (Y14.5 §2.7.5 continuous-feature hexagon)
* A redo of Wave 158 #1001 (Y14.5 §3.3.18 all-over double circle)
* A redo of Wave 157 #998 (Y14.5 §3.3.17 leader-elbow circle)
* A redo of Wave 156 #991 (Y14.5 §3.3.18 all over `◎`)
* A redo of Wave 155 #985 (Y14.5 §3.3.17 all around `↻`)
* A redo of Wave 154 #980 (Y14.5 §3.3.19 between `↔`)
* A redo of #765 3D FCF box furniture (single row)
* A redo of #756 Y14.5 3D datum triangles
* A redo of earlier note/prefix slices (TYP / EQ SP / THRU /
  chamfer / spherical / …)
* A sheet `DatumTarget` consume of `DeclaredDatumTarget`
* A sheet `CompositeFrame` consume of `composite=`
* Envelope `Ⓔ` (Y14.5 §2.7.1, Wave 164)
* Free-state `Ⓕ` (Y14.5 circled F, Wave 165)
* Projected `Ⓟ` (Y14.5 circled P, Wave 166)
* Independency `Ⓘ` (still later)
* A non-45° / two-linear chamfer form
  (Y14.5 §4.5.16 still later)
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
