# D7 3D envelope (Wave 164)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`envelope=True` on a declared feature of size now
paints the Y14.5 §2.7.1 **envelope** form on the 3D
presentation overlay:

* `Ⓔ` after a feature of size (`5.000 Ⓔ`)
* the same offset-span / circular-leader / through-line
  furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; `EQ SP` / `CF` /
  `↔` / `↻` / `◎` stay after this note; `TYP`
  stays after those
* composes with a plus-minus band (`5.000 ±0.100 Ⓔ`)
* composes with `places=N` (`4X 5.000 Ⓔ`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`
* composes with `all_over=True` (`5.000 Ⓔ ◎`)
* composes with `typical=True` (`5.000 Ⓔ TYP`)
* composes with `equally_spaced=True` (`5.000 Ⓔ EQ SP`)
* composes with `thru=True` (`⌀8.000 THRU Ⓔ`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  and `DIAMETRAL` (features of size — Rule #1)
* refused on `ANGULAR`, `ORDINATE`, `BASELINE`,
  `CHAIN`, `ORIGIN`, and `HOLE` (those are not
  an envelope note)

`ENVELOPE_NOTE` is the shop-drawing ` Ⓔ`
(U+24BA — the same `ENVELOPE_SYMBOL` glyph SVG /
LaTeX / DXF / PDF already carry for ◎ / ↻ /
↔ / ⌲). The 3D suffix is that same ` Ⓔ`.
The flag is `envelope=`.

`LINEAR` without `envelope=` stays the
offset span. `all_over=True` stays
#991 (`◎`). `all_around=True` stays
#985 (`↻`). `between=True` stays #980
(`↔`). `continuous_feature=True` stays
#975 (`CF`). `equally_spaced=True` stays
#968 (`EQ SP`). `typical=True` stays
#961 (`TYP`). `thru=True` stays
#955 (`THRU`). Movable datum target
stays #1034. Composite FCF stays #1029.
Datum target stays #1023.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 163 #1034 (Y14.5 §4.24 movable datum target)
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
* A sheet `Ⓔ` `LinearDimension` consume of
  `envelope=`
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
