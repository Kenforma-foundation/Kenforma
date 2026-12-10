# D7 3D continuous-feature hexagon (Wave 159)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`continuous_feature=True` on a declared size or angle now paints the
Y14.5 §2.7.5 **hexagonal enclosure around CF** on the 3D
presentation overlay:

* an elongated hexagon around the `CF` letters (`5.000 CF`)
* pointed ends along the lettering axis; flat top and bottom
  — the same grammar as the #883 `ST` hexagon
* the same `CF` note #975 already letters
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the enclosure wraps `CF` only; `TYP` / `↔` / `↻` /
  `◎` / `ST` stay outside it
* composes with `places=N` (`4X 5.000 CF` — the hexagon
  follows the letters)
* composes with `equally_spaced=True` (`5.000 EQ SP CF`)
* composes with `typical=True` (`5.000 CF TYP`)
* composes with `statistical=True` (CF hexagon and ST
  hexagon both paint)
* composes with `between=True` (`5.000 CF ↔`)
* composes with `basic=True` / `reference=True`
* allowed on the same kinds as `continuous_feature=`
  (`LINEAR`, `RADIAL`, `DIAMETER`, `DIAMETRAL`, `ANGULAR`)
* omitted on a datum / tolerance, and on a size or angle
  that is not `continuous_feature=True`

`ROLE_CONTINUOUS_FEATURE` is the overlay role. The flag is
still `continuous_feature=`, not a new author switch.
`continuous_feature_hexagon_from_callout` is that furniture.

`LINEAR` without `continuous_feature=` stays the
offset span. `continuous_feature=True` stays
#975 (`CF`). `equally_spaced=True` stays
#968 (`EQ SP`). `typical=True` stays
#961 (`TYP`). `statistical=True` stays
#883 (`ST`). `between=True` stays
#980 (`↔`). `all_around=True` stays
#985 (`↻`). `all_over=True` stays
#991 (`◎`). The single leader-elbow
circle stays #998. The all-over double
circle stays #1001. `thru=True` stays
#955 (`THRU`). `chamfer=True` stays
#950 (`× 45°`). `ORIGIN` stays #846.
The theoretically exact box stays #841
(`basic=True`). Reference parentheses
stay #852 (`reference=True`).

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
hexagon still wraps the `CF` on those letters.

## What this is not

* Full D7
* A redo of Wave 158 #1001 (Y14.5 §3.3.18 all-over double circle)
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
* A sheet `CF` `LinearDimension` consume of
  `continuous_feature=`
* Named extremities A and B after `↔`
  (Wave 160)
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
