# Stage 4 is aimed at the wrong half of the frame

> **Settled on the card, 2026-09-09.** This note's central
> recommendation — take `--bvh-order near` first — was run on Andrew's
> RTX PRO 2000 and read **3.409× on the starfighter and 2.848× at 100
> instances**, against the 1.05× this note published and the 1.14× that
> figure corrected to. **`near` is the default as of 2026-09-09**;
> `docs/gpu-bvh-order-card-2026-09-09.md` has all four runs verbatim and
> is the number of record.
>
> Two consequences for reading the rest of this note. **Every
> millisecond in it was measured on the `fixed` order and on
> `--dispatch instance`**, neither of which ships; the ratios stand as
> ratios and the absolutes do not. And **§5's plateau has to be
> re-measured before stage 4 is designed against it**, which is what §5
> itself says would happen if the order landed first.

Seat 4 (GPU/rendering), 2026-09-08. R1 stage 4 is *the impostor tier and
the plateau*, and §5's plateau argument was weakened by #208: the design
doc now says stage 4's tier "has to avoid the per-step descent, not
merely make the leaf cheap" (`docs/phase-r1-renderer-design.md` §7,
"Why it missed"). That was reasoning from an operation count. This note
measures it. The measurement is worse for the plateau than the reasoning
was, and it turns up something better than either.

Everything with a millisecond on it is **Mesa llvmpipe under Xvfb**:
ratios, never numbers of record. The node and leaf *counts* are not
llvmpipe's at all — they come from the CPU reference and from the
shader's own counters, and they are the same on any driver.

## 1. The leaf is already free

Stage 4's tier is a cheaper representation per part, so the first
question is what the expensive representation currently costs. The
shipped traversal already substitutes a leaf's box distance for its SDF
beyond `BVH_EXACT_K = 2` box radii, and `--bvh-exact-k` moves that
threshold. Three arms, synthetic bracket grid, `--dispatch shape`,
464×300, median of five frames:

| N | K | gpu ms | leaf evals/ray | steps/ray |
|---|---|---|---|---|
| 100 | 1e9 (never substitute) | 1 037.8 | 348.1 | 27.3 |
| 100 | **2.0 (ships)** | **748.3** | **41.3** | 27.7 |
| 100 | 0.0 (never evaluate) | 749.2 | 0.0 | 25.8 |
| 1 000 | 1e9 | 6 525.1 | 1 261.0 | 39.8 |
| 1 000 | **2.0 (ships)** | **4 327.5** | **73.7** | 40.2 |
| 1 000 | 0.0 | 2 550.2 | 0.0 | 30.5 |

The first two rows of each pair take the same number of steps, so the
only difference between them is leaf work, and the leaf counter says
exactly how much of it there is. Solving for the leaf's share:

| N | leaf work at K=1e9 | **leaf work at K=2 (ships)** |
|---|---|---|
| 100 | 328 ms of 1 038 (32 %) | **39 ms of 748 — 5.2 %** |
| 1 000 | 2 334 ms of 6 525 (36 %) | **136 ms of 4 328 — 3.2 %** |

**After the bound that already ships, evaluating parts is a single-digit
percentage of the frame, and the percentage falls as instances rise.**
An impostor tier that makes the leaf cheaper is bidding for 3–5 % of the
frame at a thousand instances and less above that. It is the wrong half.

The `K = 0` row is worth reading carefully because it looks like a
counter-example and is not. It never evaluates a part at all: every
instance renders as its bounding box, which is the crudest impostor
there is. At 100 instances that buys **nothing** (749.2 against 748.3).
At 1 000 it buys 1.70×, and the leaf counter says none of that is leaf
work — steps/ray fall from 40.2 to 30.5, because a march that stops at a
box surface stops sooner. So even the maximal leaf-side impostor pays for
itself in silhouette, not in evaluation.

## 2. The cost is the descent, and it grows with N

What the frame is actually spending is visits to BVH nodes. The CPU
reference counts them exactly. The sampler marches real rays — 300 of
them, from a fitted camera, each stepping by the distance the arm under
test returns — because a uniform sample of the scene volume answers a
different question and, on the first attempt at this, answered it very
convincingly. Sphere leaves on a cube grid: a model of the synthetic
suite, not the shipped geometry.

