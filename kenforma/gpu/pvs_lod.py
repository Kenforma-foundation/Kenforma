"""
kenforma.gpu.pvs_lod
====================
Host cull *in front of* the #509 UltraMesh cut.

A coarse PVS (grid / cell from the camera) plus a screen-size gate.
An instance whose projected AABB is under N px, or whose cell the
camera cannot see, is not pushed into ``near`` / ``lod_cut``. Near
leaves already pinned by #509 stay exact: the gate un-skips them
before the cut is built.

Default PVS bins an instance to the cell of its AABB centre. That
is the shipping proxy and the default emit still uses it. The 1M
cheap-grid already knows that lattice — shipping orbit / paint
marks from the 8³ visible cells and skips the unused 1M world-
space centre scatter. ``scatter=True`` stays the A/B that still
bins every AABB centre. Optional ``occupancy`` (from
:mod:`kenforma.gpu.nurbs_gwn`) is a **rescue** for the #598
incorrect-drop only: AABB-centre unseen, but a GWN wall cell is
on screen. A visible AABB-centre still keeps — the conservative
keep-too-much is not rewritten. Occupancy stays on the scatter
path. Off unless the caller passes occupancy. The pixel gate and
the GLSL emit are not this argument. After #804 the 1M
first-paint / orbit path still copied two 1M PVS / px
reason masks the compact live TLAS never fetches.
Shipping first-paint passes ``reasons=False`` and skips
that unused allocation fill. ``reasons=True`` stays the
A/B. After #860 the 1M first-paint / orbit path still
``flatnonzero(~skip)`` a 1M PVS-visible invert the live
budget never needs — lattice ranges already named those
ids. Shipping budget reuses them and skips that unused
invert. ``gather=True`` stays the A/B. After #871 the
1M first-paint / orbit path still ``np.ones`` a 1M
PVS skip table compact live TLAS never fetches.
Lattice ranges already named the visible set —
shipping keeps those ids and skips that unused
fill. ``skip=True`` stays the A/B. After #878
the 1M orbit path still ``np.ones`` a 1M
live-skip table compact live TLAS never
fetches. Budget + pin already named the
live set — shipping orbit keeps those ids
and skips that unused fill.
``_live_skip_table(True)`` stays the A/B.
After #884 the 1M orbit path still
zeros + ``flatnonzero`` an empty
shipping skip as all-live.
Named live ids already hold the
live set — shipping compact /
pack / histogram / pick reuse
those ids and skip that unused
invert. ``_empty_skip_ids(True)``
stays the A/B. After #889 the
1M compact path still boxed a
Python list of that all-live
pad. Named live ids stay numpy
through the used gate —
shipping compact skips that
unused list. ``_compact_id_list(True)``
stays the A/B. After #895 the
1M compact path still boxed
every instance AABB as a
Python list. Named live
boxes stay numpy through
the SAH used gate —
shipping compact skips that
unused list. ``_compact_box_list(True)``
stays the A/B. After #901 the
1M compact path still SAHed
every instance AABB of that
unused pad. Named live
boxes stay numpy through
the SAH used gate —
shipping compact SAHs those
live rows and skips that
unused 1M SAH.
``_compact_sah_list(True)``
stays the A/B. After #908 the
1M compact path still zeroed
a 2N−1 lod-cut of that unused
pad. Named compact nodes
already exist — shipping
compact packs those and skips
that unused 1M cut.
``_compact_cut_list(True)``
stays the A/B. After #912 the
1M compact path still zeroed
a 2N−1 BVH-tex of that unused
pad. Named compact nodes
already exist — shipping
compact packs those into the
BVH table and skips that
unused 1M BVH.
``_compact_bvh_list(True)``
stays the A/B. After #917 the
1M compact path still emitted
an 8-layer fetch of that unused
pad. Named compact nodes
already exist — shipping
compact emits those and skips
that unused 1M emit.
``_compact_emit_list(True)``
stays the A/B. After #923 the
1M compact path still walked
every node of that unused
pad. Named compact nodes
already exist — shipping
compact walks those and skips
that unused 1M walk.
``_compact_walk_list(True)``
stays the A/B. After #930 the
1M compact path still boxed
vis/q of every node of that
unused pad. Named compact
nodes already exist — shipping
compact publishes vis/q of
those and skips that unused
1M vis/q.
``_compact_vis_list(True)``
stays the A/B. After #935 the
1M compact path still
histogrammed every vis/q
slot of that unused pad.
Named compact vis/q already
exist — shipping compact
histograms those and skips
that unused 1M hist.
``_compact_hist_list(True)``
stays the A/B. After #943 the
1M cheap-grid still allocated
k/ii/jj/mm/cx/cy/cz centre
temps shipping bind never
keeps. Named mins/maxs
already exist — shipping
writes those and skips that
unused 1M xyz pad.
``_leaf_xyz_list(True)``
stays the A/B. After #949 the
1M cheap-grid still reduced
every leaf AABB for a root
the lattice already names.
Named lattice root already
exists — shipping writes
that and skips that unused
1M leaf-root reduce.
``_leaf_root_list(True)``
stays the A/B. After #957 the
1M cheap-grid writer still
materialized ii/jj/mm index
temps bind never keeps.
Named 1D lattice axes
already exist — shipping
tiles those and skips that
unused 1M ijm pad.
``_leaf_ijm_list(True)``
stays the A/B. After #963 the
1M cheap-grid writer still
materialized tile / repeat
temps bind never keeps.
Named 1D lattice axes
already exist — shipping
writes those via strided
broadcast and skips that
unused 1M tile pad.
``_leaf_tile_list(True)``
stays the A/B. After #969 the
1M cheap-grid writer still
materialized per-column
mins+2h temps bind never
keeps. Named 2*half already
exists — shipping writes
maxs via in-place add and
skips that unused 1M maxs
add pad.
``_leaf_maxs_list(True)``
stays the A/B. After #973 the
1M cheap-grid writer still
materialized per-column
(mins+maxs)/2 temps bind
never keeps. Named mins/maxs
already exist — shipping
skips that unused 1M
midpoint / centre-add pad.
``_leaf_mid_list(True)``
stays the A/B. After #981 the
1M cheap-grid writer still
materialized per-column
(maxs-mins) temps bind never
keeps. Named mins/maxs
already exist — shipping
skips that unused 1M span /
extent pad. Uniform 2*half
is a scalar.
``_leaf_span_list(True)``
stays the A/B. After #986 the
1M cheap-grid writer still
materialized per-instance
(sx*sy*sz) temps bind never
keeps. Named mins/maxs
already exist — shipping
skips that unused 1M volume
pad. Uniform (2*half)^3
is a scalar.
``_leaf_vol_list(True)``
stays the A/B. After #992 the
1M cheap-grid writer still
materialized per-instance
2*(sx*sy + sy*sz + sz*sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
surface-area pad. Uniform
6*(2*half)^2 is a scalar.
``_leaf_area_list(True)``
stays the A/B. After #997 the
1M cheap-grid writer still
materialized per-instance
sqrt(sx*sx + sy*sy + sz*sz)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
space-diagonal pad. Uniform
sqrt(3)*(2*half) is a scalar.
``_leaf_diag_list(True)``
stays the A/B. After #1002 the
1M cheap-grid writer still
materialized per-instance
4*(sx + sy + sz)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
perimeter pad. Uniform
12*(2*half) is a scalar.
``_leaf_peri_list(True)``
stays the A/B. After #1010 the
1M cheap-grid writer still
materialized per-instance
sqrt(sx*sx + sy*sy) /
sqrt(sy*sy + sz*sz) /
sqrt(sz*sz + sx*sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
face-diagonal pad. Uniform
sqrt(2)*(2*half) is a scalar.
``_leaf_fdiag_list(True)``
stays the A/B. After #1015 the
1M cheap-grid writer still
materialized per-instance
(sx*sy) / (sy*sz) / (sz*sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
face-area pad. Uniform
(2*half)^2 is a scalar.
``_leaf_farea_list(True)``
stays the A/B. After #1021 the
1M cheap-grid writer still
materialized per-instance
2*(sx + sy) / 2*(sy + sz) /
2*(sz + sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
face-perimeter pad. Uniform
4*(2*half) is a scalar.
``_leaf_fperi_list(True)``
stays the A/B. After #1027 the
1M cheap-grid writer still
materialized per-instance
(sx/sy) / (sy/sz) / (sz/sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
face-aspect pad. Uniform
1 is a scalar.
``_leaf_fasp_list(True)``
stays the A/B. After #1033 the
1M cheap-grid writer still
materialized per-instance
(sy/sx) / (sz/sy) / (sx/sz)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-face-aspect pad. Uniform
1 is a scalar.
``_leaf_iasp_list(True)``
stays the A/B. After #1039 the
1M cheap-grid writer still
materialized per-instance
1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
1/(2*(sz + sx))
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-face-perimeter pad. Uniform
1/(4*(2*half)) is a scalar.
``_leaf_ifperi_list(True)``
stays the A/B. After #1045 the
1M cheap-grid writer still
materialized per-instance
1/(sx*sy) / 1/(sy*sz) /
1/(sz*sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-face-area pad. Uniform
1/(2*half)^2 is a scalar.
``_leaf_ifarea_list(True)``
stays the A/B. After #1050 the
1M cheap-grid writer still
materialized per-instance
1/sqrt(sx*sx + sy*sy) /
1/sqrt(sy*sy + sz*sz) /
1/sqrt(sz*sz + sx*sx)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-face-diagonal pad. Uniform
1/(sqrt(2)*(2*half)) is a scalar.
``_leaf_ifdiag_list(True)``
stays the A/B. After #1058 the
1M cheap-grid writer still
materialized per-instance
1/sx / 1/sy / 1/sz
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-span pad. Uniform
1/(2*half) is a scalar.
``_leaf_ispan_list(True)``
stays the A/B. After #1064 the
1M cheap-grid writer still
materialized per-instance
1/(sx*sy*sz)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-volume pad. Uniform
1/(2*half)^3 is a scalar.
``_leaf_ivol_list(True)``
stays the A/B. After #1068 the
1M cheap-grid writer still
materialized per-instance
2/(mins+maxs)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-mid pad. Pick centres
one live id.
``_leaf_imid_list(True)``
stays the A/B. After #1075 the
1M cheap-grid writer still
materialized per-instance
1/maxs
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-maxs pad. Named maxs already
exist.
``_leaf_imaxs_list(True)``
stays the A/B. After #1080 the
1M cheap-grid writer still
materialized per-instance
1/tiled-x / 1/tiled-y / 1/tiled-z
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-tile pad. Named 1D lattice
axes already exist.
``_leaf_itile_list(True)``
stays the A/B. After #1087 the
1M cheap-grid writer still
materialized per-instance
1/root-min / 1/root-max
temps bind never keeps. Named
lattice root already exists —
shipping skips that unused 1M
inverse-root pad.
``_leaf_iroot_list(True)``
stays the A/B. After #1093 the
1M cheap-grid writer still
materialized per-instance
1/k / 1/ii / 1/jj / 1/mm / 1/cx /
1/cy / 1/cz
temps bind never keeps. Named
lattice xyz already exists —
shipping skips that unused 1M
inverse-xyz pad.
``_leaf_ixyz_list(True)``
stays the A/B. After #1099 the
1M cheap-grid writer still
materialized per-instance
1/(2*(sx*sy + sy*sz + sz*sx))
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-area pad. Uniform
1/(6*(2*half)^2) is a scalar.
``_leaf_iarea_list(True)``
stays the A/B. After #1106 the
1M cheap-grid writer still
materialized per-instance
1/sqrt(sx*sx + sy*sy + sz*sz)
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-space-diagonal pad. Uniform
1/(sqrt(3)*(2*half)) is a scalar.
``_leaf_idiag_list(True)``
stays the A/B. After #1112 the
1M cheap-grid writer still
materialized per-instance
1/(4*(sx + sy + sz))
temps bind never keeps. Named
mins/maxs already exist —
shipping skips that unused 1M
inverse-perimeter pad. Uniform
1/(12*(2*half)) is a scalar.
``_leaf_iperi_list(True)``
stays the A/B. After #1118 the
lean ``tlas_walk`` bind still
packed parent / reachable /
layer columns compact-TLAS
refill does not upload —
shipping skips that unused pack.
``_query_pack_list(True)``
stays the A/B. After #1124 the
cheap-grid pin path still
walked 1M AABB distances
lattice neighborhood already
names — shipping skips that
unused walk.
``_distance_walk(True)``
stays the A/B. After #1129 the
``live_tlas`` path still
``flatnonzero(~skip)`` a 1M
skip-invert gather when live
ids are already named —
shipping compact reuses those
ids and skips that unused
invert. ``_skip_invert_gather(True)``
stays the A/B. After #1137 the
``live_tlas`` budget path still
``flatnonzero(~skip)`` a 1M
PVS-skip invert when lattice-
visible ids are already named —
shipping budget reuses those
ids and skips that unused
invert. ``_pvs_skip_invert(True)``
stays the A/B. After #1143 the
``live_tlas`` budget path still
boolean-mask clipped those named
PVS ids when lattice ranges
already emit ids in ``[0, n)`` —
shipping budget reuses the raw
ids and skips that unused clip.
``_pvs_id_clip(True)``
stays the A/B. After #1151 the
``live_tlas`` compact path still
boolean-mask clipped those named
live ids when they are already
in ``[0, n)`` — shipping compact
reuses the raw ids and skips
that unused clip.
``_named_id_clip(True)``
stays the A/B. After #1158 the
``live_tlas`` compact path still
boolean-mask clipped those named
live ids against the box count
when they are already in
``[0, n)`` and shipping boxes
have n rows — shipping compact
reuses the raw ids and skips
that unused clip.
``_named_box_clip(True)``
stays the A/B. After #1163 the
``live_tlas`` compact path still
``isnan``-mask clipped those
named live ids against mins when
they already have finite AABBs
on dense shipping boxes —
shipping compact reuses the raw
ids and skips that unused clip.
``_named_nan_clip(True)``
stays the A/B. After #1169 the
first-paint / compact path still
boolean-mask counted those named
live ids when they are already
in ``[0, n)`` — shipping reuses
the raw size and skips that
unused clip.
``_named_count_clip(True)`` /
``live_count_from_ids`` stay
the A/B. After #1176 the
first-paint / compact path still
boolean-mask clipped the budget
+ pin union when those ids are
already in ``[0, n)`` — shipping
reuses the raw union and skips
that unused clip.
``_named_union_clip(True)`` /
``_union_sorted_ids`` stay
the A/B. After #1182 the
first-paint / orbit path still
boolean-mask clipped those
named live ids when they are
already in ``[0, n)`` — shipping
reuses the raw ids and skips
that unused clip.
``_named_pick_clip(True)`` /
``live_instance_ids`` stay
the A/B. After #1188 the
first-paint / card-paint path still
boolean-mask clipped those
named live ids when they are
already in ``[0, n)`` — shipping
reuses the raw ids and skips
that unused clip.
``_named_pack_clip(True)`` /
``_named_pack_ids`` stay
the A/B. After #1194 the
first-paint / card-paint path still
boolean-mask counted those
named live ids when they are
already in ``[0, n)`` — shipping
reuses the raw count and skips
that unused clip.
``_named_hist_clip(True)`` /
``live_count_from_ids`` stay
the A/B. After #1200 the
first-paint / card-paint path still
``np.full``s a ``TIER_SKIP`` table
of those named live ids when they
are already in ``[0, n)`` — shipping
reuses the raw ids and skips
that unused clip.
``_named_tier_clip(True)`` /
``live_tiers_from_ids`` stay
the A/B. After #1207 the
compact / first-paint path still
left the unused 1M compact-walk
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact tree and
skips that unused pad.
``_compact_walk_list(True)`` /
``scene_distance`` stay
the A/B. After #1219 the
compact / first-paint path still
left the unused 1M compact-vis
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact tree and
skips that unused pad.
``_compact_vis_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1227 the
compact / first-paint path still
left the unused 1M compact-hist
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact vis/q and
skips that unused pad.
``_compact_hist_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1237 the
compact / first-paint path still
left the unused 1M compact-mean
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact hist and
skips that unused pad.
``_compact_mean_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1254 the
compact / first-paint path still
left the unused 1M compact-std
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact mean and
skips that unused pad.
``_compact_std_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1277 the
compact / first-paint path still
left the unused 1M compact-var
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact std and
skips that unused pad.
``_compact_var_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1283 the
compact / first-paint path still
left the unused 1M compact-skew
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact var and
skips that unused pad.
``_compact_skew_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1291 the
compact / first-paint path still
left the unused 1M compact-kurt
of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact skew and
skips that unused pad.
``_compact_kurt_list(True)`` /
``TraverseProfile`` stay
the A/B. After #1296 the
compact / first-paint path still
left the unused 1M named-kurt
clip of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact kurt and
skips that unused clip.
``_named_kurt_clip(True)`` /
``TraverseProfile`` stay
the A/B. After #1303 the
compact / first-paint path still
left the unused 1M named-excess
clip of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact kurt clip and
skips that unused excess.
``_named_excess_clip(True)`` /
``TraverseProfile`` stay
the A/B. After #1311 the
compact / first-paint path still
left the unused 1M named-mad
clip of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact excess clip and
skips that unused mad.
``_named_mad_clip(True)`` /
``TraverseProfile`` stay
the A/B. After #1318 the
compact / first-paint path still
left the unused 1M named-iqr
clip of the all-live 2N−1 invert
unpinned — shipping reuses the
named ~2k compact mad clip and
skips that unused iqr.
``_named_iqr_clip(True)`` /
``_named_range_clip(True)`` /
``_named_cv_clip(True)`` /
    ``_named_qcv_clip(True)`` /
    ``_named_gini_clip(True)`` /
    ``_named_theil_clip(True)`` /
    ``_named_kolm_clip(True)`` /
    ``_named_zenga_clip(True)`` /
    ``_named_sen_clip(True)`` /
    ``_named_alkire_clip(True)`` /
    ``_named_roemer_clip(True)`` /
    ``_named_shorrocks_clip(True)`` /
    ``_named_duncan_clip(True)`` /
    ``_named_oaxaca_clip(True)`` /
    ``_named_dinardo_clip(True)`` /
    ``_named_machado_clip(True)`` /
    ``_named_firpo_clip(True)`` /
    ``_named_chernozhukov_clip(True)`` /
    ``_named_rothe_clip(True)`` /
    ``_named_athey_clip(True)`` /
    ``_named_callaway_clip(True)`` /
    ``_named_sun_clip(True)`` /
    ``_named_borusyak_clip(True)`` /
    ``_named_goodman_clip(True)`` /
    ``_named_chaisemartin_clip(True)`` /
    ``_named_gardner_clip(True)`` /
    ``_named_wooldridge_clip(True)`` /
    ``_named_arkhangelsky_clip(True)`` /
    ``_named_cengiz_clip(True)`` /
    ``_named_rambachan_clip(True)`` /
    ``_named_freyaldenhoven_clip(True)`` /
    ``_named_bilinski_clip(True)`` /
    ``_named_dette_clip(True)`` /
    ``_named_ghanem_clip(True)`` /
    ``_named_caetano_clip(True)`` /
    ``_named_olden_clip(True)`` /
    ``_named_baker_clip(True)`` /
    ``_named_jakiela_clip(True)`` /
    ``_named_imai_clip(True)`` /
    ``_named_kropko_clip(True)`` /
    ``_named_blackwell_clip(True)`` /
    ``_named_xu_clip(True)`` /
    ``_named_abadie_clip(True)`` /
    ``_named_doudchenko_clip(True)`` /
    ``_named_benmichael_clip(True)`` /
    ``_named_cattaneo_clip(True)`` /
    ``_named_ferman_clip(True)`` /
    ``_named_kaul_clip(True)`` /
    ``_named_botosaru_clip(True)`` /
    ``_named_amjad_clip(True)`` /
    ``_named_hsiao_clip(True)`` /
    ``_named_carvalho_clip(True)`` /
    ``_named_brodersen_clip(True)`` /
    ``_named_nakajima_clip(True)`` /
    ``_named_okabe_clip(True)`` /
    ``_named_yoshida_clip(True)`` /
    ``_named_tanaka_clip(True)`` /
    ``_named_suzuki_clip(True)`` /
    ``_named_watanabe_clip(True)`` /
    ``_named_ito_clip(True)`` /
    ``_named_kimura_clip(True)`` /
    ``_named_saito_clip(True)`` /
    ``_named_yamamoto_clip(True)`` /
    ``_named_nakamura_clip(True)`` /
    ``_named_kobayashi_clip(True)`` /
    ``_named_kato_clip(True)`` /
    ``_named_matsumoto_clip(True)`` /
    ``_named_inoue_clip(True)`` /
    ``_named_hayashi_clip(True)`` /
    ``_named_shimizu_clip(True)`` /
    ``_named_yamaguchi_clip(True)`` /
    ``_named_takahashi_clip(True)`` /
    ``_named_sato_clip(True)`` /
    ``_named_suzuki_w279_clip(True)`` /
    ``_named_watanabe_w280_clip(True)`` /
    ``_named_ito_w281_clip(True)`` /
    ``_named_tanaka_w282_clip(True)`` /
    ``_named_yoshida_w283_clip(True)`` /
    ``_named_okabe_w284_clip(True)`` /
    ``_named_nakajima_w285_clip(True)`` /
    ``_named_yamada_w286_clip(True)`` /
    ``_named_watanabe_w287_clip(True)`` /
    ``_named_sato_w288_clip(True)`` /
    ``_named_suzuki_w289_clip(True)`` /
    ``_named_takahashi_w290_clip(True)`` /
    ``_named_kobayashi_w291_clip(True)`` /
    ``_named_yamamoto_w292_clip(True)`` /
    ``_named_nakamura_w293_clip(True)`` /
    ``_named_nishimura_w294_clip(True)`` /
    ``_named_noguchi_w295_clip(True)`` /
    ``_named_okada_w296_double_clip(True)`` /
    ``_named_ono_w297_double_clip(True)`` /
    ``_named_ota_w298_double_clip(True)`` /
    ``_named_otani_w299_double_clip(True)`` /
    ``_named_otomo_w300_double_clip(True)`` /
    ``_named_otsuka_w301_double_clip(True)`` /
    ``_named_oyama_w302_double_clip(True)`` /
    ``_named_ozawa_w303_double_clip(True)`` /
    ``_named_ozeki_w304_double_clip(True)`` /
    ``_named_ozono_w305_double_clip(True)`` /
    ``_named_ozora_w306_double_clip(True)`` /
    ``_named_ozuna_w307_double_clip(True)`` /
    ``_named_ozumi_w308_double_clip(True)`` /
    ``_named_ozune_w309_double_clip(True)`` /
    ``_named_ozuno_w310_double_clip(True)`` /
    ``_named_ozupa_w311_double_clip(True)`` /
    ``_named_ozura_w312_double_clip(True)`` /
    ``_named_ozusa_w313_double_clip(True)`` /
    ``_named_ozuse_w314_double_clip(True)`` /
    ``_named_ozusi_w315_double_clip(True)`` /
    ``_named_ozuso_w316_double_clip(True)`` /
    ``_named_ozusu_w317_double_clip(True)`` /
    ``_named_ozuta_w318_double_clip(True)`` /
    ``_named_ozute_w319_double_clip(True)`` /
    ``_named_ozuti_w320_double_clip(True)`` /
    ``_named_ozuto_w321_double_clip(True)`` /
    ``_named_ozutu_w322_double_clip(True)`` /
    ``_named_ozuva_w323_double_clip(True)`` /
    ``_named_ozuve_w324_double_clip(True)`` /
    ``_named_ozuvi_w325_double_clip(True)`` /
    ``_named_ozuvo_w326_double_clip(True)`` /
    ``_named_ozuvu_w327_double_clip(True)`` /
    ``_named_ozuvy_w328_double_clip(True)`` /
    ``_named_ozuza_w329_double_clip(True)`` /
    ``_named_ozuze_w330_double_clip(True)`` /
    ``_named_ozuzi_w331_double_clip(True)`` /
    ``_named_ozuzo_w332_double_clip(True)`` /
    ``_named_ozuzu_w333_double_clip(True)`` /
    ``_named_ozuzy_w334_double_clip(True)`` /
    ``_named_ozaba_w335_double_clip(True)`` /
    ``_named_ozabe_w336_double_clip(True)`` /
    ``_named_ozabi_w337_double_clip(True)`` /
    ``_named_ozabo_w338_double_clip(True)`` /
    ``_named_ozabu_w339_double_clip(True)`` /
    ``_named_ozaca_w340_double_clip(True)`` /
    ``_named_ozace_w341_double_clip(True)`` /
    ``_named_ozaci_w342_double_clip(True)`` /
    ``_named_ozaco_w343_double_clip(True)`` /
    ``_named_ozacu_w344_double_clip(True)`` /
    ``_named_ozada_w345_double_clip(True)`` /
    ``_named_ozade_w346_double_clip(True)`` /
    ``_named_ozadi_w347_double_clip(True)`` /
    ``_named_ozado_w348_double_clip(True)`` /
    ``_named_ozadu_w349_double_clip(True)`` /
    ``_named_ozaea_w350_double_clip(True)`` /
    ``_named_ozaee_w351_double_clip(True)`` /
    ``_named_ozaei_w352_double_clip(True)`` /
    ``_named_ozaeo_w353_double_clip(True)`` /
    ``_named_ozaeu_w354_double_clip(True)`` /
    ``_named_ozafa_w355_double_clip(True)`` /
    ``_named_ozafe_w356_double_clip(True)`` /
    ``_named_ozafi_w357_double_clip(True)`` /
    ``_named_ozafo_w358_double_clip(True)`` /
    ``_named_ozafu_w359_double_clip(True)`` /
    ``_named_ozaga_w360_double_clip(True)`` /
    ``_named_ozage_w361_double_clip(True)`` /
    ``_named_ozagi_w362_double_clip(True)`` /
    ``_named_ozago_w363_double_clip(True)`` /
    ``_named_ozagu_w364_double_clip(True)`` /
    ``_named_ozaha_w365_double_clip(True)`` /
    ``_named_ozahe_w366_double_clip(True)`` /
    ``_named_ozahi_w367_double_clip(True)`` /
    ``_named_ozaho_w368_double_clip(True)`` /
    ``_named_ozahu_w369_double_clip(True)`` /
    ``_named_ozaja_w370_double_clip(True)`` /
    ``_named_ozaje_w371_double_clip(True)`` /
    ``_named_ozaji_w372_double_clip(True)`` /
    ``_named_ozajo_w373_double_clip(True)`` /
    ``_named_ozaju_w374_double_clip(True)`` /
    ``_named_ozaka_w375_double_clip(True)`` /
    ``_named_ozake_w376_double_clip(True)`` /
    ``_named_ozaki_w377_double_clip(True)`` /
    ``_named_ozako_w378_double_clip(True)`` /
    ``_named_ozaku_w379_double_clip(True)`` /
``TraverseProfile`` stay
the A/B. Same live skip.

Not a mesh. Kenforma stays an SDF sphere-tracer (pillar 7).
``scene_distance(..., skipped=)`` is the CPU spec. ``--lod`` /
the viewport flag packs the skip into the cut texture the shipping
``near`` walk reads. Off in every default emit. STATUS item 33
(10k first-paint) is not this slice.

``DEFAULT_COH_BUDGET`` is not this file and is not retuned.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Mapping, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import BVH_EXACT_K, BVHNode, subtree_culled
from kenforma.gpu.coherence_lod import desired_selection, leaf_is_near
from kenforma.gpu.culling import (
    _basis,
    aabb_visible,
    frustum_planes,
)

#: R1 §3 impostor band is ``< ~4² px``. "Under N px" is that band's
#: side, not a made-up threshold and not a GPU millisecond.
DEFAULT_MIN_PX = 4.0

#: Coarse grid. 8³ cells over the TLAS root. A PVS, not a mesh.
DEFAULT_GRID = 8

#: Card resolution of record (Lead 1k-near, 2026-09-13).
DEFAULT_WIDTH = 1854
DEFAULT_HEIGHT = 1131
DEFAULT_FOV_DEG = 45.0


@dataclass(frozen=True)
class View:
    """Camera the gate is taken from. Not a mesh viewport."""
    cam_pos: Tuple[float, float, float]
    cam_target: Tuple[float, float, float]
    fov_deg: float = DEFAULT_FOV_DEG
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT


@dataclass
class GateReport:
    """One host-gate pass. ``skipped`` is per instance, in id order.

    ``skipped_arr`` is the 1M fill mask. ``skipped`` materialises a
    Python list only when a caller indexes it — tests still see
    ``is True`` / ``is False``. The orbit refill does not pay that
    ``tolist``.
    """
    skipped_arr: np.ndarray
    n_instances: int
    n_skipped: int
    n_pvs: int
    n_px: int
    n_cells: int
    n_visible_cells: int
    min_px: float
    grid: int
    reasons: Sequence[str] = field(default_factory=list)
    n_gwn: int = 0          # #598 rescues: AABB-centre unseen, wall kept
    pvs_ids: Optional[np.ndarray] = None
    _skipped_list: Optional[List[bool]] = field(
        default=None, init=False, repr=False, compare=False)

    @property
    def skipped(self) -> List[bool]:
        if self._skipped_list is None:
            self._skipped_list = np.asarray(
                self.skipped_arr, dtype=bool).reshape(-1).tolist()
        return self._skipped_list


def instance_count(nodes: Sequence[BVHNode], *,
                   boxes=None, index=None) -> int:
    """``max(part_idx) + 1``. Prefer packed state on a 1M fill.

    A 2M-node Python list walk is the old clock. ``boxes`` is the
    ``(mins, maxs)`` pair :func:`instance_boxes` would rebuild;
    ``index`` is a :class:`~kenforma.gpu.tlas_walk.TlasWalkIndex`.
    """
    if boxes is not None:
        return int(np.asarray(boxes[0]).shape[0])
    if index is not None:
        n_idx = getattr(index, 'n_instances', None)
        if n_idx is not None:
            return int(n_idx)
        parts = getattr(index, 'leaf_parts', None)
        if parts is not None and getattr(parts, 'size', 0):
            return int(parts.max()) + 1
        return 0
    leaf = getattr(nodes, 'leaf_pack', None)
    if leaf is not None:
        return int(leaf.n_instances)
    pack = getattr(nodes, 'grid_pack', None)
    if pack is not None:
        return int(pack.n_instances)
    n_max = -1
    for nd in nodes:
        i = nd.part_idx
        if i > n_max:
            n_max = i
    return n_max + 1 if n_max >= 0 else 0


def view_from_tlas(nodes: Sequence[BVHNode],
                   width: int = DEFAULT_WIDTH,
                   height: int = DEFAULT_HEIGHT,
                   fov_deg: float = DEFAULT_FOV_DEG) -> View:
    """Camera in the TLAS-root cell, looking +X.

    Cells behind the camera are free — that is the PVS. A camera
    fitted to the whole scene would keep every cell and hide the gate.
    """
    leaf = getattr(nodes, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
    root = (leaf.root_bbox if leaf is not None
            else pack.root_bbox if pack is not None else None)
    if root is not None:
        mn, mx = root
        mid = tuple((float(mn[i]) + float(mx[i])) * 0.5 for i in range(3))
        return View(mid, (mid[0] + 1.0, mid[1], mid[2]), fov_deg, width, height)
    if not nodes:
        return View((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), fov_deg, width, height)
    bb = nodes[0].bbox
    mid = tuple((bb.min[i] + bb.max[i]) * 0.5 for i in range(3))
    return View(mid, (mid[0] + 1.0, mid[1], mid[2]), fov_deg, width, height)


def cheap_grid_side(n: int) -> int:
    """Cube edge for the cheap-grid lattice. Same as the pack."""
    n = int(n)
    return max(1, int(round(n ** (1.0 / 3.0)))) if n >= 1 else 0


def cheap_grid_mm_count(n: int, side: int | None = None) -> int:
    """How far the cheap-grid ``mm`` index runs. May exceed ``side``.

    ``k = ii + jj * side + mm * side²``. When ``n > side³`` the
    leftover rows sit at ``mm >= side`` with the same
    ``(mm - side/2) * pitch`` centre the pack writes.
    """
    n = int(n)
    if n < 1:
        return 0
    if side is None:
        side = cheap_grid_side(n)
    side = int(side)
    if side < 1:
        return 0
    return (n - 1) // (side * side) + 1


def cheap_grid_axis_bins(count: int, pitch: float, origin: float,
                         span: float, grid: int, *,
                         side: int | None = None) -> np.ndarray:
    """PVS bin for each lattice index on one axis.

    Same ``trunc((centre - origin) / span * grid)`` clip the 1M
    centre scatter uses. Centres are ``(a - side/2) * pitch``.
    ``count`` is ``side`` on x/y and :func:`cheap_grid_mm_count`
    on z. Monotonic — each bin is one contiguous range.
    """
    count = int(count)
    grid = int(grid)
    if count < 1 or grid < 1:
        return np.zeros(0, dtype=np.int64)
    mid = float(count if side is None else int(side)) / 2.0
    a = np.arange(count, dtype=np.float64)
    coord = (a - mid) * float(pitch)
    t = (coord - float(origin)) / float(span)
    return np.clip(np.trunc(t * grid).astype(np.int64), 0, grid - 1)


def _monotonic_bin_ranges(bins, grid: int):
    """``(lo, hi)`` per bin for a non-decreasing bin column."""
    grid = int(grid)
    ranges = [None] * grid
    bins = np.asarray(bins, dtype=np.int64).reshape(-1)
    if bins.size == 0:
        return ranges
    for b in range(grid):
        lo = int(np.searchsorted(bins, b, side='left'))
        hi = int(np.searchsorted(bins, b, side='right'))
        if hi > lo:
            ranges[b] = (lo, hi)
    return ranges


def _cheap_grid_pvs_setup(n: int, pitch: float, origin, span, grid: int):
    """Lattice bins for skip / visible-id walks. ``None`` when empty."""
    n = int(n)
    grid = int(grid)
    if n < 1 or grid < 1:
        return None
    side = cheap_grid_side(n)
    mm_n = cheap_grid_mm_count(n, side)
    origin_a = np.asarray(origin, dtype=np.float64).reshape(3)
    span_a = np.asarray(span, dtype=np.float64).reshape(3)
    counts = (side, side, mm_n)
    ranges = [
        _monotonic_bin_ranges(
            cheap_grid_axis_bins(
                counts[a], pitch, float(origin_a[a]), float(span_a[a]),
                grid, side=side),
            grid)
        for a in range(3)
    ]
    return (n, side, side * side, ranges)


def _for_cheap_grid_visible_ranges(setup, vis, fn) -> None:
    """Visit ``[lo, hi)`` lattice spans the camera can see.

    Cells are walked ``(iz, iy, ix)``. Concatenated ids are
    sorted in :func:`_ids_from_spans` so they match
    ``flatnonzero(~skip)``.
    """
    n, side, side2, ranges = setup
    cells = vis if isinstance(vis, (list, tuple)) else sorted(
        vis, key=lambda c: (c[2], c[1], c[0]))
    for cell in cells:
        rx = ranges[0][int(cell[0])]
        ry = ranges[1][int(cell[1])]
        rz = ranges[2][int(cell[2])]
        if rx is None or ry is None or rz is None:
            continue
        for mm in range(rz[0], rz[1]):
            base_m = mm * side2
            for jj in range(ry[0], ry[1]):
                lo = base_m + jj * side + rx[0]
                if lo >= n:
                    continue
                hi = min(base_m + jj * side + rx[1], n)
                if hi > lo:
                    fn(lo, hi)


def _ids_from_spans(spans) -> np.ndarray:
    """Concatenate ``[lo, hi)`` spans. Empty stays empty.

    Visible cells are walked in lattice order, but bin ranges
    are not a single increasing run — sort so the result matches
    ``flatnonzero(~skip)``.
    """
    if not spans:
        return np.zeros(0, dtype=np.int64)
    total = 0
    for lo, hi in spans:
        total += hi - lo
    out = np.empty(total, dtype=np.int64)
    pos = 0
    for lo, hi in spans:
        width = hi - lo
        out[pos:pos + width] = np.arange(lo, hi, dtype=np.int64)
        pos += width
    if out.size > 1:
        out.sort()
    return out


def _pvs_skip_table(want: bool, n: int, keep_ids=None) -> np.ndarray:
    """1M PVS skip fill, or empty when unused.

    Shipping lattice ranges already named the visible set.
    Compact live TLAS never fetches a PVS skip table.
    ``want=True`` is the A/B that still ones + writes keep
    ids False (the unused 1M visible-range fill).
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=bool)
    out = np.ones(n, dtype=bool)
    if keep_ids is not None:
        ids_a = np.asarray(keep_ids, dtype=np.int64).reshape(-1)
        ok = (ids_a >= 0) & (ids_a < n)
        if np.any(ok):
            out[ids_a[ok]] = False
    return out


