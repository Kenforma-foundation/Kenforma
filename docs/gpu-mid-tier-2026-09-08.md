# The mid tier, measured — and the thin-parts rule tests the wrong box

Seat 4 (GPU/rendering), 2026-09-08. Three things settled on llvmpipe
before Andrew's one evening at the card, so none of them spends a slot.

**Everything numbered here is Mesa llvmpipe under Xvfb, a software
rasteriser.** Its frame times are two to three orders of magnitude off
the RTX PRO 2000's and its cost model is a CPU's. Ratios between two
shaders on the same rasteriser are worth something; the millisecond
figures are not numbers of record. The recipe is in
`docs/gpu-1000-instance-compile-2026-09-08.md`.

## 1. The mid tier engages on a real assembly, and costs 6 %

First time it has drawn anything outside a synthetic scene. Starfighter,
`--zoom 8`, 1854×1131 = 2 096 874 px, `--frames 3`:

| run | instances | gpu ms (median) |
|---|---|---|
| `--zoom 8` | 13 traced | **691.9** |
| `--zoom 8 --bricks` | 11 traced, **2 bricked** | **728.0 / 733.6** |

Two of thirteen instances entered the band and the frame got **~6 %
slower**. Two readings, and only the card can separate them:

* llvmpipe's `texture3D` with trilinear filtering is software, where the
  RTX has a texture unit for exactly this. If that is the whole story
  the sign flips on the laptop.
* Or the tier's shape is wrong at this ratio: two cached instances out of
  thirteen cannot save much, and the branch in `_bvh_leaf` is paid by
  every leaf evaluation of every instance.

**This is stage 3 missing its premise on the only machine that has run
it.** It is not yet a miss of record — that needs the card — but it is
the first number the tier has produced on a shipped assembly and it does
not point the right way.

## 2. `--zoom 8` is the ceiling, not a choice among many

The starfighter fits at 2.077 m and the shader's `MAX_DIST` is 20 m, so
`--zoom 8` puts the camera at 16.6 m and `--zoom 24` at 49.8 m — beyond
the march entirely. At 24 and 60 every instance is culled and the frame
is background; the report says `13 culled`, which is correct and not a
cull defect. The band is reachable on this assembly only between roughly
`--zoom 6` and `--zoom 9`.

## 3. The thin-parts rule cannot fire on the part that motivated it

#214 refuses to cache a part whose thinnest extent is under-resolved.
It measures the thinnest extent **of the bounding box**. The starfighter
wing is an aerofoil inside a box that is not thin, so at an 8 px switch
radius (resolution 28):

| part | bbox cells — what #214 tests | interior cells — what pops |
|---|---|---|
| fuselage | 9.77 | 1.99 |
| **wing** | **10.02** | **0.71** |
| engine | 13.40 | 3.51 |
| cannon | 8.13 | 1.44 |

The floor is 3.46 cells. On the bounding box **all four pass**. On the
geometry — twice the largest interior clearance, i.e. how many cells fit
across the solid where it is thickest — three of four are under the floor
and the wing is at **0.71**: the solid is thinner than one voxel.

So the wing, whose 2 px silhouette becoming 22 px is the measurement the
rule was written from, passes the check written to catch it. Nothing is
refused on any shipped assembly, and `--bricks --zoom 8` therefore
**does not exercise the refusal** — it measures the tier's cost, which
is item 1 above.

That is a defect in my own merged work, not a gap in the plan. The fix is
to measure the field rather than the box: the largest interior clearance
is one evaluation of the field the cache already holds, and it is the
quantity the pop is a function of. It is a change to `brick_cache`'s
refusal and belongs in its own PR rather than widening this one.

Until then, `min_cells_across_thinnest` is a floor no shipped part has
ever been under, and the tier's answer to a thin part is still the one
that produced the 22 px silhouette.
