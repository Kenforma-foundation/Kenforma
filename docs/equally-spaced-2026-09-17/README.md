# D7 3D equally spaced (Wave 152)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`equally_spaced=True` on a declared size or angle now paints the
Y14.5 §1.8.13 **equally spaced** form on the 3D
presentation overlay:

* `EQ SP` after a size or angle (`5.000 EQ SP`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; `TYP` stays after
  this note
* composes with a plus-minus band (`5.000 ±0.100 EQ SP`)
* composes with `places=N` (`4X 5.000 EQ SP`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* composes with `typical=True` (`5.000 EQ SP TYP`)
* composes with `thru=True` (`⌀8.000 THRU EQ SP`)
* composes with `chamfer=True` (`2.000 × 45° EQ SP`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not an
  equally-spaced note)

`EQUALLY_SPACED_NOTE` is the shop-drawing ` EQ SP`
(the same `EQ_SP_TEXT` letters SVG / LaTeX /
DXF / PDF already carry for `TYP` /
`THRU` / `SF` / `CR`). The 3D suffix is that same
` EQ SP`. The flag is `equally_spaced=`, not a
second `places=` count.

`LINEAR` without `equally_spaced=` stays the
offset span. `typical=True` stays
#961 (`TYP`). `thru=True` stays
#955 (`THRU`). `chamfer=True` stays
#950 (`× 45°`). `slope=True` stays
#942 (`⌓`). `taper=True` stays
#937 (`⌲`). `spotface=True` stays
#932 (`SF`). `countersink=True` stays
#920 (`⌵`). `counterbore=True` stays
#918 (`⌴`). `depth=True` stays
#911 (`↧`). `square=True` stays #907 (`□`).
`controlled_radius=True` stays #899 (`CR`).
`spherical=True` stays #894 (`SR` / `S⌀`).
`ORIGIN` stays #846. The theoretically exact
box stays #841 (`basic=True`). Reference
parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`).
Not-to-scale underline stays #864
(`not_to_scale=True`). Single-limit MAX/MIN
stays #869 (`maximum=` / `minimum=`).
Repetitive nX stays #876 (`places=`).
Statistical ST stays #883 (`statistical=`).
Arc-length mark stays #888 (`arc_length=`).
`CHAIN` stays #834. `BASELINE` stays #830.
`ORDINATE` stays #821. Angular
arc (#806) is unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 151 #961 (Y14.5 §1.8.13 typical `TYP`)
* A redo of Wave 150 #955 (Y14.5 hole-callout `THRU`)
* A redo of Wave 149 #950 (Y14.5 §4.5.16.1 chamfer `× 45°`)
* A redo of Wave 148 #942 (Y14.5 §2.14 slope `⌓`)
* A redo of Wave 147 #937 (Y14.5 §2.13 conical taper `⌲`)
* A redo of Wave 146 #932 (Y14.5 hole-callout spotface `SF`)
* A redo of Wave 145 #920 (Y14.5 §6.3.13 countersink `⌵`)
* A redo of Wave 144 #918 (Y14.5 §6.3.12 counterbore `⌴`)
* A redo of Wave 143 #911 (Y14.5 §1.8.7 depth / deep `↧`)
* A redo of Wave 141 #899 (Y14.5 §1.8.2.1 controlled radius `CR`)
* A redo of Wave 140 #894 (Y14.5 §1.8.1 / §1.8.2.5 spherical `S⌀` / `SR`)
* A redo of #888 arc length, #883 statistical ST, #876 nX,
  or #869 MAX/MIN
* A sheet `EQ SP` `LinearDimension` consume of
  `equally_spaced=`
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
