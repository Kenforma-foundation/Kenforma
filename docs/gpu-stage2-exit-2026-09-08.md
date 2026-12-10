# Stage 2's exit will not be met, and llvmpipe can say so

Seat 4 (GPU/rendering), 2026-09-08. R1 stage 2's exit is *1 000 instances
at ≥30 fps*. It has never been attemptable — the shader did not compile
— and stage 1b changed that. The fps number itself needs the card, but
the *answer* does not: a scaling law measured offscreen and the card's
own starfighter number settle it between them.

Everything here is **Mesa llvmpipe under Xvfb**. The absolute
milliseconds are a software rasteriser's and are not numbers of record;
the ratios are what carry.

## The scaling law

`--suite synthetic --dispatch shape`, 1854×1131, `--smoke`, all four runs
back to back in one quiet container — the container's own speed drifts by
about 30 % over a session, so a scaling law measured across hours would
be measuring the container:

| instances | gpu ms (median of 3) | vs 13 |
|---|---|---|
| 13 | 1 808.5 | 1.00× |
| 100 | 8 726.2 | 4.83× |
| 1 000 | **45 137.2** | **24.96×** |

| step | instances | frame | exponent |
|---|---|---|---|
| 13 → 100 | 7.7× | 4.83× | 0.77 |
| 100 → 1 000 | 10.0× | 5.17× | 0.71 |
| 13 → 1 000 | 76.9× | 24.96× | **0.74** |

**Sub-linear, and consistently so.** Seventy-seven times the instances
costs twenty-five times the frame, at the same exponent in both decades.
The BVH is doing exactly what it is for. It is not close to enough.

## What that predicts for the card

The project already owns a card measurement of the same resolution: R1
stage 1's exit, **163.642 ms** for the starfighter at 1854×1131 with the
shipped bound (#208). Measured in the same quiet window, llvmpipe renders
that scene in **2 656 ms** — so llvmpipe is **16.2×** the card there.

Apply that factor to the 1 000-instance frame:

    45 137 ms / 16.2  =  2 781 ms  =  0.36 fps

**Stage 2's exit needs 33.3 ms. This is 84× short.**

The container's drift does not rescue it. The starfighter has read
between 2 656 and 3 519 ms across this session; taking the *largest*
reading gives the most favourable factor and still leaves:

| llvmpipe starfighter | factor | card estimate | fps | short by |
|---|---|---|---|---|
| 2 656 ms | 16.2× | 2 781 ms | 0.36 | 84× |
| 3 519 ms | 21.5× | 2 099 ms | 0.48 | 63× |

## Why the extrapolation is worth trusting, and where it is weak

**The weak point is the anchor.** The factor is measured on the
starfighter — thirteen instances of four fidelity-pass parts — and
applied to a thousand brackets. Nothing guarantees the llvmpipe-to-card
ratio is scene-independent; the traversal is compute-bound on llvmpipe
and memory-bound on the card, and instance count is exactly the axis that
might move it.

**The margin is what makes it safe anyway.** For the exit to pass, the
factor would have to be wrong by 63× — llvmpipe would have to be roughly
1 000× the card on the synthetic scene rather than the 16× it is on the
starfighter. A factor-of-two or even a factor-of-ten modelling error
changes nothing about the conclusion.

So: **do not spend a laptop slot expecting a pass.** Run section 3 of the
block on #272 to get the real number, because a measured 0.4 fps is worth
having and because the estimate should be checked. But the design
question it raises can be started now rather than after.

## One thing this run is not measuring

Stage 2's mechanism is **culling and LOD**, and at this framing the cull
contributes nothing: all 1 000 instances are on screen, `0 culled`, and
their screen radii are 37–83 px — above the mid tier's 8–32 px band, so
stage 3's tier does not engage either. This is the bare traversal.

That is the right thing to measure for the exit as written — "1 000
instances at ≥30 fps" with no qualifier about where the camera is — but
it means the number is a floor for the *scene*, not a verdict on the
cull. A framing that put most instances off-screen would be faster and
would be measuring the cull rather than the scene.

## What this says about the stage

The exit as written asks the analytic tier to carry a thousand instances
at 33 ms, and the measurement says it is two orders of magnitude away.
Nothing in stage 2's own machinery closes that: culling helps only when
instances are off-screen, and LOD selection has nothing to select yet.
What *is* measured to help is stage 3's mid tier — **2.64× at ten
thousand instances** where every instance is in its band
(`docs/gpu-stage3-scale-2026-09-08.md`) — and 2.64× against 84× is not a
rescue either.

The honest reading is that **≥30 fps at a thousand instances is a target
for stages 3–5 together, not for stage 2**, and the exit criterion was
written before anything about the cost was known. That is a question for
Andrew and the lead rather than a thing to fix here, and it is the
substance of what tonight's section-3 run should be read against.

## Decided, 2026-09-09

**Andrew took the re-scope.** ≥30 fps at 1 000 instances is now the joint
target of stages 3–5; the target itself is unchanged and still on the
card. `docs/phase-r1-renderer-design.md` §7 carries it, with Q6 in the
decisions table.

Stage 2's own exit became **the ratio its cull delivers on a framing
where the cull engages** — which needed a way to turn the camera, since
`--zoom` moves along the view axis and makes what is left larger. `--pan`
was added for it, and measuring the criterion turned up the sharper half
of the story: at `--pan 1.0` all 1 000 instances are culled and the frame
still costs **758 ms**, against 11 ms for a genuine one-instance scene.
**An off-screen instance does not cost nothing** — the cull is tested at
the leaf, so its node is still descended to. §7 has the table.
