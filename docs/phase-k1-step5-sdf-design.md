# Phase K1 step 5 — whole-face rounding in the SDF viewport — design

**Status:** 🟢 Designed and implemented, 2026-09-08. §2 and §4 are what
the emitter does; §3's table is what the OCC-marked half of
`tests/test_sdf_rounding_matches_brep.py` asserts on a smaller cloud.
Written by seat 1 (geometry kernel),
against `main` at `d199864`. Every number below was measured in this
sandbox against the OCC solid the kernel already builds.
**`spikes/k1_sdf_rounding_probe.py` reproduces every one of them**; §6
says what replaces it once there is code to test.
**Supersedes:** `docs/phase-k1-fillet-chamfer-outline.md` §3b, which is
wrong on its central point. §1 says how.
**Depends on:** K1 steps 1–4b (merged: #223, #228, #241, #254, #275).

---

## 1. The correction

The outline, the handoff note, and the task as it was handed to me all
say the same thing:

> the round-by-offset identity is exact for **every edge of a
> primitive**, which is precisely the case v1 allows

The second half does not follow from the first. **v1 allows whole-*face*
rounding, and a face is not a primitive.** `part.fillet(part.named_face(
'Box.top'), radius=3*mm)` rounds the four edges that bound the top face
of a box. Round-by-offset — `sdRoundBox`, shrink the half-extents by `r`
and subtract `r` — rounds all twelve.

Measured, on the 2″ × 2″ × 1″ box `tests/test_part_fillet_chamfer.py`
already uses, at `r = 3 mm`:

| solid | faces | edges | volume (mm³) | material removed |
|---|---:|---:|---:|---:|
| plain box | 6 | 12 | 65 548.256 | — |
| `fillet('Box.top', 3 mm)` — what the kernel builds | 10 | 20 | 65 166.146 | 382.110 |
| every edge filleted — what round-by-offset draws | 26 | 56 | 64 603.256 | 945.000 |

Round-by-offset removes **2.47× as much material** as the feature it is
supposed to be drawing. Sampled against the real solid over 4,000 points
in and around the box, it is wrong by up to **2.129 mm**, and over a
20,000-point sweep it puts **103 points on the wrong side of the
surface**. It is not an approximation of whole-face rounding. It is a
different solid, and
at any zoom it looks like one: a box with every edge rounded, where the
part has a rounded top and sharp sides.

So Andrew's ruling — whole-face only, so that the viewport and the B-rep
agree exactly — was the right ruling, and the mechanism the outline
proposed for honouring it would have broken it. The good news is that an
exact construction does exist, it is not much harder, and §2 is it.

**Why this was not caught earlier.** Nothing rendered a rounded part.
`GlslSdfCompiler.compile` branches on six feature kinds and has no final
`else`, so a `fillet` node is silently dropped — no warning, no
divergence to notice. No shipped `.kenforma` uses `fillet` or `chamfer`
yet, so no picture was ever wrong. The claim was plausible, unrendered,
and untested, which is the combination that survives review.

## 2. The construction that is exact

A whole-face rounding rounds exactly the seams between **one face** and
**its neighbours**. That is a two-argument operation on signed distance
fields, not an operation on a primitive:

```glsl
// Exact intersection of two perpendicular constraints. NOT the shipped
// sdf_intersect, which is max(a, b) — correct as a lower bound, but it
// underestimates in the wedge outside a convex corner, which is exactly
// where a rounding lives. This is the form sdf_box already uses inline.
float sdf_intersect_sharp(float a, float b) {
    return length(max(vec2(a, b), 0.0)) + min(max(a, b), 0.0);
}

// The solid is {a <= 0} ∩ {b <= 0}, with the a–b seam rounded by r.
float sdf_round_intersect(float a, float b, float r) {
    vec2 u = vec2(a + r, b + r);
    return length(max(u, 0.0)) + min(max(u.x, u.y), 0.0) - r;
}

// The same seam chamfered at 45° by distance d. The max is deliberate;
// §3 says what the natural-looking alternative does.
float sdf_chamfer_intersect(float a, float b, float d) {
    return max(sdf_intersect_sharp(a, b), (a + b + d) * 0.70710678);
}
```

**`sdf_intersect_sharp` is a new helper, not the shipped
`sdf_intersect`.** The shipped one is `max(a, b)`
(`kenforma/ui/gl/shaders.py:243`), which is a valid lower bound and is
fine for the boolean it serves, but it is not the exact distance outside
a convex corner — and every measurement in §3 was taken with the exact
form. Reusing the shipped name would have silently changed what was
validated.

**Why `sdf_round_intersect` rounds only that seam**, which is the whole
point and the thing that is easy to get wrong. Read it by region:

| region | value | meaning |
|---|---|---|
| `a+r > 0` and `b+r > 0` | `sqrt((a+r)² + (b+r)²) − r` | the fillet arc — the rolling ball |
| `a+r ≤ 0 < b+r` | `b` | face `b`, untouched |
| `b+r ≤ 0 < a+r` | `a` | face `a`, untouched |
| both `≤ 0` | `max(a, b)` | inside, unchanged |

Away from the seam it reproduces `a` or `b` *exactly*, sharp edges and
all. So if `b` is a composite — the whole rest of the solid, with its own
sharp edges — those edges survive. This is the property that separates it
from erode-intersect-dilate on the whole primitive, which rounds every
convex edge of the eroded set and is what round-by-offset actually is.

**Applying it to an extrude**, which is what the compiler emits. An
extrude is a prism: a lateral profile field `A` (the 2D polygon or circle
SDF, extended along the axis) intersected with two cap planes `T` and
`B`. The three faces v1 can name on it map to:

| named face | emitted as |
|---|---|
| `<F>.top` | `sdf_intersect_sharp(sdf_round_intersect(A, T, r), B)` |
| `<F>.bottom` | `sdf_intersect_sharp(sdf_round_intersect(A, B, r), T)` |
| `<F>.side_<i>` | `sdf_round_intersect(P_i, rest, r)` — measured in §3, **not wired**; see below |
| `<F>.lateral` (cylinder) | refused — see §4 |

The cap planes are perpendicular to the lateral faces, which is the
condition under which `sdf_intersect_sharp` is exact rather than merely a
lower bound, so every seam not being rounded stays exact too.

**`.top` and `.bottom` are what the implementation wires; `side_<i>` is
validated here and deferred.** §3 measures `Box.side_0` because the
operator is the same one and it should be on the record that it works.
What is not settled is the *index*: `side_<i>` is ordered by geometry
through `_resolve_sketch_n_sides`, not by the order the profile was
written, and the compiler's polygon emitter walks the polyline in write
order. Wiring `side_<i>` means proving those two agree, and getting it
wrong rounds the wrong face silently — the same trap the gusset weldment
hit with `Web.side_0` (handoff note §5). Refused until proven, not
guessed.

Which face is which follows the binder, not the compiler:
`_extrude_attrs` (`kenforma/drawing/binding/expected.py:320-353`) puts
`.bottom` on the profile plane and `.top` at the far end along the
extrude direction, so a `direction='-Z'` extrude has its `.top` *below*
its `.bottom` in world Z. The emitter reads the same `direction` param
rather than assuming +Z.

## 3. What it measures

Sampled against the OCC solid the kernel builds from the same feature
list — `BRepExtrema_DistShapeShape` for magnitude,
`BRepClass3d_SolidClassifier` for sign — over a fixed-seed cloud in a
bounding box inflated by 6 mm (box, 4,000 points) or 4 mm (cylinder,
3,000 points):

| part | selector | op | max \|err\| | overestimates | wrong side |
|---|---|---|---:|---:|---:|
| box | `Box.top` | fillet | 0.259 mm | 0 | 0 / 4,000 |
| box | `Box.top` | chamfer | 0.715 mm | 0 | 0 / 4,000 |
| box | `Box.side_0` | fillet | 0.256 mm | 0 | 0 / 4,000 |
| box | `Box.side_0` | chamfer | 0.594 mm | 0 | 0 / 4,000 |
| cylinder | `Cyl.top` | fillet | **0.000 mm** | 0 | 0 / 3,000 |
| cylinder | `Cyl.top` | chamfer | 0.705 mm | 0 | 0 / 3,000 |
| box | `Box.top` | **round-by-offset** | 2.129 mm | **739** | **13 / 4,000** |

A separate 20,000-point sweep, run only on `Box.top` filleted because
that is the case the outline's identity claims to draw: the seam-rounded
intersection puts **0** points on the wrong side of the surface,
round-by-offset **103**.

Three things there matter more than the maxima:

**The solid is right.** Zero points on the wrong side, in every row and
in the 20,000-point sweep; and gradient-descending onto the field's own
zero set from 600 random starts puts every landing within **1 nanometre**
of the B-rep surface (max 0.0010 µm). The rendered silhouette is the
exported silhouette. That is what Andrew's ruling asked for, and it is
now a measurement rather than an argument.

**Every deviation is an underestimate**, in all six rows. A sphere tracer
needs a lower bound on the distance to the surface, never an upper one:
underestimating costs marching steps, overestimating punctures the
geometry. The construction never overestimates, so the residual error is
paid in frame time, not in correctness. Round-by-offset overestimates at
739 of those 4,000 points, which is the other reason it is not usable
even as an approximation.

**The deviation is confined to the corner vertices.** On the box, all
44 of the 4,000 points that differ by more than 1 µm lie within 8.5 mm of
one of the four top corners — where three faces meet and OCC builds a
corner blend patch that a two-argument operator does not model. The
cylinder has no such vertex and comes out exact to floating point, which
is the cleanest confirmation that the corners are the only source.

**The chamfer's operator was chosen by measurement, not by taste.** The
Pythagorean form, `sdf_intersect(sdf_intersect(a,b), plane)`, is the
natural-looking one and it **overestimates at 767 of 3,000 points**, by
up to 5.204 mm — it would puncture. The `max` form above never does at
any sampled point. The cost is that
`max` is loose outside a convex wedge, which is the whole of the 0.6–0.7
mm in the chamfer rows; it is conservative, so it is safe.

## 4. What it refuses, and why refusing is the point

A rounding the compiler cannot place exactly raises `FeatureBuildError`,
the same class `FeatureEvaluator` already raises, rather than being
dropped. **Today it is dropped silently**, which is precisely the
failure mode Andrew ruled against for the B-rep: a viewport that shows an
unrounded part while the STEP file has the round is the same wrong answer
in the other direction, and a picture is what people trust.

Refused in v1, each with the sentence it should say:

- **`<F>.lateral` on a cylinder.** Rounding a cylinder's lateral face
  means rounding its two circular end edges — both of them, at once. That
  is two seams, not one, and composing two `sdf_round_intersect` calls
  is not exact where their arcs approach. Deferred, not approximated.
- **A rounding on a feature the compiler does not decompose** —
  `revolve`, `sweep`, `pattern_*`, and the mixed-sketch fallback that
  emits a bounding `sdf_box`. The bounding-box fallback is the dangerous
  one: it would round the box's edges, not the part's, and look
  plausible.
- **A rounding whose size does not fit.** A radius at least as large as
  the extrude's depth, or as the profile's inradius, has no rolling ball
  and the construction would produce nonsense rather than an error. OCC
  refuses these too, so the two tiers fail alike rather than one failing
  and one drawing.
- **A feature standing between the rounding and its host.** The
  compiler unions each feature into an accumulator, so by the time a
  later node is reached the host's individual face constraints are gone
  and there is nothing left to round against; §5 says why the rounding
  is therefore emitted at the host. If anything but a sketch sits
  between them, that reasoning does not hold and the emitter says so
  instead of pretending.

Nothing shipped is affected: no `.kenforma` in `examples/` and no
`.kendraw` in `drawings/` uses `fillet` or `chamfer` today, so the
refusal cannot regress a part that renders now.

## 5. Ordering

`sdf_round_intersect` must be applied where the seam exists, which is at
the point in the feature list where the rounding node sits — after the
host extrude, before anything that cuts across it. The compiler walks
`active_features` in order and accumulates into `current_var`, so a
rounding node is handled by **re-emitting its host feature in decomposed
form** rather than by post-processing `current_var`: once the host has
been unioned into the accumulator, the individual face constraints are
gone and there is nothing left to round against. This is the same reason
`_apply_rounding` binds against `current_solid` rather than through
`NamedFace.edges`.

## 6. How this is tested

`spikes/k1_sdf_rounding_probe.py` ships with this document and prints
every table above; it needs pythonocc-core and takes about four minutes.
It is a spike rather than a test because nothing in the tree emits these
fields yet — it transcribes §2's operators into Python next to the B-rep
rather than exercising anything shipped.

The implementation PR replaces it with an OCC-marked test that, for each
case,
builds the part twice — once through `FeatureEvaluator` into a B-rep,
once through `GlslSdfCompiler` into GLSL evaluated on the CPU by
`kenforma/gpu/glsl_eval.py` — and asserts:

1. no sign disagreement over a fixed-seed point cloud,
2. no overestimate anywhere, since that is the property sphere tracing
   depends on,
3. the zero set within a stated tolerance of the B-rep surface.

Asserting on volume or face count would not catch a field that is the
right shape and the wrong scale, and asserting on the GLSL text would
pin the emitter rather than the geometry. This follows the GPU seat's
own precedent for stage 3c-2, where the emitted shader was executed
against the arrays the driver would receive and checked to 1e-12 — the
first shader in the project whose correctness was settled without the
laptop, and the reason two real bugs were caught by running it rather
than reading it.

## 7. Ownership

`kenforma/ui/gl/compiler.py` and `kenforma/ui/gl/shaders.py` are **seat
4's files** (`docs/team-plan.md` §2), not seat 1's. K1 step 5 was
assigned to this seat, so the implementation crosses that boundary and
gets seat 4's read before merge under §4.2 item 4. The GLSL helpers in
§2 are additive; the change to `compile()` is one new branch plus the
decomposed re-emission of the host feature.

## 8. What this does not settle

- **Corner blends.** The 0.26 mm at a box's top corners is a lower bound
  in the safe direction and invisible at normal zoom, but it is not zero,
  and it is the one place the viewport and the B-rep describe genuinely
  different surfaces. Exact corner patches are a larger piece and are not
  proposed here.
- **`<F>.lateral`, revolves, sweeps, patterns.** §4. Each is a refusal,
  and each is a candidate for a later step.
- **The chamfer's second form.** Still deferred (outline §6), still
  Andrew's.
- **Whether the other seven stub kinds should raise.** Unchanged and
  unasked; see the handoff note §2. This document does not widen it — the
  refusals in §4 raise `FeatureBuildError` because rounding already does,
  not because anything new was decided.