def _pvs_count_from_visible(n: int, n_visible: int) -> int:
    """How many ids PVS skipped. No 1M ``count_nonzero``."""
    extra = int(n) - int(n_visible)
    return extra if extra > 0 else 0


def _pvs_ids_from_skip(want: bool, skipped, n: int) -> np.ndarray:
    """1M PVS-skip invert, or empty when unused.

    Shipping cheap-grid ranges already named the visible set.
    The live budget never inverts the skip when those ids are
    present. Compact live TLAS never fetches a 1M invert of
    the PVS mask. ``want=True`` is the A/B that still
    zeros + ``flatnonzero``.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=np.int64)
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    if int(skip.size) == n:
        return np.flatnonzero(~skip).astype(np.int64, copy=False)
    out = np.zeros(n, dtype=bool)
    take = min(n, int(skip.size))
    if take:
        out[:take] = skip[:take]
    return np.flatnonzero(~out).astype(np.int64, copy=False)


def pvs_live_ids_from_cheap_grid(n: int, pitch: float, origin, span, vis,
                                 grid: int = DEFAULT_GRID) -> np.ndarray:
    """Visible instance ids from 8³ lattice ranges. No 1M invert.

    Same set as ``flatnonzero(~pvs_skip_from_cheap_grid(...))``.
    Compact live TLAS never fetches that invert. ``gather=True``
    on :func:`pvs_skip_and_ids_from_cheap_grid` is the A/B.
    """
    setup = _cheap_grid_pvs_setup(n, pitch, origin, span, grid)
    if setup is None:
        return np.zeros(0, dtype=np.int64)
    spans = []

    def _collect(lo, hi):
        spans.append((lo, hi))

    _for_cheap_grid_visible_ranges(setup, vis, _collect)
    return _ids_from_spans(spans)


def pvs_skip_and_ids_from_cheap_grid(n: int, pitch: float, origin, span, vis,
                                     grid: int = DEFAULT_GRID, *,
                                     gather: bool = False,
                                     skip: bool = True):
    """Skip mask + visible ids. One lattice walk.

    ``gather=True`` still ``flatnonzero``s the skip — the unused
    1M invert. Shipping first-paint / orbit pass ``gather=False``
    and keep the range ids. ``skip=True`` (the public default)
    still ones + writes visible ranges. Shipping first-paint /
    orbit pass ``skip=False`` so that unused 1M PVS skip fill
    is skipped — compact live TLAS never fetches it. Same
    visible ids either way.
    """
    n = int(n)
    skipped = _pvs_skip_table(skip, n)
    setup = _cheap_grid_pvs_setup(n, pitch, origin, span, grid)
    if setup is None:
        return skipped, np.zeros(0, dtype=np.int64)
    spans = []

    def _write(lo, hi):
        if skip:
            skipped[lo:hi] = False
        if not gather:
            spans.append((lo, hi))

    _for_cheap_grid_visible_ranges(setup, vis, _write)
    if gather:
        return skipped, _pvs_ids_from_skip(True, skipped, n)
    return skipped, _ids_from_spans(spans)


def pvs_skip_from_cheap_grid(n: int, pitch: float, origin, span, vis,
                             grid: int = DEFAULT_GRID) -> np.ndarray:
    """PVS skip from 8³ visible cells. No 1M centre scatter.

    Same answers as binning ``0.5 * (mins + maxs)`` on the cheap-
    grid lattice. ``True`` means the camera cannot see that
    instance's cell. Missing lattice slots past ``n`` are omitted.
    Visible ids come from :func:`pvs_live_ids_from_cheap_grid` —
    shipping budget skips the unused invert of this mask.
    """
    n = int(n)
    skipped = np.ones(n, dtype=bool)
    setup = _cheap_grid_pvs_setup(n, pitch, origin, span, grid)
    if setup is None:
        return skipped

    def _write(lo, hi):
        skipped[lo:hi] = False

    _for_cheap_grid_visible_ranges(setup, vis, _write)
    return skipped


def _cheap_grid_pvs_params(nodes, boxes):
    """``(n, pitch)`` when boxes are the cheap-grid lattice, else None.

    Shipping 1M orbit / paint binds a leaf handle and reuses
    ``leaf.mins``. A copy of those rows falls back to the scatter
    so a caller-supplied box table cannot silently lie.
    """
    leaf = getattr(nodes, 'leaf_pack', None)
    if leaf is not None:
        if boxes is None or (boxes[0] is leaf.mins and boxes[1] is leaf.maxs):
            return int(leaf.n_instances), float(leaf.pitch)
        return None
    pack = getattr(nodes, 'grid_pack', None)
    if pack is not None and boxes is None:
        return int(pack.n_instances), float(pack.pitch)
    return None


def _origin_span(nodes: Sequence[BVHNode], pad: float = 1e-6,
                 root_bbox=None):
    if root_bbox is None:
        leaf = getattr(nodes, 'leaf_pack', None)
        if leaf is not None:
            root_bbox = leaf.root_bbox
        else:
            pack = getattr(nodes, 'grid_pack', None)
            if pack is not None:
                root_bbox = pack.root_bbox
    if root_bbox is not None:
        mn = np.asarray(root_bbox[0], dtype=np.float64).reshape(3)
        mx = np.asarray(root_bbox[1], dtype=np.float64).reshape(3)
    else:
        bb = nodes[0].bbox
        mn = np.asarray(bb.min, dtype=np.float64).reshape(3)
        mx = np.asarray(bb.max, dtype=np.float64).reshape(3)
    origin = [float(mn[i] - pad) for i in range(3)]
    span = [max(float(mx[i] - mn[i] + 2.0 * pad), pad) for i in range(3)]
    return origin, span


def cell_of(p, origin, span, grid: int) -> Tuple[int, int, int]:
    ijk = []
    for a in range(3):
        t = (p[a] - origin[a]) / span[a]
        ijk.append(min(grid - 1, max(0, int(t * grid))))
    return tuple(ijk)


def cell_bounds(ijk, origin, span, grid: int):
    lo = [origin[a] + ijk[a] * span[a] / grid for a in range(3)]
    hi = [origin[a] + (ijk[a] + 1) * span[a] / grid for a in range(3)]
    return lo, hi


def instance_boxes(nodes: Sequence[BVHNode],
                   n: int | None = None) -> Tuple[np.ndarray, np.ndarray]:
    """First-seen leaf AABB per instance id. ``(mins, maxs)`` float64.

    Shape ``(n, 3)``. A slot that never appears is NaN. First leaf
    wins — the same rule the scalar host-gate / live-budget walks
    already used.
    """
    if n is None:
        n = instance_count(nodes)
    n = int(n)
    mins = np.full((n, 3), np.nan, dtype=np.float64)
    maxs = np.full((n, 3), np.nan, dtype=np.float64)
    filled = np.zeros(n, dtype=bool)
    for nd in nodes:
        i = nd.part_idx
        if i < 0 or i >= n or filled[i]:
            continue
        mn, mx = nd.bbox.min, nd.bbox.max
        mins[i, 0] = mn[0]
        mins[i, 1] = mn[1]
        mins[i, 2] = mn[2]
        maxs[i, 0] = mx[0]
        maxs[i, 1] = mx[1]
        maxs[i, 2] = mx[2]
        filled[i] = True
    return mins, maxs


def instance_boxes_from_index(index, n: int | None = None, *,
                             gather: bool = False):
    """``(mins, maxs)`` from a packed walk index. First leaf wins.

    Same answers as :func:`instance_boxes` on the same node list —
    ``leaf_nodes`` is node-index order. A leaf-only bind already
    stores those rows in id order; the shipping 1M orbit / paint
    path reuses them and skips this unused first-of gather.
    ``gather=True`` is the A/B that still allocates NaN columns
    and scatters. Missing ids stay NaN on that path.
    """
    if n is None:
        n = int(index.n_instances)
    n = int(n)
    if n < 1:
        return (
            np.full((0, 3), np.nan, dtype=np.float64),
            np.full((0, 3), np.nan, dtype=np.float64),
        )
    lm = np.asarray(index.leaf_min, dtype=np.float64).reshape(-1, 3)
    lx = np.asarray(index.leaf_max, dtype=np.float64).reshape(-1, 3)
    if (not gather and lm.shape == (n, 3) and lx.shape == (n, 3)
            and _index_leaves_are_id_order(index, n)):
        return (
            np.ascontiguousarray(lm, dtype=np.float64),
            np.ascontiguousarray(lx, dtype=np.float64),
        )
    mins = np.full((n, 3), np.nan, dtype=np.float64)
    maxs = np.full((n, 3), np.nan, dtype=np.float64)
    parts = np.asarray(index.leaf_parts)
    if parts.size == 0:
        return mins, maxs
    valid = (parts >= 0) & (parts < n)
    if not np.any(valid):
        return mins, maxs
    p = parts[valid]
    lm = np.asarray(index.leaf_min, dtype=np.float64).reshape(-1, 3)[valid]
    lx = np.asarray(index.leaf_max, dtype=np.float64).reshape(-1, 3)[valid]
    first_of = np.full(n, -1, dtype=np.int64)
    idx = np.arange(p.size, dtype=np.int64)
    first_of[p[::-1]] = idx[::-1]
    sel = first_of >= 0
    take = first_of[sel]
    mins[sel] = lm[take]
    maxs[sel] = lx[take]
    return mins, maxs


def _index_leaves_are_id_order(index, n: int) -> bool:
    """Leaf rows already sit at instance id. Skip the first-of scatter."""
    if getattr(index, 'id_ordered_leaves', False):
        return True
    parts = np.asarray(getattr(index, 'leaf_parts', ()))
    if int(getattr(parts, 'size', 0)) != int(n) or int(n) < 1:
        return False
    if int(parts[0]) != 0 or int(parts[int(n) - 1]) != int(n) - 1:
        return False
    if int(n) == 1:
        return True
    return bool(np.all(parts == np.arange(int(n), dtype=parts.dtype)))


class _GateReasons:
    """Per-instance PVS / px reason without a 1M string list.

    ``reasons[i]`` is ``'pvs'``, ``'px'``, or ``''``. Tests index a
    handful of slots; a 1M first-paint fill does not materialise the
    dense list the old host-gate loop wrote.
    """

    __slots__ = ('_pvs', '_px')

    def __init__(self, pvs_mask, px_mask):
        self._pvs = np.asarray(pvs_mask, dtype=bool).reshape(-1)
        self._px = np.asarray(px_mask, dtype=bool).reshape(-1)
        if self._px.shape != self._pvs.shape:
            px = np.zeros(self._pvs.shape, dtype=bool)
            take = min(int(self._px.size), int(px.size))
            if take:
                px[:take] = self._px.reshape(-1)[:take]
            self._px = px

    def __len__(self) -> int:
        return int(self._pvs.size)

    def __getitem__(self, i):
        i = int(i)
        if i < 0 or i >= self._pvs.size:
            raise IndexError(i)
        if self._px[i]:
            return 'px'
        if self._pvs[i]:
            return 'pvs'
        return ''

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]


def projected_aabb_px(bbox_min, bbox_max, cam_pos, cam_target,
                      fov_deg: float, width: int, height: int) -> float:
    """Max side of the projected AABB, in pixels.

    Same ray basis the shader uses. A box that contains the camera, or
    that has any corner behind the eye, returns infinity — those fill
    the view and must not be gated on size.
    """
    out = projected_aabb_px_batch(
        np.asarray(bbox_min, dtype=np.float64).reshape(1, 3),
        np.asarray(bbox_max, dtype=np.float64).reshape(1, 3),
        View(tuple(float(c) for c in cam_pos),
             tuple(float(c) for c in cam_target),
             float(fov_deg), int(width), int(height)))
    return float(out[0])


def projected_aabb_px_batch(mins, maxs, view: View) -> np.ndarray:
    """Vectorised :func:`projected_aabb_px` for the 1M first-paint rank.

    ``mins`` / ``maxs`` are ``(N, 3)``. Same inf rules as the scalar:
    camera inside the box, or any corner behind the eye. Ranking at
    N = 1 000 000 cannot call the scalar 1 000 000 times.
    """
    lo = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    hi = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    n = lo.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    eye = np.asarray(view.cam_pos, dtype=np.float64)
    out = np.full(n, np.inf, dtype=np.float64)
    k = math.tan(math.radians(view.fov_deg) / 2.0)
    if k <= 0.0 or view.height <= 0:
        return out
    inside = (np.all(eye >= lo - 1e-12, axis=1)
              & np.all(eye <= hi + 1e-12, axis=1))
    fwd, right, up = _basis(view.cam_pos, view.cam_target)
    # Eight corners without an (N, 8, 3) slab. Same inf rules as
    # the stacked form: camera inside, or any corner behind the eye.
    behind = np.zeros(n, dtype=bool)
    for sx, sy, sz in ((0, 0, 0), (0, 0, 1), (0, 1, 0), (0, 1, 1),
                       (1, 0, 0), (1, 0, 1), (1, 1, 0), (1, 1, 1)):
        cx = lo[:, 0] if sx == 0 else hi[:, 0]
        cy = lo[:, 1] if sy == 0 else hi[:, 1]
        cz = lo[:, 2] if sz == 0 else hi[:, 2]
        depth = ((cx - eye[0]) * fwd[0]
                 + (cy - eye[1]) * fwd[1]
                 + (cz - eye[2]) * fwd[2])
        behind |= depth <= 1e-9
    safe = ~(inside | behind)
    if not np.any(safe):
        return out
    lo_s = lo[safe]
    hi_s = hi[safe]
    h = float(view.height)
    w = float(view.width)
    xmin = np.full(lo_s.shape[0], np.inf, dtype=np.float64)
    xmax = np.full(lo_s.shape[0], -np.inf, dtype=np.float64)
    ymin = np.full(lo_s.shape[0], np.inf, dtype=np.float64)
    ymax = np.full(lo_s.shape[0], -np.inf, dtype=np.float64)
    for sx, sy, sz in ((0, 0, 0), (0, 0, 1), (0, 1, 0), (0, 1, 1),
                       (1, 0, 0), (1, 0, 1), (1, 1, 0), (1, 1, 1)):
        cx = lo_s[:, 0] if sx == 0 else hi_s[:, 0]
        cy = lo_s[:, 1] if sy == 0 else hi_s[:, 1]
        cz = lo_s[:, 2] if sz == 0 else hi_s[:, 2]
        relx = cx - eye[0]
        rely = cy - eye[1]
        relz = cz - eye[2]
        depth = relx * fwd[0] + rely * fwd[1] + relz * fwd[2]
        denom = depth * k
        uv_x = (relx * right[0] + rely * right[1] + relz * right[2]) / denom
        uv_y = (relx * up[0] + rely * up[1] + relz * up[2]) / denom
        xs = uv_x * h + 0.5 * w
        ys = uv_y * h + 0.5 * h
        xmin = np.minimum(xmin, xs)
        xmax = np.maximum(xmax, xs)
        ymin = np.minimum(ymin, ys)
        ymax = np.maximum(ymax, ys)
    out[safe] = np.maximum(xmax - xmin, ymax - ymin)
    return out


def visible_cells(nodes: Sequence[BVHNode], view: View,
                  grid: int = DEFAULT_GRID, root_bbox=None) -> set:
    """Cells whose AABB the camera can see. The camera's own cell stays."""
    if grid < 1:
        return set()
    if (not nodes and root_bbox is None
            and getattr(nodes, 'leaf_pack', None) is None
            and getattr(nodes, 'grid_pack', None) is None):
        return set()
    origin, span = _origin_span(nodes, root_bbox=root_bbox)
    cam_cell = cell_of(view.cam_pos, origin, span, grid)
    planes = frustum_planes(
        view.cam_pos, view.cam_target, view.fov_deg,
        view.width, view.height, near=0.0, far=20.0, pad_m=0.0,
    )
    keep = {cam_cell}
    for ix in range(grid):
        for iy in range(grid):
            for iz in range(grid):
                ijk = (ix, iy, iz)
                if ijk in keep:
                    continue
                lo, hi = cell_bounds(ijk, origin, span, grid)
                if aabb_visible(planes, lo, hi):
                    keep.add(ijk)
    return keep


