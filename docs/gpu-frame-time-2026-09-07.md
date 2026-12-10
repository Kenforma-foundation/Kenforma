# Where the viewport's frame time goes

Seat 4 (GPU/rendering), 2026-09-07. The first GPU-timed frame times, what
they are made of, and what each way of reducing them would cost.

**This costs the options. It does not choose between them.** Whether the
SDF sphere tracer is the viewport's long-term renderer or a placeholder
ahead of a mesh/B-rep path is Andrew's call.

## The measurement

Andrew's laptop, RTX PRO 2000 Blackwell, 120 frames each, driven by
`update()`, two warm-up shader compiles excluded. 1920×1200 requested;
the window manager gave **1854×1131** at dpr 1 = **2.10 Mpx**.

**Numbers of record — `GL_TIME_ELAPSED` timer query:**

| part | cpu submit (median) | **gpu (median)** | p95 | **fps @ median** |
|---|---|---|---|---|
| bracket | 0.138 ms | **0.830 ms** | 0.857 | **1204** |
| volute_casing | 0.167 ms | **60.454 ms** | 65.76 | **16.5** |

The CPU column is the cost of *queueing* a frame. It is ~0.15 ms and
essentially unrelated to model complexity, which is why the first version
of this benchmark, which reported only that column, was wrong.

### What the earlier glFinish run was measuring

An earlier run, before the timer-query readback was fixed, reported
**14.30 ms** for the bracket and **79.40 ms** for the casing. Those are
superseded, and the difference is not a small correction.

`glFinish` blocks until the GL pipeline is *idle*, which is not the same
as until the draw is done. In an `update()`-driven loop the pipeline also
contains presentation: the compositor holds buffers until its next
refresh, and a `glFinish` inside `paintGL` waits for that too. The excess
over the timer query is **13.47 ms** for the bracket — between a 75 Hz
interval (13.33 ms) and a 72 Hz one (13.89 ms) — and **18.95 ms** for the
casing, larger because a frame longer than one refresh leaves a deeper
queue to drain.

So the bracket's earlier **"69.9 fps" was the display's refresh rate, not
the tracer**. The tracer drew that frame in 0.83 ms and then waited. A
timer query brackets only the draw, which is what a frame time should
mean.

I predicted these would come down "slightly". They came down 17× for the
bracket, because I had under-read how much of a fast frame is
presentation rather than drawing.

## What the 60 ms is made of

Frame cost is `pixels × steps-per-ray × ops-per-step`. Only the first is
fixed; the other two are the model.

Counted from the compiled GLSL:

| | bracket | volute_casing |
|---|---|---|
| `sdf_*` primitive/boolean calls | 9 | 14 |
| **`_sdPolygonEdge` calls** | **0** | **146** |
| arithmetic ops in the scene body | ~5 | ~303 |
| compiled SDF | 657 ch, 15 lines | 13 065 ch, 172 lines |

**The cost is profile complexity, not feature count.** The volute casing
has 12 features against the bracket's 5 — a ratio of 2.4 — but its
sketch profiles are polygons, and each edge becomes a `_sdPolygonEdge`
call in `sdf_scene`. 146 of them, evaluated **on every step of every
ray**.

This also retires a metric this seat published: `calls/step` in
`scripts/run_render_benchmark.py` counts `sdf_*(` calls only, so it
reported 14 for the volute casing and missed 146 polygon edges. It is a
feature-count proxy, not a cost model, and the compile suite should stop
being read as one.

### The cost is superlinear in operation count

Ops per step is ~17.8× worse. Measured time is **72.8× worse**. Under the
glFinish numbers this looked like the opposite — 5.5×, *sub*linear — and
that reading was an artifact of the presentation wait swamping the
bracket's 0.83 ms.

*Reasoned*, from the two measured points:

```
t  ∝  ops^1.49
```

Two points determine a power law exactly, so the exponent is an estimate
from a very small sample. The *sign* is what matters and it is robust:
**doubling a part's operation count more than doubles its frame time.**

The mechanism is that complexity raises two factors at once. Each polygon
edge adds work per step, and a field built from many `min()` of edge
distances is a *loose* lower bound near concave regions — so the tracer
takes smaller steps, and more of them. Ops-per-step and steps-per-ray
both grow, and the frame pays their product. Separating the two is
exactly what the first follow-up below measures.

Two consequences:

- **A simple part is essentially free.** 0.830 ms at 2.10 Mpx is 1204 fps
  — about 12 ms of headroom inside a 72 Hz frame. Nothing needs
  optimising for parts like the bracket.
