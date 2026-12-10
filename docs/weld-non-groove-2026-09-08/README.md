# AWS A2.4's non-groove weld symbols

**Rendered 2026-09-08** on `main` at `d199864`. Every picture is the **emitted
SVG** parsed back and plotted — polylines from the file's `<polyline>`, arcs
from its `A` path commands, circles from its `<circle>` — so what is shown is
what a backend wrote, not what the geometry object holds.

Companion to `docs/weld-grooves-2026-09-08/`, which did the same for the eight
groove types.

---

## What this adds

| | before | after |
|---|---|---|
| weld types | 8 — the groove family | **13** |
| of those, non-groove | 0 | **5** — plug or slot, spot, seam, back or backing, surfacing |
| primitives the geometry object carries | polylines, arcs | **+ closed circles** |
| A2.4 types still missing | 7 | **2** — edge and stud, and deliberately: see below |

`non-groove-arrow-side.png` — the five, one per panel.
`non-groove-both-sides.png` — the four that may take `WeldSide.BOTH`, which is
where a mirror that is off by anything is obvious: a plug closes into a
rectangle spanning the line, a spot into a figure-of-eight, a back weld into a
full circle, and none of those closes if the two halves disagree.
`the-family-of-thirteen.png` — all of them together, which is the only view in
which one symbol reading wrong *beside another* shows up.

## Construction, so a future reader need not re-derive it

`size` is `WELD_SYMBOL_SIZE_MM`; `radius` is `size/2`.

| symbol | width | how |
|---|---|---|
| plug or slot | `size` | three sides of a rectangle; the fourth is the reference line |
| spot | `size` | one closed circle of radius `radius`, tangent to the line |
| seam | `size` + overhang | the spot's own circle, crossed by a band that reaches past it |
| back or backing | `size` | a half-round of radius `radius` centred **on** the line, convex away |
| surfacing | `2 × size` | two of exactly that half-round, side by side, touching at a point |

The seam shares the spot's circle and the surfacing weld shares the back weld's
arc, rather than each deriving its own — the same reason a J-groove is built
from the U-groove's centre and radius. Two symbols that are one symbol twice
cannot come out different sizes.

**Only the seam's band proportions are invented here** (`SEAM_BAND_HALF_HEIGHT`,
`SEAM_BAND_OVERHANG`). The form — a circle with a band through it, reaching past
on both sides — is the standard's; those two numbers are a layout choice and the
module says so where it makes them, as `surface_finish.py` does about its field
positions.

## Two types are missing on purpose

**Edge and stud.** For the eleven that ship, the symbol's *form* is not in
doubt and only the proportions are this module's choice. For these two the form
itself is uncertain here: the edge weld symbol is two parallel lines
perpendicular to the reference line, which is the figure this module already
draws for a square groove — how A2.4 means a reader to tell them apart is the
question — and the stud weld symbol could not be established with enough
confidence to draw. Both need somebody with the standard's text. **Drawing two
symbols that look identical and mean different things is worse than drawing
neither**, and a guessed weld symbol is read by a welder.

## One placement rule is enforced, and the rest are not

A surfacing weld is refused anywhere but the arrow side: surfacing lays a bead
onto a surface rather than joining two members, so there is no other side of it
for a symbol to describe. That is the only one. A back weld sits opposite the
groove symbol it backs — a relation between two symbols this module does not
model — and A2.4's resistance-welding placement for spot and seam, centred *on*
the line with no arrow-side or other-side significance, is a layout this
module's build-above-and-reflect machinery cannot express. Spot and seam are
drawn tangent to the line on the requested side, which is the correct placement
for **arc** spot and arc seam welds. All named in `weld.py`'s docstring so the
gaps are known ones.

## What the renders caught

Nothing in the shipped code, which is worth recording as much as a defect would
be: the five symbols came out right first time, and the mirror closed on all
four that can take `BOTH`.

Two bugs, both in the **rasterising script** rather than in the package — the
same trap the grooves README records, hit twice more:

1. **`M x y` is not `M x,y`.** The script's path regex expected a comma, so it
   silently matched nothing and the back and surfacing welds appeared as a bare
   reference line. A picture that is missing the symbol is at least obviously
   wrong; the next one was not.

2. **Every arc drawn as its complement, again.** Picking the arc's centre from
   a sign rule tied to SVG's flags, which are defined on the flipped page, drew
   the J-groove and both flares as most of a circle straddling the line — while
   the tests for exactly that property passed, because the geometry was right
   the whole time. The script now tries both candidate centres and keeps the
   one whose span agrees with the large-arc flag, which no frame can invert.
   Recorded because the grooves README warned about this in as many words and
   it still took a second pass to notice: **check the emitted SVG's own text
   before trusting a plot.**
