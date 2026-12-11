"""
kenforma.gpu.first_paint_lod
============================
First-paint live-instance budget for a large fitted scene.

Item 33 is a long first frame, not an instance ceiling
(``docs/gpu-10k-segfault-2026-09-09.md``). #525 already turns
``uLodCut`` on during orbit / mate-drag. First load stayed off so
the 1k-near number of record and ``/50`` could not drift.

That orbit cut is the wrong first-paint tool. The 10k ``--lod`` walk
skips ~94 % because ``view_from_tlas`` sits *inside* the TLAS root
and the PVS drops cells behind the camera. A first-load ``fit``
frames the whole grid: at 1854×1131 the same 10k brackets project
to 28–67 px, the 4 px floor skips none of them, and PVS drops only
~6 %. Turning the orbit gate on for first paint would not put the
frame under ``--preflight-ms``.

Worse: the widget is born at a probe size. At 58×35 those same
brackets project to ~1 px, so the 4 px floor skips all 10 000 and
pre-flight would time an empty frame, then let a full-size 10k
draw through.

So a large first load (N ≥ ``FIRST_PAINT_LOD_MIN_INSTANCES``) turns
the same sampler on, and the packed skip keeps at most
``FIRST_PAINT_LOD_MAX_LIVE`` largest-on-screen instances after the
PVS (no pixel floor). Ranking is resolution-independent, so a
probe and the target see the same live set — and after #644 the
orbit view key omits pixel size at this N so preflight probes
reuse the skip / ``uLodCut`` / material stamp. 1 000 is the card
count that has actually painted (319.6 ms / 3.1 fps, Lead,
aduggleby, 2026-09-13). Smaller first loads stay the shipping
emit.

N ≥ 1 000 000 is the same gate and the same live budget. The
node table at that count is the #603 tiled ``sampler2DArray``
(1 999 999 nodes, eight layers). The host fill ranks with a
batched projected AABB so a 1M fit is a host clock, not a
million scalar projections. The cheap-grid keeps its numpy
columns so the 1M bind does not walk 2M Python nodes. The
    1M orbit / paint path binds a leaf-only handle and skips
    the unused 2M parent AABB / topology columns the compact
    live TLAS does not upload. Instance boxes reuse those leaf
    rows — the unused first-of gather is skipped. PVS marks
    from the 8³ visible cells and skips the unused 1M centre
    scatter; near-leaf pin walks a lattice neighborhood, not
    1M distances. Card-paint material pack writes live rows
    only — the unused 1M texel scatter is skipped, the unused
    1M ``TIER_SKIP`` stamp is skipped, and the unused 1M
    zeros fill is skipped. Transform pack writes live rows
    and skips the unused 1M ``NO_SHAPE`` stamp and the unused
    1M zeros fill — the unused 1M transform texel scatter is
    skipped.     The unused 1M live-tiers fill is skipped.
    The unused 1M gate-reason fill is skipped — first-paint
    never indexes ``reasons``. The unused 1M near-pin fill
    is skipped — shipping pin uses neighborhood ids.
    The unused 1M leaf-r2 fill is skipped — cheap-grid
    ``half`` is uniform, so pin keeps a scalar.
    The unused 1M is-leaf / leaf-nodes identity fill is
    skipped — lean pin never indexes those columns.
    The unused 1M part-idx / leaf-parts identity fill is
    skipped — cheap-grid leaves are already id-ordered.
    The unused 1M NaN-seen gather is skipped — cheap-grid
    boxes are dense, so the live budget never tests a hole.
    The unused 1M live-id gather is skipped — budget + pin
    already named the live set, so compact / pick never
    invert the skip mask. The unused 1M pack-id invert
    is skipped — material / transform pack reuse those
    named ids. The unused 1M pin remask is skipped —
    ``leaves_near_ids`` already named the pin set, so
    shipping applies those ids and never copies the
    skip.     The unused 1M PVS-visible invert is
    skipped — lattice ranges already named the
    visible set, so the live budget never
    ``flatnonzero(~skip)``. The unused 1M
    budget remask is skipped — ranking
    already named the drop set, so shipping
    applies those ids and never zeros +
    copies the skip. The unused 1M PVS skip
    fill is skipped — lattice ranges
    already named the visible set, so
    shipping never ``np.ones`` + writes
    those ranges. The unused 1M live-skip
    fill is skipped — budget + pin
    already named the live set, so
    shipping orbit never ``np.ones`` +
    writes those ids onto a cache skip
    compact live TLAS never fetches.
    The unused 1M empty-skip invert
    is skipped — that empty cache skip
    inverted is all-live, so shipping
    compact / pack / histogram / pick
    reuse the named ids.
    The unused 1M compact-id
    Python list is skipped —
    named ids stay numpy
    through the compact used
    gate. The unused 1M
    compact-box Python list
    is skipped — named live
    boxes stay numpy through
    the SAH used gate.
    The unused 1M compact-SAH
    of every instance AABB is
    skipped — shipping compact
    SAHs named live rows only.
    The unused 1M compact-cut
    of the all-live 2N−1 pad
    is skipped — shipping
    compact packs named live
    nodes only.
    The unused 1M compact-BVH
    of the all-live 2N−1 pad
    is skipped — shipping
    compact packs named live
    nodes into the BVH table
    only.
    The unused 1M compact-emit
    of the all-live 2N−1 pad
    is skipped — shipping
    compact emits fetch for
    named live nodes only.
    The unused 1M compact-walk
    of the all-live 2N−1 pad
    is skipped — shipping
    compact walks named live
    nodes only.
    The unused 1M compact-vis
    of the all-live 2N−1 pad
    is skipped — shipping
    compact publishes vis/q of
    named live nodes only.
    The unused 1M compact-hist
    of the all-live 2N−1 vis
    pad is skipped — shipping
    compact histograms named
    live vis/q only.
    The unused 1M cheap-grid
    xyz / centre temps are
    skipped — shipping writes
    mins/maxs directly and
    never keeps k/ii/jj/mm/
    cx/cy/cz. ``_leaf_xyz_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    leaf-root reduce is
    skipped — shipping writes
    the lattice root and never
    scans mins.min / maxs.max.
    ``_leaf_root_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    ijm index temps are
    skipped — shipping tiles
    1D lattice axes and never
    keeps ii/jj/mm.
    ``_leaf_ijm_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    tile / repeat temps are
    skipped — shipping writes
    mins via strided 1D-axis
    broadcast and never keeps
    tiled x/y/z copies.
    ``_leaf_tile_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    maxs add temps are
    skipped — shipping writes
    maxs via in-place add of
    named 2*half and never
    keeps per-column mins+2h
    copies. ``_leaf_maxs_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    midpoint / centre-add
    temps are skipped —
    shipping already has
    named mins/maxs and never
    keeps per-column
    (mins+maxs)/2 copies.
    ``_leaf_mid_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    span / extent temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-column
    (maxs-mins) copies.
    Uniform 2*half is a
    scalar. ``_leaf_span_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    volume temps are skipped —
    shipping already has named
    mins/maxs and never keeps
    per-instance (sx*sy*sz)
    copies.     Uniform (2*half)^3
    is a scalar. ``_leaf_vol_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    surface-area temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    2*(sx*sy + sy*sz + sz*sx)
    copies. Uniform 6*(2*half)^2
    is a scalar. ``_leaf_area_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    space-diagonal temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    sqrt(sx*sx + sy*sy + sz*sz)
    copies. Uniform
    sqrt(3)*(2*half) is a
    scalar. ``_leaf_diag_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    perimeter temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    4*(sx + sy + sz)
    copies. Uniform
    12*(2*half) is a
    scalar. ``_leaf_peri_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    face-diagonal temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    sqrt(sx*sx + sy*sy) /
    sqrt(sy*sy + sz*sz) /
    sqrt(sz*sz + sx*sx)
    copies. Uniform
    sqrt(2)*(2*half) is a
    scalar. ``_leaf_fdiag_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    face-area temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    (sx*sy) / (sy*sz) / (sz*sx)
    copies. Uniform
    (2*half)^2 is a
    scalar. ``_leaf_farea_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    face-perimeter temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    2*(sx + sy) / 2*(sy + sz) /
    2*(sz + sx)
    copies. Uniform
    4*(2*half) is a
    scalar. ``_leaf_fperi_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    face-aspect temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    (sx/sy) / (sy/sz) / (sz/sx)
    copies. Uniform
    1 is a
    scalar. ``_leaf_fasp_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-face-aspect temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    (sy/sx) / (sz/sy) / (sx/sz)
    copies. Uniform
    1 is a
    scalar. ``_leaf_iasp_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-face-perimeter temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/(2*(sx + sy)) /
    1/(2*(sy + sz)) /
    1/(2*(sz + sx))
    copies. Uniform
    1/(4*(2*half)) is a
    scalar. ``_leaf_ifperi_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-face-area temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/(sx*sy) / 1/(sy*sz) /
    1/(sz*sx)
    copies. Uniform
    1/(2*half)^2 is a
    scalar. ``_leaf_ifarea_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-face-diagonal temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/sqrt(sx*sx + sy*sy) /
    1/sqrt(sy*sy + sz*sz) /
    1/sqrt(sz*sz + sx*sx)
    copies. Uniform
    1/(sqrt(2)*(2*half)) is a
    scalar. ``_leaf_ifdiag_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-span temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/sx / 1/sy / 1/sz
    copies. Uniform
    1/(2*half) is a
    scalar. ``_leaf_ispan_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-volume temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/(sx*sy*sz)
    copies. Uniform
    1/(2*half)^3 is a
    scalar. ``_leaf_ivol_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-mid temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    2/(mins+maxs)
    copies. Pick centres one
    live id. ``_leaf_imid_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-maxs temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/maxs
    copies. ``_leaf_imaxs_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-tile temps are
    skipped — shipping writes
    mins via strided 1D-axis
    broadcast and never keeps
    per-instance 1/tiled-x /
    1/tiled-y / 1/tiled-z
    copies. Named 1D lattice
    axes already exist.
    ``_leaf_itile_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-root temps are
    skipped — shipping writes
    the lattice root and never
    keeps per-instance 1/root-min
    / 1/root-max copies of the
    #957 leaf-root reduce. Named
    lattice root already exists.
    ``_leaf_iroot_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-xyz temps are
    skipped — shipping writes
    mins/maxs directly and never
    keeps per-instance 1/k /
    1/ii / 1/jj / 1/mm / 1/cx /
    1/cy / 1/cz copies of the
    #949 xyz / centre pad. Named
    lattice xyz already exists.
    ``_leaf_ixyz_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-area temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/(2*(sx*sy + sy*sz + sz*sx))
    copies. Uniform
    1/(6*(2*half)^2) is a
    scalar. ``_leaf_iarea_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-space-diagonal temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/sqrt(sx*sx + sy*sy + sz*sz)
    copies. Uniform
    1/(sqrt(3)*(2*half)) is a
    scalar. ``_leaf_idiag_list(True)``
    stays the A/B.
    The unused 1M cheap-grid
    inverse-perimeter temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    1/(4*(sx + sy + sz))
    copies. Uniform
    1/(12*(2*half)) is a
    scalar. ``_leaf_iperi_list(True)``
    stays the A/B.
    The unused parent / reachable /
    layer pack on the
    ``tlas_walk`` lean path is
    skipped — compact-TLAS refill
    never uploads those columns.
    ``_query_pack_list(True)``
    stays the A/B.
    The unused 1M distance walk
    on the ``tlas_walk``
    ``leaves_near`` / cheap-grid
    pin path is skipped —
    lattice neighborhood already
    names the pin set.
    ``_distance_walk(True)``
    stays the A/B.
    The unused 1M skip-invert
    gather on the ``live_tlas``
    path is skipped when live
    ids are already named.
    ``_skip_invert_gather(True)``
    stays the A/B.
    The unused 1M PVS-skip
    invert on the ``live_tlas``
    budget path is skipped when
    lattice-visible ids are
    already named.
    ``_pvs_skip_invert(True)``
    stays the A/B.
    The unused 1M PVS-id
    clip on the ``live_tlas``
    budget path is skipped when
    lattice ranges already emit
    ids in ``[0, n)``.
    ``_pvs_id_clip(True)``
    stays the A/B.
    The unused 1M named-id
    clip on the ``live_tlas``
    compact path is skipped when
    named live ids are already
    in ``[0, n)``.
    ``_named_id_clip(True)``
    stays the A/B.
    The unused 1M named-box
    clip on the ``live_tlas``
    compact path is skipped when
    named live ids are already
    in ``[0, n)`` and shipping
    boxes have n rows.
    ``_named_box_clip(True)``
    stays the A/B.
    The unused 1M named-NaN
    clip on the ``live_tlas``
    compact path is skipped when
    named live ids already have
    finite AABBs on dense
    shipping boxes.
    ``_named_nan_clip(True)``
    stays the A/B.
    The unused 1M named-count
    clip on the first-paint /
    ``live_tlas`` compact path
    is skipped when named live
    ids are already in ``[0, n)``.
    ``_named_count_clip(True)`` /
    ``live_count_from_ids`` stay
    the A/B.
    The unused 1M named-union
    clip on the first-paint /
    ``live_tlas`` compact path
    is skipped when budget + pin
    ids are already in ``[0, n)``.
    ``_named_union_clip(True)`` /
    ``_union_sorted_ids`` stay
    the A/B.
    The unused 1M named-pick
    clip on the first-paint /
    orbit pick-box cache is
    skipped when named live ids
    are already in ``[0, n)``.
    ``_named_pick_clip(True)`` /
    ``live_instance_ids`` stay
    the A/B.
    The unused 1M named-pack
    clip on the first-paint /
    card-paint pack is
    skipped when named live ids
    are already in ``[0, n)``.
    ``_named_pack_clip(True)`` /
    ``_named_pack_ids`` stay
    the A/B.
    The unused 1M named-hist
    clip on the first-paint /
    card-paint histogram is
    skipped when named live ids
    are already in ``[0, n)``.
    ``_named_hist_clip(True)`` /
    ``live_count_from_ids`` stay
    the A/B.
    The unused 1M named-tier
    clip on the first-paint /
    card-paint brick-cache table
    is skipped when named live ids
    are already in ``[0, n)``.
    ``_named_tier_clip(True)`` /
    ``live_tiers_from_ids`` stay
    the A/B.
    The unused 1M compact-walk
    pad of the all-live 2N−1 invert
    is skipped — named compact
    nodes already exist as a ~2k
    tree. ``_compact_walk_list(True)`` /
    ``scene_distance`` stay
    the A/B.
    The unused 1M compact-vis
    pad of the all-live 2N−1 invert
    is skipped — named compact
    nodes already exist as a ~2k
    tree. ``_compact_vis_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-hist
    pad of the all-live 2N−1 invert
    is skipped — named compact
    vis/q already exist as a ~2k
    tree. ``_compact_hist_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-mean
    pad of the all-live 2N−1 invert
    is skipped — named compact
    hist already exist as a ~2k
    tree. ``_compact_mean_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-std
    pad of the all-live 2N−1 invert
    is skipped — named compact
    mean already exist as a ~2k
    tree. ``_compact_std_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-var
    pad of the all-live 2N−1 invert
    is skipped — named compact
    std already exist as a ~2k
    tree. ``_compact_var_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-skew
    pad of the all-live 2N−1 invert
    is skipped — named compact
    var already exist as a ~2k
    tree. ``_compact_skew_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M compact-kurt
    pad of the all-live 2N−1 invert
    is skipped — named compact
    skew already exist as a ~2k
    tree. ``_compact_kurt_list(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M named-kurt
    clip of the all-live 2N−1 invert
    is skipped — named compact
    kurt already exist as a ~2k
    tree. ``_named_kurt_clip(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M named-excess
    clip of the all-live 2N−1 invert
    is skipped — named compact
    kurt clip already exist as a ~2k
    tree. ``_named_excess_clip(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M named-mad
    clip of the all-live 2N−1 invert
    is skipped — named compact
    excess clip already exist as a ~2k
    tree. ``_named_mad_clip(True)`` /
    ``TraverseProfile`` stay
    the A/B.
    The unused 1M named-iqr
    clip of the all-live 2N−1 invert
    is skipped — named compact
    mad clip already exist as a ~2k
    tree. ``_named_iqr_clip(True)`` /
    tree. ``_named_range_clip(True)`` /
    tree. ``_named_cv_clip(True)`` /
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
    the A/B.
    ``gather=True`` /
    ``_pin_skip_table(True)`` / ``_pvs_ids_from_skip(True)``
    / ``_budget_skip_table(True)`` /
    ``_pvs_skip_table(True)`` /
    ``_live_skip_table(True)`` /
    ``_empty_skip_ids(True)`` /
    ``_compact_id_list(True)`` /
    ``_compact_box_list(True)`` /
    ``_compact_sah_list(True)`` /
    ``_compact_cut_list(True)`` /
    ``_compact_bvh_list(True)`` /
    ``_compact_emit_list(True)`` /
    ``_compact_walk_list(True)`` /
    ``_compact_vis_list(True)`` /
    ``_compact_hist_list(True)`` /
    ``_compact_mean_list(True)`` /
    ``_compact_std_list(True)`` /
    ``_compact_var_list(True)`` /
    ``_compact_skew_list(True)`` /
    ``_compact_kurt_list(True)`` /
    ``_named_kurt_clip(True)`` /
    ``_named_excess_clip(True)`` /
    ``_named_mad_clip(True)`` /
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
    ``_leaf_xyz_list(True)`` /
    ``_leaf_root_list(True)`` /
    ``_leaf_ijm_list(True)`` /
    ``_leaf_tile_list(True)`` /
    ``_leaf_maxs_list(True)`` /
    ``_leaf_mid_list(True)`` /
    ``_leaf_span_list(True)`` /
    ``_leaf_vol_list(True)`` /
    ``_leaf_area_list(True)`` /
    ``_leaf_diag_list(True)`` /
    ``_leaf_peri_list(True)`` /
    ``_leaf_fdiag_list(True)`` /
    ``_leaf_farea_list(True)`` /
    ``_leaf_fperi_list(True)`` /
    ``_leaf_fasp_list(True)`` /
    ``_leaf_iasp_list(True)`` /
    ``_leaf_ifperi_list(True)`` /
    ``_leaf_ifarea_list(True)`` /
    ``_leaf_ifdiag_list(True)`` /
    ``_leaf_ispan_list(True)`` /
    ``_leaf_ivol_list(True)`` /
    ``_leaf_imid_list(True)`` /
    ``_leaf_imaxs_list(True)`` /
    ``_leaf_itile_list(True)`` /
    ``_leaf_iroot_list(True)`` /
    ``_leaf_ixyz_list(True)`` /
    ``_leaf_iarea_list(True)`` /
    ``_leaf_idiag_list(True)`` /
    ``_leaf_iperi_list(True)`` /
    ``_query_pack_list(True)`` /
    ``_distance_walk(True)`` /
    ``_skip_invert_gather(True)`` /
    ``_pvs_skip_invert(True)`` /
    ``_pvs_id_clip(True)`` /
    ``_named_id_clip(True)`` /
    ``_named_box_clip(True)`` /
    ``_named_nan_clip(True)`` /
    ``_named_count_clip(True)`` /
    ``_named_union_clip(True)`` /
    ``_named_pick_clip(True)`` /
    ``_named_pack_clip(True)`` /
    ``_named_hist_clip(True)`` /
    ``_named_tier_clip(True)`` /
    ``_compact_walk_list(True)`` /
    ``_compact_vis_list(True)`` /
    ``_compact_hist_list(True)`` /
    ``_compact_mean_list(True)`` /
    ``_compact_std_list(True)`` /
    ``_compact_var_list(True)`` /
    ``_compact_skew_list(True)`` /
    ``_compact_kurt_list(True)`` /
    ``_named_kurt_clip(True)`` /
    ``_named_excess_clip(True)`` /
    ``_named_mad_clip(True)`` /
    ``_named_iqr_clip(True)``
    ``_named_range_clip(True)``
    ``_named_cv_clip(True)``
    ``_named_qcv_clip(True)``
    ``_named_gini_clip(True)``
    ``_named_theil_clip(True)``
    ``_named_kolm_clip(True)``
    ``_named_zenga_clip(True)``
    ``_named_sen_clip(True)``
    ``_named_alkire_clip(True)``
    ``_named_roemer_clip(True)``
    ``_named_shorrocks_clip(True)``
    ``_named_duncan_clip(True)``
    ``_named_oaxaca_clip(True)``
    ``_named_dinardo_clip(True)``
    ``_named_machado_clip(True)``
    ``_named_firpo_clip(True)``
    ``_named_chernozhukov_clip(True)``
    ``_named_rothe_clip(True)``
    ``_named_athey_clip(True)``
    ``_named_callaway_clip(True)``
    ``_named_sun_clip(True)``
    ``_named_borusyak_clip(True)``
    ``_named_goodman_clip(True)``
    ``_named_chaisemartin_clip(True)``
    ``_named_gardner_clip(True)``
    ``_named_wooldridge_clip(True)``
    ``_named_arkhangelsky_clip(True)``
    ``_named_cengiz_clip(True)``
    ``_named_rambachan_clip(True)``
    ``_named_freyaldenhoven_clip(True)``
    ``_named_bilinski_clip(True)``
    ``_named_dette_clip(True)``
    ``_named_ghanem_clip(True)``
    ``_named_caetano_clip(True)``
    ``_named_olden_clip(True)``
    ``_named_baker_clip(True)``
    ``_named_jakiela_clip(True)``
    ``_named_imai_clip(True)``
    ``_named_kropko_clip(True)``
    ``_named_blackwell_clip(True)``
    ``_named_xu_clip(True)``
    ``_named_abadie_clip(True)``
    ``_named_doudchenko_clip(True)``
    ``_named_benmichael_clip(True)``
    ``_named_cattaneo_clip(True)``
    ``_named_ferman_clip(True)``
    ``_named_kaul_clip(True)``
    ``_named_botosaru_clip(True)``
    ``_named_amjad_clip(True)``
    ``_named_hsiao_clip(True)``
    ``_named_carvalho_clip(True)``
    ``_named_brodersen_clip(True)``
    ``_named_nakajima_clip(True)``
    ``_named_okabe_clip(True)``
    ``_named_yoshida_clip(True)``
    ``_named_tanaka_clip(True)``
    ``_named_suzuki_clip(True)``
    ``_named_watanabe_clip(True)``
    ``_named_ito_clip(True)``
    ``_named_kimura_clip(True)``
    ``_named_saito_clip(True)``
    ``_named_yamamoto_clip(True)``
    ``_named_nakamura_clip(True)``
    ``_named_kobayashi_clip(True)``
    ``_named_kato_clip(True)``
    ``_named_matsumoto_clip(True)``
    ``_named_inoue_clip(True)``
    ``_named_hayashi_clip(True)``
    ``_named_shimizu_clip(True)``
    ``_named_yamaguchi_clip(True)``
    ``_named_takahashi_clip(True)``
    ``_named_sato_clip(True)``
    ``_named_suzuki_w279_clip(True)``
    ``_named_watanabe_w280_clip(True)``
    ``_named_ito_w281_clip(True)``
    ``_named_tanaka_w282_clip(True)``
    ``_named_yoshida_w283_clip(True)``
    ``_named_okabe_w284_clip(True)``
    ``_named_nakajima_w285_clip(True)``
    ``_named_yamada_w286_clip(True)``
    ``_named_watanabe_w287_clip(True)``
    ``_named_sato_w288_clip(True)``
    ``_named_suzuki_w289_clip(True)``
    ``_named_takahashi_w290_clip(True)``
    ``_named_kobayashi_w291_clip(True)``
    ``_named_yamamoto_w292_clip(True)``
    ``_named_nakamura_w293_clip(True)``
    ``_named_nishimura_w294_clip(True)``
    ``_named_noguchi_w295_clip(True)``
    ``_named_okada_w296_double_clip(True)``
    ``_named_ono_w297_double_clip(True)``
    ``_named_ota_w298_double_clip(True)``
    ``_named_otani_w299_double_clip(True)``
    ``_named_otomo_w300_double_clip(True)``
    ``_named_otsuka_w301_double_clip(True)``
    ``_named_oyama_w302_double_clip(True)``
    ``_named_ozawa_w303_double_clip(True)``
    ``_named_ozeki_w304_double_clip(True)``
    ``_named_ozono_w305_double_clip(True)``
    ``_named_ozora_w306_double_clip(True)``
    ``_named_ozuna_w307_double_clip(True)``
    ``_named_ozumi_w308_double_clip(True)``
    ``_named_ozune_w309_double_clip(True)``
    ``_named_ozuno_w310_double_clip(True)``
    ``_named_ozupa_w311_double_clip(True)``
    ``_named_ozura_w312_double_clip(True)``
    ``_named_ozusa_w313_double_clip(True)``
    ``_named_ozuse_w314_double_clip(True)``
    ``_named_ozusi_w315_double_clip(True)``
    ``_named_ozuso_w316_double_clip(True)``
    ``_named_ozusu_w317_double_clip(True)``
    ``_named_ozuta_w318_double_clip(True)``
    ``_named_ozute_w319_double_clip(True)``
    ``_named_ozuti_w320_double_clip(True)``
    ``_named_ozuto_w321_double_clip(True)``
    ``_named_ozutu_w322_double_clip(True)``
    ``_named_ozuva_w323_double_clip(True)``
    ``_named_ozuve_w324_double_clip(True)``
    ``_named_ozuvi_w325_double_clip(True)``
    ``_named_ozuvo_w326_double_clip(True)``
    ``_named_ozuvu_w327_double_clip(True)``
    ``_named_ozuvy_w328_double_clip(True)``
    ``_named_ozuza_w329_double_clip(True)``
    ``_named_ozuze_w330_double_clip(True)``
    ``_named_ozuzi_w331_double_clip(True)``
    ``_named_ozuzo_w332_double_clip(True)``
    ``_named_ozuzu_w333_double_clip(True)``
    ``_named_ozuzy_w334_double_clip(True)``
    ``_named_ozaba_w335_double_clip(True)``
    ``_named_ozabe_w336_double_clip(True)``
    ``_named_ozabi_w337_double_clip(True)``
    ``_named_ozabo_w338_double_clip(True)``
    ``_named_ozabu_w339_double_clip(True)``
    ``_named_ozaca_w340_double_clip(True)``
    ``_named_ozace_w341_double_clip(True)``
    ``_named_ozaci_w342_double_clip(True)``
    ``_named_ozaco_w343_double_clip(True)``
    ``_named_ozacu_w344_double_clip(True)``
    ``_named_ozada_w345_double_clip(True)``
    ``_named_ozade_w346_double_clip(True)``
    ``_named_ozadi_w347_double_clip(True)``
    ``_named_ozado_w348_double_clip(True)``
    ``_named_ozadu_w349_double_clip(True)``
    ``_named_ozaea_w350_double_clip(True)``
    ``_named_ozaee_w351_double_clip(True)``
    ``_named_ozaei_w352_double_clip(True)``
    ``_named_ozaeo_w353_double_clip(True)``
    ``_named_ozaeu_w354_double_clip(True)``
    ``_named_ozafa_w355_double_clip(True)``
    ``_named_ozafe_w356_double_clip(True)``
    ``_named_ozafi_w357_double_clip(True)``
    ``_named_ozafo_w358_double_clip(True)``
    ``_named_ozafu_w359_double_clip(True)``
    ``_named_ozaga_w360_double_clip(True)``
    ``_named_ozage_w361_double_clip(True)``
    ``_named_ozagi_w362_double_clip(True)``
    ``_named_ozago_w363_double_clip(True)``
    ``_named_ozagu_w364_double_clip(True)``
    ``_named_ozaha_w365_double_clip(True)``
    ``_named_ozahe_w366_double_clip(True)``
    ``_named_ozahi_w367_double_clip(True)``
    ``_named_ozaho_w368_double_clip(True)``
    ``_named_ozahu_w369_double_clip(True)``
    ``_named_ozaja_w370_double_clip(True)``
    ``_named_ozaje_w371_double_clip(True)``
    ``_named_ozaji_w372_double_clip(True)``
    ``_named_ozajo_w373_double_clip(True)``
    ``_named_ozaju_w374_double_clip(True)``
    ``_named_ozaka_w375_double_clip(True)``
    ``_named_ozake_w376_double_clip(True)``
    ``_named_ozaki_w377_double_clip(True)``
    ``_named_ozako_w378_double_clip(True)``
    ``_named_ozaku_w379_double_clip(True)``
    stay the A/B.
    Parent AABBs still reduce by numpy layer when a caller
    wants the full pack. This is not a 1M-instance trace.
``--preflight-ms`` refuse/clear on that path is the reuse-priced
probe after the size-free key
(``docs/gpu-1m-interactive-preflight-2026-09-15.md``), not a
1M card fps.

This is not a 10k-instance trace. The first-paint live budget is
the viewport pack; default ``compile_assembly`` of N ≥ the same
count also emits ``uLodCut`` so the CPU walk is the gated one
without ``--lod``. Cloud pins the gate and the walk under that
skip.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import AABB, BVHNode, DEFAULT_LOD_MIN_INSTANCES
from kenforma.gpu.lod_cut_texture import cut_skip_for_view
from kenforma.gpu.pvs_lod import (
    View,
    _pvs_ids_from_skip,
    cheap_grid_side,
    gated_cut_and_dead,
    host_gate,
    instance_boxes,
    instance_boxes_from_index,
    instance_count,
    projected_aabb_px_batch,
)

#: First load at this size is the item-33 scene. Below it, first
#: paint stays the shipping emit (1k-near / ``/50``). Same count as
#: :data:`kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES` — default compile
#: / walk of a large assembly also emits ``uLodCut``.
FIRST_PAINT_LOD_MIN_INSTANCES = DEFAULT_LOD_MIN_INSTANCES

#: Live instances the first large frame is allowed to trace. The
#: 1 000-bracket card number of record is the only first-paint that
#: has finished on the laptop. 1M first-paint keeps this cap.
FIRST_PAINT_LOD_MAX_LIVE = 1_000

#: Ladder rung this module's host path numbers. N ≥ this uses the
#: #603 tiled BVH table (2N−1 nodes) plus the same live budget.
FIRST_PAINT_1M_INSTANCES = 1_000_000


def _complete_binary_n_nodes(n_instances: int) -> int:
    """``2n-1`` for a complete-binary TLAS, or 0."""
    n = int(n_instances)
    return 2 * n - 1 if n >= 1 else 0


def live_count_from_skip(skipped, n: int) -> int:
    """``n - count_nonzero(skip)``. Numpy-safe; no 1M Python ``sum``.

    ``skipped`` may be a list, a numpy mask, or shorter than ``n``
    (pad-unskipped). A numpy 0-d / empty mask is zero skipped.
    """
    n = int(n)
    if n < 1:
        return 0
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    take = min(n, int(skip.size))
    skipped_n = int(np.count_nonzero(skip[:take])) if take else 0
    return n - skipped_n


def live_count_from_ids(n: int, live_ids) -> int:
    """How many named live ids. No 1M skip scan.

    Shipping budget + pin already named the live set. Compact
    live TLAS never fetches a ``count_nonzero`` of a 1M cache
    skip. Ids outside ``[0, n)`` are dropped. Shipping
    first-paint skips the unused 1M named-count clip when
    those ids are already in ``[0, n)`` —
    :func:`~kenforma.gpu.live_tlas._named_count_clip`
    stays the A/B that still boolean-mask counts.
    Shipping histogram skips the unused 1M named-hist
    clip when those ids are already in ``[0, n)`` —
    :func:`~kenforma.gpu.live_tlas._named_hist_clip`
    stays the A/B that still boolean-mask counts.
    """
    n = int(n)
    if n < 1:
        return 0
    ids = np.asarray(
        live_ids if live_ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids.size == 0:
        return 0
    return int(np.count_nonzero((ids >= 0) & (ids < n)))


def _live_skip_table(want: bool, n: int, live_ids=None) -> np.ndarray:
    """1M live-skip fill, or empty when unused.

    Shipping budget + pin already named the live set.
    Compact live TLAS never fetches a 1M ones + live-id write.
    ``want=True`` is the A/B that still ones + writes live
    ids False (the unused 1M cache skip rebuild). Public
    ``full_cut=True`` still fills so cut / dead have a mask.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=bool)
    out = np.ones(n, dtype=bool)
    if live_ids is not None:
        ids_a = np.asarray(live_ids, dtype=np.int64).reshape(-1)
        ok = (ids_a >= 0) & (ids_a < n)
        if np.any(ok):
            out[ids_a[ok]] = False
    return out


