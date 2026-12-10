# Phase R1 — the composite renderer

Seat 4 (GPU/rendering), 2026-09-07. Design only; nothing here is
implemented.

Written from the April deck's "Massive Assemblies" plan,
`docs/archive/DESIGN-2026-04.md` §8 and §11.3, and today's measurement.
Andrew's requirement is **1,000,000 parts** — ten times the deck's top row.

Everything marked **measured** was run on Andrew's laptop (RTX PRO 2000
Blackwell) or computed from the tree. Everything marked *reasoned* is a
model, and the model is shown so it can be argued with.

---

## 1. What shipped, versus what §8 specified

They are different renderers, and the difference is the whole problem.

| | DESIGN §8 (April) | Shipped (`ui/gl/`) |
|---|---|---|
| representation | SDF **sampled on a GPU voxel grid** | SDF **compiled to GLSL source**, evaluated analytically |
| when evaluated | once per feature-tree change | **every step, every ray, every frame** |
| render path | CUDA→OpenGL interop, zero copy | fragment shader sphere-traces it |
| cost driver | voxel count (fixed per edit) | features × steps × pixels |
| exactness | limited by voxel resolution | exact |
| scaling limit | GPU memory for the grid | **shader source length** |

`DESIGN.md` §7 already records that the CUDA kernel and the interop were
never built, and that sphere tracing shipped "through `ui/gl/`, not
through `gpu/raymarcher.py`". `gpu/raymarcher.py` and
`gpu/sdf.py::KernelEvaluator` are still placeholders that render a
checkerboard and answer "empty space" respectively.

**The deck's "shader overflow" at 10,000 parts is this, precisely.** The
analytic path puts the model in the shader's *source text*. Measured on
`starfighter.kenforma`: 13 instances, **4 distinct parts**, and
`compile_assembly` emits a full copy of a part's GLSL per instance —
17 150 characters of part code where the distinct parts are 6 380, a
**2.69× duplication**, in a 25 403-character shader. At 10,000 instances
that is tens of megabytes of GLSL handed to a driver.

### Which to build on

**Both, for different parts of the scene — and that is the recommendation,
not a compromise.**

The analytic tracer is not a wrong turn to undo. It is *better than §8*
for the thing being edited: exact, no resolution limit, and no rebuild
cost when a dimension changes, which is the whole point of a parametric
CAD tool. §8's voxel grid is better for everything that is *not* being
edited: its cost is paid once and its frame cost is a texture fetch.

So R1 is a composite: **the analytic GLSL trace for the part under the
cursor, a cached representation for everything else.** §8's voxel grid
returns as one candidate for that cache (§3), not as a replacement for
the tracer.

---

## 2. Where the time actually goes

**Measured.** Andrew's laptop, 1854×1131 (the window manager's size, not
the 1920×1200 requested) = **2.10 Mpx**, 120 frames, `GL_TIME_ELAPSED`
timer query:

| part | features | ops/step | **gpu median** | fps |
|---|---|---|---|---|
| bracket | 5 | 9 | **0.830 ms** | **1204** |
| volute_casing | 12 | ~160 | **60.454 ms** | **16.5** |

(An earlier glFinish run read 14.30 and 79.40 ms. Superseded — glFinish
waits for the pipeline to idle, which includes presentation, so the
bracket's "69.9 fps" was the display's refresh rate. See
`docs/gpu-frame-time-2026-09-07.md`.)

Ops/step counted from the compiled GLSL. The casing's 160 is **146
`_sdPolygonEdge` calls** plus 14 primitives/booleans: cost tracks
**profile complexity**, not feature count. (This retires `calls/step` in
the compile suite, which counts `sdf_*(` only and reported 14.)

**Retraction.** A previous draft of this document fitted a line to the
glFinish numbers and reported `t ≈ 10.4 ms + 0.431 ms × ops`, concluding
that ~10.4 ms was fixed march-and-shade overhead. **That was wrong.** The
10.4 ms was the presentation wait, and refitting the same line to the
true GPU times gives an intercept of **−2.72 ms** — a negative fixed
cost, which is impossible. The relationship is not linear, and the "fixed
overhead dominates simple parts" conclusion drawn from it is withdrawn.

*Reasoned*, from the two measured points:

```
t  ∝  ops^1.49            72.8× the time for 17.8× the operations
```

Two points determine a power law exactly, so the exponent is an estimate
from a very small sample. Its *sign* is robust and it is what matters:
**doubling a part's operation count more than doubles its frame time.**

The mechanism is that complexity raises two factors at once. Each polygon
edge costs work per step, and a field built from many `min()` of edge
distances is a *loose* lower bound near concave regions, so the tracer
takes smaller steps and more of them. Ops-per-step and steps-per-ray both
grow and the frame pays their product.

Two anchors follow, and the stages below are ordered by them:

- **A simple part is free.** 0.830 ms at 2.10 Mpx is 1204 fps — roughly
  12 ms of headroom inside a 72 Hz frame. There is nothing to optimise
  for parts like the bracket, and **the fixed cost of a full-screen trace
  is well under a millisecond**, not the 10 ms I previously claimed.
- **Everything expensive is profile complexity**, and attacking it pays
  more than linearly.

The largest gap in this page *was* **steps per ray is bounded, not
measured**. Stage 0 measured it, on the assembly.

### Stage 0 result — the starfighter, measured

**Measured.** Andrew's laptop, same surface (1854×1131 = 2.10 Mpx), 121
frames, `GL_TIME_ELAPSED`. This is the first assembly frame ever measured
with the camera actually fitted — `load_assembly` called
`self._part_world_bbox`, which is the compiler's method, so every
assembly ever loaded threw, logged, and kept the default framing. Fixed
in the same PR.

| | starfighter |
|---|---|
| instances / distinct parts | 13 / 4 |
| compiled scene | 25 403 chars, 510 lines |
| `_sdPolygonEdge` calls | **122** |
| cpu submit (median) | 0.263 ms |
| **gpu (median)** | **140.039 ms** — min 121.577, p95 142.341 |
| **fps @ median** | **7.1** |
| primary rays | 2 096 874 (= one per pixel, full coverage) |
| hits / misses | 272 787 (13.0%) / **1 824 087 (87.0%)** |
| **steps per ray** | **mean 19.7, median 17, p95 36, max 256** |
| at the 256-step cap | **63 rays — 0.003%** |

Histogram: 1–32: 1 944 912 · 33–64: 143 426 · 65–96: 6 449 · 97–128:
1 267 · 129–160: 413 · 161–192: 208 · 193–224: 88 · 225–256: 111.

**Four readings, in order of how well the data supports them.**

**1. The step cap is not the constraint. Solid.** 0.003% of rays reach
256, and p95 is 36. An adaptive cap, a distance-proportional epsilon, or
any other work aimed at *step count* on this scene recovers a rounding
error. That option is closed.

**2. A polygon-heavy scene still converges in ~20 steps. Solid.** This is
the reading that needed checking, because a low step count on a *simple*
scene would say nothing. The starfighter compiles to 122
`_sdPolygonEdge` calls against the volute casing's 146 — the same order —
and still converges. §2's proposed mechanism, that a field built from
many `min()` of edge distances is a loose bound and so inflates step
count, **does not appear at 122 edges**. Half of the superlinearity's
proposed explanation is therefore unsupported, and per-step work is the
surviving half.

**3. The attribution is not yet closed. Say so.** `ops^1.49` was fitted
between `bracket` and `volute_casing`, and *neither has a step count*.
The starfighter shows that one 465-op scene converges in ~20 steps; it
does not show that the casing's steps-per-ray equals the bracket's. Stage
0's exit asks for three histograms and has one.