| N | node visits/ray, shipped traversal |
|---|---|
| 100 | 676.7 |
| 1 000 | 2 465.5 |
| 10 000 | 6 054.1 |

Ninety times the instances, **8.9× the node visits.** That is not
`O(log N)`. A ray visits every node whose box is nearer than the best
distance it has found so far, and that set grows with how much geometry
is packed near the ray, not with the depth of the tree.

**This is the thing §5's plateau has to survive, and it is why the
plateau argument is in trouble.** §5 bounds the plateau by "a
sub-millisecond trace of trivial geometry plus a per-pixel impostor
evaluation". Both terms are leaf-side. Neither of them is this.

## 3. The design's own proposal, prototyped: prune the subtree

§7's revision says the tier decision has to prune whole subtrees rather
than individual instances. That is a four-line change to the emitted
traversal and it is in this PR behind `--bvh-prune-k`, off everywhere:
an internal node farther than K of its own box radii contributes its box
distance and is never descended into. The criterion is an angular one in
disguise — a box of radius `r` at distance `d` subtends about `r/d`, so
`d > r·K` is "subtends less than 1/K" — which is §3's tier rule written
in the quantity the traversal already holds at every node. The sphere
tracer's invariant survives it: a node's box distance is a lower bound
on everything beneath the node, so the march still cannot overstep.

It works, and it disappoints:

| N | shipped | `--bvh-prune-k 2` | saving |
|---|---|---|---|
| 100 | 676.7 visits/ray | 582.6 | 1.16× |
| 1 000 | 2 465.5 | 1 565.3 | 1.58× |
| 10 000 | 6 054.1 | 2 666.1 | **2.27×** |

It saves **no leaf evaluations at all** — 76.4, 124.8 and 148.3 per ray
with the prune off, and the same three numbers with it on. Everything a
subtree prune removes at these thresholds, the traversal's existing
`if (_bd > d) continue` was already going to remove. What is left is
node visits, growing with N, and 2.27× at ten thousand instances against
a scaling gap of 84× (`docs/gpu-stage2-exit-2026-09-08.md`).

*A correction, because the first attempt at this said 1.93×.* I ran the
four GPU arms in sequence — prune off, 8, 4, 2 — and got 4 283, 3 792,
3 405, 2 215 ms, a clean monotone trend. The container's speed drifts
about 30 % over a session in the same direction, and the leaf counter,
which is exact, was **identical to the digit in all four arms**. The
counter is the control and it said the shader had not changed its
behaviour. The numbers above are the CPU reference's, not that run's.

## 4. What is actually in the way: the traversal visits in the wrong order

The traversal has exactly one cull — skip a node whose box is farther
than the best distance found *so far* — and it can only fire once a good
distance exists. The emitter pushes `kids.x` then `kids.y`, an order the
builder chose and the query point has no say in. So a ray can walk a
large part of the tree before it meets any geometry, and everything it
walks first was unculled only because nothing had been found yet.

Comparing the two children's box distances and descending into the
nearer one first fixes that. It is in this PR behind `--bvh-order near`,
off by default, and on the same sampler as the table above:

| N | shipped order | `--bvh-order near` | saving |
|---|---|---|---|
| 100 | 676.7 visits/ray | 306.8 | 2.21× |
| 1 000 | 2 465.5 | 596.9 | 4.13× |
| 10 000 | 6 054.1 | 912.5 | **6.63×** |

Node visits per ray: **307, 597, 913 across two decades of instance
count.** That is the shape §5 wanted. The shipped order over the same
range is 677 → 6 054.

Adding the subtree prune on top of it moves 912.5 to 885.6 — **3 %.**
Once the ray descends toward the geometry, the far subtrees an impostor
tier would have replaced are already being culled on distance.

