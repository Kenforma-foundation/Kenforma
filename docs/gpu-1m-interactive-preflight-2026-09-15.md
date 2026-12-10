# 1M interactive paint / `--preflight-ms` refuse-or-clear

Seat 4 (GPU) + seat 5 (UI), 2026-09-15. Host path, not a card fps.

#663 shipped `--suite 1m-paint`: the #657 size-free `orbit_view_key`
at N ≥ 10 000 plus the #612 1k live budget, clocked at 1M. That
note left `--preflight-ms` as "may still refuse a 1M *paint*."
This slice owns that refuse-or-clear, honestly, from host clocks.

## Why the guard sees a reuse, not a 1M fill

`--preflight-ms` (default **5 000**) is the frame-time guard from
item 33 (`docs/gpu-10k-segfault-2026-09-09.md`). The widget is
born at the first probe size (1854×1131 → 231×141). First paint
does the skip fill there. Then `_preflight_estimate` times two
`grabFramebuffer` calls at the first two divisors and fits cost
against pixels.

After #657 a large-N key **omits pixel size**. The probe resize
reuses the live skip / `uLodCut` / material stamp. The timed grab
is therefore **reuse-priced**, not the first-paint fill. Small
scenes still refill — the 4 px floor empties a probe.

`--suite 1m-paint` now feeds those host skip clocks through the
same fit (`decide_card_paint_preflight` →
`_preflight_estimate_from_probes`) and prints CLEAR or REFUSE.
That is not a laptop fps.

## What the fit does with reuse-priced 1M probes

Two probes that share the skip cost about the same. The slope
does not condition (`PREFLIGHT_MAX_CONDITION` is 5.0). The pixel
span is 463×282 / 231×141 ≈ 4×, above `PREFLIGHT_MIN_SPAN`, so
the estimate is the **largest probe** (`fit=fixed`). That is the
honest reading: the frame is not pixel-limited *at these host
clocks*. The first-paint fill is absorbed by the untimed grab
before the timed one and is not the estimate.

A pair that *is* pixel-limited and extrapolates above 5 000 ms
still refuses — the original #338 hang path is unchanged.

## Host clocks (this box, 2026-09-15)

```
python3 scripts/run_render_benchmark.py --suite 1m-paint
```

`--suite 1m-paint` prints the 1M fill / reuse / probe table and
then the refuse/clear line. Host clocks only. Do not invent a
laptop fps.

`--suite 1m-paint`, one pass (same convention as
`--suite 1m-first-paint`):

| rung | inst | live | fill ms | reuse ms | probe ms | reused? |
|---|---:|---:|---:|---:|---:|---|
| small | 13 | 13 | 14.691 | 0.036 | 10.216 | no (4 px) |
| 1M | 1 000 000 | 1 001 | **4202.818** | **104.449** | **101.262** | yes |

1M extras: material pack **1219.295** ms; host pick hit 937477;
live 1001/1 000 000. First preflight divisor is 1854×1131 →
231×141. Probe is the reuse price, not a refill.

**`--preflight-ms 5000: CLEAR`**

- host probes: **231×141 101.262 ms**, **463×282 104.449 ms**
- fit `fixed` (slope did not condition)
- estimate **104.449 ms**
- ceiling **5000 ms**
- first-paint fill **4202.818 ms** is not the estimate

104.449 < 5000, so `--preflight-ms` lets a target-sized paint
run. That is permission to time, not a fps.

Published #663 clocks (that box, not this one) decide the same
way: probe **108.474 ms** / reuse **110.272 ms** / fill
**4905.588 ms** → estimate **110.272 ms** → CLEAR. This box is
not the #663 box.

## Laptop (aduggleby, logged-in)

The card path after this host CLEAR is `--suite 1m-fps`
(`docs/gpu-1m-laptop-fps-2026-09-15.md`):

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
        --suite 1m-fps --smoke
```

If that command prints `1M laptop fps: MEASURED`, the
gpu-median line is the card number — not a number this box
invents. If it prints `REFUSE`, that reason is the answer.
The card number of record remains 1k-near **319.6 ms / 3.1 fps**
(Lead) until a 1M gpu-median is recorded.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks.
- STATUS / ROADMAP / matrix — Planner.
