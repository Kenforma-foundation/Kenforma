# D7 3D conical taper (Wave 147)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`taper=True` on a declared diameter now paints the
Y14.5 §2.13 **conical taper** form on the 3D
presentation overlay:

* `⌲` before a diametral value (`⌲⌀16.000`)
* no space between the symbol and the dimension
* the same circular-leader / through-line
  furniture the kind already uses
* the prefix sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
* composes with a plus-minus band (`⌲⌀16.000 ±0.100`)
* composes with `places=N` (`4X ⌲⌀16.000`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* refused on `LINEAR`, `RADIAL`,
  `ANGULAR`, `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  taper)
* refused together with `spherical=True`
  (`S⌀` / `SR` is not `⌲`)
* refused together with `square=True`
  (`□` is not `⌲`)
* refused together with `depth=True`
  (`↧` is not `⌲`)
* refused together with `controlled_radius=True`
  (`CR` is not `⌲`)
* refused together with `counterbore=True`
  (`⌴` is not `⌲`)
* refused together with `countersink=True`
  (`⌵` is not `⌲`)
* refused together with `spotface=True`
  (`SF` is not `⌲`)

`CONICAL_TAPER_SYMBOL` is U+2332 (the ISO drafting
neighbour of ⌴ / ⌵). SVG, LaTeX, DXF, and PDF all
letter that glyph the same way the rest of the
hole-callout stack travels through `glyph_for`. The
3D prefix is that same `⌲`.

The hole-callout stack letters `⌲⌀9.0 THRU` when
`hole_kind='taper'`. That is the #808 consume of
wizard metadata, not the 3D flag. There is no
Hole Wizard `Part.hole(kind='taper')` cut.

`DIAMETRAL` without `taper=` stays the
#799 circular leader (`⌀`). `DIAMETER`
without `taper=` stays the #815
through-line (`⌀`). `spotface=True` stays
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
prefix still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 146 #932 (Y14.5 hole-callout spotface `SF`)
* A redo of Wave 145 #920 (Y14.5 §6.3.13 countersink `⌵`)
* A redo of Wave 144 #918 (Y14.5 §6.3.12 counterbore `⌴`)
* A redo of Wave 143 #911 (Y14.5 §1.8.7 depth / deep `↧`)
* A redo of Wave 142 #907 (Y14.5 §6.3.16 square size `□`)
* A redo of Wave 141 #899 (Y14.5 §1.8.2.1 controlled radius `CR`)
* A redo of Wave 140 #894 (Y14.5 §1.8.1 / §1.8.2.5 spherical `S⌀` / `SR`)
* A redo of #888 arc length, #883 statistical ST, #876 nX,
  or #869 MAX/MIN
* A sheet `⌲` `DiametralDimension` consume of
  `taper=`
* A Hole Wizard `Part.hole(kind='taper')` cut
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
