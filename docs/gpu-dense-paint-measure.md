# Dense-part paint measure

Seat 4 (GPU/rendering). The other SW-class bar: one feature-heavy
part, many cuts on one solid — not 1,000 brackets.

`--suite dense` (#503) already numbers the CPU half. This note is
the paint half: first paint + a short orbit, on the same clocks as
`--suite gl`. Only `orbit gpu ms` is a frame time.

**Do not invent a laptop frame time.** The 1k-near card number
(319.6 ms / 3.1 fps) and the #545 10k synthetic laptop paint
(5.415 ms / 184.7 fps) are different bars. A cloud-box or llvmpipe
number is not a substitute.

STATUS.md / ROADMAP.md are not edited here.

## Laptop (aduggleby)

Logged-in graphical session. Unset the offscreen platform plugin
the hardware job exports; Qt then picks xcb or wayland itself.

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
        --suite dense-paint --width 1854 --height 1131 --smoke
```

`--suite dense-paint` is `--suite dense --paint` with the laptop
viewport (1854×1131) already filled in. `--smoke` is the first
measure: one warm-up and three timed frames, so a hung frame is
found before 120 of them.

`--suite dense` without `--paint` is the CPU half and runs
anywhere.

## What the columns are

| column | clock |
|---|---|
| feats / holes | feature-tree length / `cut_extrude` count |
| compile ms | `GlslSdfCompiler.compile` on the already-built tree |
| sdf chars | `sdf_scene` body |
| first paint s | `wait_for_first_paint` after load (not a frame time) |
| orbit gpu ms | GPU-timed median of frames driven after stepping `OrbitCamera.orbit` |
| orbit fps | `1000 / orbit gpu ms`, only if `gpu ms` exists |

Default fixture: `dense_plate`, 64 through-holes as individual
sketch+`cut_extrude` pairs (**130** features). `--holes N` scales
it. `--parts NAME` measures a shipped part instead.

## Cloud box (this environment)

CPU compile is the #503 clock and is re-runnable here.

`--suite dense --repeats 5`, shipping compiler, 2026-09-14:

| part | feats | holes | compile ms | sdf chars | prims | bools |
|---|---|---|---|---|---|---|
| `dense_plate` | 130 | 64 | **0.453** | **9,157** | 64 | 64 |

Matches #503 (0.444 / 0.452 ms, 9,157 chars).

First-paint / orbit need PyQt6 + PyOpenGL + a GL context.
`QT_QPA_PLATFORM=offscreen` is not that context. xvfb + Mesa
llvmpipe *can* drive the shipping widget:

```
xvfb-run -a -s "-screen 0 2560x1600x24" env LIBGL_ALWAYS_SOFTWARE=1 \
    QT_QPA_PLATFORM=xcb python scripts/run_render_benchmark.py \
    --suite dense-paint --width 1854 --height 1131 --smoke \
    --timing glfinish
```

`--timing glfinish` is required on this rasteriser: `auto` /
`timer_query` under-reported (2.304 ms / 434.1 fps) against a
~0.4 s wall. `glFinish` matches the wall.

Cloud GL, 1854×1131, 64-hole `dense_plate`, `--smoke`,
llvmpipe (LLVM 20.1.2), 2026-09-14:

| clock | value |
|---|---|
| first paint s (probe 400×300) | 0.040 |
| pre-flight estimate at 1854×1131 | ~0.5 s / frame |
| orbit gpu ms (`glFinish` median) | **396.019** |
| orbit fps | **2.5** |
| orbit wall | 0.399 / 0.408 / 0.526 s |

This is **not a laptop number of record**. Do not scale it to
aduggleby. The card command stays `--timing auto` (timer_query).