**A prediction the missing measurement will test.** The starfighter and
the casing have near-identical per-step op counts — 122 edges + 343
arithmetic against 146 + 303 — and the starfighter takes **2.32×** the
time. If per-step cost is the same for both, the difference is all step
count, and the casing should come back at **≈ 8–9 mean steps per ray**.
If it comes back near 20 instead, per-step cost is *not* proportional to
op count between those two points, and something structural — occupancy,
branch divergence, register pressure — is doing the work. That changes
what a 2-D distance texture is worth, so it is worth knowing before
building one.

**4. The dominant term is misses, and the BVH prunes them weakly.
Solid, and this is the lever.** 87.0% of rays hit nothing and each still
marches ~20 steps through the scene. The emitted `sdf_scene` prunes a
BVH node like this:

```glsl
if (length(_q) > d + 1e-4) continue;   // _q = distance from p to node bbox
```

`d` is the best distance found *so far*, and the stack is unordered.
That prune is real, but it is weak for a **sparse** part: a thin wing
inside a large box has an SDF far larger than the distance to that box,
so `d` stays large and few siblings clear the bar.

**Measured**, on the starfighter's own instance bounds: a 160×98 grid
marched with the same step rule, each part stood in for by a sphere at
30% of its box radius — sparse enough to give a **79.9% miss fraction**
against the real 87.0%. Leaf SDF evaluations per step:

| | old rule | with the box-distance bound | |
|---|---|---|---|
| miss rays (79.9%) | **6.85** of 13 | **2.43** | 2.82× |
| hit rays | 4.00 | 3.66 | 1.09× |
| **all steps** | **6.27** | **2.68** | **2.34×** |

So roughly half the scene is evaluated per step on the rays that set the
frame time, and the hit rays — where exactness must be kept — barely
move. *(An earlier draft of this section said "nothing prunes" for a far
point. That was wrong, and this measurement is what corrected it: the
first leaf evaluated does set a usable `d`, and siblings behind it are
pruned. The defect is the weakness of the bound, not its absence.)*

The fix does not need a new representation. `length(_q)` is already a
valid *lower bound* on the distance to anything inside that node, so a
far node can contribute its **box distance instead of its part SDF**. A
sphere trace only requires a lower bound, so this cannot overstep; at
range the box distance is close to the true distance, so it costs
almost no extra steps. That is stage 1's real content, and it is worth
more on this scene than the instance-id fix beside it.

**Framing, checked rather than assumed.** The 87% is not a zoomed-out
camera. Span 1.038 m × margin 2.0 puts the camera 2.076 m away; at
`uFov` 45° the visible half-angle is `atan(0.5·tan(22.5°))` = 11.70°, so
the visible height there is 0.86 m against a 1.04 m bounding box. The
assembly fills the frame. The 87% is the starfighter's sparse
silhouette — a slender fuselage and thin wings inside a cubic box.

**Cost per step, for comparing future runs.** 140.039 ms ÷ (2 096 874 ×
19.7) = **3.39 ns per ray-step**. The mean is the right denominator here,
not the median: total work is rays × *mean* steps. At roughly 3 600
scalar operations per `sdf_scene` evaluation (122 edges at ~27 ops each,
plus 343), that is ~1.1 × 10¹² operation-evaluations per second.

### Two defects found while measuring, both current

1. **`sdf_instance_id` is O(N) and defeats the BVH.** `compile_assembly`
   builds a BVH for `sdf_scene` (O(log N) per step, `kenforma/bvh.py`,
   above `BVH_THRESHOLD = 4`) — and then emits an instance-id function
   that evaluates **every part's full SDF linearly**, `sdf_part_0` …
   `sdf_part_12`, and calls it **per shaded pixel**. The acceleration is
   real for distance and absent for identity.
2. **A silent ceiling of 8 instances.** The material arrays are
   `uniform vec3 uAlbedoArr[8]` and the viewport uploads
   `uNumInstances = min(n, 8)`, while the shader clamps
   `clamp(sdf_instance_id(p), 0, uNumInstances-1)`. On the starfighter's
   13 instances, **ids 8–12 all report as 7** — wrong material, and wrong
   identity for picking, including the face picking just merged. Nothing
   warns. This is a bug to fix regardless of R1's fate; it is stage 1's
   first casualty.

---

## 3. Per-part representation: what each part is, at what screen size

The scene is not one renderer. Each instance picks a representation from
its projected screen area, recomputed per frame:

| tier | screen area | representation | why |
|---|---|---|---|
| **edit** | any, and it is the part under edit | analytic GLSL trace | exact, no rebuild on a dimension change |
| **near** | > ~64² px | analytic trace, or brick-grid SDF | still needs silhouette fidelity |
| **mid** | ~16²–64² px | **brick-grid SDF** (sparse voxels, only near the surface) | one texture fetch replaces N ops; §8's grid, made sparse |
| **far** | ~4²–16² px | **mesh** (FlexiCubes, extracted once per rebuild) | rasterising 200 triangles beats tracing anything |
| **impostor** | < ~4² px | **neural impostor**, or a billboard | at 1M parts this is nearly everything (§5) |

**Recommendation on the three candidates for the cache:**

- **Brick-grid SDF** — sparse voxels allocated only in bricks the surface
  crosses. Keeps the SDF semantics (so booleans, picking and the existing
  shader all still work), bounded memory, and it is §8's plan minus the
  dense-grid memory cost. **Best mid-tier.**
- **FlexiCubes mesh** — decouples frame cost from SDF complexity
  entirely; a rasteriser does not care how the shape was defined. Needs a
  second render path and re-solves picking. **Best far-tier**, and the
  only option that removes the scaling problem rather than moving it.
- **Neural impostor** (the deck's 6→64→64→7 MLP, claimed 6× saving,
  "novel") — a per-part trained network is a build-time cost per part and
  a training pipeline to own. At <4² px the honest competitors are a
  billboard or a single splat, which cost approximately nothing and need
  no training. **Recommend deferring it and measuring the billboard
  first**; if a billboard hits the frame budget the MLP is unnecessary
  complexity, and if it does not, the MLP has a measured bar to beat.
  This is question Q3.

---

## 4. Instancing — the largest single win, and unbuilt

**Measured:** the starfighter is 13 instances of **4 distinct parts**;
`compile_assembly` calls `self.compile(inst.part)` per instance and
renames helpers to avoid collisions. Duplication **2.69×** today, and it
rises with repetition: a vehicle of 1M parts is overwhelmingly repeats —
fasteners, brackets, rivets — so the distinct-part count may be in the
hundreds while instances are in the millions.

The fix is the standard one and the codebase is already half-way:

- **One SDF function per distinct part**, not per instance. `compile()`
  is already per-part and already emits a self-contained function; the
  per-instance renaming exists only because it is called N times.
- **Per-instance transform from a buffer**, not baked into GLSL. Today
  `Ri`/`ti` are emitted as literals per instance. A texture or SSBO of
  transforms, indexed by instance id, removes instance count from the
  shader source entirely.
- **BVH over instance bounds** — already built (`kenforma/bvh.py`,
  `BVHBuilder` over world-space AABBs, `BVHGlslEmitter`). It needs to
  return an instance id cheaply, which is exactly what §2's defect 1
  prevents.

With those three, shader source becomes O(distinct parts) and per-frame
cost O(visible instances × their screen area). **That is the change that
makes the rest of the table possible**, which is why it is stage 1.

---

## 5. Projected scaling to 1,000,000 parts

The deck's table, with mine beside it. **Every assembly row above 13
parts is still reasoned, not measured** — that has not changed, and it is
what the rest of this section is about.

*Corrected 2026-09-08.* This paragraph used to say the starfighter's
frame time was "not yet measured at all — the most useful next number",
and the table's 13-part row said "not measured". Stage 0 measured it:
**140.039 ms, 7.1 fps** (§2). The claim outlived the measurement it was
waiting for, in the section of this document most likely to be quoted at
someone.

