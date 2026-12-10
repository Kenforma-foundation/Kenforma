# 1M box polish — skip the unused first-of gather

Seat 4 (GPU), 2026-09-16. Host path after #746 leaf.

#746 skipped the unused 2M parent AABB / topology columns.
The 1M leaf bind still paid a first-of gather: allocate two
`(N, 3)` NaN columns and scatter the same id-ordered leaf
rows the bind already holds. Shipping orbit / paint gate,
rank, and pin from those rows.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host box ms,
from gather clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Id-ordered leaf boxes.** `TlasWalkIndex.from_leaves`
  marks `id_ordered_leaves`. `instance_boxes_from_index`
  reuses `leaf_min` / `leaf_max` when those rows already sit
  at instance id. `gather=True` stays the A/B that still
  allocates NaN columns and scatters. Same answers. Missing
  ids stay NaN on the gather path.
- **Shipping bind reuses the leaf rows.** `HostFillCache.bind`
  sets `cache.boxes` to `leaf.mins` / `leaf.maxs` when a
  `leaf_pack` is present. `cut_skip_for_first_paint` does the
  same when `boxes` is omitted. A full `grid_pack` still
  gathers. Same live skip. Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is `2n-1`;
  indexing / iteration refused). Live counts stay numpy-safe.
- **`--suite 1m-box-polish`.** Host A/B: first-of gather vs
  leaf reuse; orbit first-fill / 15° refill on the reuse
  path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-box-polish
python3 scripts/run_render_benchmark.py --suite 1m-box-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-box-polish` print from
this box. Not a fps.

| rung | inst | live | gather | reuse | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 1.136 | 0.025 | 50.013 | 50.356 |
| 1M | 1 000 000 | 1 001 | **153.187** | **0.172** | 134.446 | **130.266** |

1M extras: same-key 0.058 ms; compact 2001 nodes. Host gather
**891.31×**. #746's 1M first-fill on this class of box was
**298.183 ms**; the reuse path is **134.446 ms**. `--suite
1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No
llvmpipe figure.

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
| this box host polish | 1M gather **153.187 → 0.172 ms** (891.31×); first-fill **134.446 ms**; 15° refill **130.266 ms** | `--suite 1m-box-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host gather / reuse ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column work.
- STATUS / ROADMAP / matrix — Planner.
