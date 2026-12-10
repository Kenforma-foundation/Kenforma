# 1M named-hist clip polish — skip the unused clip

Seat 4 (GPU), 2026-09-19. Host path after #1194 named-pack clip.

`_compact_bvh_list` was already gated (#917). After #1194
named-pack clip, shipping card-paint still boolean-mask
counted those named live ids when they are already in
`[0, n)`. Budget + pin already hold the live set —
shipping histogram reuses the raw count and skips that
unused clip. `_named_hist_clip(True)` / `live_count_from_ids`
stay the A/B (public callers that need a dirty-id count
still clip). Not #1194 `_named_pack_clip`. Not #1188
`_named_pick_clip`. Not #1176 `_named_count_clip`. Not #917
`_compact_bvh_list`. Histogram / pick from `live_ids`
(Wave 138–189). `n_live` is the named id count — no 1M
`(ids >= 0) & (ids < n)` count of the named live ids when
those ids are already in range.

This is not a redo of named-pack clip (#1194),
named-pick clip (#1188),
named-union clip (#1182),
named-count clip (#1176),
named-NaN clip (#1169),
named-box clip (#1163),
named-id clip (#1158),
PVS-id clip (#1151),
PVS-skip invert (#1143),
skip-invert gather (#1137),
compact-BVH pad (#917),
compact-cut pad (#912),
compact-SAH pad (#908),
compact-box list (#901),
compact-id list (#895),
NaN-seen (#842),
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
unused 1M named-hist clip on the first-paint /
card-paint histogram when named live ids are
already in `[0, n)`, plus orbit first-fill /
15° refill clocks on the compact path.

Lead printed a real gpu-median on aduggleby (2026-09-17):

```
1M laptop fps: MEASURED
  gpu median 64.242 ms / 15.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That supersedes #684 **217.069 ms / 4.6 fps**. This slice
does not invent another. Do not invent a laptop fps from
host clip ms, from pack clocks, or from llvmpipe.
`--suite 1m-fps` is still measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **1M named-hist clip skipped.** After #1194 the
  shipping card-paint histogram still boolean-mask counted
  those named live ids when they are already in
  `[0, n)`. `_named_hist_clip(False)` is zero.
  `_named_hist_clip` / `live_count_from_ids` stay the
  A/B that still count (public callers that need a dirty-id
  count still clip). Same live ids. Histogram is
  `count_tiers_from_live`. Pick / material / transform
  reuse `_lod_live_ids`. Compact live TLAS binds named
  ids and never fetches this clip.
- **Shipping first-paint / orbit keep named ids.**
  `cut_skip_for_first_paint(..., full_cut=False)` leaves
  skip empty. `n_live` is the raw named id count. Probe
  reuse histograms and aims pick from `cache.live_ids`
  (Wave 138–189 lesson). Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-namedhistclip-polish`.** Host A/B: 1M
  named-hist clip vs skip; orbit first-fill / 15°
  refill on the compact path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-19)

```
python3 scripts/run_render_benchmark.py --suite 1m-namedhistclip-polish
python3 scripts/run_render_benchmark.py --suite 1m-namedhistclip-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-namedhistclip-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.030 | 0.000 | 60.948 | 56.276 |
| 1M | 1 000 000 | 1 001 | **1.559** | **0.001** | 95.852 | **102.545** |

1M extras: namedhistclip refill **0.002** ms; same-key 0.076 ms; compact 2001 nodes; 1 000 000 namedhistclip slots. Host 1M named-hist clip **1.559 → 0.001 ms (2670.10×)**. Fill is the named clock. Not a fps.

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
| this box host polish | 1M named-hist clip 1.559 → 0.001 ms | `--suite 1m-namedhistclip-polish`; not a fps |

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
  #1137 skip-invert gather /
  #1143 PVS-skip invert /
  #1151 PVS-id clip /
  #1158 named-id clip /
  #1163 named-box clip /
  #1169 named-NaN clip /
  #1176 named-count clip /
  #1182 named-union clip /
  #1188 named-pick clip /
  #1194 named-pack clip
  work.
- STATUS / ROADMAP / matrix — Planner.
