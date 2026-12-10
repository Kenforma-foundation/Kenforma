# 1M PVS-skip invert polish — skip the unused invert

Seat 4 (GPU), 2026-09-19. Host path after #1137 skip-invert gather.

#1137 skipped the unused 1M skip-invert gather on the
`live_tlas` named-id path. Shipping budget still
`flatnonzero(~skip)` a 1M PVS-skip invert when
lattice-visible ids are already named. Named PVS ids
already hold the visible set — shipping budget reuses
those ids and skips that unused invert.
`_pvs_skip_invert(True)` / `gather=True` stay the A/B
(public callers that only have the skip table still
invert). Not #1137 `_skip_invert_gather`. Not #865
`_pvs_ids_from_skip`. Not #878 `_pvs_skip_table`.
Histogram / pick from `live_ids` (Wave 138–180).
`n_live` is the named id count — no 1M
`flatnonzero(~skip)` of the PVS skip when those ids
are present.

This is not a redo of skip-invert gather (#1137),
PVS-visible invert (#865), PVS skip fill (#878),
empty-skip invert (#889), live-id gather (#848),
walkdist (#1129), walkpack (#1124),
near-pin fill (#818), pin remask (#860),
cheap-grid inverse-perimeter (#1118),
cheap-grid inverse-space-diagonal (#1112),
cheap-grid inverse-area (#1106),
cheap-grid inverse-xyz (#1099),
cheap-grid inverse-root (#1093),
cheap-grid inverse-tile (#1087),
cheap-grid inverse-maxs (#1080),
cheap-grid inverse-mid (#1075),
cheap-grid inverse-volume (#1068),
cheap-grid inverse-span (#1064),
cheap-grid inverse-face-diagonal (#1058),
cheap-grid inverse-face-area (#1050),
cheap-grid inverse-face-perimeter (#1045),
cheap-grid inverse-face-aspect (#1039),
cheap-grid face-aspect (#1033),
cheap-grid face-perimeter (#1027), cheap-grid face-area
(#1021), cheap-grid face-diagonal
(#1015), cheap-grid perimeter (#1010), cheap-grid
space-diagonal (#1002), cheap-grid surface-area (#997),
cheap-grid volume (#992), cheap-grid span (#986),
cheap-grid midpoint (#981), cheap-grid maxs (#973),
cheap-grid tile (#969), cheap-grid ijm (#963),
cheap-grid root (#957), cheap-grid xyz (#949),
compact-hist (#943), compact-vis (#935),
compact-walk (#930), pack (#734), or parent-column
(#746). Those pads stay skipped. This slice is the
unused 1M PVS-skip invert on the `live_tlas`
budget path when lattice-visible ids are already
named, plus orbit first-fill / 15° refill clocks on
the budget path.

Lead printed a real gpu-median on aduggleby (2026-09-17):

```
1M laptop fps: MEASURED
  gpu median 64.242 ms / 15.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That supersedes #684 **217.069 ms / 4.6 fps**. This slice
does not invent another. Do not invent a laptop fps from
host invert ms, from pack clocks, or from llvmpipe.
`--suite 1m-fps` is still measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **1M PVS-skip invert skipped.** After #1137 the
  shipping budget path still inverted a 1M PVS skip
  when lattice-visible ids already named the visible
  set. `_pvs_skip_invert(False)` is empty.
  `_pvs_skip_invert` / `gather=True` stay the A/B
  that still `flatnonzero(~skip)` (public callers that
  only have the table). Same live ids. Histogram is
  `count_tiers_from_live`. Pick / material / transform
  reuse `_lod_live_ids`. Compact live TLAS binds named
  ids and never fetches this invert.
- **Shipping first-paint / orbit keep named ids.**
  `cut_skip_for_first_paint(..., full_cut=False)` leaves
  skip empty. `n_live` is `live_count_from_ids`. Probe
  reuse histograms and aims pick from `cache.live_ids`
  (Wave 138–180 lesson). Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-pvsskipinvert-polish`.** Host A/B: 1M
  PVS-skip invert vs skip; orbit first-fill / 15°
  refill on the budget path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-19)

```
python3 scripts/run_render_benchmark.py --suite 1m-pvsskipinvert-polish
python3 scripts/run_render_benchmark.py --suite 1m-pvsskipinvert-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-pvsskipinvert-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.015 | 0.001 | 56.230 | 52.979 |
| 1M | 1 000 000 | 1 001 | **0.404** | **0.001** | 102.977 | **98.447** |

1M extras: pvsskipinvert refill **0.002** ms; same-key 0.058 ms; compact 2001 nodes; 1 000 000 pvsskipinvert slots. Host 1M PVS-skip invert **0.404 → 0.001 ms (281.13×)**. Fill is the named clock. Not a fps.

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
| this box host polish | 1M PVS-skip invert 0.404 → 0.001 ms (281.13×) | `--suite 1m-pvsskipinvert-polish`; not a fps |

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
  temp / #973 cheap-grid maxs add temp /
  #981 cheap-grid midpoint / centre-add temp /
  #986 cheap-grid span / extent temp /
  #992 cheap-grid volume temp /
  #997 cheap-grid surface-area temp /
  #1002 cheap-grid space-diagonal temp /
  #1010 cheap-grid perimeter temp /
  #1015 cheap-grid face-diagonal temp /
  #1021 cheap-grid face-area temp /
  #1027 cheap-grid face-perimeter temp /
  #1033 cheap-grid face-aspect temp /
  #1039 cheap-grid inverse-face-aspect temp /
  #1045 cheap-grid inverse-face-perimeter temp /
  #1050 cheap-grid inverse-face-area temp /
  #1058 cheap-grid inverse-face-diagonal temp /
  #1064 cheap-grid inverse-span temp /
  #1068 cheap-grid inverse-volume temp /
  #1075 cheap-grid inverse-mid temp /
  #1080 cheap-grid inverse-maxs temp /
  #1087 cheap-grid inverse-tile temp /
  #1093 cheap-grid inverse-root temp /
  #1099 cheap-grid inverse-xyz temp /
  #1106 cheap-grid inverse-area temp /
  #1112 cheap-grid inverse-space-diagonal temp /
  #1118 cheap-grid inverse-perimeter temp /
  #1124 parent / reachable / layer pack /
  #1129 distance walk /
  #1137 skip-invert gather
  work.
- STATUS / ROADMAP / matrix — Planner.
