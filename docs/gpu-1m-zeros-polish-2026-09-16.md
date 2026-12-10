# 1M zeros polish — skip the unused allocation fill

Seat 4 (GPU), 2026-09-16. Host path after #785 NO_SHAPE.

#785 skipped the unused 1M `NO_SHAPE` stamp. Live transform
pack still `np.zeros` the whole 1M table the compact live
TLAS never fetches. Shipping orbit / paint write live rows
and skip that unused allocation fill.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host zeros ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Empty live pack.** `pack_transforms(..., zeros=False)`
  allocates with `np.empty` and writes live rows. `zeros=True`
  stays the #785 A/B that still fills the table. Same live
  answers. Skipped allocation fill is unused — compact live
  TLAS never fetches it. Row `i` is still instance `i`.
- **Shipping card-paint / viewport skip the zeros fill.**
  `benchmark_card_paint` and `KenformaGLViewport._transform_rows`
  pass `zeros=False` at N ≥ 10 000. Same live skip. Same
  compact ~2k lod buffer. `FirstPaintGridHandle` stays
  unpack-safe (`len` is `2n-1`; indexing / iteration refused).
  Live counts stay numpy-safe.
- **`--suite 1m-zeros-polish`.** Host A/B: 1M `np.zeros` fill vs
  empty+live write; orbit first-fill / 15° refill on the
  no-zeros path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-zeros-polish
python3 scripts/run_render_benchmark.py --suite 1m-zeros-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-zeros-polish` print from
this box. Not a fps.

| rung | inst | live | zeros | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 3.608 | 3.466 | 51.806 | 51.179 |
| 1M | 1 000 000 | 1 001 | **3.181** | **3.038** | 95.116 | **81.382** |

1M extras: pack refill **3.252** ms; same-key 0.047 ms; compact 2001 nodes; 67.1 MB. Host zeros fill **1.05×**. #785's 1M first-fill on this class of box was **93.913 ms**; the no-zeros path is **95.116 ms** (fill is not the named clock). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M zeros fill **3.181 → 3.038 ms** (1.05×); first-fill **95.116 ms**; 15° refill **81.382 ms** | `--suite 1m-zeros-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host zeros / empty-pack ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column /
  #750 first-of-gather / #758 PVS-centre / #767 material /
  #775 transform / #779 TIER_SKIP / #785 NO_SHAPE work.
- STATUS / ROADMAP / matrix — Planner.