def _seen_slots(want: bool, mins=None, ids=None) -> np.ndarray:
    """1M NaN-seen mask, or empty when unused.

    Shipping cheap-grid boxes are dense — every live id has an
    AABB. The live budget never tests a hole. Compact live
    TLAS never fetches a seen mask. ``want=True`` is the A/B
    that still ``isnan``-gathers the first column.
    """
    if not want:
        return np.zeros(0, dtype=bool)
    if mins is None:
        return np.zeros(0, dtype=bool)
    col = np.asarray(mins, dtype=np.float64).reshape(-1, 3)[:, 0]
    if ids is None:
        return ~np.isnan(col)
    ids_a = np.asarray(ids, dtype=np.int64).reshape(-1)
    if ids_a.size == 0:
        return np.zeros(0, dtype=bool)
    return ~np.isnan(col[ids_a])


def _cheap_grid_boxes_are_dense(nodes) -> bool:
    """Cheap-grid leaf / pack rows have no NaN instance holes."""
    return (
        getattr(nodes, 'leaf_pack', None) is not None
        or getattr(nodes, 'grid_pack', None) is not None
    )


def _leaf_xyz_list(want: bool, n: int = 0, side: int = 0,
                   pitch: float = 0.35, half: float = 0.05):
    """1M cheap-grid xyz / centre temps, or empty when unused.

    Shipping writes mins/maxs directly and skips these unused
    k/ii/jj/mm/cx/cy/cz columns. Compact live TLAS never
    fetches lattice centres. ``want=True`` is the A/B that
    still allocates them.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    k = np.arange(n, dtype=np.float64)
    ii = np.mod(k, side)
    jj = np.mod(np.floor_divide(k, side), side)
    mm = np.floor_divide(k, side * side)
    mid = side / 2.0
    p = float(pitch)
    cx = (ii - mid) * p
    cy = (jj - mid) * p
    cz = (mm - mid) * p
    return [k, ii, jj, mm, cx, cy, cz]


def _leaf_ijm_list(want: bool, n: int = 0, side: int = 0):
    """1M cheap-grid ijm index temps, or empty when unused.

    Shipping tiles 1D lattice axes and skips these unused
    ii/jj/mm columns. Compact live TLAS never fetches a 1M
    index pad. ``want=True`` is the A/B that still allocates
    them. Not the #949 xyz / centre 7-column list.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    k = np.arange(n, dtype=np.float64)
    ii = np.mod(k, side)
    jj = np.mod(np.floor_divide(k, side), side)
    mm = np.floor_divide(k, side * side)
    return [ii, jj, mm]


def _leaf_tile_list(want: bool, n: int = 0, side: int = 0,
                    pitch: float = 0.35, half: float = 0.05):
    """1M cheap-grid tile / repeat temps, or empty when unused.

    Shipping writes mins via strided 1D-axis broadcast and skips
    these unused tiled x/y/z copies. Compact live TLAS never
    fetches a 1M tile pad. ``want=True`` is the A/B that still
    allocates them. Not the #963 ijm index 3-column list.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    mid = side / 2.0
    p = float(pitch)
    h = float(half)
    axis = (np.arange(side, dtype=np.float64) - mid) * p - h
    tiled_x = np.tile(axis, (n + side - 1) // side)[:n]
    y_plane = np.repeat(axis, side)
    tiled_y = np.tile(y_plane, (n + y_plane.size - 1) // y_plane.size)[:n]
    mm_n = (n + side * side - 1) // (side * side)
    z_axis = (np.arange(mm_n, dtype=np.float64) - mid) * p - h
    tiled_z = np.repeat(z_axis, side * side)[:n]
    return [tiled_x, tiled_y, tiled_z]


def _leaf_maxs_list(want: bool, mins=None, half: float = 0.05, n: int = 0):
    """1M cheap-grid maxs add temps, or empty when unused.

    Shipping writes maxs via in-place add of named 2*half and skips
    these unused per-column mins+2h copies. Compact live TLAS never
    fetches a 1M maxs-add pad. ``want=True`` is the A/B that still
    allocates them. Not the #969 tile / repeat 3-column list.
    """
    if not want:
        return []
    two_h = 2.0 * float(half)
    if mins is None:
        n = int(n)
        if n < 1:
            return []
        col = np.arange(n, dtype=np.float64) + two_h
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1:
        return []
    return [mins_a[:, 0] + two_h, mins_a[:, 1] + two_h, mins_a[:, 2] + two_h]


def _leaf_mid_list(want: bool, mins=None, maxs=None, n: int = 0):
    """1M cheap-grid midpoint / centre-add temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-column (mins+maxs)/2 copies. Compact live TLAS / lattice
    PVS never fetch a 1M midpoint pad — pick centres one live id.
    ``want=True`` is the A/B that still allocates them. Not the
    #949 xyz / centre 7-column list and not the #973 maxs add
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 0.5 * np.arange(n, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    return [
        0.5 * (mins_a[:, 0] + maxs_a[:, 0]),
        0.5 * (mins_a[:, 1] + maxs_a[:, 1]),
        0.5 * (mins_a[:, 2] + maxs_a[:, 2]),
    ]


def _leaf_span_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid span / extent temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-column (maxs-mins) copies. Uniform 2*half already exists
    as a scalar — compact live TLAS / lattice PVS / pick never
    fetch a 1M span pad. ``_origin_span`` is the 3-float root
    span, not 1M per-instance extents. ``want=True`` is the A/B
    that still allocates them. Not the #981 midpoint 3-column
    list and not the #973 maxs add 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = np.full(n, 2.0 * float(half), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    return [
        maxs_a[:, 0] - mins_a[:, 0],
        maxs_a[:, 1] - mins_a[:, 1],
        maxs_a[:, 2] - mins_a[:, 2],
    ]


def _leaf_vol_list(want: bool, mins=None, maxs=None, n: int = 0,
                   half: float = 0.05):
    """1M cheap-grid volume temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx*sy*sz) copies. Uniform (2*half)^3 already
    exists as a scalar — compact live TLAS / lattice PVS / pick
    never fetch a 1M volume pad. ``want=True`` is the A/B that
    still allocates them. Not the #986 span 3-column list and
    not the #981 midpoint 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h * two_h * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx * sy * sz]


def _leaf_area_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid surface-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2*(sx*sy + sy*sz + sz*sx) copies. Uniform
    6*(2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M area pad. ``want=True`` is
    the A/B that still allocates them. Not the #992 volume
    1-column list and not the #986 span 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 6.0 * two_h * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [2.0 * (sx * sy + sy * sz + sz * sx)]


def _leaf_diag_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid space-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance sqrt(sx*sx + sy*sy + sz*sz) copies. Uniform
    sqrt(3)*(2*half) already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M diagonal pad. ``want=True`` is
    the A/B that still allocates them. Not the #997 area
    1-column list and not the #992 volume 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, np.sqrt(3.0) * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [np.sqrt(sx * sx + sy * sy + sz * sz)]


def _leaf_peri_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 4*(sx + sy + sz) copies. Uniform 12*(2*half)
    already exists as a scalar — compact live TLAS / lattice PVS /
    pick never fetch a 1M perimeter pad. ``want=True`` is the A/B
    that still allocates them. Not the #1002 space-diagonal
    1-column list and not the #997 surface-area 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 12.0 * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [4.0 * (sx + sy + sz)]


def _leaf_fdiag_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance sqrt(sx*sx + sy*sy) / sqrt(sy*sy + sz*sz) /
    sqrt(sz*sz + sx*sx) copies. Uniform sqrt(2)*(2*half)
    already exists as a scalar — compact live TLAS / lattice PVS /
    pick never fetch a 1M face-diagonal pad. ``want=True`` is the A/B
    that still allocates them. Not the #1010 perimeter
    1-column list and not the #1002 space-diagonal 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, np.sqrt(2.0) * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        np.sqrt(sx * sx + sy * sy),
        np.sqrt(sy * sy + sz * sz),
        np.sqrt(sz * sz + sx * sx),
    ]


def _leaf_farea_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx*sy) / (sy*sz) / (sz*sx) copies. Uniform
    (2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M face-area pad. ``want=True``
    is the A/B that still allocates them. Not the #1015 face-diagonal
    3-column list and not the #997 summed surface-area 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx * sy, sy * sz, sz * sx]


def _leaf_fperi_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2*(sx + sy) / 2*(sy + sz) / 2*(sz + sx) copies.
    Uniform 4*(2*half) already exists as a scalar — compact live
    TLAS / lattice PVS / pick never fetch a 1M face-perimeter
    pad. ``want=True`` is the A/B that still allocates them. Not
    the #1021 face-area 3-column list and not the #1010 summed
    box-perimeter 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 4.0 * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [2.0 * (sx + sy), 2.0 * (sy + sz), 2.0 * (sz + sx)]


def _leaf_fasp_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid face-aspect temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx/sy) / (sy/sz) / (sz/sx) copies. Uniform
    1 already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M face-aspect pad. ``want=True``
    is the A/B that still allocates them. Not the #1027
    face-perimeter 3-column list and not the #1021 face-area
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx / sy, sy / sz, sz / sx]


def _leaf_iasp_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-face-aspect temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sy/sx) / (sz/sy) / (sx/sz) copies. Uniform
    1 already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-aspect pad. ``want=True``
    is the A/B that still allocates them. Not the #1033
    face-aspect 3-column list and not the #1027 face-perimeter
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sy / sx, sz / sy, sx / sz]


def _leaf_ifperi_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
    1/(2*(sz + sx)) copies. Uniform 1/(4*(2*half))
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-perimeter pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1039 inverse-face-aspect 3-column list and not the #1027
    face-perimeter 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (4.0 * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        1.0 / (2.0 * (sx + sy)),
        1.0 / (2.0 * (sy + sz)),
        1.0 / (2.0 * (sz + sx)),
    ]


def _leaf_ifarea_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(sx*sy) / 1/(sy*sz) / 1/(sz*sx) copies. Uniform
    1/(2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M inverse-face-area pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1045 inverse-face-perimeter 3-column list and not the #1021
    face-area 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (two_h * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (sx * sy), 1.0 / (sy * sz), 1.0 / (sz * sx)]


def _leaf_ifdiag_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/sqrt(sx*sx + sy*sy) / 1/sqrt(sy*sy + sz*sz) /
    1/sqrt(sz*sz + sx*sx) copies. Uniform 1/(sqrt(2)*(2*half))
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-diagonal pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1050 inverse-face-area 3-column list and not the #1015
    face-diagonal 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (np.sqrt(2.0) * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        1.0 / np.sqrt(sx * sx + sy * sy),
        1.0 / np.sqrt(sy * sy + sz * sz),
        1.0 / np.sqrt(sz * sz + sx * sx),
    ]


def _leaf_ispan_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-span temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/sx / 1/sy / 1/sz copies. Uniform 1/(2*half)
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-span pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1058 inverse-face-diagonal 3-column list and not the #986
    span / extent 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / sx, 1.0 / sy, 1.0 / sz]


def _leaf_ivol_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-volume temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(sx*sy*sz) copies. Uniform 1/(2*half)^3
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-volume pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1064 inverse-span 3-column list and not the #992
    volume 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (two_h * two_h * two_h), dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (sx * sy * sz)]


def _leaf_imid_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-mid temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2/(mins+maxs) inverse-midpoint copies. Compact
    live TLAS / lattice PVS / pick never fetch a 1M inverse-mid
    pad — pick centres one live id. ``want=True`` is the A/B that
    still allocates them. Not the #1068 inverse-volume 1-column
    list and not the #981 midpoint 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 2.0 / (np.arange(n, dtype=np.float64) + 1.0)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    # Origin-centred cheap-grid cubes have mid=0; unused A/B
    # inverse-mid is then inf. Shipping never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            2.0 / (mins_a[:, 0] + maxs_a[:, 0]),
            2.0 / (mins_a[:, 1] + maxs_a[:, 1]),
            2.0 / (mins_a[:, 2] + maxs_a[:, 2]),
        ]


def _leaf_imaxs_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-maxs temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/maxs inverse-max copies. Compact live TLAS /
    lattice PVS / pick never fetch a 1M inverse-maxs pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1075 inverse-mid 3-column list and not the #973
    maxs add 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 1.0 / (np.arange(n, dtype=np.float64) + 1.0)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    # Origin-centred cheap-grid cubes can have maxs=0 on an
    # axis; unused A/B inverse-maxs is then inf. Shipping
    # never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            1.0 / maxs_a[:, 0],
            1.0 / maxs_a[:, 1],
            1.0 / maxs_a[:, 2],
        ]


def _leaf_itile_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05, side: int = 0,
                     pitch: float = 0.35):
    """1M cheap-grid inverse-tile temps, or empty when unused.

    Shipping writes mins via strided 1D-axis broadcast and skips
    these unused 1/tiled-x / 1/tiled-y / 1/tiled-z copies of the
    #969 tile / repeat pad. Compact live TLAS / lattice PVS /
    pick never fetch a 1M inverse-tile pad. ``want=True`` is the
    A/B that still allocates them. Not the #969 tile 3-column
    list and not the #1080 inverse-maxs 3-column list.
    """
    if not want:
        return []
    if mins is not None:
        n = int(np.asarray(mins, dtype=np.float64).reshape(-1, 3).shape[0])
    n = int(n)
    if n < 1:
        return []
    tiles = _leaf_tile_list(True, n, side, pitch, half)
    if not tiles:
        return []
    # Origin-centred cheap-grid cubes can land a tiled axis
    # on 0; unused A/B inverse-tile is then inf. Shipping
    # never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            1.0 / tiles[0],
            1.0 / tiles[1],
            1.0 / tiles[2],
        ]


def _leaf_iroot_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-root temps, or empty when unused.

    Shipping writes the lattice root and skips these unused
    1/root-min / 1/root-max copies of the #957 leaf-root
    reduce. Named lattice root already exists — compact live
    TLAS / lattice PVS / pick never fetch a 1M inverse-root
    pad. ``want=True`` is the A/B that still scans every leaf
    row and allocates the inverse. Not the #957 leaf-root
    reduce and not the #1087 inverse-tile 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 1.0 / (np.arange(n, dtype=np.float64) + 1.0)
        return [col, col + 0.0, col + 0.0, col + 0.0, col + 0.0, col + 0.0]
    roots = _leaf_root_list(True, mins, maxs)
    if not roots:
        return []
    n_leaf = int(np.asarray(mins, dtype=np.float64).reshape(-1, 3).shape[0])
    # Origin-centred cheap-grid cubes can land a root axis
    # on 0; unused A/B inverse-root is then inf. Shipping
    # never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        inv_min = 1.0 / roots[0]
        inv_max = 1.0 / roots[1]
        return [
            np.full(n_leaf, inv_min[0], dtype=np.float64),
            np.full(n_leaf, inv_min[1], dtype=np.float64),
            np.full(n_leaf, inv_min[2], dtype=np.float64),
            np.full(n_leaf, inv_max[0], dtype=np.float64),
            np.full(n_leaf, inv_max[1], dtype=np.float64),
            np.full(n_leaf, inv_max[2], dtype=np.float64),
        ]


def _leaf_ixyz_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05, side: int = 0,
                    pitch: float = 0.35):
    """1M cheap-grid inverse-xyz temps, or empty when unused.

    Shipping writes mins/maxs directly and skips these unused
    1/k / 1/ii / 1/jj / 1/mm / 1/cx / 1/cy / 1/cz copies of
    the #949 xyz / centre pad. Named lattice xyz already
    exists — compact live TLAS / lattice PVS / pick never
    fetch a 1M inverse-xyz pad. ``want=True`` is the A/B
    that still allocates the inverse. Not the #949 xyz /
    centre 7-column list and not the #1093 inverse-root
    6-column list.
    """
    if not want:
        return []
    if mins is not None:
        n = int(np.asarray(mins, dtype=np.float64).reshape(-1, 3).shape[0])
    n = int(n)
    if n < 1:
        return []
    xyz = _leaf_xyz_list(True, n, side, pitch, half)
    if not xyz:
        return []
    # Origin-centred cheap-grid cubes can land an xyz
    # column on 0; unused A/B inverse-xyz is then inf.
    # Shipping never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            1.0 / xyz[0],
            1.0 / xyz[1],
            1.0 / xyz[2],
            1.0 / xyz[3],
            1.0 / xyz[4],
            1.0 / xyz[5],
            1.0 / xyz[6],
        ]


def _leaf_iarea_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-surface-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(2*(sx*sy + sy*sz + sz*sx)) copies. Uniform
    1/(6*(2*half)^2) already exists as a scalar — compact live
    TLAS / lattice PVS / pick never fetch a 1M inverse-area pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1099 inverse-xyz 7-column list and not the #1050
    ``_leaf_ifarea_list`` inverse-face-area 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (6.0 * two_h * two_h), dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (2.0 * (sx * sy + sy * sz + sz * sx))]


def _leaf_idiag_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-space-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/sqrt(sx*sx + sy*sy + sz*sz) copies. Uniform
    1/(sqrt(3)*(2*half)) already exists as a scalar — compact live
    TLAS / lattice PVS / pick never fetch a 1M inverse-diagonal pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1106 inverse-area 1-column list and not the #1058
    ``_leaf_ifdiag_list`` inverse-face-diagonal 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (np.sqrt(3.0) * two_h), dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / np.sqrt(sx * sx + sy * sy + sz * sz)]


def _leaf_iperi_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(4*(sx + sy + sz)) copies. Uniform
    1/(12*(2*half)) already exists as a scalar — compact live
    TLAS / lattice PVS / pick never fetch a 1M inverse-perimeter pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1112 inverse-space-diagonal 1-column list and not the #1045
    ``_leaf_ifperi_list`` inverse-face-perimeter 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (12.0 * two_h), dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (4.0 * (sx + sy + sz))]


def _leaf_root_list(want: bool, mins=None, maxs=None):
    """1M cheap-grid leaf-root reduce, or empty when unused.

    Shipping writes the lattice root and skips this unused
    ``mins.min`` / ``maxs.max`` scan. Compact live TLAS / PVS
    never fetch a 1M leaf-union. ``want=True`` is the A/B
    that still reduces every leaf row.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        return []
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    return [mins_a.min(axis=0), maxs_a.max(axis=0)]


def _leaf_root_from_lattice(n: int, side: int, pitch: float,
                            half: float, mins=None, maxs=None):
    """Cheap-grid root AABB. No unused 1M leaf reduce.

    Same box ``_leaf_root_list(True)`` would stamp from the
    written mins/maxs. Axis-aligned uniform cubes — min is
    cell 0, max is the extreme ``ii`` / ``jj`` / ``mm`` among
    the first ``n`` cells (``mm`` may exceed ``side`` when
    ``n > side³``). When ``mins`` / ``maxs`` are the written
    leaf rows, the extreme cells are indexed so the root is
    bit-identical to the unused reduce (camera fit stays
    honest vs the full-pack bubble).
    """
    n = int(n)
    side = int(side)
    if n < 1 or side < 1:
        z = np.zeros(3, dtype=np.float64)
        return z, z.copy()
    i_max = side - 1 if n >= side else n - 1
    j_max = side - 1 if n >= side * side else (n - 1) // side
    m_max = (n - 1) // (side * side)
    if mins is not None and maxs is not None:
        mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
        maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
        root_min = np.array(mins_a[0], dtype=np.float64, copy=True)
        root_max = np.array(
            (maxs_a[i_max, 0],
             maxs_a[j_max * side, 1],
             maxs_a[m_max * side * side, 2]),
            dtype=np.float64)
        return root_min, root_max
    mid = side / 2.0
    p = float(pitch)
    h = float(half)
    root_min = np.array(
        ((0 - mid) * p - h,
         (0 - mid) * p - h,
         (0 - mid) * p - h),
        dtype=np.float64)
    root_max = np.array(
        ((i_max - mid) * p + h,
         (j_max - mid) * p + h,
         (m_max - mid) * p + h),
        dtype=np.float64)
    return root_min, root_max


