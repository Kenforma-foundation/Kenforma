# D7 3D thru (Wave 150)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`thru=True` on a declared diametral size now paints the
Y14.5 hole-callout **THRU** note on the 3D
presentation overlay:

* `THRU` after a diametral value (`⌀8.000 THRU`)
* the same circular-leader / through-line furniture
  the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
* composes with a plus-minus band (`⌀8.000 ±0.100 THRU`)
* composes with `places=N` (`4X ⌀8.000 THRU`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* allowed on `DIAMETER` and `DIAMETRAL`
* refused on `LINEAR`, `RADIAL`, `ANGULAR`,
  `ORDINATE`, `BASELINE`, `CHAIN`, `ORIGIN`,
  and `HOLE` (those are not a through-hole note)
* refused together with `spherical=True`
  (`S⌀` / `SR` is not `THRU`)
* refused together with `square=True`
  (`□` is not `THRU`)
* refused together with `depth=True`
  (`↧` is not `THRU`)
* refused together with `controlled_radius=True`
  (`CR` is not `THRU`)
* refused together with `counterbore=True`
  (`⌴` is not `THRU`)
* refused together with `countersink=True`
  (`⌵` is not `THRU`)
* refused together with `spotface=True`
  (`SF` is not `THRU`)
* refused together with `taper=True`
  (`⌲` is not `THRU`)
* refused together with `slope=True`
  (`⌓` is not `THRU`)
* refused together with `chamfer=True`
  (`× 45°` is not `THRU`)

`THRU_NOTE` is the shop-drawing ` THRU`
(the same `THRU_TEXT` letters the sheet
hole-callout stack already carries). SVG,
LaTeX, DXF, and PDF all letter that note
the same way the rest of the hole-callout
/ chamfer stack travels through
`glyph_for`. The 3D suffix is that same
` THRU`. The flag is `thru=`, not
`Part.hole(..., through=True)`.

`DIAMETRAL` without `thru=` stays the
rim leader. `chamfer=True` stays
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
* A sheet `THRU` `DiametralDimension` consume of
  `thru=`
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
