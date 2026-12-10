# The ordered traversal removes leaf work too, and I said it would not

Seat 4 (GPU/rendering), 2026-09-09, after `--bvh-order near` became the
default (#445, `docs/gpu-bvh-order-card-2026-09-09.md`).

Stage 4's whole argument rests on one number: **leaf evaluation is 3–5 %
of the frame**, so an impostor tier that cheapens the leaf is bidding
for the small half (`docs/gpu-stage4-plateau-2026-09-08.md` §1). That
number was measured on the `fixed` order. #445's body and that note's
own update both said the same thing about what the flip does to it:

> ordering removes descent work, not leaf work, so the leaf's **share
> rises** — the same 3–5 % of a frame that is now a third the size is
> 9–15 % of the new one.

**The first half of that sentence is wrong.** Ordering removes leaf work
as well, and nearly half of it.

## Measured

Synthetic `bracket` grid, `--dispatch shape`, 464×300, shipping leaf
bound (`BVH_EXACT_K = 2`). **These are counts from the shader's own
counter, not milliseconds** — the same on any driver, which is why no
llvmpipe timing appears in this note at all.

| N | order | leaf evals / ray | whole frame | steps / ray |
|---|---|---|---|---|
| 100 | `fixed` | 41.3 | 5 754 996 | 27.7 |
| 100 | **`near` (ships)** | **24.1** | **3 354 007** | 27.7 |
| 1 000 | `fixed` | 73.7 | 10 262 833 | 40.2 |
| 1 000 | **`near` (ships)** | **40.8** | **5 677 379** | 40.2 |

**1.71× fewer leaf evaluations at 100 instances, 1.81× at 1 000.**

Two controls make this worth believing.

**The march is identical.** Steps per ray are 27.7 and 40.2 in *both*
orders, and so is every bucket of the histogram, and so are the hit and
miss counts (49 368 / 89 832 at 100; 85 866 / 53 334 at 1 000). The two
arms render the same image by the same march; the only thing that
differs is how much work each step does. That is exactly the property
`--bvh-order` claims and it is nice to see it fall out of an
instrument that was not built to check it.

**The `fixed` column reproduces §1 to the digit.** That note recorded
41.3 and 73.7 leaf evaluations per ray and 27.7 and 40.2 steps, on
2026-09-08, before the dispatch default flipped and before two rounds of
other work. All four numbers come back identical. The instrument is the
same instrument.

## Why

The leaf bound only evaluates a leaf exactly when the query point is
within `BVH_EXACT_K = 2` of its own box radii; farther leaves contribute
a box distance. But a leaf that is never *reached* contributes nothing at
all, and reaching the near geometry first makes the running best `d`
small in the first few levels, so the traversal's one cull
(`if (_bd > d) continue`) fires on far subtrees before their leaves are
visited.

So the ordering and the leaf bound are not independent levers acting on
different halves of the frame, which is how §1 and #445 both treated
them. **The ordering subsumes part of what the leaf bound was doing.**
That is also the honest explanation for something in the sequential
sweep I ran alongside this and am *not* publishing as a measurement: on
the ordered traversal the leaf bound's own value looks much smaller than
the 1.39× §1 recorded for it. The milliseconds behind that were taken
arm-after-arm in a container that drifts ~30 % over a session — the
exact trap §3 of the stage-4 note records paying for once — so it stays
a hypothesis here, and the counts above are what this note asserts.

## What it does to stage 4's number

At 100 instances the card measured the frame ÷2.848 (#445) and the
counter measures leaf evaluations ÷1.71. Leaf share therefore rises by
about **2.848 / 1.71 ≈ 1.67×**, not the 3× the two documents claim:

    §1, on the fixed order          5.2 % of the frame at 100 instances
    corrected, on what ships        about 8.7 %

**Stage 4's conclusion survives, and its margin is thinner than it
looks.** Sub-10 % is still the small half of the frame, and an impostor
tier that cheapens the leaf is still bidding for it. But 5.2 % was
comfortable and 8.7 % is not, and the trend runs the wrong way: whatever
comes next that shrinks the frame without shrinking leaf work will push
this up again. The number to watch is this ratio, not either figure.

## What this does not measure

**A frame-time share on the card.** The counts are exact and
driver-independent; converting one to a share needs a paired timing, and
the only honest way to get one is an interleaved A/B. `--bvh-exact-k`
is not an `--ab` knob — its arms are floats where every registered knob's
are strings — so the A/B machinery cannot run it today. Making it one is
a small change to `AB_KNOBS` and is the obvious next thing here.

**The starfighter.** All of this is the synthetic grid, chosen because
§1 used it and a re-measurement has to be comparable. The scene of record
is 13 instances of four definitions and its leaf profile is its own.
