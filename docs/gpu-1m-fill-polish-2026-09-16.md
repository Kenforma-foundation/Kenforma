# 1M first-paint / refill host polish after #694 / #702

Seat 4 (GPU), 2026-09-16. Host path, not a card fps.

#694 shipped a compact live TLAS. #702 cached the live AABB
slice for pick / box-select. The remaining host cost on a 1M
first paint / 15° refill was the bind (Python node walk) and
the full 2N−1 lod pack the viewport no longer uploads.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host fill ms,
from pack bytes, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Boxes from the walk index.** `HostFillCache.bind` gathers
  instance AABBs from `TlasWalkIndex` (first leaf wins). Same
  answers as walking the Python nodes a second time.
- **Vectorized host gate / live budget.** PVS ids are marked
  in numpy. Reasons stay indexable without a 1M string list.
  Ranking still uses projected AABB size, then instance id.
- **Compact lod pack.** When the compact live TLAS is used,
  `cut_skip_for_orbit` packs that ~2k-node buffer. The
  viewport does not re-pack it.
- **`--suite 1m-fill-polish`.** Host A/B: boxes walk vs index
  gather; full 2N−1 lod pack vs compact pack; orbit first-fill
  vs a 15° refill. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-fill-polish
python3 scripts/run_render_benchmark.py --suite 1m-fill-polish --instances 10000
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
budget both arms. Host clocks only. Do not invent a laptop fps.

| rung | inst | live | boxes walk | boxes index | pack full | pack compact | first fill | 15° refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 4.862 | 1.150 | 1.649 | 0.086 | 71.515 | 56.383 |
| 1M | 1 000 000 | 1 001 | **492.104** | **137.321** | **226.388** | **0.156** | **1895.781** | **426.257** |

1M extras: cheap-grid build 6172.727 ms; index 1363.848 ms;
compact SAH 56.336 ms; same-key 0.089 ms. Host boxes **3.58×**;
lod pack **1454.49×** (33.6 MB → 32.8 KB). `--suite 1m-fps` on
this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M boxes **492.104 → 137.321 ms** (3.58×); lod pack **226.388 → 0.156 ms** (1454.49×); first fill **1895.781 ms**; 15° refill **426.257 ms** | `--suite 1m-fill-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host fill / pack ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
