# The ellipse's sign was inverted, and it was holding up a proof

Seat 4 (GPU/rendering), 2026-09-08. One line of `kenforma/gpu/glsl_eval.py`
was wrong; fixing it invalidates a claim in the R1 design doc and opens two
questions about a shipped shader primitive. This note is the evidence for
all three.

## The bug

`sdf_ellipse2d` in the fragment shader ends:

```glsl
vec2 ps = q / vec2(a, b);
float inside = step(dot(ps,ps), 1.0);
return dist*(1.0-2.0*inside);
```

GLSL's `step(edge, x)` is `x >= edge`, so that reads `1.0 >= dot(ps,ps)` —
the **inside** of the ellipse. The numpy transcription had the arguments
the other way round:

```python
inside = (np.sum(ps * ps, axis=-1) >= 1.0)     # the OUTSIDE
```

so every ellipse came back with its sign flipped: solid where there is
none, empty where the solid is. The magnitude was right, which is why it
survived a coverage test (every shader primitive has a transcription), an
agreement test (the shapes with hand-written references have no ellipse),
and a 1-Lipschitz test — see below, that one is the interesting casualty.

**Fixed:** `<= 1.0`. One line, CPU only, no shader change.

## How it surfaced

Not from a test. From R1 stage 1b unblocking a scene: a 10 000-instance
assembly now compiles, so I ran it with `--bricks` to see the mid tier
engage, and got `10000 instances share 0 grid(s)`.

The refusal reason was `bracket`'s thin-parts gate, which is correct. But
the sweep I ran to find a part that *would* cache turned up
`spur_gear` at **0.00 cells** — a 52 mm disc, 20 mm thick, scoring zero
thickness. Probing its field: the minimum over its own bounding box is
**+0.00057**, strictly positive. A signed distance field with no negative
region is a solid with no inside.

It renders correctly on the GPU — 45.6 % of pixels lit, offscreen under
llvmpipe. So the shader was right and the evaluator was wrong, which is
the one direction that matters here, because the evaluator is what R1
stage 3's mid tier builds its cache from.

## What it invalidates

`docs/phase-r1-renderer-design.md` records that stage 3b "confirmed
1-Lipschitz on all 25 example parts". That check passed **because** the
sign was inverted. With `+dist` returned on both sides of the boundary the
field is an absolute value, and `|f|` is 1-Lipschitz whatever `f` does.

With the sign corrected, and measured over 24 000 sample pairs at seed 3:

| part | ellipse calls | worst finite-difference ratio |
|---|---|---|
| `turbine_vane` | 18 | **1.516** |
| `turbopump_impeller` | 6 | 1.000 here, **1.007** on other draws |
| `spur_gear` | 24 | 1.000 |
| every other example (23 of them) | 0 | ≤ 1.000000 |

The shader has always had the sign right, so **this is what the GPU's
field has been doing all along**; the confirmation was checking a
different function. `tests/test_gpu_glsl_eval.py` now splits the check:
the 23 parts with no ellipse keep the original, unweakened assertion, and
the three ellipse parts get a characterisation that fails if the number
grows *and* fails if it is fixed — the second on purpose, so a fix has to
come back and delete it.

**This is a live gap in stage 3a's argument.** The brick grid's occupancy
test needs the 1-Lipschitz bound *everywhere*, not near the surface, and
`turbine_vane` (5.90 cells) and `turbopump_impeller` (6.59) both pass the
tier's thickness gate today. What keeps it from being a shipping bug is
that the tier is **off by default** — `--bricks` opts in, and nothing in
the app does.

## Two causes, measured, neither fixed here

Both are in the shipped `sdf_ellipse2d`, so both change rendering, and
this seat has no display. Measured and proposed rather than pushed.

### 1. The epsilons are absolute, in a renderer whose internals are metres

`atan(a*q.y + 1e-5, b*q.x + 1e-5)` and `g/(gp + 1e-5)`. Both added
quantities have dimension length², and `1e-5` is a bare constant. Residual
at points lying **exactly on** the ellipse:

| ellipse | `1e-5` absolute | `1e-5*a*b` |
|---|---|---|
| 50 × 30 mm | 3.2e-14 m | 3.2e-14 m |
| `spur_gear` tooth gap, 1.571 × 3.250 mm | **2.8e-4 m** | **7.6e-8 m** |

2.8e-4 m is 18 % of that ellipse's semi-minor axis, and it appears as a
step discontinuity of twice that where the sign flips. Scaling with `a*b`
is a two-line change and improves it 3 600×.

