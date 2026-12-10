# The 1000-instance run does not hang. It never reaches a frame.

Seat 4 (GPU/rendering), 2026-09-08. What R1 stage 2's exit criterion runs
into, measured rather than inferred.

## Offscreen GL works in the cloud sandbox now

Recorded first because it is reusable by anyone: `QT_QPA_PLATFORM=`
`offscreen` has no GL and `QOpenGLWidget` aborts under it, which is why
every seat so far has treated a frame time as unobtainable without
Andrew's laptop. **Xvfb plus Mesa's llvmpipe drives the shipping widget
unchanged.** Three apt packages are missing from the base image:

```
apt-get install -y libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4     libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0
xvfb-run -a -s "-screen 0 2560x1600x24" env LIBGL_ALWAYS_SOFTWARE=1     python scripts/run_render_benchmark.py --suite assembly     --parts starfighter --width 1854 --height 1131 --smoke
```

This does **not** give a number of record: llvmpipe is two to three
orders of magnitude slower than the RTX PRO 2000 and its cost model is a
CPU's. It gives A/B *ratios* between two shaders on the same rasteriser,
and it gives compile behaviour, which is not a timing at all — and both
of those were previously unavailable here.

## What was asked

Andrew ran `--suite synthetic --instances 1000` on the RTX PRO 2000 and
the command produced no output and had to be killed. The question put to
this seat was whether a single 1000-instance frame completes offscreen,
how long it takes, and whether the wait is in the frame, in the
timer-query read, or in the buffer swap.

## It is none of those three. It is `glCompileShader`.

A GL context is obtainable in the cloud sandbox after all — not through
`QT_QPA_PLATFORM=offscreen`, which has no GL and aborts, but through
**Xvfb with Mesa's llvmpipe**, which drives the shipping
`KenformaGLViewport` unchanged. Every number below is llvmpipe, not a
GPU, and llvmpipe is a software rasteriser: the *frame times* here are
two to three orders of magnitude off the laptop's and are quoted only for
their shape. **The compile behaviour is the finding, and it is not a
timing.**

`--suite synthetic --smoke` at 400×300, one warm-up and three frames.
"whole run" is wall clock for the process, almost all of it the compile:

| instances | GLSL lines | whole run | first frame | gpu ms/frame | outcome |
|---|---|---|---|---|---|
| 13 (starfighter) | 190 | 25 s | 0.40 s | 392 | ok |
| 50 | 410 | **57 s** | 0.75 s | 742 | ok |
| 100 | 710 | **156 s** | 1.12 s | 1 178 | ok, ~5.3 GB peak |
| 200 | 1 310 | 145 s | never | — | **OOM-killed** |
| 400 | 2 510 | 170 s | never | — | **OOM-killed** |
| 1000 | 6 110 | 390 s | never | — | **OOM-killed** |

The frames that did render scale *sub-linearly* with the instance count —
50 → 100 instances costs 1.6×, which is the BVH working. The compile is
what falls over, somewhere between 100 and 200 instances on this box.

The kills are the kernel's, recorded in `dmesg` as
`Memory cgroup out of memory: Killed process … (python) … anon-rss:
13927596kB`, and they land *inside* the driver's compile of the scene
shader: the log stops after `[GL] SDF: 6110 lines` and never reaches
`[GL] Shader compiled OK`. 13.9 GB to compile a 312 KB shader.

Nothing here is the timer-query read. The benchmark now reports that wait
as its own clock, and on every frame that did complete it is **100 % of
`gpu ms`** — it blocks for exactly as long as the frame, because that is
what a `GL_QUERY_RESULT` read does, and so it adds nothing. Nor is it the
swap: no frame is ever submitted.

## Why the shader gets that big

The per-instance geometry is *already* shared. At 1000 instances the
scene emits:

| | 13 | 100 | 1000 |
|---|---|---|---|
| `sdf_partdef_N` (the shape) | 1 | 1 | **1** |
| `sdf_part_N` (transform wrapper) | 13 | 100 | **1000** |
| `_bvh_N` (leaf wrapper) | 13 | 100 | **1000** |
| `_bvh_dispatch` branches | 13 | 100 | **1000** |
| total | 190 lines | 712 | **6 112 lines, 312 KB** |

One shape, a thousand wrappers, and a thousand-branch unrolled if-chain
that the driver must inline inside the sphere-tracing loop. Python emits
all 312 KB in **0.46 s**; the cost is entirely the driver's.

This is the same structural fact that produced `error C1068` before #211:
data that scales with the instance count living in the *source* rather
than in a buffer. #211 moved the BVH node table out. The per-instance
transform and the dispatch chain are still in there.

## What would fix it

Dispatch by data, not by branch: put each instance's transform in a
texture beside the material row it already has, and let one
`sdf_partdef_k` call be selected by index. The shader then stops growing
with the instance count — 1000 instances would emit roughly what 13 does
— and R1 stage 2's exit criterion becomes reachable on any driver.

That is a design change to the emitter, not a fix to the benchmark, and
it belongs to stage 1's instancing work rather than to this note.

## What the benchmark does about it meanwhile

A run that cannot finish should say so, not go quiet:

- every frame's wall clock is printed **to stderr as it lands**, so a
  redirected run is not silent (stdout is block-buffered when piped,
  which is why the original run showed zero bytes);
- `--frame-budget SECONDS` (default 120) stops the run and names the
  frame instead of continuing;
- `--smoke` runs three frames after one warm-up, so an untimed scene or
  resolution can be priced before 120 frames are committed to.

The budget is checked **after** a frame returns, never during one: a
`QOpenGLWidget` paints inside a single `app.processEvents()` call that
the benchmark's loop cannot interrupt. It converts an unbounded run into
one slow frame and a message, which is the whole of what can honestly be
offered without a second thread — and it would not have helped here at
all, because the compile happens before any frame is driven.
