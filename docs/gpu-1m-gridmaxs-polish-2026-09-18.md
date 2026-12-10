# 1M cheap-grid maxs polish — skip the unused maxs add temps

Seat 4 (GPU), 2026-09-18. Host path after #969 cheap-grid tile /
repeat temps.

#969 skipped the unused 1M cheap-grid tile / repeat temps.
Shipping cheap-grid still materialized per-column mins+2h
temps bind never keeps. Named 2*half already exists —
shipping writes maxs via in-place add and skips that unused
pad. `_leaf_maxs_list(True)` / `_write_leaf_mins_maxs`
stay the A/B (public callers that want the temps still
allocate). Histogram / pick from `live_ids` (Wave
138–152). `n_live` is the named id count — no 1M
per-column mins+2h copies of unused lattice extents.

This is not a redo of cheap-grid tile (#969), cheap-grid
ijm (#963), cheap-grid root (#957), cheap-grid xyz (#949),
compact-hist (#943), compact-vis (#935), or compact-walk
(#930). Those pads stay skipped. This slice is the unused
cheap-grid maxs add temps, plus orbit first-fill / 15°
refill clocks on the no-temp path.

Lead printed a real gpu-median on aduggleby (2026-09-17):

```
1M laptop fps: MEASURED
  gpu median 64.242 ms / 15.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That supersedes #684 **217.069 ms / 4.6 fps**. This slice
does not invent another. Do not invent a laptop fps from
host fill ms, from pack clocks, or from llvmpipe.
`--suite 1m-fps` is still measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Cheap-grid maxs add temps skipped.** After #969 the
  shipping leaf pack still allocated per-column mins+2h
  copies bind never keeps. `_leaf_maxs_list(False, mins)`
  is empty. `_leaf_maxs_list` / `_write_leaf_mins_maxs`
  stay the A/B that still allocates (public temps).
  Same live ids. Histogram is `count_tiers_from_live`.
  Pick / material / transform reuse `_lod_live_ids`.
  Compact live TLAS binds named mins/maxs and never
  fetches the unused maxs-add pad.
- **Shipping first-paint / orbit keep named ids.**
  `cut_skip_for_first_paint(..., full_cut=False)` leaves
  skip empty. `n_live` is `live_count_from_ids`. Probe
  reuse histograms and aims pick from `cache.live_ids`
  (Wave 138–152 lesson). Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-gridmaxs-polish`.** Host A/B: 1M
  cheap-grid maxs add temps vs skip; orbit first-fill /
  15° refill on the no-temp path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-18)

```
python3 scripts/run_render_benchmark.py --suite 1m-gridmaxs-polish
python3 scripts/run_render_benchmark.py --suite 1m-gridmaxs-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-gridmaxs-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.039 | 0.000 | 73.794 | 63.468 |
| 1M | 1 000 000 | 1 001 | **22.017** | **0.005** | 127.148 | **108.802** |

1M extras: maxs refill **0.002** ms; same-key 0.094 ms; compact 2001 nodes; 3 000 000 maxs slots. Host cheap-grid maxs temps **22.017 → 0.005 ms (4823.09×)**. Fill is the named clock. Not a fps.

`--suite 1m-fps` on this box:

```
1M laptop fps: REFUSE
  reason: no_gl
```

No gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (2026-09-17) | **64.242 ms / 15.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby; supersedes #684 |
| Lead card (#684) | 217.069 ms / 4.6 fps | prior card; superseded |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M cheap-grid maxs temps 22.017 → 0.005 ms (4823.09×) | `--suite 1m-gridmaxs-polish`; not a fps |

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
  #912 compact-cut pad / #917 compact-BVH pad /
  #923 compact-emit pad / #930 compact-walk pad /
  #935 compact-vis pad / #943 compact-hist pad /
  #949 cheap-grid xyz temp / #957 cheap-grid
  leaf-root reduce / #963 cheap-grid ijm
  index temp / #969 cheap-grid tile / repeat
  temp work.
- STATUS / ROADMAP / matrix — Planner.
