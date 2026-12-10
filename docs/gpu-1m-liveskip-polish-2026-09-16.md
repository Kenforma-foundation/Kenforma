# 1M live-skip polish — skip the unused cache skip fill

Seat 4 (GPU), 2026-09-17. Host path after #878 PVS skip fill.

#878 skipped the unused 1M PVS skip fill.
Card-paint still `np.ones` a 1M live-skip table
compact live TLAS never fetches. Budget + pin
already named the live set — shipping orbit
keeps those ids and skips that unused fill.
`full_cut=True` / `_live_skip_table(True)` stay
the A/B (public cut / dead still need a mask).
Histogram / pick / material / transform reuse
the named ids. `n_live` is the named id count —
no 1M `count_nonzero` of a cache skip.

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

- **Empty live-skip fill.** Budget + pin already hold
  the live set. Shipping orbit (`full_cut=False`) keeps
  those ids and skips the unused 1M `np.ones` + live-id
  write. `_live_skip_table(False, n, ids)` is empty.
  `_live_skip_table` / `full_cut=True` stay the A/B that
  still ones + writes keep ids False (public cut / dead
  / callers that only have the 1M table). Same live ids.
  First-paint never uploads a 1M live-skip column from
  the named set.
- **Shipping first-paint / orbit skip the live-skip fill.**
  `cut_skip_for_first_paint(..., full_cut=False)` passes
  `_live_skip_table(False, n, live_ids)`. `n_live` is
  `live_count_from_ids`. Histogram is
  `count_tiers_from_live`. Pick / material / transform
  reuse `_lod_live_ids`. Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-liveskip-polish`.** Host A/B: 1M live-skip
  fill vs empty; orbit first-fill / 15° refill on the
  no-fill path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-17)

```
python3 scripts/run_render_benchmark.py --suite 1m-liveskip-polish
python3 scripts/run_render_benchmark.py --suite 1m-liveskip-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-liveskip-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.022 | 0.001 | 59.626 | 52.874 |
| 1M | 1 000 000 | 1 001 | **0.060** | **0.001** | 85.247 | **84.151** |

1M extras: hist refill **0.001** ms; same-key 0.048 ms; compact 2001 nodes; 1 000 000 bytes. Host live-skip fill **0.060 → 0.001 ms (62.52×)**. Fill is the named clock. Not a fps.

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
| this box host polish | 1M live-skip fill 0.060 → 0.001 ms | `--suite 1m-liveskip-polish`; not a fps |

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
  #878 PVS skip fill work.
- STATUS / ROADMAP / matrix — Planner.