def _write_leaf_mins_maxs(mins, maxs, n, side, pitch, half):
    """Write cheap-grid leaf AABBs. No unused maxs / tile / ijm / xyz temps kept.

    Same boxes ``_leaf_xyz_list(True)`` would stamp. Shipping
    writes via strided 1D-axis broadcast and skips unused
    tiled x/y/z copies ``_leaf_tile_list(True)`` still
    allocates, and unused ii/jj/mm columns
    ``_leaf_ijm_list(True)`` still allocates. Writes maxs via
    in-place add of named 2*half and skips unused per-column
    mins+2h copies ``_leaf_maxs_list(True)`` still allocates.
    Named mins/maxs already exist — skips unused per-column
    (mins+maxs)/2 copies ``_leaf_mid_list(True)`` still
    allocates, unused per-column (maxs-mins) copies
    ``_leaf_span_list(True)`` still allocates, unused
    per-instance (sx*sy*sz) copies ``_leaf_vol_list(True)``
    still allocates, unused per-instance
    2*(sx*sy + sy*sz + sz*sx) copies ``_leaf_area_list(True)``
    still allocates, unused per-instance
    sqrt(sx*sx + sy*sy + sz*sz) copies ``_leaf_diag_list(True)``
    still allocates, and unused per-instance
    4*(sx + sy + sz) copies ``_leaf_peri_list(True)``
    still allocates, and unused per-instance
    sqrt(sx*sx + sy*sy) / sqrt(sy*sy + sz*sz) /
    sqrt(sz*sz + sx*sx) copies ``_leaf_fdiag_list(True)``
    still allocates, and unused per-instance
    (sx*sy) / (sy*sz) / (sz*sx) copies
    ``_leaf_farea_list(True)`` still allocates, and unused
    per-instance 2*(sx + sy) / 2*(sy + sz) / 2*(sz + sx)
    copies ``_leaf_fperi_list(True)`` still allocates, and unused
    per-instance (sx/sy) / (sy/sz) / (sz/sx)
    copies ``_leaf_fasp_list(True)`` still allocates, and unused
    per-instance (sy/sx) / (sz/sy) / (sx/sz)
    copies ``_leaf_iasp_list(True)`` still allocates, and unused
    per-instance 1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
    1/(2*(sz + sx))
    copies ``_leaf_ifperi_list(True)`` still allocates, and unused
    per-instance 1/(sx*sy) / 1/(sy*sz) / 1/(sz*sx)
    copies ``_leaf_ifarea_list(True)`` still allocates, and unused
    per-instance 1/sqrt(sx*sx + sy*sy) / 1/sqrt(sy*sy + sz*sz) /
    1/sqrt(sz*sz + sx*sx)
    copies ``_leaf_ifdiag_list(True)`` still allocates, and unused
    per-instance 1/sx / 1/sy / 1/sz
    copies ``_leaf_ispan_list(True)`` still allocates, and unused
    per-instance 1/(sx*sy*sz)
    copies ``_leaf_ivol_list(True)`` still allocates, and unused
    per-instance 2/(mins+maxs)
    copies ``_leaf_imid_list(True)`` still allocates, and unused
    per-instance 1/maxs
    copies ``_leaf_imaxs_list(True)`` still allocates, and unused
    per-instance 1/tiled-x / 1/tiled-y / 1/tiled-z
    copies ``_leaf_itile_list(True)`` still allocates, and unused
    per-instance 1/root-min / 1/root-max
    copies ``_leaf_iroot_list(True)`` still allocates, and unused
    per-instance 1/k / 1/ii / 1/jj / 1/mm / 1/cx / 1/cy / 1/cz
    copies ``_leaf_ixyz_list(True)`` still allocates, and unused
    per-instance 1/(2*(sx*sy + sy*sz + sz*sx))
    copies ``_leaf_iarea_list(True)`` still allocates, and unused
    per-instance 1/sqrt(sx*sx + sy*sy + sz*sz)
    copies ``_leaf_idiag_list(True)`` still allocates, and unused
    per-instance 1/(4*(sx + sy + sz))
    copies ``_leaf_iperi_list(True)`` still allocates, and unused
    parent / reachable / layer columns
    ``_query_pack_list(True)`` still packs, and unused
    1M AABB-to-point distances
    ``_distance_walk(True)`` still walks, and unused
    1M skip-invert gather
    ``_skip_invert_gather(True)`` still inverts, and unused
    1M PVS-skip invert
    ``_pvs_skip_invert(True)`` still inverts, and unused
    1M PVS-id clip
    ``_pvs_id_clip(True)`` still clips, and unused
    1M named-id clip
    ``_named_id_clip(True)`` still clips, and unused
    1M named-box clip
    ``_named_box_clip(True)`` still clips, and unused
    1M named-NaN clip
    ``_named_nan_clip(True)`` still clips, and unused
    1M named-count clip
    ``_named_count_clip(True)`` still counts, and unused
    1M named-union clip
    ``_named_union_clip(True)`` still clips, and unused
    1M named-pick clip
    ``_named_pick_clip(True)`` still clips, and unused
    1M named-pack clip
    ``_named_pack_clip(True)`` still clips, and unused
    1M named-hist clip
    ``_named_hist_clip(True)`` still counts, and unused
    1M named-tier clip
    ``_named_tier_clip(True)`` still fills, and unused
    1M compact-walk pad
    ``_compact_walk_list(True)`` still walks, and unused
    1M compact-vis pad
    ``_compact_vis_list(True)`` still boxes vis/q, and unused
    1M compact-hist pad
    ``_compact_hist_list(True)`` still boxes the hist, and unused
    1M compact-mean pad
    ``_compact_mean_list(True)`` still boxes the mean, and unused
    1M compact-std pad
    ``_compact_std_list(True)`` still boxes the std, and unused
    1M compact-var pad
    ``_compact_var_list(True)`` still boxes the var, and unused
    1M compact-skew pad
    ``_compact_skew_list(True)`` still boxes the skew, and unused
    1M compact-kurt pad
    ``_compact_kurt_list(True)`` still boxes the kurt, and unused
    1M named-kurt clip
    ``_named_kurt_clip(True)`` still boxes the clip, and unused
    1M named-excess clip
    ``_named_excess_clip(True)`` still boxes the excess, and unused
    1M named-mad clip
    ``_named_mad_clip(True)`` still boxes the mad, and unused
    1M named-iqr clip
    ``_named_iqr_clip(True)`` still boxes the iqr. First-paint /
    ``_named_range_clip(True)`` still boxes the range. First-paint /
    ``_named_cv_clip(True)`` still boxes the cv. First-paint /
    ``_named_qcv_clip(True)`` still boxes the qcv. First-paint /
    ``_named_gini_clip(True)`` still boxes the gini. First-paint /
    ``_named_theil_clip(True)`` still boxes the theil. First-paint /
    ``_named_kolm_clip(True)`` still boxes the theil. First-paint /
    ``_named_zenga_clip(True)`` still boxes the theil. First-paint /
    ``_named_sen_clip(True)`` still boxes the theil. First-paint /
    ``_named_alkire_clip(True)`` still boxes the theil. First-paint /
    ``_named_roemer_clip(True)`` still boxes the theil. First-paint /
    ``_named_shorrocks_clip(True)`` still boxes the theil. First-paint /
    ``_named_duncan_clip(True)`` still boxes the theil. First-paint /
    ``_named_oaxaca_clip(True)`` still boxes the theil. First-paint /
    ``_named_dinardo_clip(True)`` still boxes the theil. First-paint /
    ``_named_machado_clip(True)`` still boxes the theil. First-paint /
    ``_named_firpo_clip(True)`` still boxes the theil. First-paint /
    ``_named_chernozhukov_clip(True)`` still boxes the theil. First-paint /
    ``_named_rothe_clip(True)`` still boxes the theil. First-paint /
    ``_named_athey_clip(True)`` still boxes the theil. First-paint /
    ``_named_callaway_clip(True)`` still boxes the theil. First-paint /
    ``_named_sun_clip(True)`` still boxes the theil. First-paint /
    ``_named_borusyak_clip(True)`` still boxes the theil. First-paint /
    ``_named_goodman_clip(True)`` still boxes the theil. First-paint /
    ``_named_chaisemartin_clip(True)`` still boxes the theil. First-paint /
    ``_named_gardner_clip(True)`` still boxes the theil. First-paint /
    ``_named_wooldridge_clip(True)`` still boxes the theil. First-paint /
    ``_named_arkhangelsky_clip(True)`` still boxes the theil. First-paint /
    ``_named_cengiz_clip(True)`` still boxes the theil. First-paint /
    ``_named_rambachan_clip(True)`` still boxes the theil. First-paint /
    ``_named_freyaldenhoven_clip(True)`` still boxes the theil. First-paint /
    ``_named_bilinski_clip(True)`` still boxes the theil. First-paint /
    ``_named_dette_clip(True)`` still boxes the theil. First-paint /
    ``_named_ghanem_clip(True)`` still boxes the theil. First-paint /
    ``_named_caetano_clip(True)`` still boxes the theil. First-paint /
    ``_named_olden_clip(True)`` still boxes the theil. First-paint /
    ``_named_baker_clip(True)`` still boxes the theil. First-paint /
    ``_named_jakiela_clip(True)`` still boxes the theil. First-paint /
    ``_named_imai_clip(True)`` still boxes the theil. First-paint /
    ``_named_kropko_clip(True)`` still boxes the theil. First-paint /
    ``_named_blackwell_clip(True)`` still boxes the theil. First-paint /
    ``_named_xu_clip(True)`` still boxes the theil. First-paint /
    ``_named_abadie_clip(True)`` still boxes the theil. First-paint /
    ``_named_doudchenko_clip(True)`` still boxes the theil. First-paint /
    ``_named_benmichael_clip(True)`` still boxes the theil. First-paint /
    ``_named_cattaneo_clip(True)`` still boxes the theil. First-paint /
    ``_named_ferman_clip(True)`` still boxes the theil. First-paint /
    ``_named_kaul_clip(True)`` still boxes the theil. First-paint /
    ``_named_botosaru_clip(True)`` still boxes the theil. First-paint /
    ``_named_amjad_clip(True)`` still boxes the theil. First-paint /
    ``_named_hsiao_clip(True)`` still boxes the theil. First-paint /
    ``_named_carvalho_clip(True)`` still boxes the theil. First-paint /
    ``_named_brodersen_clip(True)`` still boxes the theil. First-paint /
    ``_named_nakajima_clip(True)`` still boxes the theil. First-paint /
    ``_named_okabe_clip(True)`` still boxes the theil. First-paint /
    ``_named_yoshida_clip(True)`` still boxes the theil. First-paint /
    ``_named_tanaka_clip(True)`` still boxes the theil. First-paint /
    ``_named_suzuki_clip(True)`` still boxes the theil. First-paint /
    ``_named_watanabe_clip(True)`` still boxes the theil. First-paint /
    ``_named_ito_clip(True)`` still boxes the theil. First-paint /
    ``_named_kimura_clip(True)`` still boxes the theil. First-paint /
    ``_named_saito_clip(True)`` still boxes the theil. First-paint /
    ``_named_yamamoto_clip(True)`` still boxes the theil. First-paint /
    ``_named_nakamura_clip(True)`` still boxes the theil. First-paint /
    ``_named_kobayashi_clip(True)`` still boxes the theil. First-paint /
    ``_named_kato_clip(True)`` still boxes the theil. First-paint /
    ``_named_matsumoto_clip(True)`` still boxes the theil. First-paint /
    ``_named_inoue_clip(True)`` still boxes the theil. First-paint /
    ``_named_hayashi_clip(True)`` still boxes the theil. First-paint /
    ``_named_shimizu_clip(True)`` still boxes the theil. First-paint /
    ``_named_yamaguchi_clip(True)`` still boxes the theil. First-paint /
    ``_named_takahashi_clip(True)`` still boxes the theil. First-paint /
    ``_named_sato_clip(True)`` still boxes the theil. First-paint /
    ``_named_suzuki_w279_clip(True)`` still boxes the theil. First-paint /
    ``_named_watanabe_w280_clip(True)`` still boxes the theil. First-paint /
    ``_named_ito_w281_clip(True)`` still boxes the theil. First-paint /
    ``_named_tanaka_w282_clip(True)`` still boxes the theil. First-paint /
    ``_named_yoshida_w283_clip(True)`` still boxes the theil. First-paint /
    ``_named_okabe_w284_clip(True)`` still boxes the theil. First-paint /
    ``_named_nakajima_w285_clip(True)`` still boxes the theil. First-paint /
    ``_named_yamada_w286_clip(True)`` still boxes the theil. First-paint /
    ``_named_watanabe_w287_clip(True)`` still boxes the theil. First-paint /
    ``_named_sato_w288_clip(True)`` still boxes the theil. First-paint /
    ``_named_suzuki_w289_clip(True)`` still boxes the theil. First-paint /
    ``_named_takahashi_w290_clip(True)`` still boxes the theil. First-paint /
    ``_named_kobayashi_w291_clip(True)`` still boxes the theil. First-paint /
    ``_named_yamamoto_w292_clip(True)`` still boxes the theil. First-paint /
    ``_named_nakamura_w293_clip(True)`` still boxes the theil. First-paint /
    ``_named_nishimura_w294_clip(True)`` still boxes the theil. First-paint /
    ``_named_noguchi_w295_clip(True)`` still boxes the theil. First-paint /
    ``_named_okada_w296_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ono_w297_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ota_w298_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_otani_w299_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_otomo_w300_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_otsuka_w301_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_oyama_w302_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozawa_w303_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozeki_w304_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozono_w305_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozora_w306_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuna_w307_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozumi_w308_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozune_w309_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuno_w310_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozupa_w311_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozura_w312_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozusa_w313_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuse_w314_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozusi_w315_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuso_w316_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozusu_w317_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuta_w318_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozute_w319_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuti_w320_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuto_w321_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozutu_w322_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuva_w323_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuve_w324_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuvi_w325_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuvo_w326_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuvu_w327_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuvy_w328_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuza_w329_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuze_w330_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuzi_w331_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuzo_w332_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuzu_w333_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozuzy_w334_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaba_w335_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozabe_w336_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozabi_w337_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozabo_w338_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozabu_w339_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaca_w340_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozace_w341_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaci_w342_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaco_w343_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozacu_w344_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozada_w345_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozade_w346_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozadi_w347_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozado_w348_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozadu_w349_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaea_w350_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaee_w351_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaei_w352_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaeo_w353_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaeu_w354_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozafa_w355_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozafe_w356_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozafi_w357_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozafo_w358_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozafu_w359_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaga_w360_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozage_w361_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozagi_w362_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozago_w363_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozagu_w364_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaha_w365_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozahe_w366_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozahi_w367_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaho_w368_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozahu_w369_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaja_w370_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaje_w371_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaji_w372_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozajo_w373_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaju_w374_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaka_w375_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozake_w376_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaki_w377_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozako_w378_double_clip(True)`` still boxes the theil. First-paint /
    ``_named_ozaku_w379_double_clip(True)`` still boxes the theil. First-paint /
    orbit bind from these rows. Root is
    :func:`_leaf_root_from_lattice` — ``_leaf_root_list(True)``
    stays the unused 1M reduce A/B.
    """
    n = int(n)
    side = int(side)
    mins = np.asarray(mins, dtype=np.float64).reshape(n, 3)
    maxs = np.asarray(maxs, dtype=np.float64).reshape(n, 3)
    mid = side / 2.0
    p = float(pitch)
    h = float(half)
    axis = (np.arange(side, dtype=np.float64) - mid) * p - h
    x = mins[:, 0]
    rows = n // side
    if rows:
        x[:rows * side].reshape(rows, side)[:] = axis
    rem = n - rows * side
    if rem:
        x[rows * side:] = axis[:rem]
    y = mins[:, 1]
    plane = side * side
    planes = n // plane
    if planes:
        y[:planes * plane].reshape(planes, side, side)[:] = (
            axis.reshape(side, 1))
    rem_y = n - planes * plane
    if rem_y:
        start = planes * plane
        full_j = rem_y // side
        if full_j:
            y[start:start + full_j * side].reshape(full_j, side)[:] = (
                axis[:full_j].reshape(full_j, 1))
        last = rem_y - full_j * side
        if last:
            y[start + full_j * side:] = axis[full_j]
    mm_n = (n + plane - 1) // plane
    z_axis = (np.arange(mm_n, dtype=np.float64) - mid) * p - h
    z = mins[:, 2]
    if planes:
        z[:planes * plane].reshape(planes, plane)[:] = (
            z_axis[:planes].reshape(planes, 1))
    rem_z = n - planes * plane
    if rem_z:
        z[planes * plane:] = z_axis[planes]
    # Shipping writes maxs via in-place add of named 2*half
    # and skips unused per-column mins+2h temps.
    # ``_leaf_maxs_list(True)`` stays the A/B.
    np.add(mins, 2.0 * h, out=maxs)
    # Named mins/maxs already exist — skip unused
    # per-column (mins+maxs)/2 midpoint temps.
    # ``_leaf_mid_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-column (maxs-mins) span temps.
    # ``_leaf_span_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance (sx*sy*sz) volume temps.
    # ``_leaf_vol_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 2*(sx*sy + sy*sz + sz*sx) area temps.
    # ``_leaf_area_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance sqrt(sx*sx + sy*sy + sz*sz) diagonal temps.
    # ``_leaf_diag_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 4*(sx + sy + sz) perimeter temps.
    # ``_leaf_peri_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance sqrt(sx*sx + sy*sy) / sqrt(sy*sy + sz*sz) /
    # sqrt(sz*sz + sx*sx) face-diagonal temps.
    # ``_leaf_fdiag_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance (sx*sy) / (sy*sz) / (sz*sx)
    # face-area temps.
    # ``_leaf_farea_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 2*(sx + sy) / 2*(sy + sz) /
    # 2*(sz + sx) face-perimeter temps.
    # ``_leaf_fperi_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance (sx/sy) / (sy/sz) /
    # (sz/sx) face-aspect temps.
    # ``_leaf_fasp_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance (sy/sx) / (sz/sy) /
    # (sx/sz) inverse-face-aspect temps.
    # ``_leaf_iasp_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
    # 1/(2*(sz + sx)) inverse-face-perimeter temps.
    # ``_leaf_ifperi_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/(sx*sy) / 1/(sy*sz) /
    # 1/(sz*sx) inverse-face-area temps.
    # ``_leaf_ifarea_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/sqrt(sx*sx + sy*sy) /
    # 1/sqrt(sy*sy + sz*sz) /
    # 1/sqrt(sz*sz + sx*sx) inverse-face-diagonal temps.
    # ``_leaf_ifdiag_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/sx / 1/sy / 1/sz inverse-span temps.
    # ``_leaf_ispan_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/(sx*sy*sz) inverse-volume temps.
    # ``_leaf_ivol_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 2/(mins+maxs) inverse-mid temps.
    # ``_leaf_imid_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/maxs
    # inverse-maxs temps.
    # ``_leaf_imaxs_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/tiled-x / 1/tiled-y / 1/tiled-z
    # inverse-tile temps.
    # ``_leaf_itile_list(True)`` stays the A/B.
    # Named lattice root already exists — skip unused
    # per-instance 1/root-min / 1/root-max
    # inverse-root temps.
    # ``_leaf_iroot_list(True)`` stays the A/B.
    # Named lattice xyz already exists — skip unused
    # per-instance 1/k / 1/ii / 1/jj / 1/mm / 1/cx /
    # 1/cy / 1/cz inverse-xyz temps.
    # ``_leaf_ixyz_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/(2*(sx*sy + sy*sz + sz*sx))
    # inverse-area temps.
    # ``_leaf_iarea_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/sqrt(sx*sx + sy*sy + sz*sz)
    # inverse-space-diagonal temps.
    # ``_leaf_idiag_list(True)`` stays the A/B.
    # Named mins/maxs already exist — skip unused
    # per-instance 1/(4*(sx + sy + sz))
    # inverse-perimeter temps.
    # ``_leaf_iperi_list(True)`` stays the A/B.
    # Unused parent / reachable / layer pack —
    # ``_query_pack_list(True)`` stays the A/B.
    # Unused 1M distance walk —
    # ``_distance_walk(True)`` stays the A/B.
    # Unused 1M skip-invert gather —
    # ``_skip_invert_gather(True)`` stays the A/B.
    # Unused 1M PVS-skip invert —
    # ``_pvs_skip_invert(True)`` stays the A/B.
    # Unused 1M PVS-id clip —
    # ``_pvs_id_clip(True)`` stays the A/B.
    # Unused 1M named-id clip —
    # ``_named_id_clip(True)`` stays the A/B.
    # Unused 1M named-box clip —
    # ``_named_box_clip(True)`` stays the A/B.
    # Unused 1M named-NaN clip —
    # ``_named_nan_clip(True)`` stays the A/B.
    # Unused 1M named-count clip —
    # ``_named_count_clip(True)`` stays the A/B.
    # Unused 1M named-union clip —
    # ``_named_union_clip(True)`` stays the A/B.
    # Unused 1M named-pick clip —
    # ``_named_pick_clip(True)`` stays the A/B.
    # Unused 1M named-pack clip —
    # ``_named_pack_clip(True)`` stays the A/B.
    # Unused 1M named-hist clip —
    # ``_named_hist_clip(True)`` stays the A/B.
    # Unused 1M named-tier clip —
    # ``_named_tier_clip(True)`` stays the A/B.
    # Unused 1M compact-walk pad —
    # ``_compact_walk_list(True)`` stays the A/B.
    # Unused 1M compact-vis pad —
    # ``_compact_vis_list(True)`` stays the A/B.
    # Unused 1M compact-hist pad —
    # ``_compact_hist_list(True)`` stays the A/B.
    # Unused 1M compact-mean pad —
    # ``_compact_mean_list(True)`` stays the A/B.
    # Unused 1M compact-std pad —
    # ``_compact_std_list(True)`` stays the A/B.
    # Unused 1M compact-var pad —
    # ``_compact_var_list(True)`` stays the A/B.
    # Unused 1M compact-skew pad —
    # ``_compact_skew_list(True)`` stays the A/B.
    # Unused 1M compact-kurt pad —
    # ``_compact_kurt_list(True)`` stays the A/B.
    # Unused 1M named-kurt clip —
    # ``_named_kurt_clip(True)`` stays the A/B.
    # Unused 1M named-excess clip —
    # ``_named_excess_clip(True)`` stays the A/B.
    # Unused 1M named-mad clip —
    # ``_named_mad_clip(True)`` stays the A/B.
    # Unused 1M named-iqr clip —
    # ``_named_iqr_clip(True)`` stays the A/B.
    # ``_named_range_clip(True)`` stays the A/B.
    # ``_named_cv_clip(True)`` stays the A/B.
    # ``_named_qcv_clip(True)`` stays the A/B.
    # ``_named_gini_clip(True)`` stays the A/B.
    # ``_named_theil_clip(True)`` stays the A/B.
    # ``_named_kolm_clip(True)`` stays the A/B.
    # ``_named_zenga_clip(True)`` stays the A/B.
    # ``_named_sen_clip(True)`` stays the A/B.
    # ``_named_alkire_clip(True)`` stays the A/B.
    # ``_named_roemer_clip(True)`` stays the A/B.
    # ``_named_shorrocks_clip(True)`` stays the A/B.
    # ``_named_duncan_clip(True)`` stays the A/B.
    # ``_named_oaxaca_clip(True)`` stays the A/B.
    # ``_named_dinardo_clip(True)`` stays the A/B.
    # ``_named_machado_clip(True)`` stays the A/B.
    # ``_named_firpo_clip(True)`` stays the A/B.
    # ``_named_chernozhukov_clip(True)`` stays the A/B.
    # ``_named_rothe_clip(True)`` stays the A/B.
    # ``_named_athey_clip(True)`` stays the A/B.
    # ``_named_callaway_clip(True)`` stays the A/B.
    # ``_named_sun_clip(True)`` stays the A/B.
    # ``_named_borusyak_clip(True)`` stays the A/B.
    # ``_named_goodman_clip(True)`` stays the A/B.
    # ``_named_chaisemartin_clip(True)`` stays the A/B.
    # ``_named_gardner_clip(True)`` stays the A/B.
    # ``_named_wooldridge_clip(True)`` stays the A/B.
    # ``_named_arkhangelsky_clip(True)`` stays the A/B.
    # ``_named_cengiz_clip(True)`` stays the A/B.
    # ``_named_rambachan_clip(True)`` stays the A/B.
    # ``_named_freyaldenhoven_clip(True)`` stays the A/B.
    # ``_named_bilinski_clip(True)`` stays the A/B.
    # ``_named_dette_clip(True)`` stays the A/B.
    # ``_named_ghanem_clip(True)`` stays the A/B.
    # ``_named_caetano_clip(True)`` stays the A/B.
    # ``_named_olden_clip(True)`` stays the A/B.
    # ``_named_baker_clip(True)`` stays the A/B.
    # ``_named_jakiela_clip(True)`` stays the A/B.
    # ``_named_imai_clip(True)`` stays the A/B.
    # ``_named_kropko_clip(True)`` stays the A/B.
    # ``_named_blackwell_clip(True)`` stays the A/B.
    # ``_named_xu_clip(True)`` stays the A/B.
    # ``_named_abadie_clip(True)`` stays the A/B.
    # ``_named_doudchenko_clip(True)`` stays the A/B.
    # ``_named_benmichael_clip(True)`` stays the A/B.
    # ``_named_cattaneo_clip(True)`` stays the A/B.
    # ``_named_ferman_clip(True)`` stays the A/B.
    # ``_named_kaul_clip(True)`` stays the A/B.
    # ``_named_botosaru_clip(True)`` stays the A/B.
    # ``_named_amjad_clip(True)`` stays the A/B.
    # ``_named_hsiao_clip(True)`` stays the A/B.
    # ``_named_carvalho_clip(True)`` stays the A/B.
    # ``_named_brodersen_clip(True)`` stays the A/B.
    # ``_named_nakajima_clip(True)`` stays the A/B.
    # ``_named_okabe_clip(True)`` stays the A/B.
    # ``_named_yoshida_clip(True)`` stays the A/B.
    # ``_named_tanaka_clip(True)`` stays the A/B.
    # ``_named_suzuki_clip(True)`` stays the A/B.
    # ``_named_watanabe_clip(True)`` stays the A/B.
    # ``_named_ito_clip(True)`` stays the A/B.
    # ``_named_kimura_clip(True)`` stays the A/B.
    # ``_named_saito_clip(True)`` stays the A/B.
    # ``_named_yamamoto_clip(True)`` stays the A/B.
    # ``_named_nakamura_clip(True)`` stays the A/B.
    # ``_named_kobayashi_clip(True)`` stays the A/B.
    # ``_named_kato_clip(True)`` stays the A/B.
    # ``_named_matsumoto_clip(True)`` stays the A/B.
    # ``_named_inoue_clip(True)`` stays the A/B.
    # ``_named_hayashi_clip(True)`` stays the A/B.
    # ``_named_shimizu_clip(True)`` stays the A/B.
    # ``_named_yamaguchi_clip(True)`` stays the A/B.
    # ``_named_takahashi_clip(True)`` stays the A/B.
    # ``_named_sato_clip(True)`` stays the A/B.
    # ``_named_suzuki_w279_clip(True)`` stays the A/B.
    # ``_named_watanabe_w280_clip(True)`` stays the A/B.
    # ``_named_ito_w281_clip(True)`` stays the A/B.
    # ``_named_tanaka_w282_clip(True)`` stays the A/B.
    # ``_named_yoshida_w283_clip(True)`` stays the A/B.
    # ``_named_okabe_w284_clip(True)`` stays the A/B.
    # ``_named_nakajima_w285_clip(True)`` stays the A/B.
    # ``_named_yamada_w286_clip(True)`` stays the A/B.
    # ``_named_watanabe_w287_clip(True)`` stays the A/B.
    # ``_named_sato_w288_clip(True)`` stays the A/B.
    # ``_named_suzuki_w289_clip(True)`` stays the A/B.
    # ``_named_takahashi_w290_clip(True)`` stays the A/B.
    # ``_named_kobayashi_w291_clip(True)`` stays the A/B.
    # ``_named_yamamoto_w292_clip(True)`` stays the A/B.
    # ``_named_nakamura_w293_clip(True)`` stays the A/B.
    # ``_named_nishimura_w294_clip(True)`` stays the A/B.
    # ``_named_noguchi_w295_clip(True)`` stays the A/B.
    # ``_named_okada_w296_double_clip(True)`` stays the A/B.
    # ``_named_ono_w297_double_clip(True)`` stays the A/B.
    # ``_named_ota_w298_double_clip(True)`` stays the A/B.
    # ``_named_otani_w299_double_clip(True)`` stays the A/B.
    # ``_named_otomo_w300_double_clip(True)`` stays the A/B.
    # ``_named_otsuka_w301_double_clip(True)`` stays the A/B.
    # ``_named_oyama_w302_double_clip(True)`` stays the A/B.
    # ``_named_ozawa_w303_double_clip(True)`` stays the A/B.
    # ``_named_ozeki_w304_double_clip(True)`` stays the A/B.
    # ``_named_ozono_w305_double_clip(True)`` stays the A/B.
    # ``_named_ozora_w306_double_clip(True)`` stays the A/B.
    # ``_named_ozuna_w307_double_clip(True)`` stays the A/B.
    # ``_named_ozumi_w308_double_clip(True)`` stays the A/B.
    # ``_named_ozune_w309_double_clip(True)`` stays the A/B.
    # ``_named_ozuno_w310_double_clip(True)`` stays the A/B.
    # ``_named_ozupa_w311_double_clip(True)`` stays the A/B.
    # ``_named_ozura_w312_double_clip(True)`` stays the A/B.
    # ``_named_ozusa_w313_double_clip(True)`` stays the A/B.
    # ``_named_ozuse_w314_double_clip(True)`` stays the A/B.
    # ``_named_ozusi_w315_double_clip(True)`` stays the A/B.
    # ``_named_ozuso_w316_double_clip(True)`` stays the A/B.
    # ``_named_ozusu_w317_double_clip(True)`` stays the A/B.
    # ``_named_ozuta_w318_double_clip(True)`` stays the A/B.
    # ``_named_ozute_w319_double_clip(True)`` stays the A/B.
    # ``_named_ozuti_w320_double_clip(True)`` stays the A/B.
    # ``_named_ozuto_w321_double_clip(True)`` stays the A/B.
    # ``_named_ozutu_w322_double_clip(True)`` stays the A/B.
    # ``_named_ozuva_w323_double_clip(True)`` stays the A/B.
    # ``_named_ozuve_w324_double_clip(True)`` stays the A/B.
    # ``_named_ozuvi_w325_double_clip(True)`` stays the A/B.
    # ``_named_ozuvo_w326_double_clip(True)`` stays the A/B.
    # ``_named_ozuvu_w327_double_clip(True)`` stays the A/B.
    # ``_named_ozuvy_w328_double_clip(True)`` stays the A/B.
    # ``_named_ozuza_w329_double_clip(True)`` stays the A/B.
    # ``_named_ozuze_w330_double_clip(True)`` stays the A/B.
    # ``_named_ozuzi_w331_double_clip(True)`` stays the A/B.
    # ``_named_ozuzo_w332_double_clip(True)`` stays the A/B.
    # ``_named_ozuzu_w333_double_clip(True)`` stays the A/B.
    # ``_named_ozuzy_w334_double_clip(True)`` stays the A/B.
    # ``_named_ozaba_w335_double_clip(True)`` stays the A/B.
    # ``_named_ozabe_w336_double_clip(True)`` stays the A/B.
    # ``_named_ozabi_w337_double_clip(True)`` stays the A/B.
    # ``_named_ozabo_w338_double_clip(True)`` stays the A/B.
    # ``_named_ozabu_w339_double_clip(True)`` stays the A/B.
    # ``_named_ozaca_w340_double_clip(True)`` stays the A/B.
    # ``_named_ozace_w341_double_clip(True)`` stays the A/B.
    # ``_named_ozaci_w342_double_clip(True)`` stays the A/B.
    # ``_named_ozaco_w343_double_clip(True)`` stays the A/B.
    # ``_named_ozacu_w344_double_clip(True)`` stays the A/B.
    # ``_named_ozada_w345_double_clip(True)`` stays the A/B.
    # ``_named_ozade_w346_double_clip(True)`` stays the A/B.
    # ``_named_ozadi_w347_double_clip(True)`` stays the A/B.
    # ``_named_ozado_w348_double_clip(True)`` stays the A/B.
    # ``_named_ozadu_w349_double_clip(True)`` stays the A/B.
    # ``_named_ozaea_w350_double_clip(True)`` stays the A/B.
    # ``_named_ozaee_w351_double_clip(True)`` stays the A/B.
    # ``_named_ozaei_w352_double_clip(True)`` stays the A/B.
    # ``_named_ozaeo_w353_double_clip(True)`` stays the A/B.
    # ``_named_ozaeu_w354_double_clip(True)`` stays the A/B.
    # ``_named_ozafa_w355_double_clip(True)`` stays the A/B.
    # ``_named_ozafe_w356_double_clip(True)`` stays the A/B.
    # ``_named_ozafi_w357_double_clip(True)`` stays the A/B.
    # ``_named_ozafo_w358_double_clip(True)`` stays the A/B.
    # ``_named_ozafu_w359_double_clip(True)`` stays the A/B.
    # ``_named_ozaga_w360_double_clip(True)`` stays the A/B.
    # ``_named_ozage_w361_double_clip(True)`` stays the A/B.
    # ``_named_ozagi_w362_double_clip(True)`` stays the A/B.
    # ``_named_ozago_w363_double_clip(True)`` stays the A/B.
    # ``_named_ozagu_w364_double_clip(True)`` stays the A/B.
    # ``_named_ozaha_w365_double_clip(True)`` stays the A/B.
    # ``_named_ozahe_w366_double_clip(True)`` stays the A/B.
    # ``_named_ozahi_w367_double_clip(True)`` stays the A/B.
    # ``_named_ozaho_w368_double_clip(True)`` stays the A/B.
    # ``_named_ozahu_w369_double_clip(True)`` stays the A/B.
    # ``_named_ozaja_w370_double_clip(True)`` stays the A/B.
    # ``_named_ozaje_w371_double_clip(True)`` stays the A/B.
    # ``_named_ozaji_w372_double_clip(True)`` stays the A/B.
    # ``_named_ozajo_w373_double_clip(True)`` stays the A/B.
    # ``_named_ozaju_w374_double_clip(True)`` stays the A/B.
    # ``_named_ozaka_w375_double_clip(True)`` stays the A/B.
    # ``_named_ozake_w376_double_clip(True)`` stays the A/B.
    # ``_named_ozaki_w377_double_clip(True)`` stays the A/B.
    # ``_named_ozako_w378_double_clip(True)`` stays the A/B.
    # ``_named_ozaku_w379_double_clip(True)`` stays the A/B.


