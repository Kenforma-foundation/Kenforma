# 1M card-paint / preflight after #657 / #612

Seat 4 (GPU) + seat 5 (UI), 2026-09-15. Host path, not a card fps.

#657 shipped the 100k preflight/paint host path: size-free
`orbit_view_key` at N ≥ 10 000 so a probe resize reuses the live
skip, plus vectorized live tiers. #612 shipped the N ≥ 1M
first-paint host path: same #545 1k live budget on a cheap-grid
TLAS. The remaining gap on the 1M *paint* path was a host suite
that clocks the #657 probe at 1M instead of inventing a laptop
fps.

## What ships

- **`--suite 1m-paint`.** Same `benchmark_card_paint` as
  `--suite 100k-paint`. Default `--instances 1000000`, one
  repeat. Small-scene rung still refills (4 px floor).
- **Size-free key at N ≥ 10 000.** Unchanged from #657. A
  1854×1131 target and the first preflight probe (231×141)
  share `orbit_view_key` at 1M.
- **#612 1k live budget.** `cut_skip_for_first_paint` / #545
  cap. Pin may un-skip a near leaf after the budget (live
  **1001/1M** on this box, same as #612's cheap-grid).
- **#657 / #644 preserved.** 100k suite still defaults to
  100 000. Same-look reuse, 15° refill, host AABB pick.
  `pick_at` still decodes the GL pixel when a context exists.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. Small-scene emit stays the shipping path. DualBrep is
out. Decision 9 is not this slice.

## Probe path

```
python3 scripts/run_render_benchmark.py --suite 1m-paint
python3 scripts/run_render_benchmark.py --suite 100k-paint --repeats 1
```

`--suite 1m-paint` is the 1M probe. `--suite 100k-paint` stays
the 100k rung — do not regress it. Both call
`benchmark_card_paint`: first fill, same-key reuse, first
preflight divisor resize, `live_tiers_from_skip`, material
pack, host pick. Large-N omits width×height from the view key.

Tests pin the path without building a 1M grid:
`orbit_key_includes_size(1_000_000) is False`, probe and target
keys match when size is omitted, live cap is 1 000, and
`run_1m_card_paint_suite` calls `benchmark_card_paint`.

## Host clocks (this box, 2026-09-15)

```
python3 scripts/run_render_benchmark.py --suite 1m-paint
python3 scripts/run_render_benchmark.py --suite 100k-paint --repeats 1
```

`--suite 1m-paint`, one pass (same convention as
`--suite 1m-first-paint`):

| rung | inst | live | fill ms | reuse ms | probe ms | tiers ms | pick ms | reused? |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| small | 13 | 13 | 8.009 | 0.043 | 7.756 | 0.009 | 0.074 | no (4 px) |
| 1M | 1 000 000 | 1 001 | **4905.588** | **110.272** | **108.474** | **0.567** | **0.372** | yes |

1M extras: material pack **1363.514** ms (once per key, not per
probe); host pick hit 937477; live 1001/1000000. First preflight
divisor is 1854×1131 → 231×141. Probe is the reuse price, not a
refill.

`--suite 100k-paint` on the same box (path still ships; one
pass):

| rung | inst | live | fill ms | reuse ms | probe ms | tiers ms | pick ms | reused? |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| small | 13 | 13 | 15.502 | 0.083 | 14.241 | 0.015 | 0.118 | no |
| 100k | 100 000 | 1 000 | 588.703 | **10.586** | **8.337** | **0.075** | **0.218** | yes |

100k extras: material pack 149.834 ms; host pick hit 82523
(same id as the #657 note). This box is not the #657 box (that
note's 100k probe was 6.123 ms). Host clocks only. Do not invent
a laptop fps.

## Laptop (aduggleby, logged-in)

```
unset QT_QPA_PLATFORM
python3 scripts/run_render_benchmark.py --suite synthetic \
    --instances 1000000 --parts bracket \
    --width 1854 --height 1131 --timing timer_query
```

`--preflight-ms` refuse/clear on this path is the reuse-priced
probe after the size-free key, not this host fill. See
`docs/gpu-1m-interactive-preflight-2026-09-15.md`. This note
does not publish a card fps from this box. The card number of
record is still the 1k-near **319.6 ms / 3.1 fps** (Lead).

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps. STATUS / ROADMAP left to Planner.
