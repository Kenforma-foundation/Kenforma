# 100k card-paint / preflight after orbit+select

Seat 4 (GPU) + seat 5 (UI), 2026-09-15. Host path, not a card fps.

#644 shipped view-key reuse and host pick. The remaining gap on
the 100k *paint* path was preflight: every probe resize put
width×height in the orbit key, so each `grabFramebuffer` refilled
the live skip (~95 ms at 100k on the #644 box) and restamped the
material table. `instance_tiers` also walked 100k frustum tests
on the first paint because `_upload_lod_cut` ran *after* tiers.

## What ships

- **Size-free key at N ≥ 10 000.** First-paint ranking is
  resolution-independent (#545). A preflight probe and the target
  share `orbit_view_key`. Small scenes still include w×h — the
  4 px floor empties a probe.
- **Paint order.** `_upload_lod_cut` runs before `instance_tiers`,
  so the first large frame reads the live skip.
- **Vectorized live tiers.** `live_tiers_from_skip` /
  `count_tiers` replace the 100k Python list walks.
- **#644 preserved.** Same-look reuse, 15° refill, host AABB pick.
  `pick_at` still decodes the GL pixel when a context exists.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. Small-scene emit stays the shipping path. DualBrep is
out. Decision 9 is not this slice.

## Host clocks (this box, 2026-09-15)

```
python3 scripts/run_render_benchmark.py --suite 100k-paint --repeats 3
python3 scripts/run_render_benchmark.py --suite orbit-select --repeats 3
```

`--suite 100k-paint`, median of 3:

| rung | inst | live | fill ms | reuse ms | probe ms | tiers ms | pick ms | reused? |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| small | 13 | 13 | 6.214 | 0.031 | 6.102 | 0.007 | 0.037 | no (4 px) |
| 100k | 100 000 | 1 000 | **102.724** | **6.470** | **6.123** | **0.063** | **0.082** | yes |

100k extras: material pack **121.228** ms (once per key, not per
probe); host pick hit 82523; live 1000/100000. First preflight
divisor is 1854×1131 → 231×141.

`--suite orbit-select` on the same box (#644 path still ships):

| rung | inst | live | fill ms | reuse ms | 15° refill ms | pick ms |
|---|---:|---:|---:|---:|---:|---:|
| small | 13 | 13 | 6.369 | 0.025 | 6.236 | 0.039 |
| 100k | 100 000 | 1 000 | 113.366 | **6.591** | 99.184 | **0.078** |

The new clock is the probe: **6.123 ms**, the reuse price, not
the **99.184 ms** size-sensitive refill #644 paid on every
resize. Host clocks only. This box is not the #644 box (that
note's 100k reuse was 0.358 ms); pick matches (0.078–0.082 vs
0.079). Do not invent a laptop fps.

## Laptop (aduggleby, logged-in)

```
unset QT_QPA_PLATFORM
python3 scripts/run_render_benchmark.py --suite synthetic \
    --instances 100000 --parts bracket \
    --width 1854 --height 1131 --timing timer_query
```

`--preflight-ms` is still the frame-time guard. This note does not
publish a card fps from this box.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 100k or 1M card fps. STATUS / ROADMAP left to Planner.
  The 1M host probe is `docs/gpu-1m-card-paint-2026-09-15.md`.