- **Everything expensive is profile complexity**, and attacking it pays
  *more* than linearly.

An upper bound, for scale: 146 edges × `MAX_STEPS` 256 × 2.10 Mpx =
**7.8 × 10¹⁰ edge evaluations per frame** if every ray ran to the step
cap. The frame takes 60 ms, which no plausible throughput reconciles with
that number, so the average ray must terminate far short of 256. The
step distribution is the biggest unknown in this page.

## The fallback

The first run reported "measured by glfinish" because the timer-query
path raised. **It was a bug in this seat's code, not a driver
limitation**, and fixing it is what produced the numbers above.

`glGetQueryObjectui64v(query, GL_QUERY_RESULT)` — the two-argument
value-returning form — raises `KeyError` on PyOpenGL 3.1.10, out of the
output-converter machinery, before any GL call:

```
KeyError: (GL_UNSIGNED_INT64_AMD, 'Failure in cConverter ...')
```

`_read_query_ns` caught only `(TypeError, ValueError)`, so it escaped to
`_end_gpu_timing`, which downgraded to glFinish once and permanently. The
timer-query path had therefore never executed anywhere. Fixed by using
the three-argument ctypes form, which is the one that works; reproducible
without a GPU, and now pinned by a test. The viewport also records *why*
it fell back, and the benchmark prints it, because "measured by glfinish"
alone could not distinguish a driver limitation from this.

The timer query now works; the numbers above are from it.

## Options, cheapest first

Each is costed as effort × risk × expected win. None is chosen here.

**1. Half-resolution while interacting, full on idle.** Trace at half
linear resolution during orbit/pan/zoom and upscale; re-trace at full
resolution when the camera settles. 4× fewer rays, so ~79 ms → ~20 ms for
the volute casing while the mouse is down. *Effort: small* — a resolution
scale on the FBO and an idle timer, no change to the SDF. *Risk: low*,
visibly softer while moving. *Wins on every part.* The obvious first
move.

**2. Adaptive step cap and a distance-proportional surface epsilon.**
`MAX_STEPS` is a flat 256 and the hit epsilon is absolute, so distant
rays keep refining past the point of visible difference. Scaling epsilon
with `t` lets far rays stop earlier and caps the tail. *Effort: small*,
a few lines. *Risk: low-moderate* — too aggressive an epsilon eats thin
features and silhouettes, so it needs a visual check. *Win: unknown until
the step distribution is measured*, which is why that measurement comes
first.

**3. Polygon profiles as a 2-D distance texture.** Replace 146 unrolled
`_sdPolygonEdge` calls with one texture fetch into a precomputed 2-D SDF
of the profile. Turns the dominant per-step cost into a sample. *Effort:
moderate* — profile rasterisation, a texture per distinct profile,
compiler changes. *Risk: moderate*, resolution artefacts on sharp corners
and a memory cost per profile. *Win: large and specific* — it targets
exactly what makes the volute casing 5.5× the bracket, and does nothing
for a part with no polygon profiles.

**4. BVH culling of operations per ray.** Bound each primitive, skip
those a ray cannot reach. `kenforma/bvh.py` exists and is this seat's.
*Effort: moderate-large* — a GPU-side traversal and a bounding-volume
build per part. *Risk: moderate*, traversal divergence can cost more than
it saves on simple parts. *Win: largest on assemblies* — the starfighter
is 13 instances and every ray currently evaluates all of them. Little
help for a single dense profile.

**5. A mesh path via FlexiCubes for static parts.** Extract triangles
once per rebuild and rasterise. *Effort: large* — extraction, caching,
invalidation, a second render path, and named-face picking would need
rebuilding on top of it. *Risk: high*, it is an architectural change and
the SDF path stays for anything being edited. *Win: decisive and
structural* — frame time becomes a function of triangle count and stops
tracking SDF complexity at all, so it is the only option that removes the
scaling problem rather than moving it.

## Follow-ups this page depends on

1. **Measure steps per ray.** A debug shader mode that writes the step
   count instead of shading, read back and histogrammed. Cheap, and it
   turns the largest guess here into a number. Option 2 cannot be sized
   without it.
2. **Re-run with `--timing timer_query`** now the readback is fixed, to
   confirm the query path works and quantify glFinish's over-read.
3. **Measure the starfighter assembly.** 13 instances; the current
   figures are single parts, and the assembly is where option 4 would be
   judged.
