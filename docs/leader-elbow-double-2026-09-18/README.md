# D7 3D all-over double circle (Wave 158)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`all_over=True` on a declared size or angle now paints the
Y14.5 §3.3.18 **double circle on the leader elbow** on the 3D
presentation overlay:

* two concentric open circles on the land from the letters
  toward the feature attach, along the existing leader
* outer diameter 3.2 mm (same as the #998 all-around
  circle so the two forms agree)
* inner diameter 1.8 mm
* land 6.0 mm, or half the leader when that run is shorter
  — the same land #998 already uses
* the same `◎` note #991 already letters (`5.000 ◎`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* composes with `all_around=True` (`5.000 ↻ ◎` plus this
  double circle beside the #998 single circle; they share
  a centre)
* allowed on the same kinds as `all_over=`
  (`LINEAR`, `RADIAL`, `DIAMETER`, `DIAMETRAL`, `ANGULAR`)
* omitted on a datum / tolerance, and on a size or angle
  that is not `all_over=True` — including `all_around=True`
  alone

`ROLE_LEADER_ELBOW_DOUBLE` is the overlay role. The flag is
still `all_over=`, not a new author switch.
`is_leader_elbow_double` is that same predicate.

`LINEAR` without `all_over=` stays the
offset span. `all_over=True` stays
#991 (`◎`). `all_around=True` stays
#985 (`↻`). The single leader-elbow
circle stays #998. `between=True` stays
#980 (`↔`). `continuous_feature=True` stays
#975 (`CF`). `equally_spaced=True` stays
#968 (`EQ SP`). `typical=True` stays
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
double circle still sits on the leader to those letters.

## What this is not

* Full D7
* A redo of Wave 157 #998 (Y14.5 §3.3.17 leader-elbow circle)
* A redo of Wave 156 #991 (Y14.5 §3.3.18 all over `◎`)
* A redo of Wave 155 #985 (Y14.5 §3.3.17 all around `↻`)
* A redo of Wave 154 #980 (Y14.5 §3.3.19 between `↔`)
* A redo of Wave 153 #975 (Y14.5 §2.7.5 continuous feature `CF`)
* A redo of Wave 152 #968 (Y14.5 §1.8.13 equally spaced `EQ SP`)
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
* A sheet `◎` `LinearDimension` consume of
  `all_over=`
* Named extremities A and B after `↔`
  (Wave 160)
* The hexagonal enclosure around `CF`
  (Wave 159)
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
