# 1M live-tiers polish — skip the unused allocation fill

Seat 4 (GPU), 2026-09-16. Host path after #797 material zeros.

#797 skipped the unused 1M material `np.zeros` fill. Card-paint
still `np.full`s a 1M `TIER_TRACE` table the compact live
TLAS never fetches. Shipping orbit / paint histogram from the
skip mask and skip that unused allocation fill.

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

- **Skip-mask histogram.** `count_tiers_from_skip(skipped, n)`
  is the same answers as
  `count_tiers(live_tiers_from_skip(skipped, n))` when every
  live instance is `TIER_TRACE`. `live_tiers_from_skip` stays
  the #657 A/B that still `np.full`s the table. Same live
  counts. Skipped allocation fill is unused — compact live
  TLAS never fetches a skipped tier. Row `i` is still
  instance `i`.
- **Shipping card-paint / viewport skip the live-tiers fill.**
  `benchmark_card_paint` and `KenformaGLViewport.instance_tiers`
  skip the unused 1M table at N ≥ 10 000 (brick cache still
  fills; it rewrites live rows). Histogram comes from the
  skip mask. Material pack still defaults live rows to
  `TIER_TRACE`. Same live skip. Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is `2n-1`;
  indexing / iteration refused). Live counts stay numpy-safe.
- **`--suite 1m-livetiers-polish`.** Host A/B: 1M `np.full`
  `TIER_TRACE` fill vs skip-mask histogram; orbit first-fill
  / 15° refill on the no-fill path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-livetiers-polish
python3 scripts/run_render_benchmark.py --suite 1m-livetiers-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-livetiers-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.030 | 0.003 | 68.139 | 52.255 |
| 1M | 1 000 000 | 1 001 | **0.602** | **0.043** | 109.353 | **82.220** |

1M extras: hist refill **0.045** ms; same-key 0.053 ms; compact 2001 nodes; 1 000 000 bytes. Host live-tiers fill **14.13×**. #797's 1M first-fill on this class of box was **125.620 ms**; the no-fill path is **109.353 ms** (fill is not the named clock). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M live-tiers fill **0.602 → 0.043 ms** (14.13×); first-fill **109.353 ms**; 15° refill **82.220 ms** | `--suite 1m-livetiers-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host fill / skip-mask ms are the numbers this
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
  #793 transform-zeros / #797 material-zeros work.
- STATUS / ROADMAP / matrix — Planner.
