# 1M grid polish — skip the unused Python node list

Seat 4 (GPU), 2026-09-16. Host path after #734 pack.

#734 skipped the unused 2M-node Python walk on bind. The 1M
cheap-grid still materialised 2M Python `BVHNode` objects the
orbit / paint path no longer indexes, and reduced parent AABBs
one internal at a time (~1M Python iterations).

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host grid ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Numpy layer AABB reduce.** `first_paint_grid_pack` reduces
  parent boxes by complete-binary layer. Same tree as the
  scalar loop (`layer_reduce=False` stays the A/B reference).
- **Pack-only handle.** `first_paint_grid` is the cheap-grid
  without a 2M Python `BVHNode` list. `len` is the node
  count. `grid_pack` is the numpy columns the bind already
  uses. Indexing / iteration are refused.
- **Shipping orbit / paint use the handle.** At
  N ≥ 10 000, `benchmark_card_paint` / orbit-select /
  pick-orbit-polish bind `_cheap_grid_for_host` →
  `first_paint_grid`. Same live skip. Same compact ~2k lod
  buffer.
- **`--suite 1m-grid-polish`.** Host A/B: scalar pack vs
  layered pack; Python `first_paint_grid_nodes` vs pack-only
  handle; orbit first-fill / 15° refill on the handle.
  Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-grid-polish
python3 scripts/run_render_benchmark.py --suite 1m-grid-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-grid-polish` print from
this box. Not a fps.

| rung | inst | live | pack scalar | pack layer | grid py | grid pack | first | refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 13.613 | 1.771 | 31.856 | 1.767 | 60.249 | 69.485 |
| 1M | 1 000 000 | 1 001 | **1395.272** | **211.429** | **5752.943** | **213.486** | 262.033 | **145.087** |

1M extras: same-key 0.085 ms; compact 2001 nodes. Host pack
**6.60×**. Host grid **26.95×**. #734's 1M bind-pack on this
class of box was **57.758 ms**; the unused Python grid was
**6381.123 ms**. `--suite 1m-fps` on this box: `REFUSE` /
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
| this box host polish | 1M pack **1395.272 → 211.429 ms** (6.60×); grid **5752.943 → 213.486 ms** (26.95×); 15° refill **145.087 ms** | `--suite 1m-grid-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host pack / grid ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