**Why it is not in this PR:** it moves **5 345 of 139 200 pixels** on
`spur_gear` (3.8 %, max channel difference 197), 880 on `turbine_vane`,
1 844 on `turbopump_impeller`, measured at 464×283 under llvmpipe. The new
image should be the more correct one — the tooth gaps land where the
geometry says rather than 0.28 mm away — but 3.8 % of a shipped example's
pixels is a change Andrew should look at, not one to merge on a residual.

### 2. The Newton iteration finds a local stationary point

This one the epsilon does not touch. Against a brute-force reference
(400 000 boundary samples, sign from `(x/a)² + (y/b)² ≤ 1`):

| ellipse | max error, 400 random points |
|---|---|
| `turbopump_impeller` vane, 20.25 × 1.5 mm (13.5:1) | **1.4e-2 m** |
| `spur_gear` tooth gap | **4.4e-3 m** |

Accurate at the boundary (1e-18 m residual once the epsilon is scaled),
wrong by centimetres away from it. **More steps do not help** — the error
is identical at 5, 10, 20, 40 and 80 iterations, so it has converged, to
the wrong root. A sphere tracer largely survives this because rays
converge onto the surface, where the primitive is right. The mid tier does
not.

Fixing it means a different algorithm, not a bigger loop.

## Questions

1. ~~**Take the epsilon scaling?**~~ **Taken by Andrew, 2026-09-09**,
   after looking at the before/after on a display. Shipped: the shader
   hoists `float eps = 1e-5*a*b;` and uses it in the `atan` and all five
   Newton divisions, and the transcription follows it.

   Re-measured through `glsl_eval` against the shader's own source — the
   figures above were an estimate, these are the function's residual at
   points lying exactly on the boundary:

   | ellipse | absolute `1e-5` | `1e-5*a*b` |
   |---|---|---|
   | `turbine_vane`, 50 × 30 mm | 3.22e-14 m | 7.8e-18 m |
   | impeller vane, 20.25 × 1.5 mm | 9.06e-05 m | 3.6e-18 m |
   | `spur_gear` tooth gap, 1.571 × 3.250 mm | 2.79e-04 m | 4.8e-19 m |

   Those are float64, because `glsl_eval` is; float32 on the card puts
   its own floor near 1e-7 relative, so read the ratio and not the
   exponent.

   **The pixel cost is larger than this note first said, and the earlier
   figure does not reproduce.** Re-measured on the same rig and the same
   464×283 framing, patching the shipped shader's `eps` back to an
   absolute `1e-5` and diffing:

   | part | pixels moved | max channel |
   |---|---|---|
   | `spur_gear` | **12 004 of 139 200 — 8.62 %** | 197 |
   | `turbopump_impeller` | 2 030 — 1.46 % | 160 |
   | `turbine_vane` | 1 133 — 0.81 % | 140 |

   This note originally reported 5 345 (3.8 %) for `spur_gear`, and that
   figure is superseded. I could not reproduce it: splitting the change
   into its two halves — the `atan` epsilon alone, the five division
   epsilons alone — gives 12 083 and 12 465, so "only half of it was
   patched" does not explain the gap either. **The relayed decision
   quoted 3.8 %.** Andrew looked at the before/after on a display rather
   than at the percentage, so the decision rests on the image; but the
   number he was given was wrong by 2.3× and that is worth knowing.

   That PR also closes the hole this whole note is about: the shader's
   own `sdf_ellipse2d` now runs through `glsl_eval` and is required to
   agree with the numpy transcription exactly, at all three shipped
   ellipse sizes. Nothing compared the two when the sign was inverted.
2. ~~**What should the mid tier do about ellipse parts meanwhile?**~~
   **Decided by the lead, 2026-09-08: refuse them**, the same shape as
   the thin-parts refusal. Shipped — `brick_cache.ELLIPSE_CALLS`. It had
   become urgent rather than theoretical in the meantime: fixing the sign
   gave `spur_gear` an inside, so its thickness went from 0.00 cells to
   **20.49** and it now passes the gate. All three ellipse parts do. The
   rule matches `sdf_ellipse_z`, which is what a compiled part actually
   emits — matching only `sdf_ellipse2d`, the primitive at fault, refuses
   nothing at all, and a test pins that.
3. **Is a correct ellipse SDF worth the work?** Three shipped parts use
   one. If the answer is no, the honest alternative is to say in
   `shaders.py` that `sdf_ellipse2d` is a surface-accurate approximation
   and not a distance bound, and let stage 3 exclude it.

## What shipped in this PR

The sign, and the tests that would have caught it: every shape primitive
is asserted negative inside and positive outside (nothing asserted that
before), the ellipse is checked against a brute-force reference, and
`spur_gear` is asserted to have an inside — the shipped consequence, so
the bug cannot return as an abstraction.
