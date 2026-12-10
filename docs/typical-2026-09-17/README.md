# D7 3D typical (Wave 151)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`typical=True` on a declared size or angle now paints the
Y14.5 §1.8.13 **typical** form on the 3D
presentation overlay:

* `TYP` after a size or angle (`5.000 TYP`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap
* composes with a plus-minus band (`5.000 ±0.100 TYP`)
* composes with `places=N` (`4X 5.000 TYP`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* composes with `thru=True` (`⌀8.000 THRU TYP`)
* composes with `chamfer=True` (`2.000 × 45° TYP`)
* allowed on `LINEAR`, `RADIAL`, `DIAMETER`,
  `DIAMETRAL`, and `ANGULAR`
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  typical-feature note)

`TYPICAL_NOTE` is the shop-drawing ` TYP`
(the same `TYP_TEXT` letters SVG / LaTeX /
DXF / PDF already carry for `THRU` /
`SF` / `CR`). The 3D suffix is that same
` TYP`. The flag is `typical=`, not a
second `places=` count.

`LINEAR` without `typical=` stays the
offset span. `thru=True` stays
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
* A sheet `TYP` `LinearDimension` consume of
  `typical=`
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The equally-spaced `EQ SP` leftover of §1.8.13
  (still later)
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