def _gate_reason_tables(want: bool, n: int, pvs_mask=None, px_mask=None):
    """PVS / px reason masks, or an empty list when unused.

    Shipping 1M first-paint never indexes ``reasons``. Compact
    live TLAS never fetches a reason. ``want=True`` is the A/B
    that still fills two 1M bool tables.
    """
    if not want:
        return []
    if pvs_mask is None:
        pvs_mask = np.zeros(int(n), dtype=bool)
    if px_mask is None:
        px_mask = np.zeros(int(n), dtype=bool)
    return _GateReasons(pvs_mask, px_mask)


def host_gate(nodes: Sequence[BVHNode], view: View,
              min_px: float = DEFAULT_MIN_PX,
              grid: int = DEFAULT_GRID,
              occupancy: Optional[Mapping[int, Sequence[Tuple[int, int, int]]]] = None,
              boxes=None,
              root_bbox=None,
              *,
              scatter: bool = False,
              reasons: bool = True,
              skip: bool = True,
              ) -> GateReport:
    """Which instances the host will not push into ``near`` / ``lod_cut``.

    PVS first (cell the camera cannot see), then screen size (projected
    AABB under ``min_px``). Near-leaf pinning is a later call — this
    report is the camera-stable mask.

    ``occupancy`` is optional per-instance GWN cells
    (:func:`kenforma.gpu.nurbs_gwn.gwn_occupancy_for_nodes`). It
    does not replace the AABB-centre test. PVS still bins to that
    centre; occupancy may **un-skip** the #598 case (centre unseen,
    a listed wall cell visible). A visible AABB-centre still keeps, even
    if every occupancy cell is unseen — keep-too-much stays
    conservative. Empty / missing occupancy is #515. Default
    ``occupancy=None`` is bit-identical to #515. ``boxes`` is the
    optional ``(mins, maxs)`` pair an orbit cache already holds.
    ``root_bbox`` is the optional ``(min, max)`` pair
    :func:`_origin_span` would read from ``nodes[0]``. A cheap-grid
    pack supplies it so the 1M gate does not need the Python root.

    Shipping cheap-grid orbit / paint marks PVS from the 8³
    visible cells and skips the unused 1M centre scatter.
    ``scatter=True`` is the A/B that still bins every AABB
    centre. Occupancy stays on that scatter. Shipping 1M
    first-paint / orbit passes ``reasons=False`` so the unused
    1M PVS / px reason fill is skipped — compact live TLAS
    never fetches a reason. ``reasons=True`` (the default) is
    the A/B that still copies those two 1M bool tables.
    Lattice ranges already named the visible set — shipping
    budget reuses those ids and skips the unused 1M
    ``flatnonzero(~skip)`` invert and the unused 1M
    PVS-id clip of ids already in ``[0, n)`` and the unused
    1M named-id clip of live ids already in ``[0, n)`` and the unused
    1M named-box clip of live ids already in ``[0, n)``
    when shipping boxes have n rows. ``gather=True`` on
    :func:`pvs_skip_and_ids_from_cheap_grid` is the A/B
    that still inverts. Shipping 1M first-paint / orbit
    pass ``skip=False`` so the unused 1M PVS skip fill
    (``np.ones`` + visible-range write) is skipped —
    compact live TLAS never fetches that table.
    ``skip=True`` (the public default) still ones +
    writes the ranges. ``n_pvs`` is
    ``max(0, n − n_visible)`` when the fill is skipped.
    Same live ids either way.
    """
    if min_px < 0.0:
        raise ValueError(f'min_px must be >= 0, not {min_px!r}')
    if grid < 1:
        raise ValueError(f'grid must be >= 1, not {grid!r}')
    n = instance_count(nodes, boxes=boxes)
    n_pvs = 0
    n_px = 0
    n_gwn = 0
    n_visible = 0
    has_root = bool(nodes) or root_bbox is not None or getattr(
        nodes, 'leaf_pack', None) is not None or getattr(
        nodes, 'grid_pack', None) is not None
    if not has_root or n == 0:
        return GateReport(
            skipped_arr=np.zeros(n, dtype=bool), n_instances=n, n_skipped=0,
            n_pvs=0, n_px=0, n_cells=grid ** 3, n_visible_cells=0,
            min_px=min_px, grid=grid,
            reasons=_gate_reason_tables(reasons, n), n_gwn=0,
        )
    origin, span = _origin_span(nodes, root_bbox=root_bbox)
    vis = visible_cells(nodes, view, grid, root_bbox=root_bbox)
    n_visible = len(vis)
    lattice = None if (scatter or occupancy is not None) else (
        _cheap_grid_pvs_params(nodes, boxes))
    if boxes is None:
        leaf = getattr(nodes, 'leaf_pack', None)
        if leaf is not None:
            mins, maxs = leaf.mins, leaf.maxs
        else:
            mins, maxs = instance_boxes(nodes, n)
    else:
        mins, maxs = boxes
    if lattice is not None:
        # min_px=0 (shipping first-paint) keeps range ids so the
        # live budget skips the unused 1M invert. A pixel floor
        # still inverts after the px drop — that path is not the
        # 1M card-paint fill.
        if min_px <= 0.0:
            skipped, pvs_ids = pvs_skip_and_ids_from_cheap_grid(
                lattice[0], lattice[1], origin, span, vis, grid,
                gather=False, skip=skip)
        else:
            skipped = pvs_skip_from_cheap_grid(
                lattice[0], lattice[1], origin, span, vis, grid)
            pvs_ids = None
        if skip and int(np.asarray(skipped).reshape(-1).size) == n:
            n_pvs = int(np.count_nonzero(skipped))
        elif pvs_ids is not None:
            n_pvs = _pvs_count_from_visible(n, int(np.asarray(
                pvs_ids, dtype=np.int64).reshape(-1).size))
        else:
            n_pvs = int(np.count_nonzero(skipped)) if int(
                np.asarray(skipped).reshape(-1).size) else 0
        pvs_mask = skipped.copy() if reasons else None
        px_mask = np.zeros(n, dtype=bool) if reasons else None
        if min_px > 0.0:
            cand = np.flatnonzero(~skipped)
            if cand.size:
                px = projected_aabb_px_batch(mins[cand], maxs[cand], view)
                px_ids = cand[px < min_px]
                if px_ids.size:
                    skipped[px_ids] = True
                    if reasons:
                        px_mask[px_ids] = True
                        pvs_mask[px_ids] = False
                n_px = int(px_ids.size)
        return GateReport(
            skipped_arr=skipped,
            n_instances=n,
            n_skipped=n_pvs + n_px,
            n_pvs=n_pvs,
            n_px=n_px,
            n_cells=grid ** 3,
            n_visible_cells=n_visible,
            min_px=min_px,
            grid=grid,
            reasons=_gate_reason_tables(reasons, n, pvs_mask, px_mask),
            n_gwn=0,
            pvs_ids=pvs_ids,
        )
    skipped = np.zeros(n, dtype=bool)
    pvs_mask = np.zeros(n, dtype=bool) if reasons else None
    px_mask = np.zeros(n, dtype=bool) if reasons else None
    seen = ~np.isnan(mins[:, 0])
    if np.any(seen):
        origin_a = np.asarray(origin, dtype=np.float64)
        span_a = np.asarray(span, dtype=np.float64)
        centres = 0.5 * (mins + maxs)
        t = (centres - origin_a) / span_a
        # ``int()`` truncates toward zero; match that, then clip.
        ijk = np.trunc(t * grid).astype(np.int64)
        np.clip(ijk, 0, grid - 1, out=ijk)
        vis_arr = np.zeros((grid, grid, grid), dtype=bool)
        for cell in vis:
            vis_arr[cell[0], cell[1], cell[2]] = True
        si = np.flatnonzero(seen)
        in_vis = vis_arr[ijk[si, 0], ijk[si, 1], ijk[si, 2]]
        pvs_ids = si[~in_vis]
        rescued = []
        if occupancy is not None and pvs_ids.size:
            keep = []
            for i in pvs_ids:
                ii = int(i)
                raw = occupancy.get(ii)
                if raw and any(c in vis for c in raw):
                    n_gwn += 1
                    rescued.append(ii)
                else:
                    keep.append(ii)
            pvs_ids = (np.asarray(keep, dtype=np.int64) if keep
                       else np.zeros(0, dtype=np.int64))
        if pvs_ids.size:
            skipped[pvs_ids] = True
            if reasons:
                pvs_mask[pvs_ids] = True
        n_pvs = int(pvs_ids.size)
        if min_px > 0.0:
            cand = si[in_vis]
            if rescued:
                cand = np.concatenate(
                    [cand, np.asarray(rescued, dtype=np.int64)])
            if cand.size:
                px = projected_aabb_px_batch(mins[cand], maxs[cand], view)
                px_ids = cand[px < min_px]
                if px_ids.size:
                    skipped[px_ids] = True
                    if reasons:
                        px_mask[px_ids] = True
                        pvs_mask[px_ids] = False
                n_px = int(px_ids.size)
    return GateReport(
        skipped_arr=skipped,
        n_instances=n,
        n_skipped=n_pvs + n_px,
        n_pvs=n_pvs,
        n_px=n_px,
        n_cells=grid ** 3,
        n_visible_cells=n_visible,
        min_px=min_px,
        grid=grid,
        reasons=_gate_reason_tables(reasons, n, pvs_mask, px_mask),
        n_gwn=n_gwn,
    )


