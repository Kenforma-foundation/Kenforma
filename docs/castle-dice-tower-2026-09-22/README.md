# Castle dice tower

Single part: `examples/castle_dice_tower.kenforma`.

Rebuild-host grade. One connected solid, 177 geometry-changing
features, and the sketches on top of that (`HONEST_FEATURE_COUNT`
in the file header is `len(part.features)`, sketches included).
This is a stress and rebuild tree. The first-hour examples are
the short ones (`first_hour.kenforma` and the single-feature
blocks). This file is not one of them.

The part material is aluminum because no print polymer is defined.
Aluminum is a stand-in for that missing material. The geometry is
not a machining preset and not a print profile.

## What the chute does

A die dropped on the centre of the 82 mm bore meets four ramps.
Each ramp is a triangular wedge: an 8 mm leg set 1 mm into the
bore wall, and a 52 mm run at 47°, 45°, 50°, or 46°. The run
finishes 10 mm past the centre, so a centred 16 mm cube lies
inside every ramp. An inboard shelf on the same slope closes the open shaft. The
shelf is ±28 mm across and ends on the Ø82 chord, about 30 mm
from the axis. Any 16 mm square whose centre is at r ≤ 33 mm
meets a shelf, including a centre about 12 mm inside the wall.
Baffle 1 stops at x = +8 mm and baffle 2 at y = +9 mm. Past
those edges the landing is the high side of the next ramp and
the solids meet. With the landing held there, the top of
baffle 0 is about 212 mm.

The leg stays short and narrow. A full-height triangle on a
52 mm run is about 50 mm tall, and a wide leg fills an arrow
slit. The shelf is the piece that covers the shaft.

Consecutive footprints overlap in plan. The tightest vertical
gap from the underside of one ramp to the face of the next,
over that overlap, is 24 mm. That is the air under the ramp.
It is not a claim that a 16 mm cube clears the gap while tumbling.

Under baffle 3 the floor lip is 4 mm under the knife. From
that lip (y = 12 mm, z = 18 mm) the slope runs at about 15.8°
down to the arch sill, flush with the tray. Outward of the lip
the floor stays at 18 mm, so the wider shelf does not bury it.
A die that leaves the last ramp slides out of the arch.

## Specification

Frozen millimetre geometry, authored with the Kenforma feature
surface in `DESIGN.md` (explicit Quantities, feature tree) and
`skills/kenforma-author/SKILL.md` (`extrude`, `cut_extrude`,
`cut_revolve`, `fillet`, `chamfer`, `rename_face`):

| Piece | Rule |
| --- | --- |
| Tower | 96 mm OD, 82 mm ID, 220 mm high. Outer circle extrude, then a bore cut. Not a shell. |
| Tray | 156 × 138 × 5 mm, toward −Y. The tower sits inside the slab, 3 mm clear of the back edge. |
| Exit | Pointed opening, 38 mm wide × 43 mm high, sill flush with the tray. The cut is through. Its five walls are the sill, two jambs, and two haunches. |
| Baffles | Four wedges at 47°, 45°, 50°, 46°. Alternating walls +Y, −Y, +X, −X. 52 mm run, 8 mm leg, buried 1 mm into the bore wall. |
| Shelves | Four more wedges on the same slopes. Half-width 28 mm, ending on the Ø82 chord (~30 mm from the axis). Baffle 1 stops at x = +8 mm and baffle 2 at y = +9 mm. |
| Floor | Lip 4 mm under baffle 3's knife, then about 15.8° down to the arch sill. Level at the lip height under the rest of the shelf. |
| Masonry | Seven courses × 16 staggered joints. Each joint is its own `cut_extrude`. |
| Mortar | Six circumferential grooves, each a `cut_revolve` of a rectangular kerf. |
| Crown | Sixteen crenels on the 220 mm rim. Eight arrow slits, each with a shallow outer frame and an inner splay. The legs and the shelves stay clear of those openings. |
| Hood | A shallow pointed recess. Its long edges are parallel to the arch haunches. |
| Edges | One 1.5 mm fillet on `Tray.bottom` immediately after the slab, then the tower. One 1.0 mm chamfer on `Tower.top`, then the baffles, the shelves, the floor, six mortar grooves, and sixteen crenels. |

`cut_revolve` is stored as a hollow `revolve`. That is the kernel's
own spelling. The file calls `part.cut_revolve` once, in a loop that
builds six grooves.

Names are face aliases, not extra features:

`tray_floor`, `tower_outer`, `chute_inner`, `chute_floor`,
`exit_sill`, `exit_jamb_right`, `exit_haunch_right`,
`exit_haunch_left`, `exit_jamb_left`,
`baffle_0`, `baffle_1`, `baffle_2`, `baffle_3`,
`shelf_0`, `shelf_1`, `shelf_2`, `shelf_3`.

`baffle_0` … `baffle_3` and `shelf_0` … `shelf_3` are the ramp
faces. The exit names are the five tunnel walls. There is no
single face for the opening; the opening is the void those walls
bound. `chute_floor` is the slope, not the tray.

No STL, OBJ, 3MF, or STEP import. No patterned joint, no
zero-effect body added to inflate the count. Positions are closed
forms of the literals at the top of the file.

No build-order warnings. The baffles, the shelves, and the floor
are added after the bore on purpose, because a wedge extruded
into the solid cylinder would not change the solid, and the bore
cut would erase a wedge that came first. They meet or cross the
cylinder wall, so they are inserts, not a plug that back-fills
the bore. The fillet is applied while the tray is still only a
slab: the two bottoms share a plane, and once the tube sits
inside the slab the matcher cannot tell them apart. The tower
stays 3 mm inside that outline, clear of the 1.5 mm arc, so the
fillet does not warn. The chamfer is applied before the baffles,
shelves, floor, mortar grooves, and crenels, which is the order
the viewport can draw. The crenels cut the inlet rim, so they
reach the chamfer's seam — the same rule as a hole through a
filleted edge. `InletChamfer` sets `later_features_ok=True` so
that order stays, and the checker does not warn. Moving the
chamfer after the crenels is the order the viewport refuses.

Baffle 2 does not meet slit 2. The 110° opening is on the far
side of the bore from that ramp, the wall leg stops at y = +9 mm,
and the shelf corner stays inside r = 39.5 mm. The top ramp sits
above the slit band, so there is no bounding-box warning against
those openings.

## Inspiration

Shape only, from
[hirthwork/dice-tower.scad](https://github.com/hirthwork/dice-tower.scad)
(BSD-2-Clause). This file does not copy that model. There is no
BOSL spiral, no Minkowski rock, and no imported mesh. The
masonry, baffles, shelves, arch, and tray are Kenforma features
sized to the table above.