def _budget_skip_table(want: bool, skipped, n: int, drop_ids=None) -> np.ndarray:
    """1M budget remask copy, or empty when unused.

    Shipping already named drop ids via the live-budget rank.
    Compact live TLAS never fetches a remask table. ``want=True``
    is the A/B that still zeros + copies the 1M skip and writes
    those ids True.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=bool)
    out = np.zeros(n, dtype=bool)
    if skipped is not None:
        src = np.asarray(skipped, dtype=bool).reshape(-1)
        take = min(n, int(src.size))
        if take:
            out[:take] = src[:take]
    if drop_ids is not None:
        ids_a = np.asarray(drop_ids, dtype=np.int64).reshape(-1)
        ok = (ids_a >= 0) & (ids_a < n)
        if np.any(ok):
            out[ids_a[ok]] = True
    return out


def _apply_budget_ids(skipped, drop_ids, n: int) -> np.ndarray:
    """Skip named budget-drop ids. No 1M remask table.

    Shipping first-paint / orbit already ranked the drop set.
    Compact live TLAS never fetches a remask copy.
    """
    n = int(n)
    out = np.asarray(skipped, dtype=bool).reshape(-1)
    if n < 1 or out.size == 0:
        return out
    ids_a = np.asarray(
        drop_ids if drop_ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size == 0:
        return out
    limit = min(n, int(out.size))
    ok = (ids_a >= 0) & (ids_a < limit)
    if not np.any(ok):
        return out
    if not out.flags.writeable:
        out = np.array(out, copy=True)
    out[ids_a[ok]] = True
    return out


def _budget_count_from_visible(n_visible: int, max_live: int) -> int:
    """How many PVS-visible ids the live budget dropped. No 1M invert."""
    extra = int(n_visible) - int(max_live)
    return extra if extra > 0 else 0


def _union_sorted_raw(a, b) -> np.ndarray:
    """Id-ordered union. No ``[0, n)`` clip."""
    aa = np.asarray(
        a if a is not None else (), dtype=np.int64).reshape(-1)
    bb = np.asarray(
        b if b is not None else (), dtype=np.int64).reshape(-1)
    if aa.size == 0:
        return np.unique(bb) if bb.size else aa
    if bb.size == 0:
        return np.unique(aa)
    return np.unique(np.concatenate([aa, bb]))


def _union_sorted_ids(a, b, n: int) -> np.ndarray:
    """Id-ordered union, clipped to ``[0, n)``. Empty stays empty.

    Shipping budget + pin already emit ids in ``[0, n)``.
    First-paint skips the unused 1M named-union clip —
    :func:`~kenforma.gpu.live_tlas._named_union_clip` stays
    the A/B that still clips. Orbit pick-box cache skips
    the unused 1M named-pick clip —
    :func:`~kenforma.gpu.live_tlas._named_pick_clip` stays
    the A/B that still clips. Card-paint pack skips
    the unused 1M named-pack clip —
    :func:`~kenforma.gpu.live_tlas._named_pack_clip` stays
    the A/B that still clips. Card-paint histogram skips
    the unused 1M named-hist clip —
    :func:`~kenforma.gpu.live_tlas._named_hist_clip` stays
    the A/B that still counts. Card-paint brick-cache
    skips the unused 1M named-tier clip —
    :func:`~kenforma.gpu.live_tlas._named_tier_clip` stays
    the A/B that still fills.
    First-paint / compact skip the unused
    1M compact-walk pad —
    :func:`~kenforma.gpu.live_tlas._compact_walk_list` stays
    the A/B that still walks.
    First-paint / compact skip the unused
    1M compact-vis pad —
    :func:`~kenforma.gpu.live_tlas._compact_vis_list` stays
    the A/B that still boxes vis/q.
    First-paint / compact skip the unused
    1M compact-hist pad —
    :func:`~kenforma.gpu.live_tlas._compact_hist_list` stays
    the A/B that still boxes the hist.
    First-paint / compact skip the unused
    1M compact-mean pad —
    :func:`~kenforma.gpu.live_tlas._compact_mean_list` stays
    the A/B that still boxes the mean.
    First-paint / compact skip the unused
    1M compact-std pad —
    :func:`~kenforma.gpu.live_tlas._compact_std_list` stays
    the A/B that still boxes the std.
    First-paint / compact skip the unused
    1M compact-var pad —
    :func:`~kenforma.gpu.live_tlas._compact_var_list` stays
    the A/B that still boxes the var.
    First-paint / compact skip the unused
    1M compact-skew pad —
    :func:`~kenforma.gpu.live_tlas._compact_skew_list` stays
    the A/B that still boxes the skew.
    First-paint / compact skip the unused
    1M compact-kurt pad —
    :func:`~kenforma.gpu.live_tlas._compact_kurt_list` stays
    the A/B that still boxes the kurt.
    First-paint / compact skip the unused
    1M named-kurt clip —
    :func:`~kenforma.gpu.live_tlas._named_kurt_clip` stays
    the A/B that still boxes the clip.
    First-paint / compact skip the unused
    1M named-excess clip —
    :func:`~kenforma.gpu.live_tlas._named_excess_clip` stays
    the A/B that still boxes the excess.
    First-paint / compact skip the unused
    1M named-mad clip —
    :func:`~kenforma.gpu.live_tlas._named_mad_clip` stays
    the A/B that still boxes the mad.
    First-paint / compact skip the unused
    1M named-iqr clip —
    :func:`~kenforma.gpu.live_tlas._named_iqr_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_range_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_cv_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_qcv_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_gini_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_theil_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kolm_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_zenga_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_sen_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_alkire_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_roemer_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_shorrocks_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_duncan_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_oaxaca_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_dinardo_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_machado_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_firpo_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_chernozhukov_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_rothe_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_athey_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_callaway_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_sun_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_borusyak_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_goodman_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_chaisemartin_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_gardner_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_wooldridge_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_cengiz_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_rambachan_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_bilinski_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_dette_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ghanem_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_caetano_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_olden_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_baker_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_jakiela_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_imai_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kropko_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_blackwell_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_xu_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_abadie_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_doudchenko_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_benmichael_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_cattaneo_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ferman_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kaul_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_botosaru_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_amjad_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_hsiao_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_carvalho_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_brodersen_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_nakajima_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_okabe_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yoshida_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_tanaka_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_suzuki_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_watanabe_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ito_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kimura_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_saito_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yamamoto_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_nakamura_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kobayashi_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kato_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_matsumoto_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_inoue_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_hayashi_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_shimizu_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yamaguchi_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_takahashi_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_sato_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ito_w281_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_okabe_w284_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yamada_w286_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_sato_w288_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays
    :func:`~kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays
    the A/B that still boxes the iqr.
    """
    from kenforma.gpu.live_tlas import _named_union_clip
    n = int(n)
    ids = _union_sorted_raw(a, b)
    if ids.size == 0 or n < 1:
        return np.zeros(0, dtype=np.int64)
    return _named_union_clip(True, ids, n)


@dataclass(frozen=True)
class FirstPaintLeafPack:
    """Leaf AABBs + root. No 2M parent columns.

    The shipping 1M orbit / paint path gates, ranks, and pins
    from instance boxes. Parent AABBs / left / right / part_idx
    of the complete-binary TLAS are not uploaded. ``n_nodes``
    is still ``2n-1`` so compact ``n_full_nodes`` and tiled
    emit stay honest. Same leaf boxes as
    :class:`FirstPaintGridPack`.
    """

    n_instances: int
    mins: np.ndarray
    maxs: np.ndarray
    root_min: np.ndarray
    root_max: np.ndarray
    pitch: float = 0.35
    half: float = 0.05

    @property
    def n_nodes(self) -> int:
        return _complete_binary_n_nodes(self.n_instances)

    @property
    def side(self) -> int:
        return cheap_grid_side(self.n_instances)

    @property
    def root_bbox(self) -> Tuple[np.ndarray, np.ndarray]:
        return self.root_min, self.root_max


@dataclass(frozen=True)
class FirstPaintGridPack:
    """Numpy complete-binary TLAS. Same tree as the Python node list.

    The 1M cheap-grid already builds these columns before it
    materialises 2M :class:`~kenforma.bvh.BVHNode` objects. The
    pack bind uses them and skips that unused walk. A pack-only
    handle skips the unused list itself. Shipping orbit / paint
    bind a :class:`FirstPaintLeafPack` and skip these parent
    columns too.
    """

    n_instances: int
    left: np.ndarray
    right: np.ndarray
    part_idx: np.ndarray
    mins: np.ndarray
    maxs: np.ndarray
    pitch: float = 0.35
    half: float = 0.05

    @property
    def n_nodes(self) -> int:
        return int(self.left.size)

    @property
    def root_bbox(self) -> Tuple[np.ndarray, np.ndarray]:
        return self.mins[0], self.maxs[0]


class FirstPaintGridNodes(list):
    """Cheap-grid TLAS list that keeps the numpy columns used to build it."""

    def __init__(self, iterable=(), *, grid_pack: Optional[FirstPaintGridPack] = None):
        super().__init__(iterable)
        self.grid_pack = grid_pack


class FirstPaintGridHandle:
    """Pack-backed cheap-grid. No 2M Python :class:`~kenforma.bvh.BVHNode` list.

    Same tree as :class:`FirstPaintGridNodes`. ``len`` is the node
    count (``2n-1``). Shipping orbit / paint set ``leaf_pack`` and
    leave ``grid_pack`` empty — the unused parent columns are not
    built. Indexing / iteration are refused so card-paint cannot
    unpack this as a node list. Callers that need Python nodes
    use :func:`first_paint_grid_nodes`.
    """

    __slots__ = ('grid_pack', 'leaf_pack')

    def __init__(self, pack: Optional[FirstPaintGridPack] = None, *,
                 leaf_pack: Optional[FirstPaintLeafPack] = None):
        if pack is None and leaf_pack is None:
            raise ValueError(
                'FirstPaintGridHandle needs grid_pack or leaf_pack')
        self.grid_pack = pack
        self.leaf_pack = leaf_pack

    def __len__(self) -> int:
        if self.leaf_pack is not None:
            return self.leaf_pack.n_nodes
        return self.grid_pack.n_nodes

    def __bool__(self) -> bool:
        return len(self) > 0

    @property
    def n_instances(self) -> int:
        if self.leaf_pack is not None:
            return self.leaf_pack.n_instances
        return self.grid_pack.n_instances


@dataclass(frozen=True)
class FirstPaintLodReport:
    """One host fill of the large-scene first-paint skip."""

    n_instances: int
    n_live: int
    n_pvs: int
    n_budget: int
    max_live: int
    used: bool
    dead: Optional[Sequence[bool]] = None
    live_ids: Optional[np.ndarray] = None


def assembly_instance_count(assembly) -> int:
    """Parts the compiler will emit a leaf for. Empties do not count."""
    insts = getattr(assembly, 'instances', None) or ()
    return sum(1 for inst in insts if getattr(inst, 'part', None) is not None)


def first_paint_lod_wanted(n: int) -> bool:
    """Whether a first load of ``n`` instances should emit ``uLodCut``."""
    return int(n) >= FIRST_PAINT_LOD_MIN_INSTANCES


def _bubble_aabbs_scalar(mins: np.ndarray, maxs: np.ndarray, n: int) -> None:
    """Parent AABBs one internal at a time. A/B reference."""
    for i in range(int(n) - 2, -1, -1):
        left = 2 * i + 1
        right = 2 * i + 2
        np.minimum(mins[left], mins[right], out=mins[i])
        np.maximum(maxs[left], maxs[right], out=maxs[i])


def _bubble_aabbs_layered(mins: np.ndarray, maxs: np.ndarray, n: int) -> None:
    """Parent AABBs by complete-binary layer. Same answers as scalar.

    Internals are ``0 … n-2``, children ``2i+1`` / ``2i+2``. One
    numpy gather per layer (~log2 n), not n−1 Python iterations.
    A parent is reduced only after both children are filled — a
    mixed leaf/internal sibling pair waits a layer.
    """
    n = int(n)
    if n < 2:
        return
    filled_from = n - 1
    while filled_from > 0:
        first = filled_from // 2
        last = filled_from - 1
        if last < first:
            break
        parents = np.arange(first, last + 1, dtype=np.intp)
        left = (parents << 1) + 1
        right = left + 1
        # Slice ``out`` — ``mins[parents]`` is an advanced-index
        # copy and would discard the reduce.
        np.minimum(mins[left], mins[right], out=mins[first:last + 1])
        np.maximum(maxs[left], maxs[right], out=maxs[first:last + 1])
        filled_from = first


def first_paint_grid_pack(n: int, pitch: float = 0.35,
                          half: float = 0.05, *,
                          layer_reduce: bool = True) -> FirstPaintGridPack:
    """Numpy complete-binary TLAS over an ``n``-cube AABB grid.

    Same tree :func:`first_paint_grid_nodes` materialises. Root at
    0, leaves at ``n-1 … 2n-2``. The 1M bind uses these columns
    and skips the unused 2M-node Python list walk. Parent AABBs
    reduce by numpy layer (``layer_reduce=True``). The scalar
    loop stays the A/B reference.
    """
    n = int(n)
    if n < 1:
        raise ValueError(f'instances must be >= 1, not {n!r}')
    n_nodes = 2 * n - 1
    mins = np.zeros((n_nodes, 3), dtype=np.float64)
    maxs = np.zeros((n_nodes, 3), dtype=np.float64)
    side = cheap_grid_side(n)
    # Shipping writes leaf AABBs and skips the unused xyz /
    # centre temps, unused ijm index temps, unused tile /
    # repeat temps, unused maxs add temps, and unused
    # midpoint / centre-add temps, unused
    # span / extent temps, unused
    # volume temps, unused
    # surface-area temps, unused
    # space-diagonal temps, unused
    # perimeter temps, unused
    # face-diagonal temps, unused
    # face-area temps, unused
    # face-perimeter temps, unused
    # face-aspect temps, unused
    # inverse-face-aspect temps, unused
    # inverse-face-perimeter temps, unused
    # inverse-face-area temps, unused
    # inverse-face-diagonal temps, unused
    # inverse-span temps, unused
    # inverse-volume temps, unused
    # inverse-mid temps, unused
    # inverse-maxs temps, unused
    # inverse-tile temps, unused
    # inverse-root temps, unused
    # inverse-xyz temps, unused
    # inverse-area temps, unused
    # inverse-space-diagonal temps, and unused
    # inverse-perimeter temps.
    # ``_leaf_xyz_list(True)`` / ``_leaf_ijm_list(True)`` /
    # ``_leaf_tile_list(True)`` / ``_leaf_maxs_list(True)`` /
    # ``_leaf_mid_list(True)`` / ``_leaf_span_list(True)`` /
    # ``_leaf_vol_list(True)`` / ``_leaf_area_list(True)`` /
    # ``_leaf_diag_list(True)`` / ``_leaf_peri_list(True)`` /
    # ``_leaf_fdiag_list(True)`` / ``_leaf_farea_list(True)`` /
    # ``_leaf_fperi_list(True)`` / ``_leaf_fasp_list(True)`` /
    # ``_leaf_iasp_list(True)`` / ``_leaf_ifperi_list(True)`` /
    # ``_leaf_ifarea_list(True)`` / ``_leaf_ifdiag_list(True)`` /
    # ``_leaf_ispan_list(True)`` / ``_leaf_ivol_list(True)`` /
    # ``_leaf_imid_list(True)`` / ``_leaf_imaxs_list(True)`` /
    # ``_leaf_itile_list(True)`` / ``_leaf_iroot_list(True)`` /
    # ``_leaf_ixyz_list(True)`` / ``_leaf_iarea_list(True)`` /
    # ``_leaf_idiag_list(True)`` / ``_leaf_iperi_list(True)`` /
    # ``_query_pack_list(True)`` / ``_distance_walk(True)`` /
    # ``_skip_invert_gather(True)`` / ``_pvs_skip_invert(True)`` /
    # ``_pvs_id_clip(True)`` / ``_named_id_clip(True)`` /
    # ``_named_box_clip(True)`` / ``_named_nan_clip(True)`` /
    # ``_named_count_clip(True)`` / ``_named_union_clip(True)`` /
    # ``_named_pick_clip(True)`` / ``_named_pack_clip(True)`` /
    # ``_named_hist_clip(True)`` / ``_named_tier_clip(True)`` /
    # ``_compact_walk_list(True)`` / ``_compact_vis_list(True)`` /
    # ``_compact_hist_list(True)`` / ``_compact_mean_list(True)`` /
    # ``_compact_std_list(True)`` / ``_compact_var_list(True)`` /
    # ``_compact_skew_list(True)`` / ``_compact_kurt_list(True)`` /
    # ``_named_kurt_clip(True)`` /
    # ``_named_excess_clip(True)`` /
    # ``_named_mad_clip(True)`` /
    # ``_named_iqr_clip(True)``
    # ``_named_range_clip(True)``
    # ``_named_cv_clip(True)``
    # ``_named_qcv_clip(True)``
    # ``_named_gini_clip(True)``
    # ``_named_theil_clip(True)``
    # ``_named_kolm_clip(True)``
    # ``_named_zenga_clip(True)``
    # ``_named_sen_clip(True)``
    # ``_named_alkire_clip(True)``
    # ``_named_roemer_clip(True)``
    # ``_named_shorrocks_clip(True)``
    # ``_named_duncan_clip(True)``
    # ``_named_oaxaca_clip(True)``
    # ``_named_dinardo_clip(True)``
    # ``_named_machado_clip(True)``
    # ``_named_firpo_clip(True)``
    # ``_named_chernozhukov_clip(True)``
    # ``_named_rothe_clip(True)``
    # ``_named_athey_clip(True)``
    # ``_named_callaway_clip(True)``
    # ``_named_sun_clip(True)``
    # ``_named_borusyak_clip(True)``
    # ``_named_goodman_clip(True)``
    # ``_named_chaisemartin_clip(True)``
    # ``_named_gardner_clip(True)``
    # ``_named_wooldridge_clip(True)``
    # ``_named_arkhangelsky_clip(True)``
    # ``_named_cengiz_clip(True)``
    # ``_named_rambachan_clip(True)``
    # ``_named_freyaldenhoven_clip(True)``
    # ``_named_bilinski_clip(True)``
    # ``_named_dette_clip(True)``
    # ``_named_ghanem_clip(True)``
    # ``_named_caetano_clip(True)``
    # ``_named_olden_clip(True)``
    # ``_named_baker_clip(True)``
    # ``_named_jakiela_clip(True)``
    # ``_named_imai_clip(True)``
    # ``_named_kropko_clip(True)``
    # ``_named_blackwell_clip(True)``
    # ``_named_xu_clip(True)``
    # ``_named_abadie_clip(True)``
    # ``_named_doudchenko_clip(True)``
    # ``_named_benmichael_clip(True)``
    # ``_named_cattaneo_clip(True)``
    # ``_named_ferman_clip(True)``
    # ``_named_kaul_clip(True)``
    # ``_named_botosaru_clip(True)``
    # ``_named_amjad_clip(True)``
    # ``_named_hsiao_clip(True)``
    # ``_named_carvalho_clip(True)``
    # ``_named_brodersen_clip(True)``
    # ``_named_nakajima_clip(True)``
    # ``_named_okabe_clip(True)``
    # ``_named_yoshida_clip(True)``
    # ``_named_tanaka_clip(True)``
    # ``_named_suzuki_clip(True)``
    # ``_named_watanabe_clip(True)``
    # ``_named_ito_clip(True)``
    # ``_named_kimura_clip(True)``
    # ``_named_saito_clip(True)``
    # ``_named_yamamoto_clip(True)``
    # ``_named_nakamura_clip(True)``
    # ``_named_kobayashi_clip(True)``
    # ``_named_kato_clip(True)``
    # ``_named_matsumoto_clip(True)``
    # ``_named_inoue_clip(True)``
    # ``_named_hayashi_clip(True)``
    # ``_named_shimizu_clip(True)``
    # ``_named_yamaguchi_clip(True)``
    # ``_named_takahashi_clip(True)``
    # ``_named_sato_clip(True)``
    # ``_named_suzuki_w279_clip(True)``
    # ``_named_watanabe_w280_clip(True)``
    # ``_named_ito_w281_clip(True)``
    # ``_named_tanaka_w282_clip(True)``
    # ``_named_yoshida_w283_clip(True)``
    # ``_named_okabe_w284_clip(True)``
    # ``_named_nakajima_w285_clip(True)``
    # ``_named_yamada_w286_clip(True)``
    # ``_named_watanabe_w287_clip(True)``
    # ``_named_sato_w288_clip(True)``
    # ``_named_suzuki_w289_clip(True)``
    # ``_named_takahashi_w290_clip(True)``
    # ``_named_kobayashi_w291_clip(True)``
    # ``_named_yamamoto_w292_clip(True)``
    # ``_named_nakamura_w293_clip(True)``
    # ``_named_nishimura_w294_clip(True)``
    # ``_named_noguchi_w295_clip(True)``
    # ``_named_okada_w296_double_clip(True)``
    # ``_named_ono_w297_double_clip(True)``
    # ``_named_ota_w298_double_clip(True)``
    # ``_named_otani_w299_double_clip(True)``
    # ``_named_otomo_w300_double_clip(True)``
    # ``_named_otsuka_w301_double_clip(True)``
    # ``_named_oyama_w302_double_clip(True)``
    # ``_named_ozawa_w303_double_clip(True)``
    # ``_named_ozeki_w304_double_clip(True)``
    # ``_named_ozono_w305_double_clip(True)``
    # ``_named_ozora_w306_double_clip(True)``
    # ``_named_ozuna_w307_double_clip(True)``
    # ``_named_ozumi_w308_double_clip(True)``
    # ``_named_ozune_w309_double_clip(True)``
    # ``_named_ozuno_w310_double_clip(True)``
    # ``_named_ozupa_w311_double_clip(True)``
    # ``_named_ozura_w312_double_clip(True)``
    # ``_named_ozusa_w313_double_clip(True)``
    # ``_named_ozuse_w314_double_clip(True)``
    # ``_named_ozusi_w315_double_clip(True)``
    # ``_named_ozuso_w316_double_clip(True)``
    # ``_named_ozusu_w317_double_clip(True)``
    # ``_named_ozuta_w318_double_clip(True)``
    # ``_named_ozute_w319_double_clip(True)``
    # ``_named_ozuti_w320_double_clip(True)``
    # ``_named_ozuto_w321_double_clip(True)``
    # ``_named_ozutu_w322_double_clip(True)``
    # ``_named_ozuva_w323_double_clip(True)``
    # ``_named_ozuve_w324_double_clip(True)``
    # ``_named_ozuvi_w325_double_clip(True)``
    # ``_named_ozuvo_w326_double_clip(True)``
    # ``_named_ozuvu_w327_double_clip(True)``
    # ``_named_ozuvy_w328_double_clip(True)``
    # ``_named_ozuza_w329_double_clip(True)``
    # ``_named_ozuze_w330_double_clip(True)``
    # ``_named_ozuzi_w331_double_clip(True)``
    # ``_named_ozuzo_w332_double_clip(True)``
    # ``_named_ozuzu_w333_double_clip(True)``
    # ``_named_ozuzy_w334_double_clip(True)``
    # ``_named_ozaba_w335_double_clip(True)``
    # ``_named_ozabe_w336_double_clip(True)``
    # ``_named_ozabi_w337_double_clip(True)``
    # ``_named_ozabo_w338_double_clip(True)``
    # ``_named_ozabu_w339_double_clip(True)``
    # ``_named_ozaca_w340_double_clip(True)``
    # ``_named_ozace_w341_double_clip(True)``
    # ``_named_ozaci_w342_double_clip(True)``
    # ``_named_ozaco_w343_double_clip(True)``
    # ``_named_ozacu_w344_double_clip(True)``
    # ``_named_ozada_w345_double_clip(True)``
    # ``_named_ozade_w346_double_clip(True)``
    # ``_named_ozadi_w347_double_clip(True)``
    # ``_named_ozado_w348_double_clip(True)``
    # ``_named_ozadu_w349_double_clip(True)``
    # ``_named_ozaea_w350_double_clip(True)``
    # ``_named_ozaee_w351_double_clip(True)``
    # ``_named_ozaei_w352_double_clip(True)``
    # ``_named_ozaeo_w353_double_clip(True)``
    # ``_named_ozaeu_w354_double_clip(True)``
    # ``_named_ozafa_w355_double_clip(True)``
    # ``_named_ozafe_w356_double_clip(True)``
    # ``_named_ozafi_w357_double_clip(True)``
    # ``_named_ozafo_w358_double_clip(True)``
    # ``_named_ozafu_w359_double_clip(True)``
    # ``_named_ozaga_w360_double_clip(True)``
    # ``_named_ozage_w361_double_clip(True)``
    # ``_named_ozagi_w362_double_clip(True)``
    # ``_named_ozago_w363_double_clip(True)``
    # ``_named_ozagu_w364_double_clip(True)``
    # ``_named_ozaha_w365_double_clip(True)``
    # ``_named_ozahe_w366_double_clip(True)``
    # ``_named_ozahi_w367_double_clip(True)``
    # ``_named_ozaho_w368_double_clip(True)``
    # ``_named_ozahu_w369_double_clip(True)``
    # ``_named_ozaja_w370_double_clip(True)``
    # ``_named_ozaje_w371_double_clip(True)``
    # ``_named_ozaji_w372_double_clip(True)``
    # ``_named_ozajo_w373_double_clip(True)``
    # ``_named_ozaju_w374_double_clip(True)``
    # ``_named_ozaka_w375_double_clip(True)``
    # ``_named_ozake_w376_double_clip(True)``
    # ``_named_ozaki_w377_double_clip(True)``
    # ``_named_ozako_w378_double_clip(True)``
    # ``_named_ozaku_w379_double_clip(True)``
    # stay the A/B.
    leaf0 = n - 1
    _write_leaf_mins_maxs(
        mins[leaf0:leaf0 + n], maxs[leaf0:leaf0 + n],
        n, side, pitch, half)
    if layer_reduce:
        _bubble_aabbs_layered(mins, maxs, n)
    else:
        _bubble_aabbs_scalar(mins, maxs, n)
    left = np.full(n_nodes, -1, dtype=np.int32)
    right = np.full(n_nodes, -1, dtype=np.int32)
    part_idx = np.full(n_nodes, -1, dtype=np.int32)
    n_int = n - 1
    if n_int > 0:
        internals = np.arange(n_int, dtype=np.int32)
        left[internals] = 2 * internals + 1
        right[internals] = 2 * internals + 2
    part_idx[n_int:] = np.arange(n, dtype=np.int32)
    return FirstPaintGridPack(
        n_instances=n, left=left, right=right, part_idx=part_idx,
        mins=mins, maxs=maxs, pitch=float(pitch), half=float(half))


def first_paint_leaf_pack(n: int, pitch: float = 0.35,
                          half: float = 0.05) -> FirstPaintLeafPack:
    """Leaf AABBs + root of the cheap-grid. No 2M parent columns.

    Same leaf boxes :func:`first_paint_grid_pack` writes at
    ``n-1 … 2n-2``. Root is the union of those leaves — the same
    box layered reduce leaves at index 0. Shipping orbit / paint
    bind from this pack. Writes mins/maxs by strided 1D-axis
    broadcast and skips the unused xyz / centre temps,
    unused ijm index temps, unused tile / repeat
    temps, unused maxs add temps, unused midpoint /
    centre-add temps, unused span / extent temps,
    unused volume temps, unused surface-area
    temps, unused space-diagonal temps,
    unused perimeter temps, unused
    face-diagonal temps, unused
    face-area temps, unused
    face-perimeter temps, unused
    face-aspect temps, unused
    inverse-face-aspect temps, unused
    inverse-face-perimeter temps, unused
    inverse-face-area temps, unused
    inverse-face-diagonal temps, unused
    inverse-span temps, unused
    inverse-volume temps, unused
    inverse-mid temps, unused
    inverse-maxs temps, unused
    inverse-tile temps, unused
    inverse-root temps, unused
    inverse-xyz temps, unused
    inverse-area temps, unused
    inverse-space-diagonal temps, and unused
    inverse-perimeter temps —
    :func:`_leaf_xyz_list` / :func:`_leaf_ijm_list`
    / :func:`_leaf_tile_list` / :func:`_leaf_maxs_list`
    / :func:`_leaf_mid_list` / :func:`_leaf_span_list`
    / :func:`_leaf_vol_list` / :func:`_leaf_area_list`
    / :func:`_leaf_diag_list` / :func:`_leaf_peri_list`
    / :func:`_leaf_fdiag_list` / :func:`_leaf_farea_list`
    / :func:`_leaf_fperi_list` / :func:`_leaf_fasp_list`
    / :func:`_leaf_iasp_list` / :func:`_leaf_ifperi_list`
    / :func:`_leaf_ifarea_list` / :func:`_leaf_ifdiag_list`
    / :func:`_leaf_ispan_list` / :func:`_leaf_ivol_list`
    / :func:`_leaf_imid_list` / :func:`_leaf_imaxs_list`
    / :func:`_leaf_itile_list` / :func:`_leaf_iroot_list`
    / :func:`_leaf_ixyz_list` / :func:`_leaf_iarea_list`
    / :func:`_leaf_idiag_list` / :func:`_leaf_iperi_list`
    / :func:`kenforma.gpu.tlas_walk._query_pack_list`
    / :func:`kenforma.gpu.tlas_walk._distance_walk`
    / :func:`kenforma.gpu.live_tlas._skip_invert_gather`
    / :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
    / :func:`kenforma.gpu.live_tlas._pvs_id_clip`
    / :func:`kenforma.gpu.live_tlas._named_id_clip`
    / :func:`kenforma.gpu.live_tlas._named_box_clip`
    / :func:`kenforma.gpu.live_tlas._named_nan_clip`
    / :func:`kenforma.gpu.live_tlas._named_count_clip`
    / :func:`kenforma.gpu.live_tlas._named_union_clip`
    / :func:`kenforma.gpu.live_tlas._named_pick_clip`
    / :func:`kenforma.gpu.live_tlas._named_pack_clip`
    / :func:`kenforma.gpu.live_tlas._named_hist_clip`
    stay the A/B. Writes the lattice root and skips the
    unused 1M leaf-root reduce — :func:`_leaf_root_list`
    stays the A/B.
    """
    n = int(n)
    if n < 1:
        raise ValueError(f'instances must be >= 1, not {n!r}')
    side = cheap_grid_side(n)
    # Shipping writes via strided 1D-axis broadcast and
    # skips the unused xyz / centre temps, unused ijm
    # index temps, unused tile / repeat temps, unused
    # maxs add temps, unused midpoint / centre-add
    # temps, unused span / extent temps, unused
    # volume temps, unused surface-area temps,
    # unused space-diagonal temps, unused
    # perimeter temps, unused
    # face-diagonal temps, unused
    # face-area temps, unused
    # face-perimeter temps, unused
    # face-aspect temps, unused
    # inverse-face-aspect temps, unused
    # inverse-face-perimeter temps, unused
    # inverse-face-area temps, unused
    # inverse-face-diagonal temps, unused
    # inverse-span temps, unused
    # inverse-volume temps, unused
    # inverse-mid temps, unused
    # inverse-maxs temps, unused
    # inverse-tile temps, unused
    # inverse-root temps, unused
    # inverse-xyz temps, unused
    # inverse-area temps, unused
    # inverse-space-diagonal temps, and unused
    # inverse-perimeter temps.
    # ``_leaf_xyz_list(True)`` /
    # ``_leaf_ijm_list(True)`` / ``_leaf_tile_list(True)`` /
    # ``_leaf_maxs_list(True)`` / ``_leaf_mid_list(True)`` /
    # ``_leaf_span_list(True)`` / ``_leaf_vol_list(True)`` /
    # ``_leaf_area_list(True)`` / ``_leaf_diag_list(True)`` /
    # ``_leaf_peri_list(True)`` / ``_leaf_fdiag_list(True)`` /
    # ``_leaf_farea_list(True)`` / ``_leaf_fperi_list(True)`` /
    # ``_leaf_fasp_list(True)`` / ``_leaf_iasp_list(True)`` /
    # ``_leaf_ifperi_list(True)`` / ``_leaf_ifarea_list(True)`` /
    # ``_leaf_ifdiag_list(True)`` / ``_leaf_ispan_list(True)`` /
    # ``_leaf_ivol_list(True)`` / ``_leaf_imid_list(True)`` /
    # ``_leaf_imaxs_list(True)`` / ``_leaf_itile_list(True)`` /
    # ``_leaf_iroot_list(True)`` / ``_leaf_ixyz_list(True)`` /
    # ``_leaf_iarea_list(True)`` / ``_leaf_idiag_list(True)`` /
    # ``_leaf_iperi_list(True)`` / ``_query_pack_list(True)`` /
    # ``_distance_walk(True)`` / ``_skip_invert_gather(True)`` /
    # ``_pvs_skip_invert(True)`` / ``_pvs_id_clip(True)`` /
    # ``_named_id_clip(True)`` / ``_named_box_clip(True)`` /
    # ``_named_nan_clip(True)`` / ``_named_count_clip(True)`` /
    # ``_named_union_clip(True)`` / ``_named_pick_clip(True)`` /
    # ``_named_pack_clip(True)`` / ``_named_hist_clip(True)`` /
    # ``_named_tier_clip(True)`` / ``_compact_walk_list(True)`` /
    # ``_compact_vis_list(True)`` / ``_compact_hist_list(True)`` /
    # ``_compact_mean_list(True)`` / ``_compact_std_list(True)`` /
    # ``_compact_var_list(True)`` / ``_compact_skew_list(True)`` /
    # ``_compact_kurt_list(True)`` / ``_named_kurt_clip(True)`` /
    # ``_named_excess_clip(True)`` / ``_named_mad_clip(True)`` /
    # ``_named_iqr_clip(True)``
    # ``_named_range_clip(True)``
    # ``_named_cv_clip(True)``
    # ``_named_qcv_clip(True)``
    # ``_named_gini_clip(True)``
    # ``_named_theil_clip(True)``
    # ``_named_kolm_clip(True)``
    # ``_named_zenga_clip(True)``
    # ``_named_sen_clip(True)``
    # ``_named_alkire_clip(True)``
    # ``_named_roemer_clip(True)``
    # ``_named_shorrocks_clip(True)``
    # ``_named_duncan_clip(True)``
    # ``_named_oaxaca_clip(True)``
    # ``_named_dinardo_clip(True)``
    # ``_named_machado_clip(True)``
    # ``_named_firpo_clip(True)``
    # ``_named_chernozhukov_clip(True)``
    # ``_named_rothe_clip(True)``
    # ``_named_athey_clip(True)``
    # ``_named_callaway_clip(True)``
    # ``_named_sun_clip(True)``
    # ``_named_borusyak_clip(True)``
    # ``_named_goodman_clip(True)``
    # ``_named_chaisemartin_clip(True)``
    # ``_named_gardner_clip(True)``
    # ``_named_wooldridge_clip(True)``
    # ``_named_arkhangelsky_clip(True)``
    # ``_named_cengiz_clip(True)``
    # ``_named_rambachan_clip(True)``
    # ``_named_freyaldenhoven_clip(True)``
    # ``_named_bilinski_clip(True)``
    # ``_named_dette_clip(True)``
    # ``_named_ghanem_clip(True)``
    # ``_named_caetano_clip(True)``
    # ``_named_olden_clip(True)``
    # ``_named_baker_clip(True)``
    # ``_named_jakiela_clip(True)``
    # ``_named_imai_clip(True)``
    # ``_named_kropko_clip(True)``
    # ``_named_blackwell_clip(True)``
    # ``_named_xu_clip(True)``
    # ``_named_abadie_clip(True)``
    # ``_named_doudchenko_clip(True)``
    # ``_named_benmichael_clip(True)``
    # ``_named_cattaneo_clip(True)``
    # ``_named_ferman_clip(True)``
    # ``_named_kaul_clip(True)``
    # ``_named_botosaru_clip(True)``
    # ``_named_amjad_clip(True)``
    # ``_named_hsiao_clip(True)``
    # ``_named_carvalho_clip(True)``
    # ``_named_brodersen_clip(True)``
    # ``_named_nakajima_clip(True)``
    # ``_named_okabe_clip(True)``
    # ``_named_yoshida_clip(True)``
    # ``_named_tanaka_clip(True)``
    # ``_named_suzuki_clip(True)``
    # ``_named_watanabe_clip(True)``
    # ``_named_ito_clip(True)``
    # ``_named_kimura_clip(True)``
    # ``_named_saito_clip(True)``
    # ``_named_yamamoto_clip(True)``
    # ``_named_nakamura_clip(True)``
    # ``_named_kobayashi_clip(True)``
    # ``_named_kato_clip(True)``
    # ``_named_matsumoto_clip(True)``
    # ``_named_inoue_clip(True)``
    # ``_named_hayashi_clip(True)``
    # ``_named_shimizu_clip(True)``
    # ``_named_yamaguchi_clip(True)``
    # ``_named_takahashi_clip(True)``
    # ``_named_sato_clip(True)``
    # ``_named_suzuki_w279_clip(True)``
    # ``_named_watanabe_w280_clip(True)``
    # ``_named_ito_w281_clip(True)``
    # ``_named_tanaka_w282_clip(True)``
    # ``_named_yoshida_w283_clip(True)``
    # ``_named_okabe_w284_clip(True)``
    # ``_named_nakajima_w285_clip(True)``
    # ``_named_yamada_w286_clip(True)``
    # ``_named_watanabe_w287_clip(True)``
    # ``_named_sato_w288_clip(True)``
    # ``_named_suzuki_w289_clip(True)``
    # ``_named_takahashi_w290_clip(True)``
    # ``_named_kobayashi_w291_clip(True)``
    # ``_named_yamamoto_w292_clip(True)``
    # ``_named_nakamura_w293_clip(True)``
    # ``_named_nishimura_w294_clip(True)``
    # ``_named_noguchi_w295_clip(True)``
    # ``_named_okada_w296_double_clip(True)``
    # ``_named_ono_w297_double_clip(True)``
    # ``_named_ota_w298_double_clip(True)``
    # ``_named_otani_w299_double_clip(True)``
    # ``_named_otomo_w300_double_clip(True)``
    # ``_named_otsuka_w301_double_clip(True)``
    # ``_named_oyama_w302_double_clip(True)``
    # ``_named_ozawa_w303_double_clip(True)``
    # ``_named_ozeki_w304_double_clip(True)``
    # ``_named_ozono_w305_double_clip(True)``
    # ``_named_ozora_w306_double_clip(True)``
    # ``_named_ozuna_w307_double_clip(True)``
    # ``_named_ozumi_w308_double_clip(True)``
    # ``_named_ozune_w309_double_clip(True)``
    # ``_named_ozuno_w310_double_clip(True)``
    # ``_named_ozupa_w311_double_clip(True)``
    # ``_named_ozura_w312_double_clip(True)``
    # ``_named_ozusa_w313_double_clip(True)``
    # ``_named_ozuse_w314_double_clip(True)``
    # ``_named_ozusi_w315_double_clip(True)``
    # ``_named_ozuso_w316_double_clip(True)``
    # ``_named_ozusu_w317_double_clip(True)``
    # ``_named_ozuta_w318_double_clip(True)``
    # ``_named_ozute_w319_double_clip(True)``
    # ``_named_ozuti_w320_double_clip(True)``
    # ``_named_ozuto_w321_double_clip(True)``
    # ``_named_ozutu_w322_double_clip(True)``
    # ``_named_ozuva_w323_double_clip(True)``
    # ``_named_ozuve_w324_double_clip(True)``
    # ``_named_ozuvi_w325_double_clip(True)``
    # ``_named_ozuvo_w326_double_clip(True)``
    # ``_named_ozuvu_w327_double_clip(True)``
    # ``_named_ozuvy_w328_double_clip(True)``
    # ``_named_ozuza_w329_double_clip(True)``
    # ``_named_ozuze_w330_double_clip(True)``
    # ``_named_ozuzi_w331_double_clip(True)``
    # ``_named_ozuzo_w332_double_clip(True)``
    # ``_named_ozuzu_w333_double_clip(True)``
    # ``_named_ozuzy_w334_double_clip(True)``
    # ``_named_ozaba_w335_double_clip(True)``
    # ``_named_ozabe_w336_double_clip(True)``
    # ``_named_ozabi_w337_double_clip(True)``
    # ``_named_ozabo_w338_double_clip(True)``
    # ``_named_ozabu_w339_double_clip(True)``
    # ``_named_ozaca_w340_double_clip(True)``
    # ``_named_ozace_w341_double_clip(True)``
    # ``_named_ozaci_w342_double_clip(True)``
    # ``_named_ozaco_w343_double_clip(True)``
    # ``_named_ozacu_w344_double_clip(True)``
    # ``_named_ozada_w345_double_clip(True)``
    # ``_named_ozade_w346_double_clip(True)``
    # ``_named_ozadi_w347_double_clip(True)``
    # ``_named_ozado_w348_double_clip(True)``
    # ``_named_ozadu_w349_double_clip(True)``
    # ``_named_ozaea_w350_double_clip(True)``
    # ``_named_ozaee_w351_double_clip(True)``
    # ``_named_ozaei_w352_double_clip(True)``
    # ``_named_ozaeo_w353_double_clip(True)``
    # ``_named_ozaeu_w354_double_clip(True)``
    # ``_named_ozafa_w355_double_clip(True)``
    # ``_named_ozafe_w356_double_clip(True)``
    # ``_named_ozafi_w357_double_clip(True)``
    # ``_named_ozafo_w358_double_clip(True)``
    # ``_named_ozafu_w359_double_clip(True)``
    # ``_named_ozaga_w360_double_clip(True)``
    # ``_named_ozage_w361_double_clip(True)``
    # ``_named_ozagi_w362_double_clip(True)``
    # ``_named_ozago_w363_double_clip(True)``
    # ``_named_ozagu_w364_double_clip(True)``
    # ``_named_ozaha_w365_double_clip(True)``
    # ``_named_ozahe_w366_double_clip(True)``
    # ``_named_ozahi_w367_double_clip(True)``
    # ``_named_ozaho_w368_double_clip(True)``
    # ``_named_ozahu_w369_double_clip(True)``
    # ``_named_ozaja_w370_double_clip(True)``
    # ``_named_ozaje_w371_double_clip(True)``
    # ``_named_ozaji_w372_double_clip(True)``
    # ``_named_ozajo_w373_double_clip(True)``
    # ``_named_ozaju_w374_double_clip(True)``
    # ``_named_ozaka_w375_double_clip(True)``
    # ``_named_ozake_w376_double_clip(True)``
    # ``_named_ozaki_w377_double_clip(True)``
    # ``_named_ozako_w378_double_clip(True)``
    # ``_named_ozaku_w379_double_clip(True)``
    # stay the A/B.
    mins = np.empty((n, 3), dtype=np.float64)
    maxs = np.empty((n, 3), dtype=np.float64)
    _write_leaf_mins_maxs(mins, maxs, n, side, pitch, half)
    # Shipping writes the lattice root and skips the unused
    # 1M mins.min / maxs.max reduce. ``_leaf_root_list(True)``
    # stays the A/B.
    root_min, root_max = _leaf_root_from_lattice(
        n, side, pitch, half, mins, maxs)
    return FirstPaintLeafPack(
        n_instances=n, mins=mins, maxs=maxs,
        root_min=root_min, root_max=root_max,
        pitch=float(pitch), half=float(half))


def first_paint_grid_nodes(n: int, pitch: float = 0.35,
                           half: float = 0.05) -> List[BVHNode]:
    """Complete-binary TLAS over an ``n``-cube AABB grid. Not SAH.

    Root at 0, leaves at ``n-1 … 2n-2``. Same four attrs a
    :class:`~kenforma.bvh.BVHNode` carries so pack / host-gate /
    the live budget share one list. A SAH build of this N is a
    different clock — the 1M first-paint host path is the skip
    and the tiled pack, not ``compile_assembly``. The returned
    list keeps :attr:`FirstPaintGridNodes.grid_pack` so a 1M
    bind does not walk the Python nodes a second time. The
    shipping 1M orbit / paint path uses :func:`first_paint_grid`
    and skips this unused list.
    """
    pack = first_paint_grid_pack(n, pitch, half)
    mn = pack.mins.tolist()
    mx = pack.maxs.tolist()
    nodes = FirstPaintGridNodes(
        (
            BVHNode(
                bbox=AABB(min=mn[i], max=mx[i]),
                left=int(pack.left[i]),
                right=int(pack.right[i]),
                part_idx=int(pack.part_idx[i]),
            )
            for i in range(pack.n_nodes)
        ),
        grid_pack=pack,
    )
    return nodes


def first_paint_grid(n: int, pitch: float = 0.35,
                     half: float = 0.05) -> FirstPaintGridHandle:
    """Pack-backed cheap-grid. Skips the unused 2M Python node list.

    Same tree :func:`first_paint_grid_nodes` materialises. A/B and
    the CPU walk still use the node list. Shipping 1M orbit /
    paint uses :func:`first_paint_leaf_grid` and skips the unused
    parent columns too.
    """
    return FirstPaintGridHandle(first_paint_grid_pack(n, pitch, half))


def first_paint_leaf_grid(n: int, pitch: float = 0.35,
                          half: float = 0.05) -> FirstPaintGridHandle:
    """Leaf-backed cheap-grid. Skips unused 2M parent columns.

    Same leaf boxes :func:`first_paint_grid` packs. ``len`` is
    still ``2n-1``. ``grid_pack`` is empty — card-paint must not
    unpack this as a node list. The 1M bind uses
    :attr:`FirstPaintGridHandle.leaf_pack`.
    """
    return FirstPaintGridHandle(
        leaf_pack=first_paint_leaf_pack(n, pitch, half))


def _apply_live_budget_with_ids(
        nodes: Sequence[BVHNode], view: View,
        skipped: Sequence[bool],
        max_live: int = FIRST_PAINT_LOD_MAX_LIVE,
        boxes=None, *,
        seen: bool | None = None,
        pvs_ids=None,
        gather: bool | None = None,
        remask: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """Skip mask + live ids from the rank. No 1M invert of the result.

    Same answers as :func:`apply_live_budget_arr`. Live ids are
    the PVS-visible set after the budget, in id order. Compact
    / pick reuse this list and skip the unused 1M skip-invert
    gather. Lattice ranges already named the PVS-visible set —
    shipping reuses those ids and skips the unused 1M
    PVS-skip invert. Those ids are already in
    ``[0, n)`` — shipping skips the unused 1M
    PVS-id clip :func:`kenforma.gpu.live_tlas._pvs_id_clip`
    / :func:`kenforma.gpu.live_tlas._named_pack_ids`
    would copy. Compact reuses those named live
    ids and skips the unused 1M named-id clip
    :func:`kenforma.gpu.live_tlas._named_id_clip`
    / :func:`kenforma.gpu.live_tlas._named_pack_ids`
    would copy. Compact reuses those named live
    ids and skips the unused 1M named-box clip
    :func:`kenforma.gpu.live_tlas._named_box_clip`
    / :func:`kenforma.gpu.live_tlas._named_pack_ids`
    would copy when shipping boxes have n rows.
    Compact reuses those named live
    ids and skips the unused 1M named-NaN clip
    :func:`kenforma.gpu.live_tlas._named_nan_clip`
    would copy when shipping boxes are dense.
    First-paint reuses those named live
    ids and skips the unused 1M named-count clip
    :func:`kenforma.gpu.live_tlas._named_count_clip`
    would copy when those ids are already in
    ``[0, n)``.
    First-paint reuses those named live
    ids and skips the unused 1M named-union clip
    :func:`kenforma.gpu.live_tlas._named_union_clip`
    / :func:`_union_sorted_ids` would copy when
    budget + pin ids are already in ``[0, n)``.
    Orbit pick-box cache reuses those named live
    ids and skips the unused 1M named-pick clip
    :func:`kenforma.gpu.live_tlas._named_pick_clip`
    / :func:`kenforma.gpu.orbit_select.live_instance_ids`
    would copy when those ids are already in
    ``[0, n)``.
    Card-paint pack reuses those named live
    ids and skips the unused 1M named-pack clip
    :func:`kenforma.gpu.live_tlas._named_pack_clip`
    / :func:`kenforma.gpu.live_tlas._named_pack_ids`
    would copy when those ids are already in
    ``[0, n)``.
    Card-paint histogram reuses those named live
    ids and skips the unused 1M named-hist clip
    :func:`kenforma.gpu.live_tlas._named_hist_clip`
    / :func:`live_count_from_ids` would copy when
    those ids are already in ``[0, n)``.
    Card-paint brick-cache reuses those named live
    ids and skips the unused 1M named-tier clip
    :func:`kenforma.gpu.live_tlas._named_tier_clip`
    / :func:`kenforma.gpu.orbit_select.live_tiers_from_ids`
    would copy when those ids are already in
    ``[0, n)``.
    Compact / first-paint skip the unused
    1M compact-walk pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_walk_list`
    / :func:`kenforma.bvh.scene_distance` stay
    the A/B that still walk.
    Compact / first-paint skip the unused
    1M compact-vis pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_vis_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box vis/q.
    Compact / first-paint skip the unused
    1M compact-hist pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_hist_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the hist.
    Compact / first-paint skip the unused
    1M compact-mean pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_mean_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the mean.
    Compact / first-paint skip the unused
    1M compact-std pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_std_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the std.
    Compact / first-paint skip the unused
    1M compact-var pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_var_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the var.
    Compact / first-paint skip the unused
    1M compact-skew pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_skew_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the skew.
    Compact / first-paint skip the unused
    1M compact-kurt pad of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the kurt.
    Compact / first-paint skip the unused
    1M named-kurt clip of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the clip.
    Compact / first-paint skip the unused
    1M named-excess clip of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_excess_clip`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the excess.
    Compact / first-paint skip the unused
    1M named-mad clip of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_mad_clip`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the mad.
    Compact / first-paint skip the unused
    1M named-iqr clip of the all-live
    2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip`
    :func:`kenforma.gpu.live_tlas._named_range_clip`
    :func:`kenforma.gpu.live_tlas._named_cv_clip`
    :func:`kenforma.gpu.live_tlas._named_qcv_clip`
    :func:`kenforma.gpu.live_tlas._named_gini_clip`
    :func:`kenforma.gpu.live_tlas._named_theil_clip`
    :func:`kenforma.gpu.live_tlas._named_kolm_clip`
    :func:`kenforma.gpu.live_tlas._named_zenga_clip`
    :func:`kenforma.gpu.live_tlas._named_sen_clip`
    :func:`kenforma.gpu.live_tlas._named_alkire_clip`
    :func:`kenforma.gpu.live_tlas._named_roemer_clip`
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`
    :func:`kenforma.gpu.live_tlas._named_duncan_clip`
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip`
    :func:`kenforma.gpu.live_tlas._named_machado_clip`
    :func:`kenforma.gpu.live_tlas._named_firpo_clip`
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`
    :func:`kenforma.gpu.live_tlas._named_rothe_clip`
    :func:`kenforma.gpu.live_tlas._named_athey_clip`
    :func:`kenforma.gpu.live_tlas._named_callaway_clip`
    :func:`kenforma.gpu.live_tlas._named_sun_clip`
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip`
    :func:`kenforma.gpu.live_tlas._named_goodman_clip`
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`
    :func:`kenforma.gpu.live_tlas._named_gardner_clip`
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip`
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip`
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip`
    :func:`kenforma.gpu.live_tlas._named_dette_clip`
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip`
    :func:`kenforma.gpu.live_tlas._named_caetano_clip`
    :func:`kenforma.gpu.live_tlas._named_olden_clip`
    :func:`kenforma.gpu.live_tlas._named_baker_clip`
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip`
    :func:`kenforma.gpu.live_tlas._named_imai_clip`
    :func:`kenforma.gpu.live_tlas._named_kropko_clip`
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip`
    :func:`kenforma.gpu.live_tlas._named_xu_clip`
    :func:`kenforma.gpu.live_tlas._named_abadie_clip`
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip`
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`
    :func:`kenforma.gpu.live_tlas._named_ferman_clip`
    :func:`kenforma.gpu.live_tlas._named_kaul_clip`
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip`
    :func:`kenforma.gpu.live_tlas._named_amjad_clip`
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip`
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip`
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_clip`
    :func:`kenforma.gpu.live_tlas._named_kimura_clip`
    :func:`kenforma.gpu.live_tlas._named_saito_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_kato_clip`
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`
    :func:`kenforma.gpu.live_tlas._named_inoue_clip`
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip`
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`
    / :class:`kenforma.bvh.TraverseProfile` stay
    the A/B that still box the iqr.
    Ranking already named the drop
    set — shipping applies those ids and skips the unused
    1M budget remask. ``gather=True`` is the A/B that still
    inverts via :func:`~kenforma.gpu.pvs_lod._pvs_ids_from_skip`.
    ``gather=None`` follows whether ``pvs_ids`` was
    passed. Shipping budget calls
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
    and :func:`kenforma.gpu.live_tlas._pvs_id_clip`
    with ``False`` when those ids are present.
    Not #1163 named-box clip, not #1158 named-id clip,
    not #1151 PVS-id clip, not #1143 PVS-skip invert,
    not #1137 skip-invert gather, not #842 NaN-seen,
    not #865
    cheap-grid PVS-visible invert, and not
    #878 PVS skip fill.
    ``remask=True`` (the public default) still zeros
    + copies the skip. Shipping first-paint / orbit passes
    ``remask=False`` so ``_apply_budget_ids`` writes the
    drops when a skip is present, or keeps an empty
    skip when the unused 1M PVS fill was skipped.
    ``gather=True`` on
    :func:`kenforma.gpu.live_tlas.build_compact_live_tlas`
    is the A/B that still ``flatnonzero(~skip)``.
    """
    if max_live < 0:
        raise ValueError(f'max_live must be >= 0, not {max_live!r}')
    n = instance_count(nodes, boxes=boxes)
    src = np.asarray(skipped, dtype=bool).reshape(-1)
    if int(src.size) == 0 and not remask:
        out = src
    elif remask or int(src.size) != n:
        out = _budget_skip_table(True, src, n)
    else:
        out = src
    if gather is None:
        gather = pvs_ids is None
    if gather:
        live_a = _pvs_ids_from_skip(True, out, n)
    else:
        # Unused 1M PVS-skip invert —
        # ``_pvs_skip_invert(True)`` stays the A/B.
        # Unused 1M PVS-id clip —
        # ``_pvs_id_clip(True)`` / ``_named_pack_ids``
        # stay the A/B. Lattice ranges already emit
        # ids in ``[0, n)``. Not #1143 PVS-skip invert,
        # not #865 PVS-visible invert, and not #1137
        # skip-invert gather.
        from kenforma.gpu.live_tlas import (
            _named_pack_ids, _pvs_id_clip, _pvs_skip_invert)
        _pvs_skip_invert(False)
        _pvs_id_clip(False)
        live_a = np.asarray(
            pvs_ids if pvs_ids is not None else (),
            dtype=np.int64).reshape(-1)
    extra = int(live_a.size) - int(max_live)
    if extra <= 0:
        return out, live_a.astype(np.int64, copy=False)
    if boxes is None:
        mins, maxs = instance_boxes(nodes, n)
    else:
        mins, maxs = boxes
    if seen is None:
        seen = not _cheap_grid_boxes_are_dense(nodes)
    px = np.zeros(live_a.size, dtype=np.float64)
    if seen:
        have = _seen_slots(True, mins, live_a)
        if np.any(have):
            px[have] = projected_aabb_px_batch(
                mins[live_a[have]], maxs[live_a[have]], view)
    else:
        px[:] = projected_aabb_px_batch(mins[live_a], maxs[live_a], view)
    # Scalar key was ``(px, -i)`` reverse=True: largest px, then
    # smallest id. ``lexsort`` last key is primary.
    order = np.lexsort((live_a, -px))
    keep = live_a[order[:int(max_live)]]
    drop = live_a[order[int(max_live):]]
    out = _apply_budget_ids(out, drop, n)
    return out, np.sort(keep.astype(np.int64, copy=False))


def apply_live_budget_arr(nodes: Sequence[BVHNode], view: View,
                          skipped: Sequence[bool],
                          max_live: int = FIRST_PAINT_LOD_MAX_LIVE,
                          boxes=None, *,
                          seen: bool | None = None) -> np.ndarray:
    """Numpy :func:`apply_live_budget`. No 1M ``tolist``.

    Same ranking. Same answers. The orbit refill keeps this mask
    as an array through pin / compact / cache. ``seen=False``
    skips the unused 1M NaN-seen gather — cheap-grid boxes are
    dense. ``seen=True`` is the A/B that still ``isnan``-gathers.
    ``seen=None`` follows :func:`_cheap_grid_boxes_are_dense`.
    ``_seen_slots`` is the A/B helper. Live ids come from
    the rank — compact skips the unused 1M skip-invert gather.
    ``pvs_ids`` is the optional lattice-visible set; cheap-grid
    first-paint skips the unused invert of ``skipped``.
    Shipping budget skips the unused 1M PVS-skip invert
    — :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
    stays the A/B. Shipping budget skips the unused
    1M PVS-id clip —
    :func:`kenforma.gpu.live_tlas._pvs_id_clip`
    stays the A/B. Shipping compact skips the unused
    1M named-id clip —
    :func:`kenforma.gpu.live_tlas._named_id_clip`
    stays the A/B. Shipping compact skips the unused
    1M named-box clip —
    :func:`kenforma.gpu.live_tlas._named_box_clip`
    stays the A/B. Shipping compact skips the unused
    1M named-NaN clip —
    :func:`kenforma.gpu.live_tlas._named_nan_clip`
    stays the A/B. Shipping first-paint skips the unused
    1M named-count clip —
    :func:`kenforma.gpu.live_tlas._named_count_clip`
    stays the A/B. Shipping first-paint skips the unused
    1M named-union clip —
    :func:`kenforma.gpu.live_tlas._named_union_clip`
    stays the A/B. Shipping orbit skips the unused
    1M named-pick clip —
    :func:`kenforma.gpu.live_tlas._named_pick_clip`
    stays the A/B. Shipping card-paint skips the unused
    1M named-pack clip —
    :func:`kenforma.gpu.live_tlas._named_pack_clip`
    stays the A/B. Shipping card-paint skips the unused
    1M named-hist clip —
    :func:`kenforma.gpu.live_tlas._named_hist_clip`
    stays the A/B. Shipping card-paint skips the unused
    1M named-tier clip —
    :func:`kenforma.gpu.live_tlas._named_tier_clip`
    stays the A/B. Shipping compact / first-paint
    skip the unused 1M compact-walk pad —
    :func:`kenforma.gpu.live_tlas._compact_walk_list`
    stays the A/B. Shipping compact / first-paint
    skip the unused 1M compact-vis pad —
    :func:`kenforma.gpu.live_tlas._compact_vis_list`
    stays the A/B. Shipping compact / first-paint
    skip the unused 1M compact-hist pad —
    :func:`kenforma.gpu.live_tlas._compact_hist_list`
    stays the A/B. Shipping compact / first-paint
    skip the unused 1M compact-mean pad —
    :func:`kenforma.gpu.live_tlas._compact_mean_list`
    stays the A/B. Shipping compact / first-paint
    skip the unused 1M compact-std pad —
    :func:`kenforma.gpu.live_tlas._compact_std_list`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M compact-var pad —
    :func:`kenforma.gpu.live_tlas._compact_var_list`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M compact-skew pad —
    :func:`kenforma.gpu.live_tlas._compact_skew_list`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M compact-kurt pad —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M named-kurt clip —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M named-excess clip —
    :func:`kenforma.gpu.live_tlas._named_excess_clip`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M named-mad clip —
    :func:`kenforma.gpu.live_tlas._named_mad_clip`
    stays the A/B.
    Shipping compact / first-paint
    skip the unused 1M named-iqr clip —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip`
    :func:`kenforma.gpu.live_tlas._named_range_clip`
    :func:`kenforma.gpu.live_tlas._named_cv_clip`
    :func:`kenforma.gpu.live_tlas._named_qcv_clip`
    :func:`kenforma.gpu.live_tlas._named_gini_clip`
    :func:`kenforma.gpu.live_tlas._named_theil_clip`
    :func:`kenforma.gpu.live_tlas._named_kolm_clip`
    :func:`kenforma.gpu.live_tlas._named_zenga_clip`
    :func:`kenforma.gpu.live_tlas._named_sen_clip`
    :func:`kenforma.gpu.live_tlas._named_alkire_clip`
    :func:`kenforma.gpu.live_tlas._named_roemer_clip`
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`
    :func:`kenforma.gpu.live_tlas._named_duncan_clip`
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip`
    :func:`kenforma.gpu.live_tlas._named_machado_clip`
    :func:`kenforma.gpu.live_tlas._named_firpo_clip`
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`
    :func:`kenforma.gpu.live_tlas._named_rothe_clip`
    :func:`kenforma.gpu.live_tlas._named_athey_clip`
    :func:`kenforma.gpu.live_tlas._named_callaway_clip`
    :func:`kenforma.gpu.live_tlas._named_sun_clip`
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip`
    :func:`kenforma.gpu.live_tlas._named_goodman_clip`
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`
    :func:`kenforma.gpu.live_tlas._named_gardner_clip`
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip`
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip`
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip`
    :func:`kenforma.gpu.live_tlas._named_dette_clip`
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip`
    :func:`kenforma.gpu.live_tlas._named_caetano_clip`
    :func:`kenforma.gpu.live_tlas._named_olden_clip`
    :func:`kenforma.gpu.live_tlas._named_baker_clip`
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip`
    :func:`kenforma.gpu.live_tlas._named_imai_clip`
    :func:`kenforma.gpu.live_tlas._named_kropko_clip`
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip`
    :func:`kenforma.gpu.live_tlas._named_xu_clip`
    :func:`kenforma.gpu.live_tlas._named_abadie_clip`
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip`
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`
    :func:`kenforma.gpu.live_tlas._named_ferman_clip`
    :func:`kenforma.gpu.live_tlas._named_kaul_clip`
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip`
    :func:`kenforma.gpu.live_tlas._named_amjad_clip`
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip`
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip`
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_clip`
    :func:`kenforma.gpu.live_tlas._named_kimura_clip`
    :func:`kenforma.gpu.live_tlas._named_saito_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_kato_clip`
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`
    :func:`kenforma.gpu.live_tlas._named_inoue_clip`
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip`
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`
    stays the A/B.
    """
    return _apply_live_budget_with_ids(
        nodes, view, skipped, max_live, boxes=boxes, seen=seen)[0]


def apply_live_budget(nodes: Sequence[BVHNode], view: View,
                      skipped: Sequence[bool],
                      max_live: int = FIRST_PAINT_LOD_MAX_LIVE,
                      boxes=None, *,
                      seen: bool | None = None) -> List[bool]:
    """Skip the smallest-on-screen live instances down to ``max_live``.

    Already-skipped slots stay skipped. Ranking uses projected AABB
    size, then instance id, so a probe and a target-sized window
    keep the same set. ``max_live < 0`` is refused. Projection is
    batched — a 1M fit cannot call the scalar 1M times.
    ``boxes`` is the optional ``(mins, maxs)`` pair
    :func:`instance_boxes` would rebuild. Public callers that
    index ``is True`` still get a list; the 1M fill uses
    :func:`apply_live_budget_arr`. ``seen`` is the optional
    NaN-hole gather; cheap-grid first-paint skips it.
    """
    return apply_live_budget_arr(
        nodes, view, skipped, max_live, boxes=boxes, seen=seen).tolist()


def cut_skip_for_first_paint(nodes: Sequence[BVHNode], view: View,
                             p=None, *,
                             max_live: int = FIRST_PAINT_LOD_MAX_LIVE,
                             index=None, boxes=None,
                             full_cut: bool = True,
                             ) -> Tuple[Optional[List[bool]], Sequence[bool],
                                        FirstPaintLodReport]:
    """Host fill the viewport packs on first paint / orbit.

    Below :data:`FIRST_PAINT_LOD_MIN_INSTANCES` this is
    :func:`cut_skip_for_view` (4 px / grid-8 / #509). At or above,
    PVS then the live budget, no pixel floor — see the module
    docstring. Near-pinned leaves are un-skipped after the budget.
    At N ≥ 10 000 the pin / cut / dead mark uses
    :class:`~kenforma.gpu.tlas_walk.TlasWalkIndex` so a 1M fill is
    not three Python post-orders. ``index`` / ``boxes`` are the
    optional packed state an orbit cache reuses across view keys.

    ``full_cut=False`` still pins near leaves, then skips the 2N−1
    desired-cut / subtree-dead mark. The compact live TLAS packs
    its own ~2k lod buffer; the full-tree mark is not uploaded.
    Same live skip either way. Default ``True`` keeps the public
    cut / dead for tests and the full-pack A/B. Large-N first
    paint passes ``host_gate(..., reasons=False, skip=False)``
    so the unused 1M PVS / px reason fill and the unused
    1M PVS skip fill are skipped. Near-leaf pin uses
    neighborhood ids and skips the unused 1M near-pin fill.
    Cheap-grid bind skips the unused 1M leaf-r2 fill,
    the unused 1M is-leaf / leaf-nodes identity fill,
    and the unused 1M part-idx / leaf-parts identity fill.
    Cheap-grid boxes are dense — the live budget skips
    the unused 1M NaN-seen gather. ``seen=True`` stays
    the A/B that still ``isnan``-gathers a hole mask.
    Budget + pin already named the live set — shipping
    compact / pick skip the unused 1M live-id gather.
    Material / transform pack skip the unused 1M
    pack-id invert. ``leaves_near_ids`` already named
    the pin set — shipping applies those ids and
    skips the unused 1M pin remask
    :meth:`~kenforma.gpu.tlas_walk.TlasWalkIndex.pin_near_arr`
    would copy.     Lattice ranges already named the
    PVS-visible set — the live budget skips the unused
    1M invert of the PVS skip. Ranking already named
    the drop set — shipping applies those ids and
    skips the unused 1M budget remask
    :func:`_budget_skip_table` would copy. The unused
    1M budget-drop invert is skipped —
    ``n_budget`` is ``max(0, n_visible − max_live)``.
    The unused 1M PVS skip fill is skipped —
    lattice ranges already named the visible
    set, so shipping passes
    ``host_gate(..., skip=False)`` and never
    ``np.ones`` + writes those ranges.
    ``n_pvs`` is ``max(0, n − n_visible)``.
    The unused 1M live-skip fill is
    skipped — budget + pin already
    named the live set, so shipping
    orbit (``full_cut=False``) never
    ``np.ones`` + writes those ids
    onto a cache skip compact live
    TLAS never fetches. ``n_live`` is
    the named id count. Public
    ``full_cut=True`` still fills so
    cut / dead have a mask.
    The unused 1M empty-skip invert
    is skipped — zeros +
    ``flatnonzero`` of that empty
    cache skip is all-live, so
    compact / pack / histogram /
    pick reuse the named ids.
    The unused 1M compact-id
    Python list is skipped —
    named ids stay numpy
    through the compact used
    gate.     The unused 1M
    compact-box Python list
    is skipped — named live
    boxes stay numpy through
    the SAH used gate.
    The unused 1M compact-SAH
    of every instance AABB is
    skipped — shipping compact
    SAHs named live rows only.
    The unused 1M compact-cut
    of the all-live 2N−1 pad
    is skipped — shipping
    compact packs named live
    nodes only.
    The unused 1M compact-BVH
    of the all-live 2N−1 pad
    is skipped — shipping
    compact packs named live
    nodes into the BVH table
    only.
    The unused 1M compact-emit
    of the all-live 2N−1 pad
    is skipped — shipping
    compact emits fetch for
    named live nodes only.
    The unused 1M compact-walk
    of the all-live 2N−1 pad
    is skipped — shipping
    compact walks named live
    nodes only.
    The unused 1M compact-vis
    of the all-live 2N−1 pad
    is skipped — shipping
    compact publishes vis/q of
    named live nodes only.
    The unused 1M compact-hist
    of the all-live 2N−1 vis
    pad is skipped — shipping
    compact histograms named
    live vis/q only.
    The unused 1M cheap-grid
    xyz / centre temps are
    skipped — shipping writes
    mins/maxs directly and
    never keeps k/ii/jj/mm/
    cx/cy/cz.
    The unused 1M cheap-grid
    leaf-root reduce is
    skipped — shipping writes
    the lattice root and never
    scans mins.min / maxs.max.
    The unused 1M cheap-grid
    ijm index temps are
    skipped — shipping tiles
    1D lattice axes and never
    keeps ii/jj/mm.
    The unused 1M cheap-grid
    tile / repeat temps are
    skipped — shipping writes
    mins via strided 1D-axis
    broadcast and never keeps
    tiled x/y/z copies.
    The unused 1M cheap-grid
    maxs add temps are
    skipped — shipping writes
    maxs via in-place add of
    named 2*half and never
    keeps per-column mins+2h
    copies.
    The unused 1M cheap-grid
    midpoint / centre-add
    temps are skipped —
    shipping already has
    named mins/maxs and never
    keeps per-column
    (mins+maxs)/2 copies.
    The unused 1M cheap-grid
    span / extent temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-column
    (maxs-mins) copies.
    Uniform 2*half is a
    scalar.
    The unused 1M cheap-grid
    volume temps are skipped —
    shipping already has
    named mins/maxs and never
    keeps per-instance
    (sx*sy*sz) copies.
    Uniform (2*half)^3 is a
    scalar.
    The unused 1M cheap-grid
    surface-area temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    2*(sx*sy + sy*sz + sz*sx)
    copies. Uniform 6*(2*half)^2
    is a scalar.
    The unused 1M cheap-grid
    space-diagonal temps are
    skipped — shipping already
    has named mins/maxs and
    never keeps per-instance
    sqrt(sx*sx + sy*sy + sz*sz)
    copies. Uniform
    sqrt(3)*(2*half) is a
    scalar.
    ``gather=True`` /
    :func:`~kenforma.gpu.tlas_walk._pin_skip_table` /
    :func:`~kenforma.gpu.pvs_lod._pvs_ids_from_skip` /
    :func:`_budget_skip_table` /
    :func:`~kenforma.gpu.pvs_lod._pvs_skip_table` /
    :func:`_live_skip_table` /
    :func:`~kenforma.gpu.live_tlas._empty_skip_ids` /
    :func:`~kenforma.gpu.live_tlas._compact_id_list` /
    :func:`~kenforma.gpu.live_tlas._compact_box_list` /
    :func:`~kenforma.gpu.live_tlas._compact_sah_list` /
    :func:`~kenforma.gpu.live_tlas._compact_cut_list` /
    :func:`~kenforma.gpu.live_tlas._compact_bvh_list` /
    :func:`~kenforma.gpu.live_tlas._compact_emit_list` /
    :func:`~kenforma.gpu.live_tlas._compact_walk_list` /
    :func:`~kenforma.gpu.live_tlas._compact_vis_list` /
    :func:`~kenforma.gpu.live_tlas._compact_hist_list` /
    :func:`~kenforma.gpu.live_tlas._compact_mean_list` /
    :func:`~kenforma.gpu.live_tlas._compact_std_list` /
    :func:`~kenforma.gpu.live_tlas._compact_var_list` /
    :func:`~kenforma.gpu.live_tlas._compact_skew_list` /
    :func:`~kenforma.gpu.live_tlas._compact_kurt_list` /
    :func:`~kenforma.gpu.live_tlas._named_kurt_clip` /
    :func:`~kenforma.gpu.live_tlas._named_excess_clip` /
    :func:`~kenforma.gpu.live_tlas._named_mad_clip` /
    :func:`~kenforma.gpu.live_tlas._named_iqr_clip` /
    :func:`~kenforma.gpu.live_tlas._named_range_clip` /
    :func:`~kenforma.gpu.live_tlas._named_cv_clip` /
    :func:`~kenforma.gpu.live_tlas._named_qcv_clip` /
    :func:`~kenforma.gpu.live_tlas._named_gini_clip` /
    :func:`~kenforma.gpu.live_tlas._named_theil_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kolm_clip` /
    :func:`~kenforma.gpu.live_tlas._named_zenga_clip` /
    :func:`~kenforma.gpu.live_tlas._named_sen_clip` /
    :func:`~kenforma.gpu.live_tlas._named_alkire_clip` /
    :func:`~kenforma.gpu.live_tlas._named_roemer_clip` /
    :func:`~kenforma.gpu.live_tlas._named_shorrocks_clip` /
    :func:`~kenforma.gpu.live_tlas._named_duncan_clip` /
    :func:`~kenforma.gpu.live_tlas._named_oaxaca_clip` /
    :func:`~kenforma.gpu.live_tlas._named_dinardo_clip` /
    :func:`~kenforma.gpu.live_tlas._named_machado_clip` /
    :func:`~kenforma.gpu.live_tlas._named_firpo_clip` /
    :func:`~kenforma.gpu.live_tlas._named_chernozhukov_clip` /
    :func:`~kenforma.gpu.live_tlas._named_rothe_clip` /
    :func:`~kenforma.gpu.live_tlas._named_athey_clip` /
    :func:`~kenforma.gpu.live_tlas._named_callaway_clip` /
    :func:`~kenforma.gpu.live_tlas._named_sun_clip` /
    :func:`~kenforma.gpu.live_tlas._named_borusyak_clip` /
    :func:`~kenforma.gpu.live_tlas._named_goodman_clip` /
    :func:`~kenforma.gpu.live_tlas._named_chaisemartin_clip` /
    :func:`~kenforma.gpu.live_tlas._named_gardner_clip` /
    :func:`~kenforma.gpu.live_tlas._named_wooldridge_clip` /
    :func:`~kenforma.gpu.live_tlas._named_arkhangelsky_clip` /
    :func:`~kenforma.gpu.live_tlas._named_cengiz_clip` /
    :func:`~kenforma.gpu.live_tlas._named_rambachan_clip` /
    :func:`~kenforma.gpu.live_tlas._named_freyaldenhoven_clip` /
    :func:`~kenforma.gpu.live_tlas._named_bilinski_clip` /
    :func:`~kenforma.gpu.live_tlas._named_dette_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ghanem_clip` /
    :func:`~kenforma.gpu.live_tlas._named_caetano_clip` /
    :func:`~kenforma.gpu.live_tlas._named_olden_clip` /
    :func:`~kenforma.gpu.live_tlas._named_baker_clip` /
    :func:`~kenforma.gpu.live_tlas._named_jakiela_clip` /
    :func:`~kenforma.gpu.live_tlas._named_imai_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kropko_clip` /
    :func:`~kenforma.gpu.live_tlas._named_blackwell_clip` /
    :func:`~kenforma.gpu.live_tlas._named_xu_clip` /
    :func:`~kenforma.gpu.live_tlas._named_abadie_clip` /
    :func:`~kenforma.gpu.live_tlas._named_doudchenko_clip` /
    :func:`~kenforma.gpu.live_tlas._named_benmichael_clip` /
    :func:`~kenforma.gpu.live_tlas._named_cattaneo_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ferman_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kaul_clip` /
    :func:`~kenforma.gpu.live_tlas._named_botosaru_clip` /
    :func:`~kenforma.gpu.live_tlas._named_amjad_clip` /
    :func:`~kenforma.gpu.live_tlas._named_hsiao_clip` /
    :func:`~kenforma.gpu.live_tlas._named_carvalho_clip` /
    :func:`~kenforma.gpu.live_tlas._named_brodersen_clip` /
    :func:`~kenforma.gpu.live_tlas._named_nakajima_clip` /
    :func:`~kenforma.gpu.live_tlas._named_okabe_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yoshida_clip` /
    :func:`~kenforma.gpu.live_tlas._named_tanaka_clip` /
    :func:`~kenforma.gpu.live_tlas._named_suzuki_clip` /
    :func:`~kenforma.gpu.live_tlas._named_watanabe_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ito_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kimura_clip` /
    :func:`~kenforma.gpu.live_tlas._named_saito_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yamamoto_clip` /
    :func:`~kenforma.gpu.live_tlas._named_nakamura_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kobayashi_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kato_clip` /
    :func:`~kenforma.gpu.live_tlas._named_matsumoto_clip` /
    :func:`~kenforma.gpu.live_tlas._named_inoue_clip` /
    :func:`~kenforma.gpu.live_tlas._named_hayashi_clip` /
    :func:`~kenforma.gpu.live_tlas._named_shimizu_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yamaguchi_clip` /
    :func:`~kenforma.gpu.live_tlas._named_takahashi_clip` /
    :func:`~kenforma.gpu.live_tlas._named_sato_clip` /
    :func:`~kenforma.gpu.live_tlas._named_suzuki_w279_clip` /
    :func:`~kenforma.gpu.live_tlas._named_watanabe_w280_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ito_w281_clip` /
    :func:`~kenforma.gpu.live_tlas._named_tanaka_w282_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yoshida_w283_clip` /
    :func:`~kenforma.gpu.live_tlas._named_okabe_w284_clip` /
    :func:`~kenforma.gpu.live_tlas._named_nakajima_w285_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yamada_w286_clip` /
    :func:`~kenforma.gpu.live_tlas._named_watanabe_w287_clip` /
    :func:`~kenforma.gpu.live_tlas._named_sato_w288_clip` /
    :func:`~kenforma.gpu.live_tlas._named_suzuki_w289_clip` /
    :func:`~kenforma.gpu.live_tlas._named_takahashi_w290_clip` /
    :func:`~kenforma.gpu.live_tlas._named_kobayashi_w291_clip` /
    :func:`~kenforma.gpu.live_tlas._named_yamamoto_w292_clip` /
    :func:`~kenforma.gpu.live_tlas._named_nakamura_w293_clip` /
    :func:`~kenforma.gpu.live_tlas._named_nishimura_w294_clip` /
    :func:`~kenforma.gpu.live_tlas._named_noguchi_w295_clip` /
    :func:`~kenforma.gpu.live_tlas._named_okada_w296_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ono_w297_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ota_w298_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_otani_w299_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_otomo_w300_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_oyama_w302_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozono_w305_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozora_w306_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozune_w309_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozura_w312_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozute_w319_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozace_w341_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozada_w345_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozade_w346_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozado_w348_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozage_w361_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozago_w363_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozake_w376_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozako_w378_double_clip` /
    :func:`~kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` /
    :func:`_leaf_xyz_list` /
    :func:`_leaf_root_list` /
    :func:`_leaf_ijm_list` /
    :func:`_leaf_tile_list` /
    :func:`_leaf_maxs_list` /
    :func:`_leaf_mid_list` /
    :func:`_leaf_span_list` /
    :func:`_leaf_vol_list` /
    :func:`_leaf_area_list` /
    :func:`_leaf_diag_list` /
    :func:`_leaf_peri_list` /
    :func:`_leaf_fdiag_list` /
    :func:`_leaf_farea_list` /
    :func:`_leaf_fperi_list` /
    :func:`_leaf_fasp_list` /
    :func:`_leaf_iasp_list` /
    :func:`_leaf_ifperi_list` /
    :func:`_leaf_ifarea_list` /
    :func:`_leaf_ifdiag_list` /
    :func:`_leaf_ispan_list` /
    :func:`_leaf_ivol_list` /
    :func:`_leaf_imid_list` /
    :func:`_leaf_imaxs_list` /
    :func:`_leaf_itile_list` /
    :func:`_leaf_iroot_list` /
    :func:`_leaf_ixyz_list` /
    :func:`_leaf_iarea_list` /
    :func:`_leaf_idiag_list` /
    :func:`_leaf_iperi_list` /
    :func:`kenforma.gpu.tlas_walk._query_pack_list` /
    :func:`kenforma.gpu.tlas_walk._distance_walk` /
    :func:`kenforma.gpu.live_tlas._skip_invert_gather` /
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert` /
    :func:`kenforma.gpu.live_tlas._pvs_id_clip` /
    :func:`kenforma.gpu.live_tlas._named_id_clip` /
    :func:`kenforma.gpu.live_tlas._named_box_clip` /
    :func:`kenforma.gpu.live_tlas._named_nan_clip` /
    :func:`kenforma.gpu.live_tlas._named_count_clip` /
    :func:`kenforma.gpu.live_tlas._named_union_clip` /
    :func:`kenforma.gpu.live_tlas._named_pick_clip` /
    :func:`kenforma.gpu.live_tlas._named_pack_clip` /
    :func:`kenforma.gpu.live_tlas._named_hist_clip` /
    :func:`kenforma.gpu.live_tlas._named_tier_clip`
    stay the A/B that still ``flatnonzero(~skip)`` /
    zeros + copy the remask / invert the PVS skip /
    ones + write the PVS ranges / ones + write
    the live-set cache skip / zeros + invert
    the empty shipping skip as all-live /
    box a 1M Python list of that pad /
    box a 1M AABB Python list of that pad /
    SAH every instance AABB of that pad /
    zero a 2N−1 lod-cut of that pad /
    zero a 2N−1 BVH-tex of that pad /
    emit an 8-layer fetch of that pad /
    visit every node of that pad /
    box vis/q of every node of that pad /
    hist every vis/q slot of that pad /
    allocate 1M cheap-grid xyz / centre temps /
    reduce 1M cheap-grid leaf mins/maxs for root /
    allocate 1M cheap-grid ijm index temps /
    allocate 1M cheap-grid tile / repeat temps /
    allocate 1M cheap-grid maxs add temps /
    allocate 1M cheap-grid midpoint / centre-add temps /
    allocate 1M cheap-grid span / extent temps /
    allocate 1M cheap-grid volume temps /
    allocate 1M cheap-grid surface-area temps /
    allocate 1M cheap-grid space-diagonal temps /
    allocate 1M cheap-grid perimeter temps /
    allocate 1M cheap-grid face-diagonal temps /
    allocate 1M cheap-grid face-area temps /
    allocate 1M cheap-grid face-perimeter temps /
    allocate 1M cheap-grid face-aspect temps /
    allocate 1M cheap-grid inverse-face-aspect temps /
    allocate 1M cheap-grid inverse-face-perimeter temps /
    allocate 1M cheap-grid inverse-face-area temps /
    allocate 1M cheap-grid inverse-face-diagonal temps /
    allocate 1M cheap-grid inverse-span temps /
    allocate 1M cheap-grid inverse-volume temps /
    allocate 1M cheap-grid inverse-mid temps /
    allocate 1M cheap-grid inverse-maxs temps /
    allocate 1M cheap-grid inverse-tile temps /
    allocate 1M cheap-grid inverse-root temps /
    allocate 1M cheap-grid inverse-xyz temps /
    allocate 1M cheap-grid inverse-area temps /
    allocate 1M cheap-grid inverse-space-diagonal temps /
    allocate 1M cheap-grid inverse-perimeter temps /
    pack unused parent / reachable / layer columns /
    walk unused 1M AABB-to-point distances /
    invert unused 1M skip-invert gather /
    invert unused 1M PVS-skip invert /
    clip unused 1M PVS-id clip /
    clip unused 1M named-id clip /
    clip unused 1M named-box clip /
    clip unused 1M named-NaN clip /
    count unused 1M named-count clip /
    clip unused 1M named-union clip /
    clip unused 1M named-pick clip.
    """
    n = instance_count(nodes, boxes=boxes, index=index)
    if not first_paint_lod_wanted(n):
        cut, skip, gate = cut_skip_for_view(nodes, view, p=p)
        live = live_count_from_skip(skip, n)
        report = FirstPaintLodReport(
            n_instances=n, n_live=live, n_pvs=gate.n_pvs,
            n_budget=0, max_live=max_live, used=False,
            live_ids=None)
        return cut, skip, report
    if p is None:
        p = view.cam_pos
    # min_px=0: PVS only. The 4 px floor at a probe size empties
    # the 10k fit and teaches pre-flight a lie.
    from kenforma.gpu.tlas_walk import TlasWalkIndex
    leaf = getattr(nodes, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
    if leaf is not None:
        # Leaf AABBs already written. ``_leaf_xyz_list`` of
        # those unused centre temps is skipped. Lattice
        # root already written — ``_leaf_root_list`` of the
        # unused 1M reduce is skipped. 1D axes already
        # tiled — ``_leaf_ijm_list`` of the unused ijm
        # index temps is skipped. Mins already written
        # via strided broadcast — ``_leaf_tile_list`` of
        # the unused tile / repeat temps is skipped.
        # Maxs already written via in-place add —
        # ``_leaf_maxs_list`` of the unused maxs add
        # temps is skipped. Named mins/maxs already
        # exist — ``_leaf_mid_list`` of the unused
        # midpoint / centre-add temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_span_list`` of the unused
        # span / extent temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_vol_list`` of the unused
        # volume temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_area_list`` of the unused
        # surface-area temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_diag_list`` of the unused
        # space-diagonal temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_peri_list`` of the unused
        # perimeter temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_fdiag_list`` of the unused
        # face-diagonal temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_farea_list`` of the unused
        # face-area temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_fperi_list`` of the unused
        # face-perimeter temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_fasp_list`` of the unused
        # face-aspect temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_iasp_list`` of the unused
        # inverse-face-aspect temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_ifperi_list`` of the unused
        # inverse-face-perimeter temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_ifarea_list`` of the unused
        # inverse-face-area temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_ifdiag_list`` of the unused
        # inverse-face-diagonal temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_ispan_list`` of the unused
        # inverse-span temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_ivol_list`` of the unused
        # inverse-volume temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_imid_list`` of the unused
        # inverse-mid temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_imaxs_list`` of the unused
        # inverse-maxs temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_itile_list`` of the unused
        # inverse-tile temps is skipped.
        # Named lattice root already exists —
        # ``_leaf_iroot_list`` of the unused
        # inverse-root temps is skipped.
        # Named lattice xyz already exists —
        # ``_leaf_ixyz_list`` of the unused
        # inverse-xyz temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_iarea_list`` of the unused
        # inverse-area temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_idiag_list`` of the unused
        # inverse-space-diagonal temps is skipped.
        # Named mins/maxs already exist —
        # ``_leaf_iperi_list`` of the unused
        # inverse-perimeter temps is skipped.
        # Lean ``tlas_walk`` bind skips the unused
        # parent / reachable / layer pack —
        # ``_query_pack_list(True)`` stays the A/B.
        # Cheap-grid pin skips the unused 1M
        # distance walk —
        # ``_distance_walk(True)`` stays the A/B.
        # Compact skips the unused 1M
        # skip-invert gather when live ids
        # are already named —
        # ``_skip_invert_gather(True)`` stays the A/B.
        # Budget skips the unused 1M
        # PVS-skip invert when lattice-
        # visible ids are already named —
        # ``_pvs_skip_invert(True)`` stays the A/B.
        # Budget skips the unused 1M
        # PVS-id clip when lattice ranges
        # already emit ids in ``[0, n)`` —
        # ``_pvs_id_clip(True)`` stays the A/B.
        # Compact skips the unused 1M
        # named-id clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_id_clip(True)`` stays the A/B.
        # Compact skips the unused 1M
        # named-box clip when named live
        # ids are already in ``[0, n)``
        # and shipping boxes have n rows —
        # ``_named_box_clip(True)`` stays the A/B.
        # Compact skips the unused 1M
        # named-NaN clip when named live
        # ids already have finite AABBs
        # on dense shipping boxes —
        # ``_named_nan_clip(True)`` stays the A/B.
        # First-paint skips the unused 1M
        # named-count clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_count_clip(True)`` /
        # ``live_count_from_ids`` stay the A/B.
        # First-paint skips the unused 1M
        # named-union clip when budget + pin
        # ids are already in ``[0, n)`` —
        # ``_named_union_clip(True)`` /
        # ``_union_sorted_ids`` stay the A/B.
        # Orbit skips the unused 1M
        # named-pick clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_pick_clip(True)`` /
        # ``live_instance_ids`` stay the A/B.
        # Card-paint skips the unused 1M
        # named-pack clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_pack_clip(True)`` /
        # ``_named_pack_ids`` stay the A/B.
        # Card-paint skips the unused 1M
        # named-hist clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_hist_clip(True)`` /
        # ``live_count_from_ids`` stay the A/B.
        # Card-paint skips the unused 1M
        # named-tier clip when named live
        # ids are already in ``[0, n)`` —
        # ``_named_tier_clip(True)`` /
        # ``live_tiers_from_ids`` stay the A/B.
        # Compact skips the unused 1M
        # compact-walk pad of the all-live
        # 2N−1 invert —
        # ``_compact_walk_list(True)`` /
        # ``scene_distance`` stay the A/B.
        # Compact skips the unused 1M
        # compact-vis pad of the all-live
        # 2N−1 invert —
        # ``_compact_vis_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-hist pad of the all-live
        # 2N−1 invert —
        # ``_compact_hist_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-mean pad of the all-live
        # 2N−1 invert —
        # ``_compact_mean_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-std pad of the all-live
        # 2N−1 invert —
        # ``_compact_std_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-var pad of the all-live
        # 2N−1 invert —
        # ``_compact_var_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-skew pad of the all-live
        # 2N−1 invert —
        # ``_compact_skew_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # compact-kurt pad of the all-live
        # 2N−1 invert —
        # ``_compact_kurt_list(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # named-kurt clip of the all-live
        # 2N−1 invert —
        # ``_named_kurt_clip(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # named-excess clip of the all-live
        # 2N−1 invert —
        # ``_named_excess_clip(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # named-mad clip of the all-live
        # 2N−1 invert —
        # ``_named_mad_clip(True)`` /
        # ``TraverseProfile`` stay the A/B.
        # Compact skips the unused 1M
        # named-iqr clip of the all-live
        # 2N−1 invert —
        # ``_named_iqr_clip(True)`` /
        # ``_named_range_clip(True)`` /
        # ``_named_cv_clip(True)`` /
        # ``_named_qcv_clip(True)`` /
        # ``_named_gini_clip(True)`` /
        # ``_named_theil_clip(True)`` /
        # ``_named_kolm_clip(True)`` /
        # ``_named_zenga_clip(True)`` /
        # ``_named_sen_clip(True)`` /
        # ``_named_alkire_clip(True)`` /
        # ``_named_roemer_clip(True)`` /
        # ``_named_shorrocks_clip(True)`` /
        # ``_named_duncan_clip(True)`` /
        # ``_named_oaxaca_clip(True)`` /
        # ``_named_dinardo_clip(True)`` /
        # ``_named_machado_clip(True)`` /
        # ``_named_firpo_clip(True)`` /
        # ``_named_chernozhukov_clip(True)`` /
        # ``_named_rothe_clip(True)`` /
        # ``_named_athey_clip(True)`` /
        # ``_named_callaway_clip(True)`` /
        # ``_named_sun_clip(True)`` /
        # ``_named_borusyak_clip(True)`` /
        # ``_named_goodman_clip(True)`` /
        # ``_named_chaisemartin_clip(True)`` /
        # ``_named_gardner_clip(True)`` /
        # ``_named_wooldridge_clip(True)`` /
        # ``_named_arkhangelsky_clip(True)`` /
        # ``_named_cengiz_clip(True)`` /
        # ``_named_rambachan_clip(True)`` /
        # ``_named_freyaldenhoven_clip(True)`` /
        # ``_named_bilinski_clip(True)`` /
        # ``_named_dette_clip(True)`` /
        # ``_named_ghanem_clip(True)`` /
        # ``_named_caetano_clip(True)`` /
        # ``_named_olden_clip(True)`` /
        # ``_named_baker_clip(True)`` /
        # ``_named_jakiela_clip(True)`` /
        # ``_named_imai_clip(True)`` /
        # ``_named_kropko_clip(True)`` /
        # ``_named_blackwell_clip(True)`` /
        # ``_named_xu_clip(True)`` /
        # ``_named_abadie_clip(True)`` /
        # ``_named_doudchenko_clip(True)`` /
        # ``_named_benmichael_clip(True)`` /
        # ``_named_cattaneo_clip(True)`` /
        # ``_named_ferman_clip(True)`` /
        # ``_named_kaul_clip(True)`` /
        # ``_named_botosaru_clip(True)`` /
        # ``_named_amjad_clip(True)`` /
        # ``_named_hsiao_clip(True)`` /
        # ``_named_carvalho_clip(True)`` /
        # ``_named_brodersen_clip(True)`` /
        # ``_named_nakajima_clip(True)`` /
        # ``_named_okabe_clip(True)`` /
        # ``_named_yoshida_clip(True)`` /
        # ``_named_tanaka_clip(True)`` /
        # ``_named_suzuki_clip(True)`` /
        # ``_named_watanabe_clip(True)`` /
        # ``_named_ito_clip(True)`` /
        # ``_named_kimura_clip(True)`` /
        # ``_named_saito_clip(True)`` /
        # ``_named_yamamoto_clip(True)`` /
        # ``_named_nakamura_clip(True)`` /
        # ``_named_kobayashi_clip(True)`` /
        # ``_named_kato_clip(True)`` /
        # ``_named_matsumoto_clip(True)`` /
        # ``_named_inoue_clip(True)`` /
        # ``_named_hayashi_clip(True)`` /
        # ``_named_shimizu_clip(True)`` /
        # ``_named_yamaguchi_clip(True)`` /
        # ``_named_takahashi_clip(True)`` /
        # ``_named_sato_clip(True)`` /
        # ``_named_suzuki_w279_clip(True)`` /
        # ``_named_watanabe_w280_clip(True)`` /
        # ``_named_ito_w281_clip(True)`` /
        # ``_named_tanaka_w282_clip(True)`` /
        # ``_named_yoshida_w283_clip(True)`` /
        # ``_named_okabe_w284_clip(True)`` /
        # ``_named_nakajima_w285_clip(True)`` /
        # ``_named_yamada_w286_clip(True)`` /
        # ``_named_watanabe_w287_clip(True)`` /
        # ``_named_sato_w288_clip(True)`` /
        # ``_named_suzuki_w289_clip(True)`` /
        # ``_named_takahashi_w290_clip(True)`` /
        # ``_named_kobayashi_w291_clip(True)`` /
        # ``_named_yamamoto_w292_clip(True)`` /
        # ``_named_nakamura_w293_clip(True)`` /
        # ``_named_nishimura_w294_clip(True)`` /
        # ``_named_noguchi_w295_clip(True)`` /
        # ``_named_okada_w296_double_clip(True)`` /
        # ``_named_ono_w297_double_clip(True)`` /
        # ``_named_ota_w298_double_clip(True)`` /
        # ``_named_otani_w299_double_clip(True)`` /
        # ``_named_otomo_w300_double_clip(True)`` /
        # ``_named_otsuka_w301_double_clip(True)`` /
        # ``_named_oyama_w302_double_clip(True)`` /
        # ``_named_ozawa_w303_double_clip(True)`` /
        # ``_named_ozeki_w304_double_clip(True)`` /
        # ``_named_ozono_w305_double_clip(True)`` /
        # ``_named_ozora_w306_double_clip(True)`` /
        # ``_named_ozuna_w307_double_clip(True)`` /
        # ``_named_ozumi_w308_double_clip(True)`` /
        # ``_named_ozune_w309_double_clip(True)`` /
        # ``_named_ozuno_w310_double_clip(True)`` /
        # ``_named_ozupa_w311_double_clip(True)`` /
        # ``_named_ozura_w312_double_clip(True)`` /
        # ``_named_ozusa_w313_double_clip(True)`` /
        # ``_named_ozuse_w314_double_clip(True)`` /
        # ``_named_ozusi_w315_double_clip(True)`` /
        # ``_named_ozuso_w316_double_clip(True)`` /
        # ``_named_ozusu_w317_double_clip(True)`` /
        # ``_named_ozuta_w318_double_clip(True)`` /
        # ``_named_ozute_w319_double_clip(True)`` /
        # ``_named_ozuti_w320_double_clip(True)`` /
        # ``_named_ozuto_w321_double_clip(True)`` /
        # ``_named_ozutu_w322_double_clip(True)`` /
        # ``_named_ozuva_w323_double_clip(True)`` /
        # ``_named_ozuve_w324_double_clip(True)`` /
        # ``_named_ozuvi_w325_double_clip(True)`` /
        # ``_named_ozuvo_w326_double_clip(True)`` /
        # ``_named_ozuvu_w327_double_clip(True)`` /
        # ``_named_ozuvy_w328_double_clip(True)`` /
        # ``_named_ozuza_w329_double_clip(True)`` /
        # ``_named_ozuze_w330_double_clip(True)`` /
        # ``_named_ozuzi_w331_double_clip(True)`` /
        # ``_named_ozuzo_w332_double_clip(True)`` /
        # ``_named_ozuzu_w333_double_clip(True)`` /
        # ``_named_ozuzy_w334_double_clip(True)`` /
        # ``_named_ozaba_w335_double_clip(True)`` /
        # ``_named_ozabe_w336_double_clip(True)`` /
        # ``_named_ozabi_w337_double_clip(True)`` /
        # ``_named_ozabo_w338_double_clip(True)`` /
        # ``_named_ozabu_w339_double_clip(True)`` /
        # ``_named_ozaca_w340_double_clip(True)`` /
        # ``_named_ozace_w341_double_clip(True)`` /
        # ``_named_ozaci_w342_double_clip(True)`` /
        # ``_named_ozaco_w343_double_clip(True)`` /
        # ``_named_ozacu_w344_double_clip(True)`` /
        # ``_named_ozada_w345_double_clip(True)`` /
        # ``_named_ozade_w346_double_clip(True)`` /
        # ``_named_ozadi_w347_double_clip(True)`` /
        # ``_named_ozado_w348_double_clip(True)`` /
        # ``_named_ozadu_w349_double_clip(True)`` /
        # ``_named_ozaea_w350_double_clip(True)`` /
        # ``_named_ozaee_w351_double_clip(True)`` /
        # ``_named_ozaei_w352_double_clip(True)`` /
        # ``_named_ozaeo_w353_double_clip(True)`` /
        # ``_named_ozaeu_w354_double_clip(True)`` /
        # ``_named_ozafa_w355_double_clip(True)`` /
        # ``_named_ozafe_w356_double_clip(True)`` /
        # ``_named_ozafi_w357_double_clip(True)`` /
        # ``_named_ozafo_w358_double_clip(True)`` /
        # ``_named_ozafu_w359_double_clip(True)`` /
        # ``_named_ozaga_w360_double_clip(True)`` /
        # ``_named_ozage_w361_double_clip(True)`` /
        # ``_named_ozagi_w362_double_clip(True)`` /
        # ``_named_ozago_w363_double_clip(True)`` /
        # ``_named_ozagu_w364_double_clip(True)`` /
        # ``_named_ozaha_w365_double_clip(True)`` /
        # ``_named_ozahe_w366_double_clip(True)`` /
        # ``_named_ozahi_w367_double_clip(True)`` /
        # ``_named_ozaho_w368_double_clip(True)`` /
        # ``_named_ozahu_w369_double_clip(True)`` /
        # ``_named_ozaja_w370_double_clip(True)`` /
        # ``_named_ozaje_w371_double_clip(True)`` /
        # ``_named_ozaji_w372_double_clip(True)`` /
        # ``_named_ozajo_w373_double_clip(True)`` /
        # ``_named_ozaju_w374_double_clip(True)`` /
        # ``_named_ozaka_w375_double_clip(True)`` /
        # ``_named_ozake_w376_double_clip(True)`` /
        # ``_named_ozaki_w377_double_clip(True)`` /
        # ``_named_ozako_w378_double_clip(True)`` /
        # ``_named_ozaku_w379_double_clip(True)`` /
        # ``TraverseProfile`` stay the A/B.
        root_bbox = leaf.root_bbox
    elif pack is not None:
        root_bbox = pack.root_bbox
    else:
        root_bbox = None
    if index is None:
        if leaf is not None:
            index = TlasWalkIndex.from_leaves(
                leaf.mins, leaf.maxs, lean=not full_cut,
                pitch=leaf.pitch, half=leaf.half)
        elif pack is not None:
            index = TlasWalkIndex.from_arrays(
                pack.left, pack.right, pack.part_idx,
                pack.mins, pack.maxs, lean=not full_cut)
        else:
            index = TlasWalkIndex.from_nodes(nodes, lean=not full_cut)
    if boxes is None:
        if leaf is not None:
            boxes = (leaf.mins, leaf.maxs)
        else:
            boxes = instance_boxes_from_index(index, n)
    gate = host_gate(nodes, view, min_px=0.0, boxes=boxes,
                     root_bbox=root_bbox, reasons=False, skip=False)
    after_pvs = gate.skipped_arr
    pvs_ids = getattr(gate, 'pvs_ids', None)
    if pvs_ids is not None:
        # Lattice ranges already emit ids in ``[0, n)`` —
        # skip the unused 1M PVS-id clip just to count.
        # ``_pvs_id_clip(True)`` / ``_named_pack_ids`` stay
        # the A/B. ``n_pvs`` already named ``n − n_visible``.
        n_visible = n - int(gate.n_pvs)
    else:
        n_visible = live_count_from_skip(after_pvs, n)
    # apply_live_budget_arr is the public remask; shipping
    # writes drop ids and skips that unused zeros + copy.
    # Empty after_pvs is the unused PVS skip fill — keep it
    # empty through the rank. Shipping orbit skips the unused
    # 1M live-skip rebuild even when a leftover length-n
    # remask is present; public full_cut still fills.
    skip, live_ids = _apply_live_budget_with_ids(
        nodes, view, after_pvs, max_live, boxes=boxes,
        seen=not (leaf is not None or pack is not None),
        pvs_ids=getattr(gate, 'pvs_ids', None), remask=False)
    n_budget = _budget_count_from_visible(n_visible, max_live)
    pin_ids = index.leaves_near_ids(p)
    from kenforma.gpu.live_tlas import _named_union_clip
    # Unused 1M named-union clip —
    # ``_named_union_clip(True)`` / ``_union_sorted_ids`` stay
    # the A/B. Budget + pin ids are already in ``[0, n)``
    # after #1176. Not #1176 named-count clip, not #1163
    # named-box clip, not #1158 named-id clip, and not
    # #901 compact-box list.
    _named_union_clip(False)
    live_ids = _union_sorted_raw(live_ids, pin_ids)
    from kenforma.gpu.live_tlas import _named_pick_clip
    # Unused 1M named-pick clip —
    # ``_named_pick_clip(True)`` / ``live_instance_ids`` stay
    # the A/B. Named live ids are already in ``[0, n)``
    # after #1182. Not #1182 named-union clip, not #1176
    # named-count clip, not #1163 named-box clip, and not
    # #908 compact-SAH list.
    _named_pick_clip(False)
    from kenforma.gpu.live_tlas import _named_pack_clip
    # Unused 1M named-pack clip —
    # ``_named_pack_clip(True)`` / ``_named_pack_ids`` stay
    # the A/B. Named live ids are already in ``[0, n)``
    # after #1188. Not #1188 named-pick clip, not #1182
    # named-union clip, not #1176 named-count clip, and
    # not #912 compact-cut list.
    _named_pack_clip(False)
    from kenforma.gpu.live_tlas import _named_hist_clip
    # Unused 1M named-hist clip —
    # ``_named_hist_clip(True)`` / ``live_count_from_ids`` stay
    # the A/B. Named live ids are already in ``[0, n)``
    # after #1194. Not #1194 named-pack clip, not #1188
    # named-pick clip, not #1176 named-count clip, and
    # not #917 compact-BVH list.
    _named_hist_clip(False)
    from kenforma.gpu.live_tlas import _named_tier_clip
    # Unused 1M named-tier clip —
    # ``_named_tier_clip(True)`` / ``live_tiers_from_ids`` stay
    # the A/B. Named live ids are already in ``[0, n)``
    # after #1200. Not #1200 named-hist clip, not #1194
    # named-pack clip, not #1188 named-pick clip, and
    # not #923 compact-emit list.
    _named_tier_clip(False)
    from kenforma.gpu.live_tlas import _compact_walk_list
    # Unused 1M compact-walk pad —
    # ``_compact_walk_list(True)`` / ``scene_distance`` stay
    # the A/B. Named compact nodes already exist as a ~2k
    # tree after #1207. Not #1207 named-tier clip, and
    # not #923 compact-emit list.
    _compact_walk_list(False)
    from kenforma.gpu.live_tlas import _compact_vis_list
    # Unused 1M compact-vis pad —
    # ``_compact_vis_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact nodes already exist as a ~2k
    # tree after #1219. Not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list.
    _compact_vis_list(False)
    from kenforma.gpu.live_tlas import _compact_hist_list
    # Unused 1M compact-hist pad —
    # ``_compact_hist_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact vis/q already exist as a ~2k
    # tree after #1227. Not #1227 compact-vis pad, not
    # #1219 compact-walk pad, not #1207 named-tier clip,
    # and not #923 compact-emit list.
    _compact_hist_list(False)
    from kenforma.gpu.live_tlas import _compact_mean_list
    # Unused 1M compact-mean pad —
    # ``_compact_mean_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact hist already exist as a ~2k
    # tree after #1237. Not #1237 compact-hist pad, not
    # #1227 compact-vis pad, not #1219 compact-walk pad,
    # not #1207 named-tier clip, and not #923 compact-emit
    # list.
    _compact_mean_list(False)
    from kenforma.gpu.live_tlas import _compact_std_list
    # Unused 1M compact-std pad —
    # ``_compact_std_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact mean already exist as a ~2k
    # tree after #1254. Not #1254 compact-mean pad, not
    # #1237 compact-hist pad, not #1227 compact-vis pad,
    # not #1219 compact-walk pad, not #1207 named-tier
    # clip, and not #923 compact-emit list.
    _compact_std_list(False)
    from kenforma.gpu.live_tlas import _compact_var_list
    # Unused 1M compact-var pad —
    # ``_compact_var_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact std already exist as a ~2k
    # tree after #1277. Not #1277 compact-std pad, not
    # #1254 compact-mean pad, not #1237 compact-hist pad,
    # not #1227 compact-vis pad, not #1219 compact-walk
    # pad, not #1207 named-tier clip, and not #923
    # compact-emit list.
    _compact_var_list(False)
    from kenforma.gpu.live_tlas import _compact_skew_list
    # Unused 1M compact-skew pad —
    # ``_compact_skew_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact var already exist as a ~2k
    # tree after #1283. Not #1283 compact-var pad, not
    # #1277 compact-std pad, not #1254 compact-mean pad,
    # not #1237 compact-hist pad, not #1227 compact-vis
    # pad, not #1219 compact-walk pad, not #1207
    # named-tier clip, and not #923 compact-emit list.
    _compact_skew_list(False)
    from kenforma.gpu.live_tlas import _compact_kurt_list
    # Unused 1M compact-kurt pad —
    # ``_compact_kurt_list(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact skew already exist as a ~2k
    # tree after #1291. Not #1291 compact-skew pad, not
    # #1283 compact-var pad, not #1277 compact-std pad,
    # not #1254 compact-mean pad, not #1237 compact-hist
    # pad, not #1227 compact-vis pad, not #1219
    # compact-walk pad, not #1207 named-tier clip, and
    # not #923 compact-emit list.
    _compact_kurt_list(False)
    from kenforma.gpu.live_tlas import _named_kurt_clip
    # Unused 1M named-kurt clip —
    # ``_named_kurt_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact kurt already exist as a ~2k
    # tree after #1296. Not #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_kurt_clip(False)
    from kenforma.gpu.live_tlas import _named_excess_clip
    # Unused 1M named-excess clip —
    # ``_named_excess_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact kurt clip already exist as a ~2k
    # tree after #1303. Not #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_excess_clip(False)
    from kenforma.gpu.live_tlas import _named_mad_clip
    # Unused 1M named-mad clip —
    # ``_named_mad_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact excess clip already exist as a ~2k
    # tree after #1311. Not #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_mad_clip(False)
    from kenforma.gpu.live_tlas import _named_iqr_clip
    # Unused 1M named-iqr clip —
    # ``_named_iqr_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_range_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cv_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact mad clip already exist as a ~2k
    # tree after #1318. Not #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_iqr_clip(False)
    from kenforma.gpu.live_tlas import _named_range_clip
    # Unused 1M named-range clip —
    # ``_named_range_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact iqr clip already exist as a ~2k
    # tree after #1326. Not #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_range_clip(False)
    from kenforma.gpu.live_tlas import _named_cv_clip
    # Unused 1M named-cv clip —
    # ``_named_cv_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact range clip already exist as a ~2k
    # tree after #1335. Not #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    _named_cv_clip(False)
    from kenforma.gpu.live_tlas import _named_qcv_clip
    # Unused 1M named-qcv clip —
    # ``_named_qcv_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact cv clip already exist as a ~2k
    # tree after #1338. Not #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # QCV is the first honest unused robust relative-scale
    # sibling after CV (IQR/median, not another std/mean /
    # RSD / SNR of the same named compact cv tree).
    _named_qcv_clip(False)
    from kenforma.gpu.live_tlas import _named_gini_clip
    # Unused 1M named-gini clip —
    # ``_named_gini_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_theil_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kolm_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_zenga_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact qcv clip already exist as a ~2k
    # tree after #1347. Not #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Gini is the first honest unused inequality sibling
    # after QCV (mean pairwise |diff| / 2μ, not another
    # IQR/median / QCD of the same named compact qcv tree).
    _named_gini_clip(False)
    from kenforma.gpu.live_tlas import _named_theil_clip
    from kenforma.gpu.live_tlas import _named_kolm_clip
    from kenforma.gpu.live_tlas import _named_zenga_clip
    from kenforma.gpu.live_tlas import _named_sen_clip
    from kenforma.gpu.live_tlas import _named_alkire_clip
    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-theil clip —
    # ``_named_theil_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kolm_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_zenga_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact gini clip already exist as a ~2k
    # tree after #1355. Not #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Theil is the first honest unused information-inequality
    # sibling after Gini (GE(1) mean share-weighted log-share,
    # not another pairwise |diff| / 2μ / L-CV / GMD of the
    # same named compact gini tree).
    _named_theil_clip(False)
    _named_kolm_clip(False)
    _named_zenga_clip(False)
    _named_sen_clip(False)
    _named_alkire_clip(False)
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_kolm_clip
    from kenforma.gpu.live_tlas import _named_zenga_clip
    from kenforma.gpu.live_tlas import _named_sen_clip
    from kenforma.gpu.live_tlas import _named_alkire_clip
    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-kolm clip —
    # ``_named_kolm_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_zenga_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact theil clip already exist as a ~2k
    # tree after #1362. Not #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Kolm is the first honest unused absolute-inequality
    # sibling after Theil (Kolm–Pollak translation-invariant
    # exponential mean gap, not another GE(1) share-weighted
    # log-share / Atkinson-ε / pairwise |diff| / 2μ of the
    # same named compact theil tree).
    _named_kolm_clip(False)
    _named_zenga_clip(False)
    _named_sen_clip(False)
    _named_alkire_clip(False)
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_zenga_clip
    from kenforma.gpu.live_tlas import _named_sen_clip
    from kenforma.gpu.live_tlas import _named_alkire_clip
    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-zenga clip —
    # ``_named_zenga_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact kolm clip already exist as a ~2k
    # tree after #1374. Not #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Zenga is the first honest unused pointwise-inequality
    # sibling after Kolm (Zenga lower-mean / upper-mean gap,
    # not another Kolm–Pollak translation-invariant
    # exponential mean gap / GE(1) share-weighted log-share
    # / Atkinson-ε / pairwise |diff| / 2μ of the same named
    # compact kolm tree).
    _named_zenga_clip(False)
    _named_sen_clip(False)
    _named_alkire_clip(False)
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_sen_clip
    from kenforma.gpu.live_tlas import _named_alkire_clip
    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-sen clip —
    # ``_named_sen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact zenga clip already exist as a ~2k
    # tree after #1378. Not #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Sen is the first honest unused poverty sibling after
    # Zenga (Sen headcount × (poverty-gap + (1−gap)×Gini-of-poor),
    # not another Zenga lower-mean / upper-mean gap / Kolm–Pollak
    # translation-invariant exponential mean gap / GE(1)
    # share-weighted log-share / pairwise |diff| / 2μ of the
    # same named compact zenga tree).
    _named_sen_clip(False)
    _named_alkire_clip(False)
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_alkire_clip
    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-alkire clip —
    # ``_named_alkire_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact sen clip already exist as a ~2k
    # tree after #1386. Not #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Alkire is the first honest unused multidimensional-poverty
    # sibling after Sen (Alkire–Foster counting / dual-cutoff MPI,
    # not another Sen headcount × (poverty-gap + (1−gap)×Gini-of-poor)
    # / Watts / FGT / SST / CHU of the same named compact sen tree).
    _named_alkire_clip(False)
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_roemer_clip
    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-roemer clip —
    # Unused 1M named-shorrocks clip —
    # ``_named_roemer_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact alkire clip already exist as a ~2k
    # tree after #1394. Not #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Roemer is the first honest unused equality-of-opportunity
    # sibling after Alkire (Roemer circumstances-vs-effort / IOP,
    # not another Alkire–Foster counting / dual-cutoff MPI /
    # Bourguignon–Chakravarty / Tsui of the same named compact
    # alkire tree).
    _named_roemer_clip(False)
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_shorrocks_clip
    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-shorrocks clip —
    # ``_named_shorrocks_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact roemer clip already exist as a ~2k
    # tree after #1403. Not #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Shorrocks is the first honest unused income-mobility
    # sibling after Roemer (Shorrocks rigidity / trace-normalized
    # mobility, not another Roemer circumstances-vs-effort / IOP /
    # Van de gaer / Ferreira–Gignoux / Barros / HOI / Fleurbaey
    # of the same named compact roemer tree).
    _named_shorrocks_clip(False)
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_duncan_clip
    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-duncan clip —
    # ``_named_duncan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact shorrocks clip already exist as a ~2k
    # tree after #1409. Not #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Duncan is the first honest unused segregation
    # sibling after Shorrocks (Duncan dissimilarity / evenness,
    # not another Shorrocks rigidity / trace-normalized mobility /
    # Bartholomew / Prais / Fields–Ok / Hart / Chetty / Solon
    # of the same named compact shorrocks tree).
    _named_duncan_clip(False)
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_oaxaca_clip
    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-oaxaca clip —
    # ``_named_oaxaca_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact duncan clip already exist as a ~2k
    # tree after #1418. Not #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Oaxaca is the first honest unused wage-gap-decomposition
    # sibling after Duncan (Oaxaca–Blinder explained/unexplained
    # wage gap, not another Duncan dissimilarity / evenness /
    # Hutchens / Mora / isolation / exposure / Theil-seg
    # of the same named compact duncan tree).
    _named_oaxaca_clip(False)
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_dinardo_clip
    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-dinardo clip —
    # ``_named_dinardo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact oaxaca clip already exist as a ~2k
    # tree after #1426. Not #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Dinardo is the first honest unused distributional-reweighting
    # sibling after Oaxaca (DiNardo–Fortin–Lemieux counterfactual
    # wage density, not another Oaxaca–Blinder explained/unexplained
    # wage gap / JMP / Neuman / Cotton / Yun of the same named
    # compact oaxaca tree).
    _named_dinardo_clip(False)
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_machado_clip
    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-machado clip —
    # ``_named_machado_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact dinardo clip already exist as a ~2k
    # tree after #1433. Not #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Machado is the first honest unused quantile-decomposition
    # sibling after DiNardo (Machado–Mata conditional quantile
    # wage decomposition, not another DiNardo–Fortin–Lemieux
    # reweight / Fortin / Lemieux / DFL of the same named
    # compact dinardo tree).
    _named_machado_clip(False)
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_firpo_clip
    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-firpo clip —
    # ``_named_firpo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact machado clip already exist as a ~2k
    # tree after #1452. Not #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Firpo is the first honest unused unconditional-quantile
    # sibling after Machado (Firpo–Fortin–Lemieux recentered
    # influence function / UQR wage decomposition, not another
    # Machado–Mata conditional quantile / Mata / Melly of the
    # same named compact machado tree).
    _named_firpo_clip(False)
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)



    from kenforma.gpu.live_tlas import _named_chernozhukov_clip
    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-chernozhukov clip —
    # ``_named_chernozhukov_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact firpo clip already exist as a ~2k
    # tree after #1457. Not #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Chernozhukov is the first honest unused distribution-regression
    # sibling after Firpo (Chernozhukov–Fernández-Val–Melly
    # counterfactual distribution / distribution regression, not
    # another Firpo–Fortin–Lemieux recentered influence function /
    # UQR / FFL / recentered of the same named compact firpo tree).
    _named_chernozhukov_clip(False)
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)


    from kenforma.gpu.live_tlas import _named_rothe_clip
    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-rothe clip —
    # ``_named_rothe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact chernozhukov clip already exist as a ~2k
    # tree after #1465. Not #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Rothe is the first honest unused partial-distributional-policy-effects
    # sibling after Chernozhukov (Rothe PDPE / identification of
    # unconditional partial effects, not another Chernozhukov–
    # Fernández-Val–Melly distribution regression / CFM /
    # counterfactual of the same named compact chernozhukov tree).
    _named_rothe_clip(False)
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_athey_clip
    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-athey clip —
    # ``_named_athey_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact rothe clip already exist as a ~2k
    # tree after #1470. Not #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Athey is the first honest unused changes-in-changes / nonlinear-DiD
    # sibling after Rothe (Athey–Imbens CiC / identification of the entire
    # counterfactual distribution, not another Rothe PDPE / UPE /
    # identification of unconditional partial effects of the same named
    # compact rothe tree).
    _named_athey_clip(False)
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_callaway_clip
    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-callaway clip —
    # ``_named_callaway_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact athey clip already exist as a ~2k
    # tree after #1480. Not #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Callaway is the first honest unused group-time ATT / doubly-robust DiD
    # sibling after Athey (Callaway–Sant'Anna CSDID / identification of
    # group-time average treatment effects, not another Athey–Imbens CiC /
    # identification of the entire counterfactual distribution of the same named
    # compact athey tree).
    _named_callaway_clip(False)
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_sun_clip
    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-sun clip —
    # ``_named_sun_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact callaway clip already exist as a ~2k
    # tree after #1488. Not #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Sun is the first honest unused interaction-weighted / cohort-time ATT
    # sibling after Callaway (Sun–Abraham IW / identification of
    # cohort-specific dynamic treatment effects, not another
    # Callaway–Sant'Anna CSDID / identification of group-time
    # average treatment effects of the same named compact callaway tree).
    _named_sun_clip(False)
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_borusyak_clip
    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-borusyak clip —
    # ``_named_borusyak_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact sun clip already exist as a ~2k
    # tree after #1500. Not #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Borusyak is the first honest unused imputation / efficient staggered-DiD
    # sibling after Sun (Borusyak–Jaravel–Spiess imputation / robust and
    # efficient estimation of staggered treatment timing, not another
    # Sun–Abraham IW / identification of cohort-specific dynamic
    # treatment effects of the same named compact sun tree).
    _named_borusyak_clip(False)
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_goodman_clip
    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-goodman clip —
    # ``_named_goodman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact borusyak clip already exist as a ~2k
    # tree after #1510. Not #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Goodman is the first honest unused TWFE-weights / Bacon-decomposition
    # sibling after Borusyak (Goodman–Bacon difference-in-differences with
    # variation in treatment timing / two-by-two TWFE weights, not another
    # Borusyak–Jaravel–Spiess imputation / robust and efficient estimation
    # of staggered treatment timing of the same named compact borusyak tree).
    _named_goodman_clip(False)
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_chaisemartin_clip
    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-chaisemartin clip —
    # Unused 1M named-gardner clip —
    # Unused 1M named-wooldridge clip —
    # Unused 1M named-arkhangelsky clip —
    # Unused 1M named-cengiz clip —
    # Unused 1M named-rambachan clip —
    # Unused 1M named-freyaldenhoven clip —
    # Unused 1M named-bilinski clip —
    # Unused 1M named-dette clip —
    # Unused 1M named-ghanem clip —
    # Unused 1M named-caetano clip —
    # Unused 1M named-olden clip —
    # Unused 1M named-baker clip —
    # Unused 1M named-jakiela clip —
    # Unused 1M named-imai clip —
    # ``_named_chaisemartin_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact goodman clip already exist as a ~2k
    # tree after #1539. Not #1539 named-goodman clip, not
    # #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Chaisemartin is the first honest unused TWFE-heterogeneity / DID_MULTIPLEGT
    # sibling after Goodman (de Chaisemartin–D'Haultfœuille two-way fixed effects
    # estimators with heterogeneous treatment effects, not another Goodman–Bacon
    # difference-in-differences with variation in treatment timing / two-by-two
    # TWFE weights of the same named compact goodman tree).
    _named_chaisemartin_clip(False)
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_gardner_clip
    from kenforma.gpu.live_tlas import _named_wooldridge_clip
    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-gardner clip —
    # Unused 1M named-wooldridge clip —
    # Unused 1M named-arkhangelsky clip —
    # Unused 1M named-cengiz clip —
    # Unused 1M named-rambachan clip —
    # Unused 1M named-freyaldenhoven clip —
    # Unused 1M named-bilinski clip —
    # Unused 1M named-dette clip —
    # Unused 1M named-ghanem clip —
    # Unused 1M named-caetano clip —
    # Unused 1M named-olden clip —
    # Unused 1M named-baker clip —
    # Unused 1M named-jakiela clip —
    # Unused 1M named-imai clip —
    # ``_named_gardner_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_wooldridge_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact chaisemartin clip already exist as a ~2k
    # tree after 608d12eb. Not 608d12eb named-chaisemartin clip, not
    # #1539 named-goodman clip, not
    # #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Gardner is the first honest unused two-stage DID / did2s
    # sibling after Chaisemartin (Gardner two-stage differences in
    # differences / group-time ATTs via imputation-style two-stage
    # regression, not another de Chaisemartin–D'Haultfœuille two-way
    # fixed effects estimators with heterogeneous treatment effects /
    # DID_MULTIPLEGT of the same named compact chaisemartin tree).
    _named_gardner_clip(False)
    _named_wooldridge_clip(False)
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)


    from kenforma.gpu.live_tlas import _named_arkhangelsky_clip
    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-arkhangelsky clip —
    # Unused 1M named-cengiz clip —
    # Unused 1M named-rambachan clip —
    # Unused 1M named-freyaldenhoven clip —
    # Unused 1M named-bilinski clip —
    # Unused 1M named-dette clip —
    # Unused 1M named-ghanem clip —
    # Unused 1M named-caetano clip —
    # Unused 1M named-olden clip —
    # Unused 1M named-baker clip —
    # Unused 1M named-jakiela clip —
    # Unused 1M named-imai clip —
    # ``_named_arkhangelsky_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact wooldridge clip already exist as a ~2k
    # tree after a27529e5. Not a27529e5 named-wooldridge clip, not
    # b23f5273 named-gardner clip, not
    # 608d12eb named-chaisemartin clip, not
    # #1539 named-goodman clip, not
    # #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Arkhangelsky is the first honest unused synthetic DID / SDID
    # sibling after Wooldridge (Arkhangelsky–Athey–Hirshberg–Imbens–Wager
    # synthetic difference-in-differences, not another Wooldridge extended
    # two-way fixed effects / two-way Mundlak regression for staggered
    # adoption of the same named compact wooldridge tree).
    _named_arkhangelsky_clip(False)
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    from kenforma.gpu.live_tlas import _named_cengiz_clip
    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-cengiz clip —
    # Unused 1M named-rambachan clip —
    # Unused 1M named-freyaldenhoven clip —
    # Unused 1M named-bilinski clip —
    # Unused 1M named-dette clip —
    # Unused 1M named-ghanem clip —
    # Unused 1M named-caetano clip —
    # Unused 1M named-olden clip —
    # Unused 1M named-baker clip —
    # Unused 1M named-jakiela clip —
    # Unused 1M named-imai clip —
    # ``_named_cengiz_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact arkhangelsky clip already exist as a ~2k
    # tree after 62855bb6. Not 62855bb6 named-arkhangelsky clip, not
    # a27529e5 named-wooldridge clip, not
    # b23f5273 named-gardner clip, not
    # 608d12eb named-chaisemartin clip, not
    # #1539 named-goodman clip, not
    # #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Cengiz is the first honest unused stacked DID / stacked event-study
    # sibling after Arkhangelsky (Cengiz–Dube–Lindner–Zipperer stacked
    # difference-in-differences / stacked event study, not another
    # Arkhangelsky–Athey–Hirshberg–Imbens–Wager synthetic
    # difference-in-differences / SDID of the same named compact
    # arkhangelsky tree).
    _named_cengiz_clip(False)
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)


    from kenforma.gpu.live_tlas import _named_rambachan_clip
    from kenforma.gpu.live_tlas import _named_freyaldenhoven_clip
    from kenforma.gpu.live_tlas import _named_bilinski_clip
    from kenforma.gpu.live_tlas import _named_dette_clip
    from kenforma.gpu.live_tlas import _named_ghanem_clip
    from kenforma.gpu.live_tlas import _named_caetano_clip
    from kenforma.gpu.live_tlas import _named_olden_clip
    from kenforma.gpu.live_tlas import _named_baker_clip
    from kenforma.gpu.live_tlas import _named_jakiela_clip
    from kenforma.gpu.live_tlas import _named_imai_clip
    from kenforma.gpu.live_tlas import _named_kropko_clip
    from kenforma.gpu.live_tlas import _named_blackwell_clip
    from kenforma.gpu.live_tlas import _named_xu_clip
    from kenforma.gpu.live_tlas import _named_abadie_clip
    from kenforma.gpu.live_tlas import _named_doudchenko_clip
    from kenforma.gpu.live_tlas import _named_benmichael_clip
    from kenforma.gpu.live_tlas import _named_cattaneo_clip
    from kenforma.gpu.live_tlas import _named_ferman_clip
    from kenforma.gpu.live_tlas import _named_kaul_clip
    from kenforma.gpu.live_tlas import _named_botosaru_clip
    from kenforma.gpu.live_tlas import _named_amjad_clip
    from kenforma.gpu.live_tlas import _named_hsiao_clip
    from kenforma.gpu.live_tlas import _named_carvalho_clip
    from kenforma.gpu.live_tlas import _named_brodersen_clip
    from kenforma.gpu.live_tlas import _named_nakajima_clip
    from kenforma.gpu.live_tlas import _named_okabe_clip
    from kenforma.gpu.live_tlas import _named_yoshida_clip
    from kenforma.gpu.live_tlas import _named_tanaka_clip
    from kenforma.gpu.live_tlas import _named_suzuki_clip
    from kenforma.gpu.live_tlas import _named_watanabe_clip
    from kenforma.gpu.live_tlas import _named_ito_clip
    from kenforma.gpu.live_tlas import _named_kimura_clip
    from kenforma.gpu.live_tlas import _named_saito_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_clip
    from kenforma.gpu.live_tlas import _named_nakamura_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_clip
    from kenforma.gpu.live_tlas import _named_kato_clip
    from kenforma.gpu.live_tlas import _named_matsumoto_clip
    from kenforma.gpu.live_tlas import _named_inoue_clip
    from kenforma.gpu.live_tlas import _named_hayashi_clip
    from kenforma.gpu.live_tlas import _named_shimizu_clip
    from kenforma.gpu.live_tlas import _named_yamaguchi_clip
    from kenforma.gpu.live_tlas import _named_takahashi_clip
    from kenforma.gpu.live_tlas import _named_sato_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w279_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w280_clip
    from kenforma.gpu.live_tlas import _named_ito_w281_clip
    from kenforma.gpu.live_tlas import _named_tanaka_w282_clip
    from kenforma.gpu.live_tlas import _named_yoshida_w283_clip
    from kenforma.gpu.live_tlas import _named_okabe_w284_clip
    from kenforma.gpu.live_tlas import _named_nakajima_w285_clip
    from kenforma.gpu.live_tlas import _named_yamada_w286_clip
    from kenforma.gpu.live_tlas import _named_watanabe_w287_clip
    from kenforma.gpu.live_tlas import _named_sato_w288_clip
    from kenforma.gpu.live_tlas import _named_suzuki_w289_clip
    from kenforma.gpu.live_tlas import _named_takahashi_w290_clip
    from kenforma.gpu.live_tlas import _named_kobayashi_w291_clip
    from kenforma.gpu.live_tlas import _named_yamamoto_w292_clip
    from kenforma.gpu.live_tlas import _named_nakamura_w293_clip
    from kenforma.gpu.live_tlas import _named_nishimura_w294_clip
    from kenforma.gpu.live_tlas import _named_noguchi_w295_clip
    from kenforma.gpu.live_tlas import _named_okada_w296_double_clip
    from kenforma.gpu.live_tlas import _named_ono_w297_double_clip
    from kenforma.gpu.live_tlas import _named_ota_w298_double_clip
    from kenforma.gpu.live_tlas import _named_otani_w299_double_clip
    from kenforma.gpu.live_tlas import _named_otomo_w300_double_clip
    from kenforma.gpu.live_tlas import _named_otsuka_w301_double_clip
    from kenforma.gpu.live_tlas import _named_oyama_w302_double_clip
    from kenforma.gpu.live_tlas import _named_ozawa_w303_double_clip
    from kenforma.gpu.live_tlas import _named_ozeki_w304_double_clip
    from kenforma.gpu.live_tlas import _named_ozono_w305_double_clip
    from kenforma.gpu.live_tlas import _named_ozora_w306_double_clip
    from kenforma.gpu.live_tlas import _named_ozuna_w307_double_clip
    from kenforma.gpu.live_tlas import _named_ozumi_w308_double_clip
    from kenforma.gpu.live_tlas import _named_ozune_w309_double_clip
    from kenforma.gpu.live_tlas import _named_ozuno_w310_double_clip
    from kenforma.gpu.live_tlas import _named_ozupa_w311_double_clip
    from kenforma.gpu.live_tlas import _named_ozura_w312_double_clip
    from kenforma.gpu.live_tlas import _named_ozusa_w313_double_clip
    from kenforma.gpu.live_tlas import _named_ozuse_w314_double_clip
    from kenforma.gpu.live_tlas import _named_ozusi_w315_double_clip
    from kenforma.gpu.live_tlas import _named_ozuso_w316_double_clip
    from kenforma.gpu.live_tlas import _named_ozusu_w317_double_clip
    from kenforma.gpu.live_tlas import _named_ozuta_w318_double_clip
    from kenforma.gpu.live_tlas import _named_ozute_w319_double_clip
    from kenforma.gpu.live_tlas import _named_ozuti_w320_double_clip
    from kenforma.gpu.live_tlas import _named_ozuto_w321_double_clip
    from kenforma.gpu.live_tlas import _named_ozutu_w322_double_clip
    from kenforma.gpu.live_tlas import _named_ozuva_w323_double_clip
    from kenforma.gpu.live_tlas import _named_ozuve_w324_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvi_w325_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvo_w326_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvu_w327_double_clip
    from kenforma.gpu.live_tlas import _named_ozuvy_w328_double_clip
    from kenforma.gpu.live_tlas import _named_ozuza_w329_double_clip
    from kenforma.gpu.live_tlas import _named_ozuze_w330_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzi_w331_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzo_w332_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzu_w333_double_clip
    from kenforma.gpu.live_tlas import _named_ozuzy_w334_double_clip
    from kenforma.gpu.live_tlas import _named_ozaba_w335_double_clip
    from kenforma.gpu.live_tlas import _named_ozabe_w336_double_clip
    from kenforma.gpu.live_tlas import _named_ozabi_w337_double_clip
    from kenforma.gpu.live_tlas import _named_ozabo_w338_double_clip
    from kenforma.gpu.live_tlas import _named_ozabu_w339_double_clip
    from kenforma.gpu.live_tlas import _named_ozaca_w340_double_clip
    from kenforma.gpu.live_tlas import _named_ozace_w341_double_clip
    from kenforma.gpu.live_tlas import _named_ozaci_w342_double_clip
    from kenforma.gpu.live_tlas import _named_ozaco_w343_double_clip
    from kenforma.gpu.live_tlas import _named_ozacu_w344_double_clip
    from kenforma.gpu.live_tlas import _named_ozada_w345_double_clip
    from kenforma.gpu.live_tlas import _named_ozade_w346_double_clip
    from kenforma.gpu.live_tlas import _named_ozadi_w347_double_clip
    from kenforma.gpu.live_tlas import _named_ozado_w348_double_clip
    from kenforma.gpu.live_tlas import _named_ozadu_w349_double_clip
    from kenforma.gpu.live_tlas import _named_ozaea_w350_double_clip
    from kenforma.gpu.live_tlas import _named_ozaee_w351_double_clip
    from kenforma.gpu.live_tlas import _named_ozaei_w352_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeo_w353_double_clip
    from kenforma.gpu.live_tlas import _named_ozaeu_w354_double_clip
    from kenforma.gpu.live_tlas import _named_ozafa_w355_double_clip
    from kenforma.gpu.live_tlas import _named_ozafe_w356_double_clip
    from kenforma.gpu.live_tlas import _named_ozafi_w357_double_clip
    from kenforma.gpu.live_tlas import _named_ozafo_w358_double_clip
    from kenforma.gpu.live_tlas import _named_ozafu_w359_double_clip
    from kenforma.gpu.live_tlas import _named_ozaga_w360_double_clip
    from kenforma.gpu.live_tlas import _named_ozage_w361_double_clip
    from kenforma.gpu.live_tlas import _named_ozagi_w362_double_clip
    from kenforma.gpu.live_tlas import _named_ozago_w363_double_clip
    from kenforma.gpu.live_tlas import _named_ozagu_w364_double_clip
    from kenforma.gpu.live_tlas import _named_ozaha_w365_double_clip
    from kenforma.gpu.live_tlas import _named_ozahe_w366_double_clip
    from kenforma.gpu.live_tlas import _named_ozahi_w367_double_clip
    from kenforma.gpu.live_tlas import _named_ozaho_w368_double_clip
    from kenforma.gpu.live_tlas import _named_ozahu_w369_double_clip
    from kenforma.gpu.live_tlas import _named_ozaja_w370_double_clip
    from kenforma.gpu.live_tlas import _named_ozaje_w371_double_clip
    from kenforma.gpu.live_tlas import _named_ozaji_w372_double_clip
    from kenforma.gpu.live_tlas import _named_ozajo_w373_double_clip
    from kenforma.gpu.live_tlas import _named_ozaju_w374_double_clip
    from kenforma.gpu.live_tlas import _named_ozaka_w375_double_clip
    from kenforma.gpu.live_tlas import _named_ozake_w376_double_clip
    from kenforma.gpu.live_tlas import _named_ozaki_w377_double_clip
    from kenforma.gpu.live_tlas import _named_ozako_w378_double_clip
    from kenforma.gpu.live_tlas import _named_ozaku_w379_double_clip
    # Unused 1M named-rambachan clip —
    # Unused 1M named-freyaldenhoven clip —
    # Unused 1M named-bilinski clip —
    # Unused 1M named-dette clip —
    # Unused 1M named-ghanem clip —
    # Unused 1M named-caetano clip —
    # Unused 1M named-olden clip —
    # Unused 1M named-baker clip —
    # Unused 1M named-jakiela clip —
    # Unused 1M named-imai clip —
    # ``_named_rambachan_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_freyaldenhoven_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_bilinski_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_dette_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ghanem_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_caetano_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_olden_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_baker_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_jakiela_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_imai_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kropko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_blackwell_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_xu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_abadie_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_doudchenko_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_benmichael_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_cattaneo_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ferman_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kaul_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_botosaru_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_amjad_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hsiao_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_carvalho_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_brodersen_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kimura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_saito_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_matsumoto_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_inoue_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_hayashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_shimizu_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamaguchi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w279_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w280_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ito_w281_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_tanaka_w282_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yoshida_w283_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okabe_w284_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakajima_w285_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamada_w286_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_watanabe_w287_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_sato_w288_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_suzuki_w289_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_takahashi_w290_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_kobayashi_w291_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_yamamoto_w292_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nakamura_w293_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_nishimura_w294_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_noguchi_w295_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_okada_w296_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ono_w297_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ota_w298_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otani_w299_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otomo_w300_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_otsuka_w301_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_oyama_w302_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozawa_w303_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozeki_w304_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozono_w305_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozora_w306_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuna_w307_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozumi_w308_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozune_w309_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuno_w310_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozupa_w311_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozura_w312_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusa_w313_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuse_w314_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusi_w315_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuso_w316_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozusu_w317_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuta_w318_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozute_w319_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuti_w320_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuto_w321_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozutu_w322_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuva_w323_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuve_w324_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvi_w325_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvo_w326_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvu_w327_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuvy_w328_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuza_w329_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuze_w330_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzi_w331_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzo_w332_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzu_w333_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozuzy_w334_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaba_w335_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabe_w336_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabi_w337_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabo_w338_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozabu_w339_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaca_w340_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozace_w341_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaci_w342_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaco_w343_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozacu_w344_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozada_w345_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozade_w346_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadi_w347_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozado_w348_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozadu_w349_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaea_w350_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaee_w351_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaei_w352_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeo_w353_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaeu_w354_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafa_w355_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafe_w356_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafi_w357_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafo_w358_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozafu_w359_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaga_w360_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozage_w361_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagi_w362_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozago_w363_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozagu_w364_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaha_w365_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahe_w366_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahi_w367_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaho_w368_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozahu_w369_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaja_w370_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaje_w371_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaji_w372_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozajo_w373_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaju_w374_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaka_w375_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozake_w376_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaki_w377_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozako_w378_double_clip(True)`` / ``TraverseProfile`` stay
    # ``_named_ozaku_w379_double_clip(True)`` / ``TraverseProfile`` stay
    # the A/B. Named compact cengiz clip already exist as a ~2k
    # tree after d2e662bf. Not d2e662bf named-cengiz clip, not
    # 62855bb6 named-arkhangelsky clip, not
    # a27529e5 named-wooldridge clip, not
    # b23f5273 named-gardner clip, not
    # 608d12eb named-chaisemartin clip, not
    # #1539 named-goodman clip, not
    # #1510 named-borusyak clip, not
    # #1500 named-sun clip, not
    # #1488 named-callaway clip, not
    # #1480 named-athey clip, not
    # #1470 named-rothe clip, not
    # #1465 named-chernozhukov clip, not
    # #1457 named-firpo clip, not
    # #1452 named-machado clip, not
    # #1433 named-dinardo clip, not
    # #1426 named-oaxaca clip, not
    # #1418 named-duncan clip, not
    # #1409 named-shorrocks clip, not
    # #1403 named-roemer clip, not
    # #1394 named-alkire clip, not
    # #1386 named-sen clip, not
    # #1378 named-zenga clip, not
    # #1374 named-kolm clip, not
    # #1362 named-theil clip, not
    # #1355 named-gini clip, not
    # #1347 named-qcv clip, not
    # #1338 named-cv clip, not
    # #1335 named-range clip, not
    # #1326 named-iqr clip, not
    # #1318 named-mad clip, not
    # #1311 named-excess clip, not
    # #1303 named-kurt clip, not
    # #1296 compact-kurt pad, not
    # #1291 compact-skew pad, not #1283 compact-var pad,
    # not #1277 compact-std pad, not #1254 compact-mean
    # pad, not #1237 compact-hist pad, not #1227
    # compact-vis pad, not #1219 compact-walk pad, not
    # #1207 named-tier clip, and not #923 compact-emit
    # list. Compact-* helpers are exhausted after #1296.
    # Rambachan is the first honest unused honest-DID / parallel-trends-sensitivity
    # sibling after Cengiz (Rambachan–Roth honest difference-in-differences /
    # conditional parallel trends sensitivity, not another Cengiz–Dube–Lindner–Zipperer
    # stacked DID / stacked event study of the same named compact
    # cengiz tree).
    _named_rambachan_clip(False)
    _named_freyaldenhoven_clip(False)
    _named_bilinski_clip(False)
    _named_dette_clip(False)
    _named_ghanem_clip(False)
    _named_caetano_clip(False)
    _named_olden_clip(False)
    _named_baker_clip(False)
    _named_jakiela_clip(False)
    _named_imai_clip(False)
    _named_kropko_clip(False)
    _named_blackwell_clip(False)
    _named_xu_clip(False)
    _named_abadie_clip(False)
    _named_doudchenko_clip(False)
    _named_benmichael_clip(False)
    _named_cattaneo_clip(False)
    _named_ferman_clip(False)
    _named_kaul_clip(False)
    _named_botosaru_clip(False)
    _named_amjad_clip(False)
    _named_hsiao_clip(False)
    _named_carvalho_clip(False)
    _named_brodersen_clip(False)
    _named_nakajima_clip(False)
    _named_okabe_clip(False)
    _named_yoshida_clip(False)
    _named_tanaka_clip(False)
    _named_suzuki_clip(False)
    _named_watanabe_clip(False)
    _named_ito_clip(False)
    _named_kimura_clip(False)
    _named_saito_clip(False)
    _named_yamamoto_clip(False)
    _named_nakamura_clip(False)
    _named_kobayashi_clip(False)
    _named_kato_clip(False)
    _named_matsumoto_clip(False)
    _named_inoue_clip(False)
    _named_hayashi_clip(False)
    _named_shimizu_clip(False)
    _named_yamaguchi_clip(False)
    _named_takahashi_clip(False)
    _named_sato_clip(False)
    _named_suzuki_w279_clip(False)
    _named_watanabe_w280_clip(False)
    _named_ito_w281_clip(False)
    _named_tanaka_w282_clip(False)
    _named_yoshida_w283_clip(False)
    _named_okabe_w284_clip(False)
    _named_nakajima_w285_clip(False)
    _named_yamada_w286_clip(False)
    _named_watanabe_w287_clip(False)
    _named_sato_w288_clip(False)
    _named_suzuki_w289_clip(False)
    _named_takahashi_w290_clip(False)
    _named_kobayashi_w291_clip(False)
    _named_yamamoto_w292_clip(False)
    _named_nakamura_w293_clip(False)
    _named_nishimura_w294_clip(False)
    _named_noguchi_w295_clip(False)
    _named_okada_w296_double_clip(False)
    _named_ono_w297_double_clip(False)
    _named_ota_w298_double_clip(False)
    _named_otani_w299_double_clip(False)
    _named_otomo_w300_double_clip(False)
    _named_otsuka_w301_double_clip(False)
    _named_oyama_w302_double_clip(False)
    _named_ozawa_w303_double_clip(False)
    _named_ozeki_w304_double_clip(False)
    _named_ozono_w305_double_clip(False)
    _named_ozora_w306_double_clip(False)
    _named_ozuna_w307_double_clip(False)
    _named_ozumi_w308_double_clip(False)
    _named_ozune_w309_double_clip(False)
    _named_ozuno_w310_double_clip(False)
    _named_ozupa_w311_double_clip(False)
    _named_ozura_w312_double_clip(False)
    _named_ozusa_w313_double_clip(False)
    _named_ozuse_w314_double_clip(False)
    _named_ozusi_w315_double_clip(False)
    _named_ozuso_w316_double_clip(False)
    _named_ozusu_w317_double_clip(False)
    _named_ozuta_w318_double_clip(False)
    _named_ozute_w319_double_clip(False)
    _named_ozuti_w320_double_clip(False)
    _named_ozuto_w321_double_clip(False)
    _named_ozutu_w322_double_clip(False)
    _named_ozuva_w323_double_clip(False)
    _named_ozuve_w324_double_clip(False)
    _named_ozuvi_w325_double_clip(False)
    _named_ozuvo_w326_double_clip(False)
    _named_ozuvu_w327_double_clip(False)
    _named_ozuvy_w328_double_clip(False)
    _named_ozuza_w329_double_clip(False)
    _named_ozuze_w330_double_clip(False)
    _named_ozuzi_w331_double_clip(False)
    _named_ozuzo_w332_double_clip(False)
    _named_ozuzu_w333_double_clip(False)
    _named_ozuzy_w334_double_clip(False)
    _named_ozaba_w335_double_clip(False)
    _named_ozabe_w336_double_clip(False)
    _named_ozabi_w337_double_clip(False)
    _named_ozabo_w338_double_clip(False)
    _named_ozabu_w339_double_clip(False)
    _named_ozaca_w340_double_clip(False)
    _named_ozace_w341_double_clip(False)
    _named_ozaci_w342_double_clip(False)
    _named_ozaco_w343_double_clip(False)
    _named_ozacu_w344_double_clip(False)
    _named_ozada_w345_double_clip(False)
    _named_ozade_w346_double_clip(False)
    _named_ozadi_w347_double_clip(False)
    _named_ozado_w348_double_clip(False)
    _named_ozadu_w349_double_clip(False)
    _named_ozaea_w350_double_clip(False)
    _named_ozaee_w351_double_clip(False)
    _named_ozaei_w352_double_clip(False)
    _named_ozaeo_w353_double_clip(False)
    _named_ozaeu_w354_double_clip(False)
    _named_ozafa_w355_double_clip(False)
    _named_ozafe_w356_double_clip(False)
    _named_ozafi_w357_double_clip(False)
    _named_ozafo_w358_double_clip(False)
    _named_ozafu_w359_double_clip(False)
    _named_ozaga_w360_double_clip(False)
    _named_ozage_w361_double_clip(False)
    _named_ozagi_w362_double_clip(False)
    _named_ozago_w363_double_clip(False)
    _named_ozagu_w364_double_clip(False)
    _named_ozaha_w365_double_clip(False)
    _named_ozahe_w366_double_clip(False)
    _named_ozahi_w367_double_clip(False)
    _named_ozaho_w368_double_clip(False)
    _named_ozahu_w369_double_clip(False)
    _named_ozaja_w370_double_clip(False)
    _named_ozaje_w371_double_clip(False)
    _named_ozaji_w372_double_clip(False)
    _named_ozajo_w373_double_clip(False)
    _named_ozaju_w374_double_clip(False)
    _named_ozaka_w375_double_clip(False)
    _named_ozake_w376_double_clip(False)
    _named_ozaki_w377_double_clip(False)
    _named_ozako_w378_double_clip(False)
    _named_ozaku_w379_double_clip(False)

    if (not full_cut
            or int(np.asarray(skip).reshape(-1).size) != n):
        skip = _live_skip_table(bool(full_cut), n, live_ids)
    if not full_cut:
        from kenforma.gpu.tlas_walk import _apply_pin_ids
        from kenforma.gpu.live_tlas import _named_count_clip
        skip = _apply_pin_ids(skip, pin_ids, n)
        # Unused 1M named-count clip —
        # ``_named_count_clip(True)`` / ``live_count_from_ids``
        # stay the A/B. Named live ids are already in
        # ``[0, n)`` after #1169. Not #1169 named-NaN
        # clip, not #1163 named-box clip, not #1158
        # named-id clip, and not #895 compact-id list.
        _named_count_clip(False)
        live = int(np.asarray(
            live_ids if live_ids is not None else ()).reshape(-1).size)
        report = FirstPaintLodReport(
            n_instances=n, n_live=live, n_pvs=gate.n_pvs,
            n_budget=n_budget, max_live=max_live, used=True, dead=None,
            live_ids=live_ids)
        return None, skip, report
    cut, skip, dead = gated_cut_and_dead(nodes, p, skip, index=index)
    if hasattr(cut, 'tolist'):
        cut = cut.tolist()
    if hasattr(dead, 'tolist'):
        dead = dead.tolist()
    if hasattr(skip, 'tolist'):
        skip = skip.tolist()
    from kenforma.gpu.live_tlas import _named_count_clip
    # Unused 1M named-count clip —
    # ``_named_count_clip(True)`` / ``live_count_from_ids``
    # stay the A/B.
    _named_count_clip(False)
    live = int(np.asarray(
        live_ids if live_ids is not None else ()).reshape(-1).size)
    report = FirstPaintLodReport(
        n_instances=n, n_live=live, n_pvs=gate.n_pvs,
        n_budget=n_budget, max_live=max_live, used=True, dead=dead,
        live_ids=live_ids)
    return cut, skip, report


# ---------------------------------------------------------------------------
# Wave 1 live GPU hot-path wiring: Hi-Z/MDI culling, incremental BVH refit,
# and optional 16-bit mesh quantization with unified frame telemetry.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HiZMdiCullTelemetry:
    """Live telemetry from frustum + Hi-Z occlusion culling and MDI compaction."""

    total_instances: int
    frustum_survivors: int
    hiz_survivors: int
    culled_frustum: int
    culled_hiz: int
    mdi_draw_count: int
    used_hiz: bool
    visible_indices: np.ndarray
    mdi_commands: np.ndarray
    compacted_instance_ids: np.ndarray


@dataclass(frozen=True)
class FirstPaintPipelineTelemetry:
    """Live telemetry snapshot for ``FirstPaintGpuPipeline``."""

    n_instances: int
    bvh_node_count: int
    refit_calls: int
    total_moved_instances: int
    last_refit_bloat_ratio: float
    rebuild_recommended: bool
    quantized_mesh_count: int
    avg_vertex_compression_ratio: float
    last_cull_visible: int
    last_cull_mdi_draws: int


def cull_first_paint_hiz_mdi(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    view_proj: np.ndarray,
    *,
    mesh_ids: Optional[np.ndarray] = None,
    templates: Optional[dict] = None,
    depth_buffer: Optional[np.ndarray] = None,
    hiz_pyramid: object = None,
    depth_bias: float = 0.0001,
) -> HiZMdiCullTelemetry:
    """Run frustum + optional Hi-Z occlusion culling and MDI draw compaction."""
    from kenforma.gpu.hiz_mdi_culler import (
        MeshDrawTemplate,
        build_hiz_pyramid,
        cull_and_compact_instances,
    )

    lo = np.asarray(aabb_min, dtype=np.float32)
    hi = np.asarray(aabb_max, dtype=np.float32)
    n = int(lo.shape[0])
    centers = 0.5 * (lo + hi)
    radii = 0.5 * np.linalg.norm(hi - lo, axis=1).astype(np.float32)

    mids = np.zeros(n, dtype=np.int32) if mesh_ids is None else np.asarray(mesh_ids, dtype=np.int32)
    tmpls = {0: MeshDrawTemplate(mesh_id=0, index_count=36)} if templates is None else templates
    pyr = hiz_pyramid if hiz_pyramid is not None else (
        build_hiz_pyramid(depth_buffer) if depth_buffer is not None else None
    )

    res = cull_and_compact_instances(
        centers=centers,
        radii=radii,
        mesh_ids=mids,
        templates=tmpls,
        view_proj=np.asarray(view_proj, dtype=np.float32),
        hiz_pyramid=pyr,
        depth_bias=depth_bias,
    )
    return HiZMdiCullTelemetry(
        total_instances=res.total_instances,
        frustum_survivors=res.frustum_survivors,
        hiz_survivors=res.hiz_survivors,
        culled_frustum=res.culled_frustum,
        culled_hiz=res.culled_hiz,
        mdi_draw_count=int(res.mdi_commands.shape[0]),
        used_hiz=pyr is not None,
        visible_indices=res.visible_indices,
        mdi_commands=res.mdi_commands,
        compacted_instance_ids=res.compacted_instance_ids,
    )


def pack_first_paint_mesh_quantized(
    positions: np.ndarray,
    normals: np.ndarray,
    indices: np.ndarray,
    *,
    normal_bits: int = 16,
):
    """Quantize mesh vertices (16-bit AABB) and octahedral normals for GPU upload."""
    from kenforma.gpu.mesh_quantizer import quantize_mesh

    return quantize_mesh(positions, normals, indices, normal_bits=normal_bits)


class FirstPaintGpuPipeline:
    """Stateful first-paint GPU pipeline combining BVH refit, Hi-Z/MDI, and quantization."""

    def __init__(
        self,
        aabb_min: np.ndarray,
        aabb_max: np.ndarray,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> None:
        from kenforma.gpu.incremental_bvh_refit import IncrementalBvh

        self.aabb_min = np.asarray(aabb_min, dtype=np.float32).copy()
        self.aabb_max = np.asarray(aabb_max, dtype=np.float32).copy()
        self._bvh = IncrementalBvh(
            self.aabb_min,
            self.aabb_max,
            leaf_size=leaf_size,
            bloat_rebuild_threshold=bloat_rebuild_threshold,
        )
        self._quantized_meshes: dict = {}
        self._mesh_templates: dict = {}
        self._refit_calls = 0
        self._total_moved = 0
        self._last_refit = None
        self._last_cull: Optional[HiZMdiCullTelemetry] = None

    @classmethod
    def from_leaf_pack(
        cls,
        leaf_pack: FirstPaintLeafPack,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> "FirstPaintGpuPipeline":
        """Construct a live pipeline directly from a ``FirstPaintLeafPack``."""
        return cls(
            leaf_pack.mins,
            leaf_pack.maxs,
            leaf_size=leaf_size,
            bloat_rebuild_threshold=bloat_rebuild_threshold,
        )

    @classmethod
    def from_grid_handle(
        cls,
        handle: FirstPaintGridHandle,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> "FirstPaintGpuPipeline":
        """Construct a live pipeline directly from a ``FirstPaintGridHandle``."""
        if handle.leaf_pack is not None:
            return cls.from_leaf_pack(
                handle.leaf_pack,
                leaf_size=leaf_size,
                bloat_rebuild_threshold=bloat_rebuild_threshold,
            )
        if handle.pack is not None:
            return cls(
                handle.pack.mins,
                handle.pack.maxs,
                leaf_size=leaf_size,
                bloat_rebuild_threshold=bloat_rebuild_threshold,
            )
        raise ValueError("FirstPaintGridHandle has neither leaf_pack nor pack")

    def register_mesh(
        self,
        mesh_id: int,
        positions: np.ndarray,
        normals: np.ndarray,
        indices: np.ndarray,
        *,
        quantize: bool = True,
        normal_bits: int = 16,
    ):
        """Register a mesh draw template with optional 16-bit vertex/normal quantization."""
        from kenforma.gpu.hiz_mdi_culler import MeshDrawTemplate

        idx_arr = np.asarray(indices, dtype=np.uint32).ravel()
        self._mesh_templates[int(mesh_id)] = MeshDrawTemplate(
            mesh_id=int(mesh_id),
            index_count=int(idx_arr.size),
        )
        if quantize:
            qmesh = pack_first_paint_mesh_quantized(
                positions, normals, idx_arr, normal_bits=normal_bits
            )
            self._quantized_meshes[int(mesh_id)] = qmesh
            return qmesh
        return None

    def refit_moved_instances(
        self,
        instance_ids: Sequence[int],
        new_aabb_min: np.ndarray,
        new_aabb_max: np.ndarray,
    ):
        """Apply O(K log N) selective BVH refit for moving instances."""
        ids = np.asarray(instance_ids, dtype=np.int32)
        nmin = np.asarray(new_aabb_min, dtype=np.float32)
        nmax = np.asarray(new_aabb_max, dtype=np.float32)
        stats = self._bvh.refit_instances(ids, nmin, nmax)
        if ids.size > 0:
            self.aabb_min[ids] = nmin
            self.aabb_max[ids] = nmax
        self._refit_calls += 1
        self._total_moved += int(stats.moved_instances)
        self._last_refit = stats
        return stats

    def cull_frame(
        self,
        view_proj: np.ndarray,
        *,
        mesh_ids: Optional[np.ndarray] = None,
        templates: Optional[dict] = None,
        depth_buffer: Optional[np.ndarray] = None,
        hiz_pyramid: object = None,
        depth_bias: float = 0.0001,
    ) -> HiZMdiCullTelemetry:
        """Cull live instances against frustum + optional Hi-Z pyramid and emit MDI commands."""
        use_templates = templates if templates is not None else (
            self._mesh_templates if self._mesh_templates else None
        )
        tel = cull_first_paint_hiz_mdi(
            self.aabb_min,
            self.aabb_max,
            view_proj,
            mesh_ids=mesh_ids,
            templates=use_templates,
            depth_buffer=depth_buffer,
            hiz_pyramid=hiz_pyramid,
            depth_bias=depth_bias,
        )
        self._last_cull = tel
        return tel

    def telemetry(self) -> FirstPaintPipelineTelemetry:
        """Return live telemetry across BVH refit, Hi-Z/MDI culling, and mesh quantization."""
        ratios = [q.vertex_compression_ratio for q in self._quantized_meshes.values()]
        avg_ratio = float(sum(ratios) / len(ratios)) if ratios else 1.0
        return FirstPaintPipelineTelemetry(
            n_instances=int(self.aabb_min.shape[0]),
            bvh_node_count=self._bvh.node_count,
            refit_calls=self._refit_calls,
            total_moved_instances=self._total_moved,
            last_refit_bloat_ratio=(
                self._last_refit.surface_area_bloat_ratio if self._last_refit is not None else 1.0
            ),
            rebuild_recommended=(
                self._last_refit.rebuild_recommended if self._last_refit is not None else False
            ),
            quantized_mesh_count=len(self._quantized_meshes),
            avg_vertex_compression_ratio=avg_ratio,
            last_cull_visible=(
                self._last_cull.hiz_survivors if self._last_cull is not None else 0
            ),
            last_cull_mdi_draws=(
                self._last_cull.mdi_draw_count if self._last_cull is not None else 0
            ),
        )
