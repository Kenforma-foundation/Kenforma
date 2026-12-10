# 1M transform polish — skip the unused texel scatter

Seat 4 (GPU), 2026-09-16. Host path after #767 material.

#767 skipped the unused 1M material texel scatter. Card-paint still
walked every instance into the transform table the compact live
TLAS never fetches. Shipping orbit / paint write live rows and
leave `NO_SHAPE` on the rest.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host transform ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Live-only transform pack.** `pack_transforms(..., skipped=)`
  writes live rows and leaves `NO_SHAPE` on the rest. A single
  `(rot, offset, shape_index)` entry broadcasts onto live
  rows. `scatter=True` stays the A/B that still walks every
  instance. Same live answers. Skipped transform is unused —
  compact live TLAS never fetches it. Row `i` is still instance
  `i`.
- **Shipping card-paint / viewport use the live pack.**
  `benchmark_card_paint` and `KenformaGLViewport._transform_rows`
  pass the orbit skip at N ≥ 10 000. Uniform pending rows (the
  1M cheap-grid identity) skip the unused 1M list walk. Paint
  fills the skip before the transform upload so the live set
  is known. Same live skip. Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is `2n-1`;
  indexing / iteration refused). Live counts stay numpy-safe.
- **`--suite 1m-xform-polish`.** Host A/B: 1M Python texel
  scatter vs live-only write; orbit first-fill / 15° refill on
  the live-pack path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-xform-polish
python3 scripts/run_render_benchmark.py --suite 1m-xform-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-xform-polish` print from
this box. Not a fps.

| rung | inst | live | scatter | live-pack | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 31.211 | 12.391 | 54.220 | 53.336 |
| 1M | 1 000 000 | 1 001 | **2516.847** | **47.353** | 102.305 | **88.633** |

1M extras: pack refill **56.459** ms; same-key 0.066 ms; compact 2001 nodes; 67.1 MB. Host transform **53.15×**. #767's 1M first-fill on this class of box was **98.042 ms**; the live-pack path is **102.305 ms** (fill is not the named clock). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M transform **2516.847 → 47.353 ms** (53.15×); first-fill **102.305 ms**; 15° refill **88.633 ms** | `--suite 1m-xform-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host transform / live-pack ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column /
  #750 first-of-gather / #758 PVS-centre / #767 material work.
- STATUS / ROADMAP / matrix — Planner.
