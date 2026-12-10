# D7 3D chamfer (Wave 149)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`chamfer=True` on a declared linear size now paints the
Y14.5 §4.5.16.1 **45° chamfer note** on the 3D
presentation overlay:

* `× 45°` after a linear value (`2.000 × 45°`)
* the same offset-span furniture the kind already uses
* the note sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
* composes with a plus-minus band (`2.000 ±0.100 × 45°`)
* composes with `places=N` (`4X 2.000 × 45°`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* refused on `RADIAL`, `DIAMETRAL`,
  `DIAMETER`, `ANGULAR`, `ORDINATE`,
  `BASELINE`, `CHAIN`, `ORIGIN`, and `HOLE`
  (those are not a 45° chamfer note)
* refused together with `spherical=True`
  (`S⌀` / `SR` is not `× 45°`)
* refused together with `square=True`
  (`□` is not `× 45°`)
* refused together with `depth=True`
  (`↧` is not `× 45°`)
* refused together with `controlled_radius=True`
  (`CR` is not `× 45°`)
* refused together with `counterbore=True`
  (`⌴` is not `× 45°`)
* refused together with `countersink=True`
  (`⌵` is not `× 45°`)
* refused together with `spotface=True`
  (`SF` is not `× 45°`)
* refused together with `taper=True`
  (`⌲` is not `× 45°`)
* refused together with `slope=True`
  (`⌓` is not `× 45°`)

`CHAMFER_NOTE` is the shop-drawing ` × 45°`
(U+00D7 / U+00B0 — the same times / degree pair
the countersink stack already letters). SVG, LaTeX,
DXF, and PDF all letter that note the same way the
rest of the hole-callout / slope stack travels
through `glyph_for`. The 3D suffix is that same
` × 45°`.

`LINEAR` without `chamfer=` stays the
offset span. `slope=True` stays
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
* A redo of Wave 148 #942 (Y14.5 §2.14 slope `⌓`)
* A redo of Wave 147 #937 (Y14.5 §2.13 conical taper `⌲`)
* A redo of Wave 146 #932 (Y14.5 hole-callout spotface `SF`)
* A redo of Wave 145 #920 (Y14.5 §6.3.13 countersink `⌵`)
* A redo of Wave 144 #918 (Y14.5 §6.3.12 counterbore `⌴`)
* A redo of Wave 143 #911 (Y14.5 §1.8.7 depth / deep `↧`)
* A redo of Wave 142 #907 (Y14.5 §6.3.16 square size `□`)
* A redo of Wave 141 #899 (Y14.5 §1.8.2.1 controlled radius `CR`)
* A redo of Wave 140 #894 (Y14.5 §1.8.1 / §1.8.2.5 spherical `S⌀` / `SR`)
* A redo of #888 arc length, #883 statistical ST, #876 nX,
  or #869 MAX/MIN
* A sheet `× 45°` `LinearDimension` consume of
  `chamfer=`
* A Hole Wizard `Part.hole(kind='chamfer')` cut
* A non-45° / two-linear chamfer form
  (Y14.5 §4.5.16 still later)
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
