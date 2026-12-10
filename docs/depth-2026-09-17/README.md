# D7 3D depth / deep (Wave 143)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`depth=True` on a declared linear size now paints the
Y14.5 §1.8.7 **depth / deep** form on the 3D
presentation overlay:

* `↧` before a linear value (`↧5.000`)
* no space between the symbol and the value
* the same offset-span furniture the kind already uses
* the prefix sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
* composes with a plus-minus band (`↧5.000 ±0.100`)
* composes with `places=N` (`4X ↧5.000`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* refused on `DIAMETER`, `DIAMETRAL`, `RADIAL`,
  `ANGULAR`, `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  depth)
* refused together with `square=True`
  (`□` is not `↧`)
* refused together with `spherical=True`
  (`S⌀` / `SR` is not `↧`)
* refused together with `controlled_radius=True`
  (`CR` is not `↧`)

`LINEAR` without `depth=` stays the
#774 / #776 / #792 offset span. `square=True`
stays #907 (`□`). `controlled_radius=True`
stays #899 (`CR`). `spherical=True` stays
#894 (`SR` / `S⌀`). `ORIGIN` stays #846. The
theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). Single-limit
MAX/MIN stays #869 (`maximum=` / `minimum=`).
Repetitive nX stays #876 (`places=`).
Statistical ST stays #883 (`statistical=`).
Arc-length mark stays #888 (`arc_length=`).
`CHAIN` stays #834. `BASELINE` stays #830.
`ORDINATE` stays #821. Hole-callout stack
(#808) already letters this glyph from wizard
metadata — that is not this flag. Angular
arc (#806) is unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 142 #907 (Y14.5 §6.3.16 square size `□`)
* A redo of Wave 141 #899 (Y14.5 §1.8.2.1 controlled radius `CR`)
* A redo of Wave 140 #894 (Y14.5 §1.8.1 / §1.8.2.5 spherical `S⌀` / `SR`)
* A redo of #888 arc length, #883 statistical ST, #876 nX,
  or #869 MAX/MIN
* A sheet `↧` `LinearDimension` consume of
  `depth=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
