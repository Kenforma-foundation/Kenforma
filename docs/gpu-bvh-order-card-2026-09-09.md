# The traversal order, settled: 3.41× on the card, and the default is flipped

Seat 4 (GPU/rendering), 2026-09-09. Andrew ran the four queued lines on
his **RTX PRO 2000 Blackwell at 1854×1131, `timer_query`**, at 12:45Z on
`main`. `--bvh-order near` — built 2026-09-08, unmeasured on hardware for
two rounds, and named by both handoff notes as *the one thing waiting on
the card* — is **3.409× faster on the starfighter**.

The default moved to `near` in this PR. The starfighter goes from
**140.6 ms / 7.0 fps to 41.2 ms / 24 fps**.

## The four runs, verbatim

**1. `--ab bvh-order`, starfighter (13 instances)**

```
fixed   median 140.6 ms   [143.4, 140.5, 140.6]
near    median  41.2 ms   [ 40.8,  41.2,  41.3]
ratio 3.409x — near is faster than fixed

image: control fixed vs fixed        0 differing
       measured fixed vs near        8 differing, largest channel delta 67
       3.82e-06 of the image, x 1119-1144, y 340-360
pre-flight per frame: fixed ~147 ms, near ~45 ms
```

**2. `--ab bvh-order`, synthetic `starfighter_engine --instances 100`**

```
fixed   median 587.1 ms   [595.6, 587.1, 586.1]
near    median 206.2 ms   [206.0, 206.3, 206.2]
ratio 2.848x

image: 0 differing, control and measured both
```

**3. `starfighter --frames 5 --warmup 2`** (single arm, `fixed`, the
number of record this replaces)

```
pre-flight 147.0 / 147.5 / 146.5 / 146.9 ms
gpu ms median 143.610, p95 144.350, min 142.374, 7.0 fps
dispatch shape, bvh table texture, 12,909 chars GLSL, 62 polygon-edge calls
cpu submit median 0.826 ms; gpu wait 144.384 ms (101%)
```

**4. synthetic `starfighter_engine --instances 10000 --frames 2
--warmup 1`**

```
[GL] SDF: 154 lines
first paint after 0.154 s; 1 warm-up frame(s) then 2 timed.
Segmentation fault (core dumped)
```

**No pre-flight line was printed for run 4**, unlike runs 1–3. That is a
separate defect — the guard did not engage on this path — and it is
`docs/gpu-10k-segfault-2026-09-09.md`'s guard failing to fire rather
than the crash being new. It is being fixed on its own branch.

## What the numbers say

**llvmpipe was right in sign and low by three.** It measured 1.14× on
the starfighter (#368, on the shipping `shape` dispatch) and 1.976× at
100 instances. The card reads 3.409× and 2.848×. This is the **first
time this seat's software rasteriser has understated a change rather
than inverting it** — the node table, the dispatch and the mid tier were
all wrong in *sign*. The rule the notes carry stands and is now better
calibrated: a ratio between two shaders on one rasteriser predicts the
direction, not the size.

**The gain grows as the scene shrinks, which is the right shape.** 3.41×
at thirteen instances against 2.85× at a hundred looks backwards until
you read what the arms are doing: at thirteen instances the fixed order
walks nearly the whole tree on every ray, and the tree is small enough
that `near` finds its bound in two or three levels. The stage-4 note's
own node-visit table predicted the *direction* of the effect across
instance count and got the magnitudes wrong in both directions on this
hardware; the honest reading is that the count model is a good
qualitative guide and not a quantitative one.

**The 8 pixels are the 7 pixels.** The card differs from the fixed order
in 8 of 2 096 874 pixels, one cluster, **x 1119–1144, y 340–360**.
llvmpipe found 7, in one 6×8 cluster at **(1120, 341)** (#368). Two
rasterisers, independent implementations, the same cluster on the same
silhouette. That is float non-associativity at a geometric tie — the
shipped leaf substitution makes the returned *number* order-dependent,
tighter and never looser, all pinned by `tests/test_bvh.py` — and not a
fidelity tier. Control 0 both times.

## What the next per-ray cost item is

With the traversal ordered, run 3's own instrumentation says where the
frame now goes, and two things follow.

**The frame is entirely GPU-bound and always was**: `cpu submit median
0.826 ms` against `gpu wait 144.384 ms`, 101 %. Nothing on the CPU side
is worth touching.

**Leaf evaluation is not the next item either.** After the shipped box
bound it was 5.2 % of the frame at 100 instances and 3.2 % at 1 000
(`docs/gpu-stage4-plateau-2026-09-08.md` §1), measured on the *fixed*
order.

> *Corrected the same day, and the correction is worth reading.* The
> paragraph here said **"ordering the traversal removes descent work,
> not leaf work, so the leaf's share rises"** and put it at 9–15 %.
> Measured rather than reasoned
> (`docs/gpu-leaf-share-after-order-2026-09-09.md`), ordering removes
> leaf work as well — **1.71× fewer leaf evaluations per ray at 100
> instances, 1.81× at 1 000** — because a leaf the cull reaches before
> the ray does is never evaluated at all. The two levers are not
> independent; the ordering subsumes part of what the leaf bound was
> doing. So the share rises by about **1.67×**, to roughly **8.7 %** at
> 100 instances, not the 9–15 % claimed above. The control is that
> steps per ray are identical in both orders — 27.7 and 40.2, every
> histogram bucket — so the march is the same march.

Still not where the frame is, then, but with a thinner margin than §1's
5.2 % suggests, and the trend runs the wrong way: anything that shrinks
the frame without shrinking leaf work pushes it up again.

**What is left is the march itself.** Run 3 reports **62 polygon-edge
calls** in a 12 909-character scene shader, and every one of them is
`_sdPolygonEdge` arithmetic paid per step per ray. Two branches of that
are already built and waiting on the same card, both off by default and
both measured only on llvmpipe:

- **#441, `--ab rect-path`** — six extrude profiles that are axis-aligned
  rectangles drawn as polygon walks. Small: one profile on the
  starfighter.
- **#444, `--ab revolve-rect`** — fourteen revolve profiles likewise,
  **three of them on three of the starfighter's four part definitions**.
  Not image-neutral (876 pixels), so it needs an eye as well as a ratio.

Between them they are the only measured, built candidates that reduce
per-step arithmetic on the scene of record. **The line to run next is
`--ab revolve-rect` on the starfighter**, because it touches three parts
of four and because its 876-pixel image change needs Andrew's judgement
rather than a threshold.

And the plateau itself: every stage-4 number in
`docs/gpu-stage4-plateau-2026-09-08.md` was measured on the fixed order,
so **the plateau has to be re-measured before stage 4 is designed
against it** — which is exactly what that note said would happen if the
order landed first.
