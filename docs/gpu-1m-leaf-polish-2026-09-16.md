# 1M leaf polish — skip unused 2M parent columns

Seat 4 (GPU), 2026-09-16. Host path after #739 grid.

#739 skipped the unused 2M Python `BVHNode` list. The 1M
cheap-grid still built 2M unused parent AABB / topology
columns the compact live TLAS does not upload. Shipping
orbit / paint gate, rank, and pin from instance boxes.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host leaf ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Leaf pack.** `first_paint_leaf_pack` is the cheap-grid
  leaf AABBs plus the root union. Same leaves as
  `first_paint_grid_pack` at `n-1 … 2n-2`. No parent AABB
  reduce. No 2M left / right / part_idx.
- **Leaf-only handle.** `first_paint_leaf_grid` is that pack
  without a `grid_pack`. `len` is still `2n-1`. Indexing /
  iteration are refused — card-paint stays unpack-safe.
- **Shipping orbit / paint use the leaf handle.** At
  N ≥ 10 000, `_cheap_grid_for_host` → `first_paint_leaf_grid`.
  `HostFillCache.bind` prefers `TlasWalkIndex.from_leaves`.
  Live counts use `live_count_from_skip` (numpy
  `count_nonzero`). Same live skip. Same compact ~2k lod
  buffer. `cache.rows` is still the compact pack.
- **`--suite 1m-leaf-polish`.** Host A/B: full pack vs leaf
  pack; pack-only handle vs leaf-only handle; orbit first-
  fill / 15° refill on the leaf handle. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-leaf-polish
python3 scripts/run_render_benchmark.py --suite 1m-leaf-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-leaf-polish` print from
this box. Not a fps.

| rung | inst | live | pack full | pack leaf | grid full | grid leaf | first | refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 2.147 | 1.128 | 1.592 | 1.097 | 70.534 | 68.732 |
| 1M | 1 000 000 | 1 001 | **299.458** | **160.165** | **247.326** | **161.323** | 298.183 | **198.103** |

1M extras: same-key 0.096 ms; compact 2001 nodes. Host pack
**1.87×**. Host grid **1.53×**. #739's 1M layered pack on this
class of box was **211.429 ms**; the unused Python grid was
**5752.943 ms**. `--suite 1m-fps` on this box: `REFUSE` /
`no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M pack **299.458 → 160.165 ms** (1.87×); grid **247.326 → 161.323 ms** (1.53×); 15° refill **198.103 ms** | `--suite 1m-leaf-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host leaf / pack ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
