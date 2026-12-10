# D7 3D between A/B extremities (Wave 160)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`between_from` / `between_to` on a declared size or angle now
paint the Y14.5 §3.3.19 **named extremities** after the
between symbol on the 3D presentation overlay:

* `↔ A/B` after a size or angle (`5.000 ↔ A/B`)
* the same offset-span / circular-leader / through-line /
  angular-arc furniture the kind already uses
* the pair sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside;
  `ST` stays outside that wrap; `EQ SP` / `CF` stay
  before this note; `TYP` / `↻` / `◎` stay after it
* both letters or neither; the pair implies `between=True`
* letters normalise to A–Z; I, O, Q are reserved (they
  read as 1 and 0 — same grammar as a datum letter)
* the two letters must be distinct
* `between=True` without the pair stays the bare `↔`
  note (#980)
* composes with a plus-minus band (`5.000 ±0.100 ↔ A/B`)
* composes with `places=N` (`4X 5.000 ↔ A/B`)
* composes with `continuous_feature=True` (`5.000 CF ↔ A/B`)
* composes with `typical=True` (`5.000 ↔ A/B TYP`)
* composes with `all_around=True` (`5.000 ↔ A/B ↻`)
* composes with `all_over=True` (`5.000 ↔ A/B ◎`)
* allowed on the same kinds as `between=`
  (`LINEAR`, `RADIAL`, `DIAMETER`, `DIAMETRAL`, `ANGULAR`)
* refused on `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE`

`BETWEEN_EXTREMITY_SEP` is the shop-drawing `/`.
`between_extremities_note` is that ` ↔ A/B` suffix.
`is_between_extremities` is the overlay predicate.

`LINEAR` without `between=` stays the
offset span. `between=True` stays
#980 (`↔`). `continuous_feature=True` stays
#975 (`CF`). The CF hexagon stays
#1009. `equally_spaced=True` stays
#968 (`EQ SP`). `typical=True` stays
#961 (`TYP`). `all_around=True` stays
#985 (`↻`). `all_over=True` stays
#991 (`◎`). The single leader-elbow
circle stays #998. The all-over double
circle stays #1001.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
note still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 159 #1009 (Y14.5 §2.7.5 continuous-feature hexagon)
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
* A sheet `↔ A/B` `LinearDimension` consume of
  `between_from` / `between_to`
* The 3D datum-target divided circle
  (Y14.5 §4.24, Wave 161)
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* `Part.hole(..., through=True)` cut metadata
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
