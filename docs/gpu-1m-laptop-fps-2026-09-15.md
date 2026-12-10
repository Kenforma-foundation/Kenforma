# 1M interactive laptop fps — measure or honest refuse

Seat 4 (GPU), 2026-09-15. Card path after #674 host CLEAR.

#674 printed `--preflight-ms` CLEAR or REFUSE from host skip
clocks. That is permission to time a target-sized paint. It is
**not** a 1M card fps. This slice owns the measurement path
Lead runs on aduggleby: a real gpu-median, or an honest refuse
if this process cannot measure yet.

Never invent a laptop fps. Do not invent one from host skip
clocks, from llvmpipe, or from this box. A number that is not
GPU-timed is a wrong number, not a rough one.

## What ships

- **`--suite 1m-fps`.** Same 1M card-paint path as
  `--suite 1m-paint`: #657 size-free `orbit_view_key` at
  N ≥ 10 000 (`kenforma.gpu.orbit_select`) plus the #612 1k
  live budget. Defaults: 1 000 000 × `bracket` at 1854×1131,
  `--timing timer_query`. `--preflight-ms` still guards a
  would-be long frame.
- **Measure.** A `gpu-median` fps is printed only when the GPU
  clock (`timer_query`, else `glFinish`) produced a median.
  `fps = 1000 / median_ms`.
- **Refuse.** No GL, no GPU card (PyOpenGL importable is not a
  card), `QT_QPA_PLATFORM=offscreen`, a refill-priced 1M key, a
  preflight refuse, host CLEAR without a GPU median, or no GPU
  clock. The line is `1M laptop fps: REFUSE` plus a reason. No
  fps figure. Headless unit tests force that refuse; a card
  machine still paints.

`--suite 1m-paint` is unchanged (host clocks + refuse/clear).
`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not this
slice. STATUS / ROADMAP left to Planner.

## Lead command (aduggleby, logged-in)

First measure (`--smoke`: one warm-up, three timed frames):

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
        --suite 1m-fps --instances 1000000 --parts bracket --width 1854 --height 1131 --timing timer_query --smoke
```

Same flags as `laptop_1m_fps_command()` /
`laptop_1m_fps_argv()`. `--suite 1m-fps` alone fills size,
instances, part, and `timer_query`; `--smoke` is the first-
measure switch so a hung frame is found before 60 of them.

Drop `--smoke` for a 60-frame number of record (same size /
part / clock):

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
        --suite 1m-fps
```

If the run CLEARS and prints `1M laptop fps: MEASURED`, that
gpu-median line is the card number. If it prints `REFUSE`, the
reason is the answer — do not invent a fps from host clocks or
from this box.

## Lead laptop (aduggleby, recorded)

Lead ran the first-measure command on aduggleby (logged-in,
RTX PRO 2000 Blackwell). Not invented; not this box:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

1k-near remains **319.6 ms / 3.1 fps** (Lead). Host CLEAR from
`--suite 1m-paint` stays a host number
(`docs/gpu-1m-interactive-preflight-2026-09-15.md`).

## This box

Cloud / headless is the refuse arm (`no_gl`, `no_card`, or
`offscreen`). Do not invent a fps here.

## After this slice

Host polish on the same path is
`docs/gpu-1m-fps-polish-2026-09-16.md` (`--suite 1m-fps-polish`):
a compact live TLAS so the 1k-live walk is ~2k nodes, not 2M.
That note publishes host vis/q. It does not replace this
gpu-median. `--suite 1m-fps` is still measure-or-refuse.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- STATUS / ROADMAP / matrix — Planner.
