# Pick / orbit polish — live AABB slice after #694

Seat 4 (GPU), 2026-09-16. Host path after compact live TLAS.

#694 shipped a SAH TLAS over the 1k live-budget AABBs and
bound that ~2k-node table. Host pick and box-select still
scanned the full N-long skip mask on every click / rubber-band.
That scan is not a card fps. This slice caches the live AABB
slice the orbit refill already paid.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host pick ms,
from box-id clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Live AABB slice.** `HostFillCache.live_ids` / `live_mins` /
  `live_maxs` are gathered once on a view-key refill. Same live
  union as the skip mask.
- **Host pick.** `pick_instance_along_ray(..., cache=)` slabs the
  sliced boxes. Viewport `pick_instance_host` uses that path.
  Same hit as the N-long scan.
- **Box-select.** `_box_targets` iterates the live ids, not every
  instance. Hidden / undrawn still drop.
- **`--suite pick-orbit-polish`.** Host A/B: skip-scan pick /
  box-ids vs the live slice. Prints `1M laptop fps: UNCHANGED`.
  No invented fps.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number.

## Refused with evidence (this box)

A compact-TLAS *Python* walk of the same live boxes (stack +
per-node slab) was **slower** than the sliced 1k numpy test
(100k: walk **0.389 ms** vs cached **0.028 ms**; same hit).
That walk is not shipped.

Vectorizing `apply_live_budget` on a 1M PVS mask was
**203.933 → 192.116 ms** (same live set, ~6 % of a 4.5 s
fill). Not enough to retune the budget path, and not a
reason to touch `DEFAULT_COH_BUDGET` / 4 px / grid-8.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite pick-orbit-polish
python3 scripts/run_render_benchmark.py --suite pick-orbit-polish --instances 10000
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
leaves both arms. Host clocks only. Do not invent a laptop fps.

| rung | inst | live | pick scan ms | pick live ms | box scan ms | box live ms |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.058 | 0.033 | 0.163 | 0.003 |
| 1M | 1 000 000 | 1 001 | **0.256** | **0.031** | **15.568** | **0.013** |

1M host pick **8.21×**; box-ids **1197.92×**. Fill 4428.820 ms
(skip + compact SAH; not this slice). Same hit both arms
(937477). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`.
No gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M pick **0.256 → 0.031 ms** (8.21×); box-ids **15.568 → 0.013 ms** (1197.92×) | `--suite pick-orbit-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host pick / box-id ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Compact-TLAS Python pick (measured slower; refused).
- STATUS / ROADMAP / matrix — Planner.