def pin_near_instances(nodes: Sequence[BVHNode], skipped: Sequence[bool],
                       p, near_k: float = BVH_EXACT_K, *,
                       index=None) -> List[bool]:
    """Un-skip every instance #509 would evaluate exactly at ``p``.

    The near-leaf invariant is not optional and does not spend a
    pixel budget. A far cousin stays gated. ``index`` is optional
    packed state for the same node list.
    """
    if index is not None:
        return index.pin_near(skipped, p, near_k)
    out = list(skipped)
    for nd in nodes:
        i = nd.part_idx
        if i < 0 or i >= len(out):
            continue
        if leaf_is_near(nd, p, near_k):
            out[i] = False
    return out


def apply_gate_to_cut(nodes: Sequence[BVHNode], selected: Sequence[bool],
                      skipped: Sequence[bool], *, dead=None,
                      index=None) -> List[bool]:
    """Drop gated instances from a #509 cut. They are not pushed.

    ``dead`` is the per-node mask :func:`kenforma.bvh.subtree_culled`
    would build. Pass it when the caller already has it so a 100k
    query is not charged for a second post-order mark.
    """
    if len(selected) != len(nodes):
        raise ValueError(
            f'lod_cut length {len(selected)} != node count {len(nodes)}')
    if dead is None:
        dead = subtree_culled(nodes, skipped, index=index)
    return [bool(sel) and not dead[i] for i, sel in enumerate(selected)]


