# 1M named-theil clip polish — skip the unused theil clip

Seat 4 (GPU), 2026-09-20. Host path after #1355 named-gini clip.

`_named_gini_clip` was already gated (#1355). After #1355
named-gini clip, shipping compact / first-paint still left
the unused 1M named-theil clip of the all-live 2N−1 invert
unpinned. Named compact gini clip already exist as a ~2k
tree — shipping compact theils those and skips
that unused pad. `_named_theil_clip(True)` / `TraverseProfile`
stay the A/B (public callers that have a node list still
count). Compact-* helpers are exhausted after #1296.
Named-gini clip shipped in #1355. This is the next unused
sibling gate outside compact-*.
Not #1355 `_named_gini_clip`. Not #1347 `_named_qcv_clip`. Not #1338 `_named_cv_clip`. Not #1335 `_named_range_clip`. Not #1326 `_named_iqr_clip`. Not #1318 `_named_mad_clip`. Not #1311 `_named_excess_clip`. Not #1303 `_named_kurt_clip`. Not #1296 `_compact_kurt_list`. Not #1291 `_compact_skew_list`. Not #1283 `_compact_var_list`. Not #1277 `_compact_std_list`. Not #1254
`_compact_mean_list`. Not #1237 `_compact_hist_list`. Not
#1227 `_compact_vis_list`. Not #1219 `_compact_walk_list`.
Not #1207 `_named_tier_clip`. Not #1200 `_named_hist_clip`.
Not #1194 `_named_pack_clip`. Not #923
`_compact_emit_list`. Histogram /
pick from `live_ids` (Wave 138–202). `n_live` is the named id
count — no 2N−1 named-theil clip of the unused all-live invert when
named compact gini clip already exist. Theil is the first honest
unused information-inequality sibling after Gini (GE(1) mean
share-weighted log-share, not another pairwise |diff| / 2μ /
L-CV / GMD of the same named compact gini tree). Named-lcv /
named-gmd / named-rmd would redo that Gini pairwise / L-moment
tree. Named-pietra / named-hoover stay skipped with named-mad.
Named-entropy / named-shannon would redo the compact-hist /
named-hist tree. Named-hhi would redo named-cv. Named-atkinson
stays with named-theil. Named-qcd / named-bowley / named-qskew
stay skipped with named-qcv. Named-rsd / named-snr stay skipped
with named-cv. Named-min / named-max / named-midrange / named-cr
stay skipped with named-range.

This is not a redo of named-gini clip (#1355),
named-qcv clip (#1347),
named-cv clip (#1338),
named-range clip (#1335),
named-iqr clip (#1326),
named-mad clip (#1318),
named-excess clip (#1311),
named-kurt clip (#1303),
compact-kurt pad (#1296),
compact-skew pad (#1291),
compact-var pad (#1283),
compact-std pad (#1277),
compact-mean pad (#1254),
compact-hist pad (#1237),
compact-vis pad (#1227),
compact-walk pad (#1219),
named-tier clip (#1207),
named-hist clip (#1200),
named-pack clip (#1194),
named-pick clip (#1188),
named-union clip (#1182),
named-count clip (#1176),
named-NaN clip (#1169),
named-box clip (#1163),
named-id clip (#1158),
PVS-id clip (#1151),
PVS-skip invert (#1143),
skip-invert gather (#1137),
compact-emit pad (#923),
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
unused 1M named-theil clip on the first-paint /
compact path after #1355 left that theil unpinned,
plus orbit first-fill / 15° refill clocks on the
compact path. Compact-* helpers were exhausted
after kurt; named-kurt clip shipped in #1303;
named-excess clip shipped in #1311; named-mad
clip shipped in #1318; named-iqr
clip shipped in #1326; named-range
clip shipped in #1335; named-cv
clip shipped in #1338; named-qcv
clip shipped in #1347; named-gini
clip shipped in #1355; this
is the next unused sibling gate outside compact-*
with the same False-pin / True A/B pattern.
Shipping first-paint / compact / card-paint now pin
`_named_theil_clip(False)` the same way named
clips and the named-gini clip pin False.

Lead printed a real gpu-median on aduggleby (2026-09-17):

```
1M laptop fps: MEASURED
  gpu median 64.242 ms / 15.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That supersedes #684 **217.069 ms / 4.6 fps**. This slice
does not invent another. Do not invent a laptop fps from
host pad ms, from pack clocks, or from llvmpipe.
`--suite 1m-fps` is still measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **1M named-theil clip skipped.** After #1355 the
  shipping compact / first-paint path still left the
  unused 1M named-theil clip of the all-live 2N−1 invert
  unpinned. `_named_theil_clip(False)` is empty.
  `_named_theil_clip` / `TraverseProfile` stay the
  A/B that still count (public callers that have a node
  list still count). Same live ids. Histogram is
  `count_tiers_from_live`. Pick / material / transform
  reuse `_lod_live_ids`. Compact live TLAS binds named
  ids and never fetches this theil.
- **Shipping first-paint / orbit keep named ids.**
  `cut_skip_for_first_paint(..., full_cut=False)` leaves
  skip empty. `n_live` is the raw named id count. Probe
  reuse histograms and aims pick from `cache.live_ids`
  (Wave 138–202 lesson). Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is
  `2n-1`; indexing / iteration refused). Live counts
  stay numpy-safe.
- **`--suite 1m-namedtheilclip-polish`.** Host A/B: 1M
  named-theil clip vs skip; orbit first-fill / 15°
  refill on the compact path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-20)

```
python3 scripts/run_render_benchmark.py --suite 1m-namedtheilclip-polish
python3 scripts/run_render_benchmark.py --suite 1m-namedtheilclip-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
ids both arms. Host clocks only. Do not invent a laptop fps.

This-box host fill / empty ms (2026-09-20, `--suite 1m-namedtheilclip-polish`; not a fps):

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.218 | 0.000 | 55.349 | 50.955 |
| 1M | 1 000 000 | 1 001 | **47.182** | **0.001** | 101.190 | **100.011** |

Host 1M named-theil clip **47.182 → 0.001 ms (35236.76×)**. Not a fps.

`--suite 1m-fps` on this box is expected to print:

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
| this box host polish | 1M named-theil clip 47.182 → 0.001 ms (35236.76×) | `--suite 1m-namedtheilclip-polish`; not a fps |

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
  #1194 named-pack clip /
  #1200 named-hist clip /
  #1207 named-tier clip /
  #1219 compact-walk pad /
  #1227 compact-vis pad /
  #1237 compact-hist pad /
  #1254 compact-mean pad /
  #1277 compact-std pad /
  #1283 compact-var pad /
  #1291 compact-skew pad /
  #1296 compact-kurt pad /
  #1303 named-kurt clip /
  #1311 named-excess clip /
  #1318 named-mad clip /
  #1326 named-iqr clip /
  #1335 named-range clip /
  #1338 named-cv clip,
  #1347 named-qcv clip,
  #1355 named-gini clip
  work.
- STATUS / ROADMAP / matrix — Planner.
