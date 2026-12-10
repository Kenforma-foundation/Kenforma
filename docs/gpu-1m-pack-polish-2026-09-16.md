# 1M pack polish — skip the unused Python node walk

Seat 4 (GPU), 2026-09-16. Host path after #729 bind.

#729 skipped the unused 2M-node Python post-order. The 1M bind
still walked 2M Python `BVHNode` objects to gather left / right
/ part_idx / leaf AABBs, then packed parent / reachable / layer
columns the compact-TLAS refill does not upload.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host pack ms,
from bind clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Numpy cheap-grid pack.** `first_paint_grid_pack` is the
  complete-binary TLAS as left / right / part_idx / AABB
  columns. `first_paint_grid_nodes` keeps that pack on the
  returned list. Same tree as before.
- **`TlasWalkIndex.from_arrays`.** Bind from those columns.
  No `fromiter`, no 1M Python bbox gather. `lean=True`
  skips the unused parent / reachable / layer pack. Query
  methods still work — they fill those columns on first use.
- **Shipping bind is lean.** `HostFillCache.bind` uses the
  pack when present, else `from_nodes(..., lean=True)`.
  Same live skip. Same compact ~2k lod buffer.
- **`--suite 1m-pack-polish`.** Host A/B: Python `from_nodes`
  walk vs `from_arrays`; orbit first-fill / 15° refill on
  the pack path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-pack-polish
python3 scripts/run_render_benchmark.py --suite 1m-pack-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

| rung | inst | live | bind py | bind pack | pack | grid | first | refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 7.629 | 0.462 | 12.619 | 37.385 | 53.488 | 61.676 |
| 1M | 1 000 000 | 1 001 | **837.816** | **57.758** | 1267.759 | 6381.123 | 312.052 | **154.878** |

1M extras: same-key 0.077 ms; compact 2001 nodes. Host bind
**14.51×**. #729's 1M bind-root on this class of box was
**848.480 ms**; the pack path is **57.758 ms**. Orbit first-fill
is **312.052 ms** because bind is now the pack. `--suite 1m-fps`
on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe
figure.

`--suite 1m-fps` on this box:

```
1M laptop fps: REFUSE
  reason: no_gl
```

No gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M bind **837.816 → 57.758 ms** (14.51×); 15° refill **154.878 ms** | `--suite 1m-pack-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host pack / bind ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