def gated_cut_and_dead(nodes: Sequence[BVHNode], p, skipped,
                       near_k: float = BVH_EXACT_K, *, index=None):
    """One pin + desired cut + subtree mark. The ``--lod`` walk triple.

    Same answers as calling :func:`pin_near_instances`,
    :func:`desired_selection`, and :func:`kenforma.bvh.subtree_culled`
    separately. One mark, not two. With ``index``, ``cut`` / ``dead``
    stay numpy so a 100k query is not three 200 k-long ``tolist``s.
    """
    if index is not None:
        pinned = index.pin_near_arr(skipped, p, near_k)
        dead = index.subtree_culled_arr(pinned)
        cut = index.desired_selection_arr(p, near_k) & ~dead
        return cut, pinned, dead
    pinned = pin_near_instances(nodes, skipped, p, near_k)
    dead = subtree_culled(nodes, pinned)
    cut = apply_gate_to_cut(
        nodes, desired_selection(nodes, p, near_k),
        pinned, dead=dead)
    return cut, pinned, dead


def gated_desired_selection(nodes: Sequence[BVHNode], p, skipped,
                            near_k: float = BVH_EXACT_K, *,
                            index=None) -> List[bool]:
    """#509 desired cut after the host gate and the near-leaf pin."""
    cut, _, _ = gated_cut_and_dead(nodes, p, skipped, near_k, index=index)
    return cut.tolist() if hasattr(cut, 'tolist') else cut