Stage 1's A/B has since re-measured the starfighter on today's geometry
and today's shipped path: **163.642 ms, 6.1 fps** (§7). That is the row's
number. 140.039 ms is retired — it described both older geometry *and* an
older traversal, and §7 explains why comparing the two directly credits
stage 1 with the fidelity pass's cost.

| parts | deck: today | deck: with pipeline | **mine, with R1** | governing cost |
|---|---|---|---|---|
| 6 | 60 fps | 60 fps | **>200 fps** if simple, **~16 fps** if one is a volute casing — *measured* | *which parts*, not how many |
| 13 (starfighter) | — | — | **6.1 fps** — *measured 2026-09-08*, today's geometry and shipped path | polygon-edge count |
| 1,000 | ~8 fps | 45–60 fps | **45–60 fps** — reasoned | visible-instance count |
| 10,000 | shader overflow | 25–45 fps | **30–60 fps** — reasoned; stage 3's exit | culling + LOD tier mix |
| 100,000 | impossible | 10–25 fps | **30–60 fps** — reasoned | impostor tier |
| **1,000,000** | — | — | **30–60 fps** — reasoned | **pixels, not parts** |

Three of those four reasoned rows have never had a number put against
them and the fourth is what stage 3 exits on. Nothing in this table
should reach a customer before stage 4, per Q5.

**The assumption the last three rows rest on**, and the reason I am more
optimistic than the deck at the top end:

> The screen has 2.10 Mpx. At 1,000,000 parts, if every part were visible
> and equal, each covers **2.1 pixels**. At 100,000 parts, 21 pixels. At
> 10,000, 210.

Past ~100,000 parts, essentially every part is at or below the impostor
threshold, so frame time stops being a function of part count and becomes
a function of *resolution* — bounded by the sub-millisecond cost of a
full-screen trace of trivial geometry (measured: 0.830 ms) plus a
per-pixel impostor evaluation. **A million parts and ten million parts
should cost nearly the same.** What grows instead is the BVH traversal
(O(log N): 20 levels at 1M against 10 at 1,000) and the CPU-side culling
and transform upload, which is why §6 is about data movement.

This inverts the deck's shape: it shows frame rate degrading with part
count; I expect a **cliff** where the last non-impostor part crosses the
threshold, and a plateau after it. If the plateau is above 30 fps, 1M is
reachable; if the plateau is 15 fps, no amount of culling saves it,
because it is pixel-bound. **Stage 4 measures the plateau**; stage 0
measured only the near end of it, and one point does not locate a cliff.
*(This sentence said "stage 0 and stage 4" until 2026-09-08. Stage 0
measured a 13-part assembly, which is nowhere near the threshold where
the last non-impostor part crosses over — it constrains the left edge of
the curve and says nothing about where it flattens.)*

### The part under edit sets the floor, and LOD cannot lift it

The sharpest consequence of the timer-query numbers, and it applies at
*every* part count including six:

> The part being edited is always traced analytically at full complexity,
> because that is what makes it exact and rebuild-free (§1, §3). The
> volute casing costs **60.454 ms** on its own. A million impostors around
> it change nothing: the frame cannot beat **16.5 fps** while that part is
> the one under the cursor.

So the pipeline's stages 1–4 govern *how many* parts the viewport can
hold, and they do not govern *whether editing a complex part is
interactive*. That is a separate lever, and only two things move it:
fewer operations per step (option 3, the polygon distance texture) or
fewer steps per ray (option 2). Both act on the `ops^1.49` term.

**This puts option 2 or 3 on the critical path for interactivity even at
small assemblies**, which the earlier draft did not say because the
retracted model attributed most of a frame to fixed overhead. If Andrew's
question is "is the viewport pleasant to edit in", the answer today is
"only for simple parts", and it is independent of the 1M question.
Stage 0 measures which of the two levers is the larger.

*Confidence: the 1,000 row is a modest extrapolation. The 1M row rests on
the plateau argument, which is sound in principle and unmeasured in
practice. It should not be quoted to a customer until stage 4.*

---

## 6. What needs CUDA interop, and what does not

DESIGN §11.3 makes CUDA→OpenGL interop central: the field renders "directly
from CUDA memory to the OpenGL framebuffer … Zero CPU copy."

**Most of R1 does not need it.**

| needs interop | why |
|---|---|
| brick-grid SDF built by a CUDA kernel and sampled by the shader | otherwise the bricks round-trip through the CPU on every rebuild |
| FlexiCubes extraction on the GPU | same: vertices would come back to the CPU only to go out again |
| **does not need interop** | |
| per-instance transforms, BVH nodes, LOD assignments | kilobytes to megabytes per frame; a plain buffer upload is not the bottleneck |
| the analytic tracer | it has no data — the model is the shader |
| culling and tier selection | CPU-side, or a compute shader, either is fine |

So interop is a **stage-3+ concern**, needed when a *large* GPU-resident
representation is produced by CUDA and consumed by GL. Stages 0–2 are
pure OpenGL. That matters because interop constrains deployment: §11.3
notes it requires a native GL context, which the owner-provisioned cloud
path (Docker, H.265 streaming, WebGPU client) does not have. **A WebGPU
client cannot use the interop path at all**, so anything that depends on
it is desktop-only — which is question Q4.

---

## 7. Build order — each a PR, each with an exit criterion

Every criterion is a number on Andrew's laptop, because that is the only
machine that renders.

