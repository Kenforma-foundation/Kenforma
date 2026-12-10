# 1M interactive card fps polish — compact live TLAS

Seat 4 (GPU), 2026-09-16. Host path after #684.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host vis/q,
from skip clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

## Why the next card millisecond is a 2M-node walk

The 1M paint path already keeps ≤ 1 000 live instances
(`first_paint_lod`, #612) and reuses the skip across probe
sizes (`orbit_select`, #657). The shipping `near` walk still
descends the full 1 999 999-node tiled TLAS and tests
`uLodCut` per node. Live instances after a fitted PVS +
budget are scattered in id-order, so `subtree_culled` rarely
marks a large parent dead. The card then pays a tiled
`sampler2DArray` fetch for a 1k-leaf field.

1k-near (Lead, no live budget) is **319.6 ms / 3.1 fps**.
1M with 1k live is **217.069 ms / 4.6 fps**. The live budget
already helps. The remaining host-visible waste is visits
into dead subtrees the complete-binary / SAH-over-all-N tree
cannot skip.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **`kenforma.gpu.live_tlas`.** SAH TLAS over the live AABBs.
  Leaves keep the original `part_idx`, so transform /
  material / pick ids do not change.
- **Orbit cache.** `HostFillCache.compact` is rebuilt on a
  view-key change (15°) and reused on a pixel of drag.
- **Viewport upload.** When the compact tree exists, the
  bound BVH / `uLodCut` tables are that tree. A 1M emit that
  already declared `sampler2DArray` gets `force_array` (one
  tight layer) so the bind matches. Small-scene 2-D emit is
  unchanged.
- **`--suite 1m-fps-polish`.** Host A/B: shipping full+skip
  walk vs compact walk. Prints vis/q and pack bytes. Prints
  `1M laptop fps: UNCHANGED` plus the Lead #684 line. No
  invented fps.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-fps-polish
python3 scripts/run_render_benchmark.py --suite 1m-fps-polish --instances 10000
```

Default N is 1 000 000. Cheap-grid, fitted camera, along-view
walk of five points. Same live leaves both arms. Host clocks
only. Do not invent a laptop fps.

| rung | inst | live | full nodes | compact nodes | full vis/q | compact vis/q | full walk ms | compact walk ms | SAH ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 19 999 | 1 999 | **113.0** | **24.2** | 1.809 | 0.332 | 41.419 |
| 1M | 1 000 000 | 1 001 | 1 999 999 | 2 001 | **600.2** | **41.4** | 10.656 | 0.727 | 350.067 |

1M extras: cheap-grid build 7113.588 ms; skip 4309.049 ms;
compact pack **3.487 ms / 98.3 KB** (`2d_array`, one layer).
1M host vis/q **14.50×** fewer. `--suite 1m-first-paint` on
the same class of box published full-tree **600.2 vis/q**
(#612); this full arm matches that clock.

`--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No
gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M vis/q **600.2 → 41.4** (14.50×) | `--suite 1m-fps-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host vis/q is the number this slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Host pick / box-select on the live AABB slice
  (`docs/gpu-pick-orbit-polish-2026-09-16.md`).
- STATUS / ROADMAP / matrix — Planner.
