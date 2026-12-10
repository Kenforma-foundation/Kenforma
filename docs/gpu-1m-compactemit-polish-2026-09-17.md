# 1M compact-emit polish — skip the unused all-live 2N−1 GLSL fetch

Seat 4 (GPU), 2026-09-17. Host path after #917 compact-BVH pad.

#917 skipped the unused 1M compact-BVH of the all-live 2N−1
BVH-tex. Shipping orbit skip is empty. Card-paint still
emitted an 8-layer `sampler2DArray` fetch of that unused
invert before the used pack. Named compact nodes already
exist — shipping compact emits fetch for those live nodes
and skips that unused pad.
`_compact_emit_list(True)` / `node_fetch_glsl` /
`lod_cut_fetch_glsl` stay the A/B
(public callers that have a node count still emit). Histogram /
pick from `live_ids` (Wave 138–144). `n_live` is the named id
count — no 8-layer fetch of an empty cache skip.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host fill ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Compact-emit pad skipped.** After #917 the shipping
  cache skip is empty. `_compact_emit_list` of that unused
  invert is an 8-layer `sampler2DArray` fetch of every node.
  `_compact_emit_list(False, n_nodes)` is empty.
  `_compact_emit_list` / `node_fetch_glsl` /
  `lod_cut_fetch_glsl` stay the A/B
  that still emits (public node count). Same live ids.
  Histogram is `count_tiers_from_live`. Pick / material /
  transform reuse `_lod_live_ids`. Compact live TLAS emits
  fetch for named live nodes and never fetches
  the all-live pad.
- **Shipping first-paint / orbit keep named ids.**
  `cut_skip_for_first_paint(..., full_cut=False)` leaves
  skip empty. `n_live` is `live_count_from_ids`. Probe
  reuse histograms and aims pick from `cache.live_ids`
  (Wave 138–144 lesson). Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-compactemit-polish`.** Host A/B: 1M compact-emit
  pad vs skip; orbit first-fill / 15° refill on the
  no-pad path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-17)

```
python3 scripts/run_render_benchmark.py --suite 1m-compactemit-polish
python3 scripts/run_render_benchmark.py --suite 1m-compactemit-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-compactemit-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.019 | 0.001 | 87.624 | 58.679 |
| 1M | 1 000 000 | 1 001 | **0.030** | **0.001** | 103.693 | **107.722** |

1M extras: hist refill **0.003** ms; same-key 0.069 ms; compact 2001 nodes; 1 574 chars. Host compact-emit pad **0.030 → 0.001 ms (32.80×)**. Fill is the named clock. Not a fps.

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
| this box host polish | 1M compact-emit pad 0.030 → 0.001 ms (32.80×) | `--suite 1m-compactemit-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host fill / empty ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column /
  #750 first-of-gather / #758 PVS-centre / #767 material /
  #775 transform / #779 TIER_SKIP / #785 NO_SHAPE /
  #793 transform-zeros / #797 material-zeros /
  #804 live-tiers / #809 gate-reason / #818 near-pin /
  #823 leaf-r2 / #829 leaf-id / #835 parts / #842 NaN-seen /
  #848 live-id / #853 pack-id / #860 pin remask /
  #865 PVS-visible invert / #871 budget remask /
  #878 PVS skip fill / #884 live-skip fill /
  #889 empty-skip invert / #895 compact-id list /
  #901 compact-box list / #908 compact-SAH pad /
  #912 compact-cut pad / #917 compact-BVH pad work.
- STATUS / ROADMAP / matrix — Planner.