**Stage 0 — instrument.** Debug shader mode writing steps-per-ray instead
of shading; read back and histogram. Measure the starfighter assembly.
*Exit: a steps-per-ray histogram for bracket, volute_casing and
starfighter, and the starfighter's frame time.* Nothing below can be
sized without it. **Small.**
**Shipped (PR #145) and measured for the starfighter — see §2. The two
single-part histograms are outstanding**, and they are what closes the
attribution; one command, on the laptop:

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
    --suite gl --steps --width 1920 --height 1200 --frames 120
```

**Stage 1 — real instancing, and the 8-instance ceiling.** One SDF
function per distinct part; per-instance transforms in a buffer;
instance id from the BVH rather than the linear scan; material arrays
sized to the scene. *Exit: starfighter shader source drops from 25 403
chars to under 10 000 (measured 2.69× duplication removed); all 13
instances report their own id; a 100-instance synthetic assembly compiles
and renders.* **Medium.**

**The character threshold above was mis-derived and is replaced.** 25 403
÷ 2.69 = 9 443 assumed the whole shader was duplicated part bodies. It
is not: about 8 200 chars are BVH arrays, per-instance wrappers and the
dispatch chain, and removing duplication does not touch them. With every
distinct part emitted once the starfighter compiles to **14 697 chars**,
and no amount of sharing gets that under 10 000.

The property the threshold was standing in for is better stated
directly, and it is met: **the per-instance source cost no longer depends
on what the instance is of.** It was the part's whole body — 13 065 chars
for the volute casing against 657 for the bracket — and it is now ~484
bytes for either, being a wrapper, two BVH nodes and a dispatch line.
**Re-measured 2026-09-08** on `main` at f074f6f, adding one instance to a
100-instance synthetic scene: **484 chars** for the bracket and **483**
for the volute casing, a 27× complexity ratio collapsed to 1.002×; over
1 → 1 000 instances the mean is 485.8 for both. The ~474 above was taken
before stage 2 added the tier lookup, and 486 307 chars at 1 000
instances (§7 stage 2) is the same constant seen from the other end.
That is still *linear* in instance count, so it is a constant and not a
fix: at 1M parts the instance data has to leave the shader source
altogether, which is what the deferred half of this stage — transforms
and BVH bounds in a buffer — is for. They have to move together: bounds
that go stale against transforms make the prune wrong, and a wrong prune
deletes geometry rather than slowing it down.

*Revised exit: one definition per distinct part with per-instance cost
independent of part complexity; all 13 instances report their own id; a
100-instance synthetic assembly compiles; and the starfighter's frame
time improved by **at least 1.4×** with the box-distance bound on versus
off, ~1.8× predicted.*

**Why not "under 95 ms, from 140.039" as first written.** Between that
measurement and the merge, the kernel seat's fidelity pass gave the
starfighter an ogive, a canopy, a bell nozzle and a kinked wing
(`docs/starfighter-2026-09-07/`). The compiled scene went from 44 polygon
edges to **62**, and from 14 697 chars to 16 457. *(Both char figures are
of their moment. Re-measured on `main` at f074f6f the starfighter compiles
to **16 813 chars**, still 62 edges: stage 2's culling and the material
texture landed after 16 457 was taken. A run's own printed scene size is
the number to compare against, not this one.)* 140.039 ms describes a
model that no longer exists, so comparing a new run against it would
credit this change with whatever the fidelity pass cost, or blame it for
the same — and the sign of that error is not even knowable in advance.

The comparison that survives is the same binary against the same
geometry, with the substitution on and off. `--bvh-exact-k` does that,
and the benchmark now prints the scene's size and polygon-edge count on
every row so two runs can be told apart at a glance. The absolute frame
time on the new model is worth recording as the new baseline, but it is
not what stage 1 is judged by.

Two runs, both on the laptop:

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
    --suite assembly --steps --width 1920 --height 1200 --frames 120
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
    --suite assembly --width 1920 --height 1200 --frames 120 --bvh-exact-k 1e9
```

The second is the A/B baseline — the traversal as it was before stage 1,
on today's model. The first is the shipped path.

The prediction comes from a measurement made on the starfighter's own
instance bounds, marching a grid with each part stood in for by a sphere
at 30% of its box radius — sparse, like a thin wing inside its bounding
box, which is the case the old prune handles worst. Leaf SDF evaluations
per step fall from 6.27 to 2.68 overall (**2.34×**), and from 6.85 to
2.43 on the miss rays that are 87% of the frame, while hit rays — where
exactness is kept — barely move, 4.00 to 3.66.
`tests/test_bvh.py::TestTheMeasuredReduction` re-derives it.

### Stage 1 result — measured, and it missed

**Andrew's laptop, 2026-09-08**, RTX PRO 2000, timer query, 1854×1131,
the same binary and the same geometry either side. 13 instances traced, 0
culled; 16 813 chars, 62 polygon-edge calls; 281 862 hits / 1 815 012
misses of 2 096 874 rays.

| | gpu median | mean | p95 | min | fps |
|---|---|---|---|---|---|
| box distance **on** (K = 2) | **163.642 ms** | 163.581 | 167.304 | 136.924 | **6.1** |
| box distance **off** (K = 1e9) | **217.843 ms** | 217.992 | 220.646 | 214.684 | 4.6 |

**Ratio 1.33×. The exit asked for ≥1.4× and this document predicted
~1.8×, so stage 1 misses its criterion.** Steps per ray on the shipped
path: mean 20.3, median 18, p95 36, 64 rays at the 256 cap — unchanged in
character from stage 0, so the cap remains closed as an option.

**What 140.039 ms is not.** It is tempting to read 140.0 → 163.6 as the
fidelity pass costing 17%. It is not that comparison. Stage 0's 140.039
ms was measured at `dc8a2bb`, where `_BVH_K` did not exist — the
box-distance substitution is stage 1's, added at `0511725`. So 140.039 is
*old geometry on the unsubstituted traversal*, and 163.642 is *new
geometry on the substituted one*: two changes of opposite sign, and their
net understates both. The like-for-like pair is 140.039 → 217.843,
**1.56×**, which bounds the fidelity pass's cost (it also crosses stage
1's instancing changes) against +41% polygon edges. The clean number for
stage 1 alone is the 1.33× above, which is exactly why the A/B knob
exists.

### Stage 1 confirmed on the card, 2026-09-09

The leaf counter's own prediction was that the box-distance bound removes
about half the leaf evaluations, and #242 put the ratio at 2.06× from the
shader's counter alone. Andrew ran the pair at 1854×1131, n=120:

| | leaf evaluations | gpu ms |
|---|---|---|
| bound **on** | **127 659 912** | **156.8** |
| bound **off** | 263 478 213 | 210.8 |
| | **2.06×** | **1.34×** |

**Both halves land where they were predicted.** The 2.06× is exactly the
counter's figure — it is pure shader arithmetic and therefore driver-
independent, so agreement was required rather than encouraging — and the
1.34× reproduces the 1.33× above on a different day and a different
frame count. Per ray with the bound on: mean 60.9, median 42, p95 165,
max 2 249; hits 119.4, misses 51.8.

So **stage 1 misses its ≥1.4× exit by a confirmed margin, not a noisy
one**, and the reason is the one §7's "Why it missed" section already
gives: traversal is about half the per-step cost, so halving leaf work
cannot buy 1.8×.

### Two defaults, decided by the card, 2026-09-09

Both switches were emitted so the choice would be measured rather than
argued. Both times the card contradicted the software rasteriser **in
sign**, which is the case they were built for. Starfighter at 1854×1131,
timer_query, n=120:

| switch | A | B | card | llvmpipe |
|---|---|---|---|---|
| node table | array 240.1 ms | **texture 158.8 ms** | texture **1.51× faster** | array 1.16× faster |
| dispatch | instance 159.1 ms | **shape 143.8 ms** | shape **1.11× faster** | shape 1.15× *slower* |

`shape` is now the default and `instance` stays behind `set_dispatch`
for the A/B. **`--bvh-table auto` is removed rather than redefined**: it
chose the array below about ninety instances, and the starfighter's
thirteen is exactly there, so it could only ever have selected the
slower path.

*The 1280×800 pair that read as a 2.5× texture regression cannot be
reconciled with this one.* #208's own resolution result — 1.94× the time
for 2.05× the pixels — says cost is close to linear in pixels at this
scene, so resolution alone cannot turn a 2.5× deficit into a 1.51× lead.
Something else differed between those runs and it is not recorded. The
n=120 pair at the resolution of record is the one to believe.

### Why it missed — settled, 2026-09-08

The counter this section asked for exists (`--leaves`,
`kenforma/gpu/leaf_histogram.py`). It answers the question and it
corrects two things written here.

Take the per-step cost as *A* (traversal, dispatch, march bookkeeping —
untouched by K) plus *B* (leaf SDF evaluation, which K substitutes away).
Turning the bound on takes *A + B* to *A + B/R*, so with
*f = B/(A+B)*:

```
speedup = 1 / ((1 − f) + f/R)      →      f = (1 − 1/speedup) / (1 − 1/R)
```

**The formula previously here — `speedup = 1 + f·(R − 1)` — is wrong.**
It agrees with the correct one only at *f* = 1. At *f* = 0.5 and *R* = 2
the true speedup is 1.33 and it says 1.5.

**And the proxy's 2.34× was 13 % optimistic.** Counted in the shader on
the real geometry, at 1854×1131 on the starfighter:

| | leaf evaluations | per ray, hits | per ray, misses |
|---|---|---|---|
| K = 1e9 (bound off) | 263 477 176 | 128.3 | 125.2 |
| shipped K | **127 659 524** | 119.4 | **51.8** |
| ratio | **2.06×** | 1.07× | **2.42×** |

Deterministic — byte-identical across runs — and pure shader arithmetic,
so the ratio is the same on any driver. Only the share of frame *time*
needs the card.

The bound does almost all its work on rays that hit nothing (2.42×
against 1.07× on hits), which is exactly what it was designed for: 74 %
of all leaf evaluations in the shipped frame are on missing rays.

With the correct formula and the measured ratio:

```
laptop,   speedup 1.33   →   f ≈ 0.48
llvmpipe, speedup 1.15   →   f ≈ 0.25
```

So **about half the shipped frame on the RTX is leaf SDF evaluation**,
not a quarter. Counting operations gave *f* near 0.7. The "factor of
three" disagreement recorded here was mostly the wrong formula and an
optimistic proxy; what remains is 0.48 against 0.7, a factor of 1.5,
which is within what an operation count of this kind can be trusted to.

The warp-divergence hypothesis is therefore **not needed to explain the
gap** and is no longer supported by one. It may still be real — nothing
here measures divergence — but it is now an ordinary suspicion rather
than the leading explanation, and #224 supplies a separate and much
harder-edged reason to remove the unrolled chain: at 1 000 instances it
is 6 112 lines of GLSL that no driver tested has compiled at all.

**What follows for the plan.** Stage 1's deferred half — transforms and
BVH bounds in a buffer, removing the per-instance dispatch chain — was
"still linear, so it is a constant and not a fix". It is worth doing,
but for the compile wall rather than for a missing three quarters: the
missing share is about half, not three quarters, and making leaves
cheaper is now roughly as valuable as making traversal cheaper. **§5's plateau argument still weakens, though less than
this section first said**: it bounds per-pixel cost by the
sub-millisecond trace of trivial geometry (0.830 ms), a scene with no
BVH at all. Traversal is about half the per-step cost rather than three
quarters, so the floor is higher than 0.830 ms and grows with depth
(O(log N): 20 levels at 1M against 10 at 1 000). Stage 4's impostor tier therefore has to
avoid the per-step descent, not merely make the leaf cheap: a tier
decision that prunes whole subtrees, not individual instances.

**Stage 2 — frustum culling and a screen-area LOD selector.** CPU-side
per instance, uploaded as a tier index. No new representations yet —
tiers select between "trace" and "skip". *Exit: on a 1,000-instance
synthetic assembly, turning the camera until a third of the instances
leave the frustum makes the frame at least 2× faster, with the culled
count and the frame time reported together — `--pan`.* **Medium.**

> **Re-scoped 2026-09-09, by Andrew.** This exit read *"a 1,000-instance
> synthetic assembly at ≥30 fps with off-screen instances costing
> nothing, demonstrated by turning the camera"*. The 30 fps half has
> moved to stages 3–5 jointly; see **the 1,000-instance target** below.
> The other half changed too, and the reason is measured rather than
> editorial: **an off-screen instance does not cost nothing.**
>
> The cull is tested at the *leaf* — `matSkipped(_pi)` sits inside the
> BVH's leaf branch — so a culled instance is not traced but its node is
> still descended to. Measured offscreen, 1 000 instances of `bracket`,
> `--dispatch shape`, 464×300, llvmpipe (ratios only):
>
> | framing | culled | gpu ms | vs nothing culled |
> |---|---|---|---|
> | fitted | 0 | 4 248.6 | 1.00× |
> | `--pan 0.35` | 91 | 2 717.8 | 1.56× |
> | `--pan 0.5` | **331** | **1 897.0** | **2.24×** |
> | `--pan 1.0` | 1 000 | 758.1 | 5.60× |
> | *a genuine 1-instance scene* | 0 | **11.1** | — |
>
> A scene whose every instance is off-screen still costs **758 ms — 68×
> what one instance costs, and 18 % of the frame it would have taken
> fully on screen.** That is the traversal, and it is the same finding
> `docs/gpu-stage4-plateau-2026-09-08.md` reaches from the other side.
> So the exit now asks for the ratio the cull actually delivers, on a
> framing where it engages, rather than for a nothing it cannot deliver.
>
> `--zoom` cannot be used for this: it moves the camera along the view
> axis, so what is left gets *larger*. At `--zoom 0.15` the scene culls
> 82 instances and gets **slower** (4 642 ms), which is magnification
> and not culling. `--pan` slides the rig sideways with the view
> direction unchanged, and was added for this exit — there had been no
> way to turn the camera, so the criterion as written had never been
> runnable.

**The 1,000-instance target — moved to stages 3–5, 2026-09-09.**
*≥30 fps at 1,000 instances* was stage 2's, and is now the joint target
of stages 3, 4 and 5. **Decided by Andrew** on the reasoning in
`docs/gpu-stage2-exit-2026-09-08.md`, which is summarised here because a
criterion should carry its own justification:

- Stage 1b made the scene compile for the first time, so the exit became
  attemptable and was attempted. Measured offscreen, the frame scales
  **sub-linearly and consistently** — 77× the instances for 25× the
  frame, exponent 0.74 in both decades — and lands **84× short** of
  33.3 ms after the llvmpipe-to-card factor. The most favourable reading
  of the container's own drift still leaves 63×.
- **Nothing in stage 2's own machinery closes that.** Culling helps when
  instances are off screen, and the exit as written puts all thousand on
  screen; LOD selection has nothing to select between until stage 3
  ships a second representation.
- What is measured to help is stage 3's mid tier — **2.64×** where every
  instance is in its band — and, since then, an exact traversal
  reordering worth **3.72×** at this exact scene and resolution. 84×
  needs several of those, which is what "stages 3–5 together" means.

The exit criterion was written before anything about the cost was known.
Nothing about the target has moved: **1,000 instances at ≥30 fps is still
required**, and it is still on the card. What has changed is which stage
is asked to deliver it alone.

**Two instance ceilings stood between stage 2 and its exit criterion.
Both are gone; this records what they were, because each was invisible
until something needed the number past it.**

*The pick id.* It travelled in the pick pixel's red byte with 255
reserved for the miss sentinel, so 745 of 1 000 instances would have
folded onto index 254 — wrong material, wrong identity, no warning. It
is 16 bits now, red the low byte and alpha the high, alpha having been
written as 1.0 and read by nothing. Depth keeps green and blue, so face
picking is untouched, and the old miss sentinel already decodes to the
new reserved 65 535. The usable range is 0..65 534, and instance 255
stops colliding with the sentinel — a collision one byte could not
avoid.

*The material arrays.* `vec3 uAlbedoArr[N]` plus three `float` arrays
cost about `4N` fragment uniform vectors on a driver that gives each
array element its own vector, and GL 3.3 guarantees only 1 024. 255
instances is ~1 020 — at the floor, and known to work only because it
was what shipped. This one was not an encoding but a budget, so it could
not be raised by changing a constant:

| | cost | ceiling |
|---|---|---|
| **Pack** the four arrays into two `vec4`s per instance | small, local to the shader and the upload | ~2 000 vectors at 1 000 instances — still above the guaranteed 1 024, so it works on a desktop card and is not safe in general |
| **Move** per-instance data into a texture | larger: a new lookup in the shader and an upload path | none worth counting |

**Decided: the texture**, one `RGBA32F` row per instance indexed by the
16-bit id. Stage 2's own **tier index is per-instance data of exactly
the same kind**, and so is everything stages 3–5 will attach to an
instance; packing solves 1 000 and has to be undone at 10 000. The
uniform arrays and `MAX_MATERIAL_INSTANCES` are gone with it, and
`uNumInstances` is the true count, so the clamp that remains is a bounds
guard rather than a fold.

**Nothing in front of stage 2 now.** `MAX_PICKABLE_INSTANCES` — 65 534 —
is the only instance ceiling left in the renderer, and no stage of R1
approaches it.

### Stage 2 exit — the 1 000-instance shader did not compile

**Andrew's laptop, 2026-09-08.** `--suite synthetic --instances 1000`
produced no frame: NVIDIA rejected the shader with **`error C1068: too
much data in type constructor`** on nine consecutive lines.

The emitter wrote the BVH node table as ten GLSL array constructors, and
a BVH over 1 000 instances has 1 999 nodes, so the largest was **21 292
characters on one line**. Reproduced offscreen exactly.

**It is not an arity mistake, which is what the message first suggests.**
Every array declared N and carried exactly N elements — a check on arity
*passes on the failing shader*, so building that test would have produced
a green suite and an unchanged bug. The limit is on how much data a
driver accepts in one constructor; GLSL 3.30 specifies none, so there is
no threshold to design against and nothing to make smaller.

Nothing caught it because the table is 2N−1 nodes: the starfighter emits
25 elements, a hundred instances emit 199, and everything anyone had run
worked. **The failure mode of an unspecified limit is that it is fine
until it is not, at a size nobody chose.**

*The fix is the one §7 stage 1 already named.* "At 1M parts the instance
data has to leave the shader source altogether." The node table is now an
`RGBA32F` texture, three texels per node, read by `_bvhMin` / `_bvhMax` /
`_bvhKids` — `kenforma/gpu/bvh_texture.py`. Emitted at every size rather
than above a threshold: a path that switches at some node count is
exercised only in the scenes nobody runs, which is how a 1 999-element
array reached a driver in the first place.

| | before | after |
|---|---|---|
| longest emitted line, 1 000 instances | 21 292 chars | **214** |
| scene source, 1 000 instances | 486 453 chars | **312 657** (−36%) |
| array constructors, any size | 10 | **0** |

The ceiling this introduces is stated rather than discovered: at
`NODES_PER_ROW = 256` inside GL 3.3's *guaranteed* 1024 texture edge,
**262 144 nodes — about 131 000 instances**, refused with the count and
the limit rather than as a driver message. That is above stage 3 and 4's
needs and below the million-part target, and it is a number in a
docstring instead of a surprise on one card.

**One risk, and it wanted the A/B rather than an argument.** A texel
fetch per node visit replaces an array index, and stage 1's own result
says traversal may be most of the frame — so this could have cost time as
well as compile. **It does not: the card puts the texture path 1.51×
faster** (158.8 ms against the array's 240.1, n=120), and the array mode
is now kept only so that pair stays re-runnable. See "Two defaults,
decided by the card" above.

### Stage 2's exit, attempted on the card, 2026-09-09

1 000 brackets on the shape path at 1854×1131: **2 084.7 ms, 0.48 fps**
(n=30; smoke 2 090.7 ms), 0 culled, 0 bricked, screen radii 37–83 px.

`docs/gpu-stage2-exit-2026-09-08.md` predicted 2 781 ms and 0.36 fps
from llvmpipe plus a scene-independence assumption it flagged as its
weak point. The card came in **1.33× better than the estimate and two
orders of magnitude short of the exit**, which is the reading that
mattered: the estimate was close enough to have been worth trusting, and
the conclusion it supported does not move. ≥30 fps at 1 000 instances is
now the joint target of stages 3–5 (Q6).

**Stage 3 — the mid/far cache.** Brick-grid SDF, or FlexiCubes mesh,
chosen by stage 0's data and Q1. *Exit: 10,000 instances at ≥30 fps, and
a part switching tiers with no visible pop at the threshold.* **Large.**

**Stage 3 splits into three, because only the first two can be checked
without the laptop.**

*3a — the representation* (`kenforma/gpu/brick_grid.py`, shipped). A
sparse brick grid over a part's local field, taking the field as a
callable so it knows nothing about GL. Bricks of 8 cells store 9³ corner
samples, overlapping by one plane, so trilinear interpolation inside a
brick never reaches into a neighbour — the seam that produces a grid of
cracks at exactly the brick spacing cannot occur. Only bricks the surface
band reaches are stored; an empty brick keeps one float, its centre
sample, and answers `f(centre) − |p − centre|`.

The reconstruction is a **conservative lower bound everywhere, by
construction**. Trilinear interpolation is a convex combination of the
corner values, so for a 1-Lipschitz field it overstates by at most the
cell's half diagonal, `(√3/2)·h`; subtracting that makes it safe, and
bounds the total error by `√3·h`. A sphere trace needs exactly this and
nothing more: overstate once and a ray steps through a wall.

The cost of the safety shift is that a cached part renders **inflated by
at most `(√3/2)·h`**, never eroded. That one-sided error is what turns
"no visible pop" from an opinion into arithmetic: the projection cancels,
so the resolution needed to keep the inflation under half a pixel is
`√3 · r_px / budget` cells across the part, whatever the camera.

| switch radius | cells | stored / total bricks | MB per **distinct part** |
|---|---|---|---|
| 8 px (band bottom) | 28 | 60 / 64 | 0.18 |
| 16 px | 56 | 244 / 343 | 0.71 |
| 32 px (band top) | 111 | 874 / 2 744 | **2.57** |

Measured on a sphere; `--suite brick` prints it, no GPU. Resolution is
linear in the switch radius and storage is its square, so **the band's
upper edge is the whole cost**, and lowering the near/mid boundary is the
cheapest lever this tier has. A thin plate comes back 100% occupied — its
bounding box is already thin, so sparsity buys nothing and only shapes
with volume to leave out benefit.

Storage is per distinct part, so 10 000 instances of four parts pay four
grids. **Instance count is not this tier's limit; distinct-part count
is** — hundreds of distinct parts all at the band's top would cost
gigabytes, which is the constraint to carry into stage 4.

*3b — the field source* (`kenforma/gpu/glsl_eval.py`, shipped). 3a takes
a callable, and the only evaluator of a feature tree today is the GLSL
one (`gpu/sdf.py::KernelEvaluator` still answers "empty space"). The grid
must be built from the *same* definition the tracer uses or the tiers
disagree and the pop returns, so this is not a second implementation of
the geometry: it interprets `GlslSdfCompiler`'s own output — 23 statement
shapes across every part in `examples/` — and raises on anything else.

Two measurements came out of it. All 25 loadable example parts are
**1-Lipschitz**, which is the assumption every bound in 3a rests on and
had until then been checked only against analytic stand-ins. And the
build cost is dominated by polygon profiles, by an order of magnitude:

| part | polygon edges | samples/s | a 111³ grid |
|---|---|---|---|
| bracket | 0 | 1.42 M | 1.0 s |
| starfighter_wing | 22 | 1.23 M | 1.1 s |
| volute_casing | 146 | 0.13 M | **11 s** |

Eleven seconds is tolerable per *rebuild* and not tolerable per *edit*.
That is the first concrete reason stage 5's interop might be **needed**
rather than merely available: building the grid on the GPU, from the same
`sdf_partdef_k` the tracer already runs, avoids the CPU evaluation
entirely. It does not change stage 3's exit, and it should be revisited
when stage 3c has a frame time.

*3c — the GL half.* Splitting again, for the same reason: the packing can
be checked here and the draw cannot.

**3c-1 (shipped)** — `kenforma/gpu/brick_texture.py`, a scene's grids as
the three textures a shader reads. A `R32F` 3-D sample atlas; a single
`RG32F` 3-D index texture carrying each brick's atlas slot *and* its
centre bound, one texture rather than two **because they must agree** —
the same argument the doc already makes for transforms and BVH bounds
having to move together; and an `RGBA32F` parameter texture, three texels
per distinct part. All `texelFetch` on `GL_TEXTURE_3D`, core in GL 3.3,
so no extension and no compute shader.

Two results worth recording. First, the guarantee survives the format:
textures are float32 and a grid's origin is float64, so packing displaces
the query point by a few nanometres, and a 1-Lipschitz field then reads
that much high — enough to turn "never oversteps" into "almost never".
The packer subtracts a bound on that error, derived from the stored
values rather than chosen, so the packed reconstruction is a lower bound
in the same strict sense. It is ~0.1 nm against a grid error in
millimetres.

Second, **the atlas puts a number on the distinct-part ceiling.** GL 3.3
guarantees `GL_MAX_3D_TEXTURE_SIZE` of only 256, and the atlas is sized
to that rather than to what a desktop card happens to allow. At B = 8 a
slot is 9 voxels, so 256 gives 28 slots per axis — 21 952 slots, 67 MB —
and at 3a's measured 874 stored bricks per part at the band's top, that
is about **25 distinct parts** at full resolution. The same limit 3a's
memory table implies, from the other direction. A scene that does not fit
is refused with the overflow reported, never truncated: a truncated atlas
renders parts as empty space, which reads as a modelling bug and sends
someone to the wrong file.

**3c-2 (shipped)** — `kenforma/gpu/brick_shader.py`, the `brickFetch`
GLSL as a transcription of `brick_texture.sample_packed`, with the
constants generated from the Python so they cannot drift.

**And it is checked, not merely asserted.** Stage 3b's evaluator now
reads texture fetches, branches, ternaries and helper functions, so the
emitted GLSL is *executed on the CPU against the very arrays the GPU
would be handed* and compared element for element against the Python it
was transcribed from — agreement to 1e-12 on a sphere, a box, a hollow
shell and the bracket, inside stored bricks, inside empty ones, and
outside the grid's box. That matters beyond this stage: the normal state
of `ui/gl/` is that a shader change is unprovable until Andrew runs it,
and this is the first shader in the project whose *correctness* is
settled in the cloud tier. What the laptop still answers is whether it
compiles and how fast it runs.

One deliberate choice is recorded in a test rather than only in a
comment. `brickFetch` **branches** on whether a brick holds samples.
Written branchlessly with `mix` it would have needed no new machinery in
the evaluator at all — and it would cost the shader eight texture fetches
per step in empty space, where 87% of primary rays spend their time
(stage 0). Distorting the renderer to suit its test harness is the wrong
way round, so the harness grew instead.

**3c-3 (shipped)** — the cache, the wiring and the upload.
`kenforma/gpu/brick_cache.py` decides which parts have a grid; the
material texture gains a fourth texel carrying each instance's grid row;
`bvh.py`'s leaves go through one `_bvh_leaf` used by *both* traversals;
and the viewport uploads three textures and binds three samplers.

**The constraint that shaped it.** 3b measured the build at 1.0 s for the
bracket and 11 s for the volute casing, against a 33 ms frame. A grid can
therefore never be built inside a frame, and the tier selection must be
*unable* to ask for one — which is why `assign_mid_tier` takes a
`has_grid` argument rather than working it out, and why this is a cache
rather than a function. The per-frame path is two dict lookups.

**Every failure resolves to the analytic trace.** Nothing cached, an
atlas overflow, a field that will not evaluate: each leaves every
instance's grid row negative and `_bvh_leaf` falling through to
`_bvh_dispatch`. The renderer without a cache is the renderer this
project already shipped, so the worst outcome of the whole tier failing
is the frame time it had before stage 3. The tier is also **off by
default** — building costs seconds per part and nothing has yet measured
what it saves, so `--bricks` opts in and the viewport does not.

**One measured correction, and it is the stage's own headline claim.**
Grids are shared by compiled *text*, not by `Part` identity, because that
is what `compile_assembly` shares a GLSL definition by. Keyed on identity
the first `--bricks` run on the starfighter built **13 grids for 4
shapes** — "instance count is not this tier's limit, distinct-part count
is" quietly failing in the one place it is cashed out. Keyed on text it
builds **4 grids for 13 instances, 0.2 MB, in 0.1 s**, which is the
number the tier was designed around, now demonstrated on a real assembly
rather than argued for.

**3c-4 (shipped, except the run itself)** — what a laptop run has to
report, and half the exit criterion measured without one.

*The second half of the criterion is now a number.*
`kenforma/gpu/pop_metric.py` rasterises a part's silhouette from the
exact field and from the shader's own `brickFetch`, at the radius where
the switch happens, and measures how far the edge moved. A pop is a
change in the silhouette, so it can be counted; "no visible pop" as
written was an opinion held by whoever was watching the screen, which
cannot be reported, regressed against, or failed.

**On compact shapes the criterion is met**: a sphere, a hollow shell, a
plate face-on and the bracket all come back with the silhouette **grown
by at most about one pixel and never eroded**, at both ends of the mid
band. One-sidedness was §7's claim by construction and is now observed.

**On a thin part seen edge-on it is missed by a factor of twenty**, and
that is the more useful result. The starfighter's wing covers *two*
pixels from +Z at an 8-pixel switch radius — its bounding sphere is large
and its silhouette is a line — and the cached version covers twenty-two.

| part | switch | exact silhouette | displacement |
|---|---|---|---|
| bracket, face-on | 32 px | 995 px | 1.41 px |
| starfighter_wing | 32 px | 109 px | 1.00 px |
| starfighter_wing, edge-on | 8 px | **2 px** | **10.00 px** |

The mechanism is not a defect in the grid. The inflation is `(√3/2)·h`
and `h` is sized by the part's **largest** extent, so a 150 mm wing 6 mm
thick inflates by an amount negligible against its span and large against
its thickness; edge-on, the thickness is the whole silhouette. Sizing `h`
by the smallest extent would fix it and costs ~15 000× the memory at a
25:1 aspect ratio.

**So it is a limit of the mid tier rather than a bug in it**, and the
right response is a tier decision, not a finer grid.

**Decided by Andrew, 2026-09-08: thin parts stay on the exact tracer.**
Implemented in `kenforma/gpu/brick_cache.py`, and refused at *build* time
rather than at promotion time so the memory is not spent either — a grid
nothing may use is megabytes of atlas for nothing.

The threshold is derived, not chosen. The inflation is `(√3/2)·h` on each
side, so a slab of thickness `T` grows by `√3·h` against its own width,
and with `cells = T/h` that is `√3/cells`. Bounding it by an edge-on
growth budget of a quarter gives **cells ≥ √3/(2·0.25) = 3.46**.

The reason to trust it is the derivation — bounding the edge-on growth —
rather than a fit to two points. **The two points originally quoted here
were not the wing's.** "1.12 cells at 8 px and 4.44 at 32 px" is
`0.006 / (0.150 / resolution)` exactly: the 150 mm × 6 mm plate the
tests use as a stand-in, not `starfighter_wing`, whose box is
0.52 × 0.25 × 0.19 m.

Measured on the wing's own field (2026-09-08), the same quantity is
**0.49** cells at 8 px and **2.41** at 32 px. The floor does not sit
between them — the wing is under it at both ends of the band, and is
refused across the whole band rather than only at the bottom of it.

That agrees with the row above better than the old reading did: the
wing's displacement at a 32 px switch is **1.00 px** against a
`POP_BUDGET_PX` of **0.5**. It was over budget there and was being
cached anyway.

The first implementation could not have refused it in any case: it
measured the thinnest extent of the *bounding box*, which for an
aerofoil inside a box that is not thin scores 39.71 cells at 32 px and
passes. Nothing was ever refused on any shipped assembly until the
measure moved onto the field. A refusal is reported separately from a
failure, because nothing went wrong — the part traces exactly, which is
the better answer rather than a degraded one.

The metric can fail, which is what makes the passing rows mean anything:
a grid at resolution 6 scores 10 px, and the score tracks the grid's own
stated inflation across resolutions to within a pixel, so `(√3/2)·h`
*predicts* what a rasteriser sees rather than merely bounding it. What it
does not measure is shading — normals from the cached field differ
slightly, and only the laptop can say whether that reads.

*What a run reports.* `--suite assembly --bricks` prints the grids built,
the atlas size, and how many instances share how many grids; every gl row
now prints a **tier histogram** — traced, bricked, culled — read from the
viewport after the cache has had its say rather than recomputed from the
cull. A frame time cannot say why it was what it was: 10 000 instances at
30 fps means one thing if 9 000 were cached and quite another if the cull
threw 9 000 away and the mid tier never engaged, and those are
indistinguishable from the number alone. That is how a stage exits on a
measurement that was really testing something else.

*The first `--bricks` run, and what it settled.* Andrew, 1280×800,
starfighter: **4 grids built in 0.6 s (3 reused), 2.4 MB, 13 instances
sharing 4 grids** — the distinct-part economy, confirmed on the laptop.
Then **0 bricked**, and a report that said "nothing was cached — pass
--bricks" to someone who had passed `--bricks`.

The tier did not fail. A fitted camera on 13 instances puts every one of
them between **156 and 570 px of screen radius** at that size — five
times above the mid band's 32 px top edge, and 234 px at the median
against a band that ends at 32. **No framing of a 13-part assembly can
reach the band while the assembly is still the subject**; you would have
to pull back ~7×, at which point the whole ship is 78 px. The band is for
parts that are small *because the assembly is large*, so the mid tier
cannot be demonstrated on the starfighter at all — only on a scene with
far more instances, which is what the synthetic run is for.

Two fixes followed. The report now says which of the three things
happened — no cache, a cache with every instance outside the band (with
the numbers), or instances inside the band that were not tiered, *which
is a bug and is named as one* — and every gl row prints the screen-radius
distribution, because "0 bricked" has two unrelated causes that a tier
histogram alone cannot tell apart. `--zoom` pulls the camera back so a
real assembly can be pushed into the band deliberately, and says in the
output that the framing is no longer the fitted one.

*A third resolution point, for free.* 1280×800 at 37.601 ms against
1854×1131 at 163.642 ms: 1.94× the time for 2.05× the pixels, close
enough to linear that per-step cost dominates and per-frame overhead is
small — consistent with the stage 1 result above and with §2's cost
model.

*The sign at 2-of-13, answered by the card, 2026-09-09.* llvmpipe put the
mid tier **6 % slower** at `--zoom 8` — 2 of 13 instances bricked, the
tier's worst case, where it pays a texture fetch on two and eleven still
march. The card:

| | gpu ms | fps |
|---|---|---|
| analytic | 16.7 | 60.0 |
| `--bricks` | **11.8** | **84.8** |

**1.41× faster**, on the framing that was supposed to be the tier's
worst. llvmpipe's 6 % was its own `texture3D` cost — software where the
RTX has a unit — exactly as suspected when that number was published;
so the direction of that bias is now measured rather than argued. Three
grids built in 3.2 s (two reused), atlas (81, 81, 72) at 1.9 MB, and the
wing refused at 2.41 cells exactly as #236 intended.

*Outstanding, and it needs the laptop.* The first half of the exit —
**10 000 instances at ≥30 fps** — which **crashed the driver** on
2026-09-09 and is now guarded by a pre-flight
(`docs/gpu-10k-segfault-2026-09-09.md`); and confirmation that the
shaded result looks right where the silhouette says it should.

**Stage 4 — the impostor tier and the plateau.** Billboard first, MLP
only if the billboard misses. *Exit: 100,000 and 1,000,000 instances
measured; the plateau located and published.* **Large.**

**Stage 5 — CUDA interop**, only if stage 3 chose a CUDA-built
representation. *Exit: no CPU round-trip on rebuild, measured.* **Medium.**

Half-resolution-while-interacting is deliberately *not* a stage: it is a
~1-day change orthogonal to all of this that buys ~4× during camera
motion, and it should be done whenever someone wants it. It is not
architecture.

---

## 8. Questions for Andrew — **answered 2026-09-07**

**All five decided by Andrew, each per the recommendation below.** The
questions and their reasoning are kept as written, because the reasoning
is what the decisions rest on and later stages will be argued against it.
Logged in `decisions.md`.

| | decision | what it settles |
|---|---|---|
| **Q1** | **Brick-grid SDF for the mid tier; mesh for far only** | Stage 3 builds a grid, not a mesh. SDF semantics — booleans, picking, the current shader — survive into the mid tier, and the second render path is deferred to the far tier where picking matters least. |
| **Q2** | **Exactness only for the part under edit; cached tiers may approximate** | The budget stands. No invalidate-and-rebuild-on-approach, and §5's "the part under edit sets the floor" is now the governing constraint rather than one reading of it. |
| **Q3** | **Billboard impostor first; the MLP only if the billboard misses** | The research risk comes off the critical path. Stage 4 ships a billboard and the MLP has a measured bar to beat before anyone owns a training pipeline. |
| **Q4** | **Desktop first; the cloud/WebGPU client is not a constraint on stages 3–5** | CUDA interop stays available, so stage 5 is a real option rather than one forbidden in advance. |
| **Q5** | **One million stays the target, decided explicitly** — the plateau argument is the route, and the far tier is held to *excellent*, not adequate | 10k–100k is not the honest number to build for. Stage 4's exit — locating the plateau — is load-bearing, and the impostor tier's quality is a requirement and not a preference. |
| **Q6** *(2026-09-09)* | **≥30 fps at 1,000 instances belongs to stages 3–5 together, not to stage 2** | Stage 2's exit was written before anything about the cost was known, and measurement puts it 84× short with nothing in stage 2's own machinery to close the gap. The target is unchanged and still on the card; stage 2 now exits on the ratio its cull actually delivers. See §7 stage 2 and `docs/gpu-stage2-exit-2026-09-08.md`. |

Two consequences worth stating, because they are what the answers buy:
stage 3's dependency on Q1 and Q2 is discharged, so **stages 0–5 are now
a straight line with no open questions in front of them**; and Q5 means
the plateau in §5 is a claim this project has to *land*, not merely
project — it stays unmeasured until stage 4 and must not be quoted before
then.

### The questions as put, and the reasoning behind each

**Q1. Mid-tier representation: brick-grid SDF or FlexiCubes mesh?**
*Recommend brick-grid for mid, mesh for far.* The grid keeps SDF
semantics, so booleans, picking and the current shader keep working; the
mesh decouples cost from complexity but needs a second render path and
re-solves picking. Doing both is stage 3 plus stage 4, not one stage.

**Q2. Is exactness required at every zoom, or only for the part under
edit?** *Recommend: only the part under edit.* Every cached tier is an
approximation. If a customer must be able to zoom to any fastener in a
million-part vehicle and see exact geometry, the cache must be
invalidated and rebuilt on approach, which is achievable but changes the
budget. This is the single question that most affects the design.

**Q3. Neural impostors now, or a billboard first?** *Recommend billboard
first, and only build the MLP if it misses.* A per-part trained network
is a training pipeline to own for parts under 4² pixels. The deck's 6×
claim is unverified and, per the deck itself, "not done anywhere" — which
is a research risk sitting on the critical path to 1M.

**Q4. Does 1M parts need to work in the cloud/WebGPU client, or is
desktop enough?** *Recommend desktop-first.* Interop is desktop-only by
§11.3's own argument, so a cloud requirement forbids the fastest path for
stages 3–5 and should be known before stage 3, not after.

**Q5. Is 1,000,000 a real requirement or a headline?** *Recommend
deciding explicitly.* 1M and 100k are the same architecture by §5's
plateau argument, but 1M forces the impostor tier to be excellent rather
than adequate, and it makes Q2 acute. If the real target is "a large
aerospace assembly", 10k–100k may be the honest number and stages 0–3
would deliver it.

---

## 9. Sizes

| stage | size | depends on |
|---|---|---|
| 0 instrument | small | — |
| 1 instancing + ceiling fix | medium | — |
| 2 culling + LOD selector | medium | 1 |
| 3 mid/far cache | large | 0, 1 — Q1, Q2 answered |
| 4 impostor + plateau | large | 3 — Q3 answered |
| 5 CUDA interop | medium | 3 — Q4 answered |

Stages 0–2 were worth doing whatever the answers to Q1–Q5, because they
are true of any renderer that draws a million of anything: know the cost,
stop duplicating identical work, and do not shade what is not on screen.
Stage 3 onward needed the answers and now has them, so the dependency
column above is stage numbers only.

**Stage 0 is shipped and measured (§2). Stage 1 is in flight. Q1–Q5 are
answered, so nothing below stage 1 is waiting on a decision.**