Measured on the real shader, arms interleaved A,B,A,B,A,B so a drifting
container cannot produce a trend, wall clock around a synchronous
`grabFramebuffer` (not the benchmark's timer query), 464×300:

*Read every row of this table as an `instance`-dispatch, llvmpipe
number, and every ratio as a lower bound. The card reads **3.409×** for
the first row and **2.848×** for a 100-instance scene; the first row's
1.05× also re-measured to 1.14× on the shipping `shape` dispatch (#368).
The one row the card contradicts outright is the pixel column — see
below.*

| scene | fixed | near | ratio | pixels differing |
|---|---|---|---|---|
| starfighter (13 instances) | 251.8 ms | 239.5 | 1.05× | **0** of 139 200 |
| synthetic 100 | 807.2 | 374.1 | 2.16× | **0** of 139 200 |
| synthetic 1 000 | 4 351.1 | 1 032.0 | 4.22× | **0** of 139 200 |
| synthetic 10 000 | 17 410.0 | 2 249.1 | **7.74×** | **0** of 139 200 |
| synthetic 1 000, **at 1854×1131** | 46 307.3 | 12 457.4 | **3.72×** | **0** of 2 096 874 |

Predicted 2.21× / 4.13× / 6.63× from node counts; measured 2.16× / 4.22×
/ 7.74× in milliseconds. Two instruments that share no code, agreeing to
within 5 % at 100 and 1 000, with llvmpipe doing rather better than the
count predicts at 10 000.

**Why this is not an LOD, stated exactly.** The same leaves are
reachable. The returned *number* is not always bit-identical, and the
reason is worth recording: the shipped leaf substitution makes the
traversal order-dependent, because a far leaf contributes a loose box
distance if it is reached and nothing at all if the running best has
already passed it. Reaching the near geometry first means more of those
are skipped, so the bound comes back **tighter** — never looser, and
never above the true distance. `tests/test_bvh.py` asserts all three:
bit-exact with the substitution off, never looser with it on, and still
a lower bound.

*"The rendered image is identical at every size above" — the sentence
that stood here — is not true and this table is where it came from.*
Every row is 464×300 or a synthetic scene; measured on the starfighter
at the resolution of record the image differs in **7 pixels of
2 096 874** on llvmpipe (#368) and in **8** on the card, both in one
cluster on one silhouette at x≈1120, y≈341, control 0 both times. 3.8e-6
of the image and float non-associativity at a geometric tie, not a
fidelity tier — but "0 pixels" is the kind of sentence that gets
checked, and at the size Andrew renders at it was wrong.

**~~It buys nothing at thirteen instances.~~ It buys the most there.**
This was the note's stated risk and the card inverted it: 3.409× on the
thirteen-instance starfighter against 2.848× at a hundred. The
reasoning behind the risk — that the saving is a function of tree size
— was sound and the arithmetic on this hardware is not the arithmetic
of a CPU rasteriser. **The 1.05× above is llvmpipe on `instance`
dispatch**; it re-measured to 1.14× on the shipping `shape` dispatch
(#368) and to 3.409× on the card. Recorded rather than deleted, because
a published risk that turned out backwards is worth more to the next
reader than a clean table.

## 5. What this says stage 4 should be

**The plateau does not come from the tier.** Both levers were measured
here. Making the leaf cheaper is bidding for 3–5 % of the frame. Making
the tier decision at a node — the design's own revised proposal — is
worth 2.27× at ten thousand instances and 3 % once the traversal is
ordered. Neither is a plateau, and 84× is the gap.

**The plateau comes from the traversal.** The one change measured here
that flattens node visits against instance count is a reordering that
costs no image at all. It is not an impostor tier and it is not
stage 4; it is a defect in the traversal that only shows up at the
instance counts stage 4 is about.

**What it would do to the gap.** Stage 2's exit was measured 84× short
at a thousand instances, and stage 3's mid tier is worth 2.64× where
every instance is in its band. A 3.72× on top of those would leave about
**8.6×**, from 84×. That is not a pass and this note is not claiming one
— the 2.64× is llvmpipe's at 928×566, and multiplying two ratios
measured on different framings is the kind of arithmetic that should be
checked before it is believed. But it is the difference between a gap
that needs a new architecture and a gap that might not.

The child order's own ratio, at least, is no longer only a small-window
number: the last row of the table above is the same scene at **1854×1131,
the resolution every other number of record uses**, and it reads 3.72×
against 4.22× at 464×300 with 0 of 2 096 874 pixels different. Fifteen
times the pixels moves the ratio by 12 %, which is what a per-ray saving
should do and is the check that it is one.

So the honest ordering is:

1. ~~**Take `--bvh-order near` first, if the card agrees.**~~ **Done,
   2026-09-09: the card agreed at 3.409× and it is the default.** It
   needs no new representation, no build step and no cache, and it is
   the only measured thing that makes per-ray cost stop growing. It also
   changes what every later number means, so measuring stage 4 before it
   would be measuring the wrong traversal — which is now the operative
   sentence in this note, because everything below it *was* measured on
   the wrong traversal. `docs/gpu-bvh-order-card-2026-09-09.md`.
2. **Then re-ask what the impostor tier is for.** With the ray no longer
   walking the tree, the residual is leaf evaluation plus the march, and
   the leaf is 3–5 %. An impostor tier inside the sphere tracer would be
   bidding for that.
3. **Which points at the far tier being a second render path, not a
   shader tier.** §3 already recommends a FlexiCubes mesh at the far tier
   and notes it is "the only option that removes the scaling problem
   rather than moving it". This is the measurement behind that sentence.
   A billboard or a mesh drawn by the rasteriser costs one primitive per
   instance **per frame**; anything inside `sdf_scene` costs work per
   step per ray, and this note is a measurement of how fast that
   multiplies. Q3's "billboard before MLP" is unaffected and still
   right — but the question underneath it is whether the billboard is
   *rasterised* or traced, and the answer here is that a traced impostor
   is bidding for the small half of the frame.

**What this does not say.** It does not say stage 4 is unnecessary: at a
million parts the leaf share and the node-visit curve both need
re-measuring, and neither was measured above 10 000 here. It does not
locate the plateau, which is stage 4's exit and needs the card. And it
does not touch §5's *other* claim — that frame time stops depending on
part count once every part is sub-pixel — which is about how many parts
are on screen, not about what one ray costs.

## 6. Open

- ~~**Does the card agree about the child order?**~~ **Answered
  2026-09-09: yes, by 3.409× and 2.848×.** The reasoning here — that a
  GPU pays differently for the two extra texel reads and the per-lane
  branch than a CPU rasteriser does — was right about the mechanism and
  right about the direction of the surprise: the card liked the trade
  *more* than llvmpipe did, not less.
- **The plateau itself, on the shipping traversal.** Every millisecond
  in this note is a `fixed`-order, `instance`-dispatch number and
  neither ships. ~~§1's "the leaf is 3–5 % of the frame" in particular:
  ordering removes descent work and not leaf work, so the leaf's
  *share* is now roughly three times what §1 measured.~~ **Measured
  2026-09-09, and that reasoning was wrong** — ordering removes leaf
  work too, **1.71× less at 100 instances and 1.81× at 1 000**, because
  a leaf that is never reached is never evaluated. The share rises by
  about 1.67×, so §1's 5.2 % at 100 instances is about **8.7 %** on what
  ships. Counts, controls and the arithmetic are in
  `docs/gpu-leaf-share-after-order-2026-09-09.md`; §1's own `fixed`
  column reproduces there to the digit. Stage 4's conclusion survives
  with a thinner margin. The **frame-time** share on the card is still
  unmeasured and needs an interleaved A/B that `--bvh-exact-k` cannot
  run today.
- **What it does under a moving camera.** Every measurement here is a
  still frame. The ordering decision is per-node per-step, so it should
  be framing-independent, but nothing above shows that.
- **Above 10 000.** The node-visit curve is measured at 100, 1 000 and
  10 000. Stage 4's exit is 100 000 and 1 000 000.
- **`sdf_instance_id` was left alone.** The ordering is emitted into
  `sdf_scene` only, so the A/B has one variable. The identity traversal
  prunes on `bd > d` and never substitutes a box distance, so the same
  reordering should help it strictly and change nothing at all about its
  answer — it is the easier case, and it runs once per shaded pixel.
