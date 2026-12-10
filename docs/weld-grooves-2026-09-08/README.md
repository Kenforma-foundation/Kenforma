# The rest of the AWS A2.4 groove family

**Rendered 2026-09-08** on `main` at `2ebbf76`. Both pictures are the **emitted
SVG** parsed back and plotted — polylines from the file's `<polyline>`, arcs
from the file's own `A` path command — so what is shown is what a backend
wrote, not what the geometry object holds.

---

## Before and after

D5.9 shipped four weld types and said the rest were "the same machinery with
different line segments". That was true of none of them.

| | before | after |
|---|---|---|
| weld types | 4 | **8** — A2.4's eight groove preparations less the scarf, which is a brazing symbol, plus the fillet |
| of those, curved | 0 | **4** — U, J, flare-V, flare-bevel |
| backends with an arc primitive | 1 (DXF) | **4** |
| arc implementations in the package | 1 helper + 4 inline in `angular.py` | 4 helpers + the same 4 inline in `angular.py` |
| arc sites the eight weld symbols add | — | **0** — they call the helpers |

`angular.py`'s four are pre-existing and are **not** migrated by this change: its
arc is given as two endpoints and a rendered sweep direction rather than as a
centre and two angles, so moving it is a rewrite of the geometry object, and it
would need before/after bytes from a sheet carrying an angular dimension — of
which none ships. Named in each new helper's docstring so the copies are known
ones.

## What the pictures show

`grooves-arrow-side.png` — the eight, one per panel, each on the arrow side.
`grooves-both-sides.png` — the same with `WeldSide.BOTH`, which is where a
mirror that is off by anything is obvious: a U becomes a stadium, a J becomes a
D, a flare-V becomes a four-pointed star, and none of those closes if the two
halves disagree.

## Three things the renders caught that no assertion did

Each is now pinned by a test named after the property it broke.

1. **A flare-bevel with a flat at its root.** A round member touches a flat one
   at a *point*; a flat drawn there is a root face the joint does not have.
   → `test_a_flare_bevel_has_no_root_face`.

2. **The flares at half everything else's depth.** Holding the *width* equal to
   the other six is the tangent construction that fits, and it draws both flares
   at depth `size/2`. Beside a V-groove on the same sheet they read as faint
   marks rather than as symbols. Holding the **depth** equal instead is what
   ships: the flares are the only two members of the family that are not `size`
   wide, and that is the trade, made with both versions rendered side by side.
   → `test_a_flare_bevel_is_half_a_flare_v`.

3. **The length–pitch text placed from a constant.** `symbol_x +
   WELD_SYMBOL_SIZE_MM` was the symbol's right edge for as long as every symbol
   was one width. A flare-V is twice that, so `50-100` would have been drawn
   through the middle of one. The text now measures from the symbol's own
   extent. **Nothing that shipped moves** — the pitch text sits at 15.90 mm for
   all four D5.9 types and for U, J and flare-bevel, and only flare-V's differs,
   at 19.40 mm. → `test_the_pitch_clears_a_symbol_wider_than_the_others`.

## And one the render did *not* catch, because it was in the eye

The first rasterisation of the SVG drew every arc as its **complement** — the
same circle, the other three quarters of it — which made a U-groove look like an
hourglass. That was this script's bug, not the backend's: SVG's sweep flag is
measured on the flipped page, so flag 0 is counter-clockwise in the raw sheet
numbers being plotted. Recorded because the wrong picture was momentarily
convincing, and because it is the same inversion the four backends now share one
convention to avoid.

## Construction, so a future reader need not re-derive it

| symbol | width | depth | how |
|---|---|---|---|
| U-groove | `size` | `size` | two legs, half-round root of radius `size/2` |
| J-groove | `size` | `size` | the U with its left half squared off — same centre, same radius |
| flare-V | `2 × size` | `size` | two members of radius `size`, tangent at the root, crowns on the joint face |
| flare-bevel | `size` | `size` | half of that: one such member against a flat one |

Every one of them opens at the reference line and narrows away from it, which is
the rule the V and the bevel got backwards in D5.9's first render and the reason
`TestTheGrooveSymbolsOpenAtTheLine` exists.
