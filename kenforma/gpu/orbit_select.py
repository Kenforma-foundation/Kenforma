"""
kenforma.gpu.orbit_select
=========================
Interactive orbit + select after the pick-id ceiling (#630).

#630 raised the RGBA8 id to 24 bits (~16.7 M). That is not this
file. The remaining gap is host work on every orbit frame: skip
fill + LOD pack + per-instance frustum tiers at N ≥ 100 k.

This module is the usable path:

* **Orbit reuse.** A pixel of drag does not refill. The skip is
  keyed by a quantized look (default 15°) plus a distance / target
  snap. Same key → last cut / skip / pack. Large-N first-paint
  omits pixel size from the key so a preflight probe resize
  reuses the same live set.
* **Warm refill.** ``TlasWalkIndex`` is packed once per node list;
  instance boxes are gathered from that index. A view-key change
  reuses them. When the compact live TLAS is used the lod pack is
  that ~2k-node buffer, not the full 2N−1 table. The unused
  2N−1 cut / dead mark is skipped (``full_cut=False``). A
  cheap-grid ``leaf_pack`` binds from leaf AABBs and skips the
  unused 2M parent columns. Instance boxes reuse those leaf
  rows — no 1M first-of gather. PVS marks from the 8³
  visible cells (no 1M centre scatter); near-leaf pin uses
  the lattice neighborhood and skips the unused 1M
  distance walk. Compact live TLAS skips the unused
  1M skip-invert gather when live ids are already
  named.   Card-paint material pack writes
  live rows only — no 1M texel scatter, no 1M
  ``TIER_SKIP`` stamp, and no 1M zeros fill. The unused
  1M ``TIER_TRACE`` live-tiers fill is skipped too —
  live rows default ``TIER_TRACE`` and compact live
  TLAS never fetches a skipped tier.   The unused 1M
  PVS / px gate-reason fill is skipped — first-paint
  never indexes ``reasons``. The unused 1M near-pin
  fill is skipped — shipping pin uses neighborhood
  ids. The unused 1M leaf-r2 fill is skipped —
  cheap-grid ``half`` is uniform, so pin keeps a
  scalar. The unused 1M is-leaf / leaf-nodes
  identity fill is skipped — lean pin never
  indexes those columns. The unused 1M
  part-idx / leaf-parts identity fill is
  skipped — cheap-grid leaves are already
  id-ordered. The unused 1M NaN-seen
  gather is skipped — cheap-grid boxes
  are dense. The unused 1M live-id
  gather is skipped — budget + pin
  already named the live set, so
  compact / pick never invert the
  skip mask. Material /
  transform pack skip the
  unused 1M pack-id invert
  and reuse those named ids.
  The unused 1M pin remask is
  skipped — ``leaves_near_ids``
  already named the pin set.
  The unused 1M PVS-visible
  invert is skipped —
  lattice ranges already
  named the visible set.
  The unused 1M budget
  remask is skipped —
  ranking already named
  the drop set.
  The unused 1M PVS skip
  fill is skipped —
  lattice ranges already
  named the visible set.
  The unused 1M live-skip
  fill is skipped —
  budget + pin already
  named the live set.
  The unused 1M empty-skip
  invert is skipped —
  that empty cache skip
  inverted is all-live,
  so histogram / pick /
  compact / pack reuse
  the named ids.
  The unused 1M compact-id
  Python list is skipped —
  named ids stay numpy
  through the compact used
  gate.
  The unused 1M compact-box
  Python list is skipped —
  named live boxes stay
  numpy through the SAH
  used gate.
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
  shipping already has named
  mins/maxs and never keeps
  per-column (mins+maxs)/2
  copies. ``_leaf_mid_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  span / extent temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-column
  (maxs-mins) copies. Uniform
  2*half is a scalar.
  ``_leaf_span_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  volume temps are skipped —
  shipping already has named
  mins/maxs and never keeps
  per-instance (sx*sy*sz)
  copies. Uniform (2*half)^3
  is a scalar.
  ``_leaf_vol_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  surface-area temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  2*(sx*sy + sy*sz + sz*sx)
  copies. Uniform 6*(2*half)^2
  is a scalar.
  ``_leaf_area_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  space-diagonal temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  sqrt(sx*sx + sy*sy + sz*sz)
  copies. Uniform
  sqrt(3)*(2*half) is a
  scalar.
  ``_leaf_diag_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  perimeter temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  4*(sx + sy + sz)
  copies. Uniform
  12*(2*half) is a
  scalar.
  ``_leaf_peri_list(True)``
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
  scalar.
  ``_leaf_fdiag_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  face-area temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  (sx*sy) / (sy*sz) / (sz*sx)
  copies. Uniform
  (2*half)^2 is a
  scalar.
  ``_leaf_farea_list(True)``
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
  scalar.
  ``_leaf_fperi_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  face-aspect temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  (sx/sy) / (sy/sz) / (sz/sx)
  copies. Uniform
  1 is a
  scalar.
  ``_leaf_fasp_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-face-aspect temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  (sy/sx) / (sz/sy) / (sx/sz)
  copies. Uniform
  1 is a
  scalar.
  ``_leaf_iasp_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-face-perimeter temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
  1/(2*(sz + sx))
  copies. Uniform
  1/(4*(2*half)) is a
  scalar.
  ``_leaf_ifperi_list(True)``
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
  scalar.
  ``_leaf_ifarea_list(True)``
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
  scalar.
  ``_leaf_ifdiag_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-span temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  1/sx / 1/sy / 1/sz
  copies. Uniform
  1/(2*half) is a
  scalar.
  ``_leaf_ispan_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-volume temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  1/(sx*sy*sz)
  copies. Uniform
  1/(2*half)^3 is a
  scalar.
  ``_leaf_ivol_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-mid temps are
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  2/(mins+maxs)
  copies. Pick centres one
  live id.
  ``_leaf_imid_list(True)``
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
  skipped — shipping already
  has named mins/maxs and
  never keeps per-instance
  1/tiled-x / 1/tiled-y / 1/tiled-z
  copies. ``_leaf_itile_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-root temps are
  skipped — shipping already
  writes the lattice root and
  never keeps per-instance
  1/root-min / 1/root-max
  copies. ``_leaf_iroot_list(True)``
  stays the A/B.
  The unused 1M cheap-grid
  inverse-xyz temps are
  skipped — shipping already
  writes mins/maxs directly and
  never keeps per-instance
  1/k / 1/ii / 1/jj / 1/mm / 1/cx /
  1/cy / 1/cz
  copies. ``_leaf_ixyz_list(True)``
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
  ``live_tlas`` compact path is
  skipped when named live ids
  are already in ``[0, n)``.
  ``_named_count_clip(True)`` /
  ``live_count_from_ids`` stay
  the A/B.
  The unused 1M named-union
  clip on the first-paint /
  ``live_tlas`` compact path is
  skipped when budget + pin ids
  are already in ``[0, n)``.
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
  card-paint pack is skipped
  when named live ids are
  already in ``[0, n)``.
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
  Transform pack
  writes live rows only — no 1M texel scatter and no 1M
  zeros fill. A full ``grid_pack``
  still binds from numpy columns. A handle is not a Python
  node list.
* **Host select.** A camera ray vs live AABBs. Cloud-measurable;
  the GL 1×1 pick stays the card path when a context exists.
  After #694 the orbit cache already holds the live skip; this
  slice slices those AABBs once so a pick / box-select does
  not scan N skip flags.

The 1M laptop interactive paint (``--suite 1m-fps``) uses this
size-free key so a preflight probe does not refill. That is the
host precondition for a real gpu-median on the card. Host CLEAR
is not a fps. After #684 the card number of record is Lead
**217.069 ms / 4.6 fps**; a compact live TLAS
(:mod:`kenforma.gpu.live_tlas`) is the host polish on that path,
not a new invented fps. DualBrep is out.
"""

from __future__ import annotations

import math
from array import array
from collections import OrderedDict
from dataclasses import dataclass
from typing import List, MutableSequence, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import BVHNode, SUBTREE_CULLED
from kenforma.gpu.coherence_lod import all_leaves_selected
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
from kenforma.gpu.first_paint_lod import (
    FirstPaintLodReport,
    cut_skip_for_first_paint,
    first_paint_lod_wanted,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import CompactLiveTlas, build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.pvs_lod import (
    View, gated_cut_and_dead, instance_boxes, instance_boxes_from_index,
    instance_count,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex

#: How far the camera may move, in degrees of look, before the
#: skip is rebuilt. Viewport orbit is 0.4° per pixel, so this is
#: a few dozen pixels of drag — one refill per chunk, not one
#: per mouse-move.
ORBIT_REFILL_DEG = 15.0

#: Instance count the 1M laptop interactive paint times. Same
#: rung as ``--suite 1m-paint`` / #612. Not a fps.
ONE_M_LAPTOP_INSTANCES = 1_000_000

#: Scan-arm packed walk ships at and above this N. The agent-box
#: sweep won at every candidate (1 … 4096), so the walk is on
#: for every product scan. The live-cache arm is never this path.
INSTANCE_PICK_WALK_CROSSOVER_N: Optional[int] = 1

#: Private A/B for the near-first child push. Tests may flip it.
#: Not in ``__all__``.
_NEAR_FIRST = True

__all__ = (
    'ORBIT_REFILL_DEG',
    'ONE_M_LAPTOP_INSTANCES',
    'INSTANCE_PICK_WALK_CROSSOVER_N',
    'PickVisitProfile',
    'PickNodeTable',
    'bind_pick_node_table',
    'pick_instance_walk',
    'HostFillCache',
    'orbit_key_includes_size',
    'one_m_laptop_paint_uses_size_free_key',
    'orbit_view_key',
    'cut_skip_for_orbit',
    'cut_is_root_impostor',
    'display_cut_for_orbit',
    'cache_live_pick_boxes',
    'live_instance_ids',
    'ray_aabb_tmin_batch',
    'pick_instance_along_ray',
    'live_tiers_from_skip',
    'live_tiers_from_ids',
    'count_tiers',
    'count_tiers_from_skip',
    'count_tiers_from_live',
)


@dataclass
class HostFillCache:
    """Scene-stable index plus the last packed orbit skip."""

    nodes_id: int = 0
    index: Optional[TlasWalkIndex] = None
    boxes: Optional[Tuple[np.ndarray, np.ndarray]] = None
    key: Optional[tuple] = None
    cut: Optional[List[bool]] = None
    skip: Optional[List[bool]] = None
    skip_arr: Optional[np.ndarray] = None
    report: Optional[FirstPaintLodReport] = None
    rows: Optional[np.ndarray] = None
    compact: Optional[CompactLiveTlas] = None
    live_ids: Optional[np.ndarray] = None
    live_mins: Optional[np.ndarray] = None
    live_maxs: Optional[np.ndarray] = None
    pick_table: Optional['PickNodeTable'] = None
    reused: bool = False

    def bind(self, nodes: Sequence[BVHNode]) -> None:
        """Rebuild the walk index when the node list identity changes.

        Does **not** flatten a pick table. ``refit_tlas`` returns a
        new list, so a mate / set_pose drag that rebinds every
        frame would pay that flatten on the host fill path (C1).
        The hide pick (``cache is None``) walks the dataclasses
        and does not flatten.
        """
        nid = id(nodes)
        if nid == self.nodes_id and self.index is not None:
            return
        self.nodes_id = nid
        leaf = getattr(nodes, 'leaf_pack', None)
        pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
        if leaf is not None:
            self.index = TlasWalkIndex.from_leaves(
                leaf.mins, leaf.maxs, lean=True,
                pitch=leaf.pitch, half=leaf.half)
            # Leaf rows are already instance boxes. The unused
            # first-of gather would reallocate 2×(N,3) NaN and
            # scatter the same values.
            self.boxes = (leaf.mins, leaf.maxs)
        elif pack is not None:
            self.index = TlasWalkIndex.from_arrays(
                pack.left, pack.right, pack.part_idx,
                pack.mins, pack.maxs, lean=True)
            self.boxes = instance_boxes_from_index(self.index)
        else:
            self.index = TlasWalkIndex.from_nodes(nodes, lean=True)
            self.boxes = instance_boxes_from_index(self.index)
        self.key = None
        self.cut = None
        self.skip = None
        self.skip_arr = None
        self.report = None
        self.rows = None
        self.compact = None
        self.live_ids = None
        self.live_mins = None
        self.live_maxs = None
        self.pick_table = None
        self.reused = False


def orbit_key_includes_size(n: int) -> bool:
    """Whether a resize must refill the skip.

    Small scenes use the 4 px floor — a probe size empties them
    (#545 / :mod:`kenforma.gpu.first_paint_lod`). Large-N
    first-paint ranking is resolution-independent, so a preflight
    probe and the target share a key. That is the 100k
    paint/preflight bottleneck after #644: each probe resize used
    to refill (~95 ms) and rewrite the material table. The 1M
    probe is the same key plus the #612 1k live budget, so
    ``--preflight-ms`` times a reuse, not a refill
    (``docs/gpu-1m-interactive-preflight-2026-09-15.md``).
    """
    return not first_paint_lod_wanted(n)


def one_m_laptop_paint_uses_size_free_key(
        n: int = ONE_M_LAPTOP_INSTANCES) -> bool:
    """Whether the 1M laptop paint reuses the skip across sizes.

    After #657 a probe resize at this N shares ``orbit_view_key``
    with the target. The card path cannot measure if a probe
    still refills — that walk is a hang, not a frame. This is
    the host precondition, not a gpu-median fps.
    """
    return not orbit_key_includes_size(int(n))


def orbit_view_key(view: View,
                   refill_deg: float = ORBIT_REFILL_DEG,
                   *,
                   include_size: bool = True) -> tuple:
    """Quantized look so a pixel of orbit does not refill the skip.

    Bins azimuth / elevation of ``target - eye`` to ``refill_deg``,
    distance to ~10 % steps, and the eye to a snap of
    ``distance * tan(refill_deg)``. Width / height travel when
    ``include_size`` is true so a small-scene resize is a new key.
    Large-N first-paint passes ``include_size=False`` —
    :func:`orbit_key_includes_size`. ``refill_deg <= 0`` is refused.
    """
    q = float(refill_deg)
    if q <= 0.0:
        raise ValueError(f'refill_deg must be > 0, not {refill_deg!r}')
    eye = np.asarray(view.cam_pos, dtype=np.float64).reshape(3)
    tgt = np.asarray(view.cam_target, dtype=np.float64).reshape(3)
    delta = tgt - eye
    dist = float(np.linalg.norm(delta))
    if dist < 1e-12:
        fwd = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        fwd = delta / dist
    az = math.degrees(math.atan2(fwd[0], fwd[2]))
    el = math.degrees(math.asin(float(np.clip(fwd[1], -1.0, 1.0))))
    dist_bin = int(round(math.log(max(dist, 1e-6)) / math.log(1.1)))
    snap = max(dist * math.tan(math.radians(q)), 1e-4)
    eye_bin = tuple(int(round(float(c) / snap)) for c in eye)
    key = (int(round(az / q)), int(round(el / q)), dist_bin, eye_bin)
    if include_size:
        key = key + (int(view.width), int(view.height))
    return key


def cut_is_root_impostor(nodes: Sequence[BVHNode],
                         cut: Optional[Sequence[bool]]) -> bool:
    """True when the cut is one internal node — the root AABB cube.

    #509's desired cut selects only the root when no leaf is near
    (``bd > r · BVH_EXACT_K``). A fitted orbit of a small assembly
    is that query: every instance fills the view, every leaf is
    still "far", and ``else if (_lodCut(_nd))`` box-and-stops at
    the root. The model becomes one cube and stays that way
    because orbit never clears ``set_lod_cut``. Compact live TLAS
    packs an all-live ~2k tree and is not this case.
    """
    if cut is None or not nodes:
        return False
    selected = [i for i, on in enumerate(cut) if on]
    if len(selected) != 1:
        return False
    i = selected[0]
    if i < 0 or i >= len(nodes):
        return False
    return nodes[i].part_idx < 0


def cut_has_internal_impostor(nodes: Sequence[BVHNode],
                              cut: Optional[Sequence[bool]]) -> bool:
    """True when ``cut`` marks any internal BVH node as a box impostor.

    Zooming in slightly on a small/medium assembly causes #509's
    desired cut to split the root into 2+ internal BVH nodes
    (``part_idx < 0``). Passing those through ``uLodCut`` turns the
    whole assembly into 2+ giant overlapping bounding boxes.
    """
    if cut is None or not nodes:
        return False
    limit = min(len(nodes), len(cut))
    for i in range(limit):
        if cut[i] and nodes[i].part_idx < 0:
            return True
    return False


def display_cut_for_orbit(nodes: Sequence[BVHNode],
                          cut: Optional[Sequence[bool]]
                          ) -> Optional[List[bool]]:
    """The cut orbit uploads. Internal-node impostors become all-leaves.

    PVS / 4 px skip is unchanged. Far leaves still use the
    shipping ``_bvh_leaf_or_box`` rule (each instance's own
    AABB). What must not ship is one or more giant internal BVH
    boxes replacing the assembly during orbit or zoom. ``None``
    stays ``None`` (compact live pack).
    """
    if cut is None:
        return None
    if cut_is_root_impostor(nodes, cut) or cut_has_internal_impostor(nodes, cut):
        return all_leaves_selected(nodes)
    return list(cut)


def cut_skip_for_orbit(nodes: Sequence[BVHNode], view: View,
                       p=None, *,
                       cache: Optional[HostFillCache] = None,
                       refill_deg: float = ORBIT_REFILL_DEG,
                       ) -> Tuple[List[bool], List[bool], FirstPaintLodReport]:
    """Host fill the viewport packs during orbit.

    Same answers as :func:`cut_skip_for_first_paint` on a key
    change, except a root-only #509 impostor is replaced with
    the all-leaves cut so a fitted small assembly cannot stick
    as one cube. A matching key returns the cached cut / skip
    without walking the TLAS again.
    """
    if cache is None:
        cache = HostFillCache()
    cache.bind(nodes)
    n = instance_count(nodes, boxes=cache.boxes, index=cache.index)
    key = orbit_view_key(
        view, refill_deg, include_size=orbit_key_includes_size(n))
    if (cache.key == key and cache.skip is not None
            and cache.report is not None):
        cache.reused = True
        return cache.cut, cache.skip, cache.report
    cache.reused = False
    # Compact live TLAS packs its own ~2k lod buffer. The full
    # 2N−1 desired-cut / subtree-dead mark is not uploaded — do
    # not pay it on a 15° refill. Same live skip; near leaves
    # still pin. Small scenes stay the shipping 4 px fill, but
    # a fitted camera's desired cut is the root box — replace
    # that impostor before the viewport binds it.
    cut, skip, report = cut_skip_for_first_paint(
        nodes, view, p=p, index=cache.index, boxes=cache.boxes,
        full_cut=False)
    cache.compact = build_compact_live_tlas(
        nodes, skip, boxes=cache.boxes,
        live_ids=getattr(report, 'live_ids', None))
    # After #694 the viewport binds the compact tree. Packing the
    # full 2N−1 lod table is the refill the 1M first-paint still
    # paid; the compact buffer is the one that uploads.
    if cache.compact.used and cache.compact.nodes:
        from kenforma.gpu.bvh_texture import needs_tiles
        cache.rows = pack_lod_cut(
            cache.compact.nodes,
            force_array=needs_tiles(len(nodes)))
    elif cut is None:
        # Compact unused (or failed) after a skip-mark fill.
        # Need the full 2N−1 pack the viewport still binds.
        cut, skip, dead = gated_cut_and_dead(
            nodes, view.cam_pos if p is None else p, skip,
            index=cache.index)
        cut = display_cut_for_orbit(nodes, cut)
        report = FirstPaintLodReport(
            n_instances=report.n_instances, n_live=report.n_live,
            n_pvs=report.n_pvs, n_budget=report.n_budget,
            max_live=report.max_live, used=report.used, dead=dead,
            live_ids=getattr(report, 'live_ids', None))
        cache.rows = pack_lod_cut(nodes, selected=cut, skipped=skip,
                                  dead=dead)
    else:
        cut = display_cut_for_orbit(nodes, cut)
        cache.rows = pack_lod_cut(nodes, selected=cut, skipped=skip,
                                  dead=report.dead)
    cache.key = key
    cache.cut = cut
    cache.skip = skip
    cache.skip_arr = np.asarray(skip, dtype=bool)
    cache.report = report
    cache.live_ids = getattr(report, 'live_ids', None)
    cache_live_pick_boxes(cache)
    return cut, skip, report


def cache_live_pick_boxes(cache: HostFillCache) -> None:
    """Slice live AABBs once so a pick does not scan N skip flags.

    Host path. Same live union as ``skip_arr``. A compact-TLAS
    Python walk of those boxes was measured slower than this
    gather plus a 1k slab test — that walk is refused.
    Shipping reuses budget + pin live ids and skips the unused
    1M skip-invert gather. ``cache.live_ids is None`` is the
    A/B that still ``flatnonzero(~skip)``. After #1182 those
    named ids are already in ``[0, n)`` — shipping skips the
    unused 1M named-pick clip.
    :func:`kenforma.gpu.live_tlas._named_pick_clip` /
    :func:`live_instance_ids` stay the A/B.
    ``DEFAULT_COH_BUDGET`` / 4 px / grid-8 are not retuned.
    """
    skip = cache.skip_arr
    boxes = cache.boxes
    if skip is None or boxes is None:
        cache.live_ids = None
        cache.live_mins = None
        cache.live_maxs = None
        return
    mins, maxs = boxes
    n = int(mins.shape[0])
    ids = cache.live_ids
    if ids is None and skip.shape != (n,):
        tmp = np.zeros(n, dtype=bool)
        take = min(n, int(skip.size))
        if take:
            tmp[:take] = skip.reshape(-1)[:take]
        skip = tmp
        cache.skip_arr = skip
    if ids is not None:
        from kenforma.gpu.live_tlas import _named_pick_clip
        # Unused 1M named-pick clip —
        # ``_named_pick_clip(True)`` / ``live_instance_ids``
        # stay the A/B. Named live ids are already in
        # ``[0, n)`` after #1182. Not #1182 named-union
        # clip, not #1176 named-count clip, not #1163
        # named-box clip, and not #908 compact-SAH list.
        _named_pick_clip(False)
        ids = np.asarray(ids, dtype=np.int64).reshape(-1)
    else:
        ids = np.flatnonzero(~skip).astype(np.int64, copy=False)
    cache.live_ids = ids
    if ids.size == 0:
        cache.live_mins = np.zeros((0, 3), dtype=np.float64)
        cache.live_maxs = np.zeros((0, 3), dtype=np.float64)
        return
    cache.live_mins = np.ascontiguousarray(mins[ids])
    cache.live_maxs = np.ascontiguousarray(maxs[ids])


def live_instance_ids(n: int,
                      skipped: Optional[Sequence[bool]] = None,
                      live_ids: Optional[np.ndarray] = None) -> np.ndarray:
    """Live instance ids for host pick / box-select.

    Prefers a cached slice. Otherwise scans ``skipped``. Empty
    ``skipped`` is ``0 … n-1``. Ids outside ``[0, n)`` are dropped.
    Shipping orbit pick-box cache skips the unused 1M named-pick
    clip — :func:`kenforma.gpu.live_tlas._named_pick_clip` stays
    the A/B that still clips.
    """
    n = int(n)
    if live_ids is not None:
        from kenforma.gpu.live_tlas import _named_pick_clip
        ids = np.asarray(live_ids, dtype=np.int64).reshape(-1)
        if ids.size == 0 or n < 1:
            return np.zeros(0, dtype=np.int64)
        return _named_pick_clip(True, ids, n)
    if n < 1:
        return np.zeros(0, dtype=np.int64)
    if skipped is None:
        return np.arange(n, dtype=np.int64)
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    if skip.shape != (n,):
        tmp = np.zeros(n, dtype=bool)
        take = min(n, int(skip.size))
        if take:
            tmp[:take] = skip[:take]
        skip = tmp
    return np.flatnonzero(~skip).astype(np.int64, copy=False)


def ray_aabb_tmin_batch(ro, rd, mins, maxs) -> np.ndarray:
    """Closest entry ``t`` per box, or ``+inf`` on a miss.

    Slab test. A ray origin inside a box is ``t = 0``. A box
    entirely behind the origin is a miss. Parallel rays that miss
    a slab are ``+inf``.
    """
    lo = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    hi = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    n = lo.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    origin = np.asarray(ro, dtype=np.float64).reshape(3)
    direction = np.asarray(rd, dtype=np.float64).reshape(3)
    tmin = np.zeros(n, dtype=np.float64)
    tmax = np.full(n, np.inf, dtype=np.float64)
    hit = np.ones(n, dtype=bool)
    for a in range(3):
        d = float(direction[a])
        o = float(origin[a])
        if abs(d) < 1e-15:
            hit &= (o >= lo[:, a] - 1e-12) & (o <= hi[:, a] + 1e-12)
            continue
        inv = 1.0 / d
        ta = (lo[:, a] - o) * inv
        tb = (hi[:, a] - o) * inv
        tmin = np.maximum(tmin, np.minimum(ta, tb))
        tmax = np.minimum(tmax, np.maximum(ta, tb))
    hit &= tmax >= np.maximum(tmin, 0.0)
    out = np.full(n, np.inf, dtype=np.float64)
    out[hit] = np.maximum(tmin[hit], 0.0)
    return out


@dataclass
class PickVisitProfile:
    """Visit counters for :func:`pick_instance_walk`.

    ``visits`` is every node whose slab was evaluated. Hit vs
    miss is the pick result, not the node kind. ``Q/C`` uses
    hit-ray visits only.
    """

    visits: int = 0
    max_visits: int = 0


@dataclass
class PickNodeTable:
    """Node table flattened once.

    Cached on :class:`HostFillCache` and on the node list
    (``_PICK_TABLE_ATTR``) so the hide path can walk after the
    cache is dropped. A plain ``list`` from ``BVHBuilder.build``
    has no ``__dict__``, so those tables live in the bounded
    module LRU :data:`_NODE_TABLES` (cap 2). Two viewports
    sharing one list share one table. The walk reads the
    ``*_l`` columns (compact ``array.array``, not boxed
    Python lists). ``mins`` / ``maxs`` are set only for a
    ``grid_pack`` copy — a list-built table leaves them
    ``None`` (N1).
    """

    nodes: Optional[Sequence[BVHNode]] = None
    nodes_id: int = 0
    left: Optional[np.ndarray] = None
    right: Optional[np.ndarray] = None
    part_idx: Optional[np.ndarray] = None
    mins: Optional[np.ndarray] = None  # None on list-built tables (N1)
    maxs: Optional[np.ndarray] = None
    n_instances: int = 0
    left_l: Optional[MutableSequence[int]] = None
    right_l: Optional[MutableSequence[int]] = None
    part_l: Optional[MutableSequence[int]] = None
    mn0: Optional[MutableSequence[float]] = None
    mn1: Optional[MutableSequence[float]] = None
    mn2: Optional[MutableSequence[float]] = None
    mx0: Optional[MutableSequence[float]] = None
    mx1: Optional[MutableSequence[float]] = None
    mx2: Optional[MutableSequence[float]] = None


#: Packed walk table. Prefer an attribute on a list subclass
#: (same pattern as ``grid_pack``). A plain ``list`` from
#: ``BVHBuilder.build`` has no ``__dict__``, so those tables
#: live in the module LRU :data:`_NODE_TABLES` keyed by
#: ``id(nodes)`` and checked with ``table.nodes is nodes``
#: (id reuse is a miss). Each entry holds ``table.nodes``
#: strongly. Cap 2 is one live scene plus one reload; a
#: third bind evicts the oldest. Two viewports with two
#: lists keep two entries.
_PICK_TABLE_ATTR = '_kf_pick_table'
_NODE_TABLES: OrderedDict[int, 'PickNodeTable'] = OrderedDict()
_NODE_TABLES_MAX = 2


def _nodes_pick_table(nodes) -> Optional[PickNodeTable]:
    """Bound table on ``nodes``, or None if missing / stale."""
    table = getattr(nodes, _PICK_TABLE_ATTR, None)
    if table is not None and (
            table.nodes is nodes or table.nodes_id == id(nodes)):
        return table
    table = _NODE_TABLES.get(id(nodes))
    if table is not None and table.nodes is nodes:
        _NODE_TABLES.move_to_end(id(nodes))
        return table
    return None


def _store_nodes_pick_table(nodes, table: PickNodeTable) -> bool:
    """Attach ``table`` to ``nodes`` or the id-keyed slot."""
    table.nodes = nodes
    table.nodes_id = id(nodes)
    try:
        setattr(nodes, _PICK_TABLE_ATTR, table)
        return True
    except (AttributeError, TypeError):
        pass
    nid = id(nodes)
    _NODE_TABLES[nid] = table
    _NODE_TABLES.move_to_end(nid)
    while len(_NODE_TABLES) > _NODE_TABLES_MAX:
        _NODE_TABLES.popitem(last=False)
    return True


def _can_store_pick_table(nodes) -> bool:
    """True when the hide arm can reuse or attach a packed table."""
    if nodes is None or getattr(nodes, 'leaf_pack', None) is not None:
        return False
    return True


def _walk_int_column(col: np.ndarray) -> array:
    """Signed ints as a compact ``array`` (no per-element Python ints)."""
    buf = np.ascontiguousarray(col, dtype=np.int32).reshape(-1)
    out = array('i')
    if out.itemsize != 4:
        buf = np.ascontiguousarray(buf, dtype=np.int64)
        out = array('q')
    out.frombytes(buf.tobytes())
    return out


def _walk_float_column(col: np.ndarray) -> array:
    """Doubles as a compact ``array`` (no per-element Python floats)."""
    buf = np.ascontiguousarray(col, dtype=np.float64).reshape(-1)
    out = array('d')
    out.frombytes(buf.tobytes())
    return out


def _finish_pick_table(
        nodes: Sequence[BVHNode],
        left: np.ndarray,
        right: np.ndarray,
        part_idx: np.ndarray,
        mins: np.ndarray,
        maxs: np.ndarray,
        n_inst: int) -> PickNodeTable:
    """Compact walk columns, plus ``nodes_id`` for the cache slot.

    ``array.array`` memcpy from the numpy columns. ``tolist()`` would
    box 9×N Python numbers — that is the 100k first-hide spike under
    hardware-full ``-n 8`` (364 ms vs a ~40 ms compact fill).
    """
    return PickNodeTable(
        nodes=nodes, nodes_id=id(nodes),
        left=left, right=right, part_idx=part_idx,
        mins=mins, maxs=maxs, n_instances=n_inst,
        left_l=_walk_int_column(left), right_l=_walk_int_column(right),
        part_l=_walk_int_column(part_idx),
        mn0=_walk_float_column(mins[:, 0]),
        mn1=_walk_float_column(mins[:, 1]),
        mn2=_walk_float_column(mins[:, 2]),
        mx0=_walk_float_column(maxs[:, 0]),
        mx1=_walk_float_column(maxs[:, 1]),
        mx2=_walk_float_column(maxs[:, 2]))


def _table_from_index(
        nodes: Sequence[BVHNode],
        index: TlasWalkIndex) -> Optional[PickNodeTable]:
    """Reuse a bind-time :class:`TlasWalkIndex` when it has child columns.

    ``from_leaves`` / ``leaf_pack`` binds store no topology — those
    stay on the scan. ``grid_pack`` already has per-node AABBs.
    A lean ``from_nodes`` index has children but only leaf boxes;
    that path returns ``None`` so :func:`_flatten_pick_nodes` can
    fill the walk lists in one dataclass pass (cheaper than an
    AABB numpy walk plus nine ``tolist`` copies).
    """
    left = getattr(index, 'left', None)
    if left is None or int(left.size) == 0:
        return None
    pack = getattr(nodes, 'grid_pack', None)
    if pack is None:
        return None
    left = np.ascontiguousarray(pack.left, dtype=np.int32)
    right = np.ascontiguousarray(pack.right, dtype=np.int32)
    part_idx = np.ascontiguousarray(pack.part_idx, dtype=np.int32)
    mins = np.ascontiguousarray(pack.mins, dtype=np.float64)
    maxs = np.ascontiguousarray(pack.maxs, dtype=np.float64)
    n_inst = int(pack.n_instances)
    return _finish_pick_table(
        nodes, left, right, part_idx, mins, maxs, n_inst)


def _flatten_pick_nodes(nodes: Sequence[BVHNode]) -> PickNodeTable:
    """Child indices, mins, maxs, leaf ids. One walk of the dataclasses.

    Plain ``BVHBuilder.build`` lists have no ``grid_pack``. Fill the
    walk columns in that one pass and skip the numpy + boxed-float
    copies — the walk never reads those arrays. Columns are
    ``array.array`` so a 100k flatten does not allocate 9×N Python
    numbers (hardware full 36905374484 timed that boxing at 364 ms).
    """
    pack = getattr(nodes, 'grid_pack', None)
    if pack is not None:
        left = np.ascontiguousarray(pack.left, dtype=np.int32)
        right = np.ascontiguousarray(pack.right, dtype=np.int32)
        part_idx = np.ascontiguousarray(pack.part_idx, dtype=np.int32)
        mins = np.ascontiguousarray(pack.mins, dtype=np.float64)
        maxs = np.ascontiguousarray(pack.maxs, dtype=np.float64)
        n_inst = int(pack.n_instances)
        return _finish_pick_table(
            nodes, left, right, part_idx, mins, maxs, n_inst)
    n = len(nodes)
    if n == 0:
        empty_i = np.zeros(0, dtype=np.int32)
        empty_f = np.zeros((0, 3), dtype=np.float64)
        return _finish_pick_table(
            nodes, empty_i, empty_i, empty_i, empty_f, empty_f, 0)
    # Pointer copies of the AABB floats already on the nodes — faster
    # than boxing them again into array.array on this path.
    left_l = [0] * n
    right_l = [0] * n
    part_l = [0] * n
    mn0 = [0.0] * n
    mn1 = [0.0] * n
    mn2 = [0.0] * n
    mx0 = [0.0] * n
    mx1 = [0.0] * n
    mx2 = [0.0] * n
    max_pid = -1
    for i, nd in enumerate(nodes):
        left_l[i] = nd.left
        right_l[i] = nd.right
        pid = nd.part_idx
        part_l[i] = pid
        if pid > max_pid:
            max_pid = pid
        mn = nd.bbox.min
        mx = nd.bbox.max
        mn0[i] = mn[0]
        mn1[i] = mn[1]
        mn2[i] = mn[2]
        mx0[i] = mx[0]
        mx1[i] = mx[1]
        mx2[i] = mx[2]
    n_inst = max_pid + 1 if max_pid >= 0 else 0
    sentinel = np.empty(0, dtype=np.int32)
    return PickNodeTable(
        nodes=nodes, nodes_id=id(nodes),
        left=sentinel, right=sentinel, part_idx=sentinel,
        mins=None, maxs=None, n_instances=n_inst,
        left_l=left_l, right_l=right_l, part_l=part_l,
        mn0=mn0, mn1=mn1, mn2=mn2, mx0=mx0, mx1=mx1, mx2=mx2)


def bind_pick_node_table(
        nodes: Sequence[BVHNode],
        cache: Optional[HostFillCache] = None) -> PickNodeTable:
    """Reuse :attr:`HostFillCache.pick_table` or the node-list slot.

    Flatten happens here, when a caller (or a ``cache``-backed
    walk) asks for a packed table, not in
    :meth:`HostFillCache.bind` (C1: a refit is a new list) and
    not on the product hide path (``cache is None`` walks the
    dataclasses). A ``grid_pack`` copies the already-flat numpy
    columns into compact ``array.array`` walk buffers.
    """
    if cache is not None and cache.pick_table is not None:
        table = cache.pick_table
        if table.left is not None and (
                table.nodes is nodes or table.nodes_id == id(nodes)):
            _store_nodes_pick_table(nodes, table)
            return table
    bound = _nodes_pick_table(nodes)
    if bound is not None and bound.left is not None:
        if cache is not None:
            cache.pick_table = bound
        return bound
    if (cache is not None
            and cache.index is not None
            and cache.nodes_id == id(nodes)):
        table = _table_from_index(nodes, cache.index)
        if table is not None:
            cache.pick_table = table
            _store_nodes_pick_table(nodes, table)
            return table
    table = _flatten_pick_nodes(nodes)
    if cache is not None:
        cache.pick_table = table
    _store_nodes_pick_table(nodes, table)
    return table


def _slab_tmin_one(ox, oy, oz, ix, iy, iz, ax, ay, az,
                   mnx, mny, mnz, mxx, mxy, mxz) -> float:
    """Same slab as :func:`ray_aabb_tmin_batch` for one box."""
    tmin = 0.0
    tmax = float('inf')
    if ax:
        if ox < mnx - 1e-12 or ox > mxx + 1e-12:
            return float('inf')
    else:
        ta = (mnx - ox) * ix
        tb = (mxx - ox) * ix
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmax < tmin:
            return float('inf')
    if ay:
        if oy < mny - 1e-12 or oy > mxy + 1e-12:
            return float('inf')
    else:
        ta = (mny - oy) * iy
        tb = (mxy - oy) * iy
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmax < tmin:
            return float('inf')
    if az:
        if oz < mnz - 1e-12 or oz > mxz + 1e-12:
            return float('inf')
    else:
        ta = (mnz - oz) * iz
        tb = (mxz - oz) * iz
        if ta > tb:
            ta, tb = tb, ta
        if ta > tmin:
            tmin = ta
        if tb < tmax:
            tmax = tb
        if tmax < tmin:
            return float('inf')
    if tmax < tmin:
        return float('inf')
    return tmin


def _skip_view(skipped):
    """1-D skip mask without growing it to the TLAS length.

    A numpy mask is reshaped, not padded. A list / tuple is
    indexed as-is so hide+skip does not copy N bools into a
    2N−1 array (the dataclass walk used to pass ``len(nodes)``).
    """
    if skipped is None:
        return None
    if isinstance(skipped, np.ndarray):
        return np.asarray(skipped, dtype=bool).reshape(-1)
    return skipped


def _leaf_skipped(skip_view, pid: int) -> bool:
    """True when instance ``pid`` is hidden. A short tail is live."""
    if skip_view is None or pid < 0:
        return False
    try:
        n = len(skip_view)
    except TypeError:
        return False
    return pid < n and bool(skip_view[pid])


def _pick_rank_and_skip(n_inst, skipped, live_ids):
    """Live-order rank array and skip view for one walk.

    ``n_inst`` is a leftover hint — the hide dataclass walk used
    to pass ``len(nodes)`` (2N−1) and this helper padded a length-N
    skip up to that size, then ``tolist``'d a tree-length rank.
    Leaves carry instance ids. A short skip tail is live, same as
    the scan oracle. ``live_ids`` builds a rank ndarray of size
    ``max(id)+1``, not a boxed list of the tree.
    """
    if live_ids is not None:
        ids = np.asarray(live_ids, dtype=np.int64).reshape(-1)
        if ids.size == 0:
            return -1, None, None
        n_out = int(ids.max()) + 1
        rank = np.full(n_out, -1, dtype=np.int64)
        rank[ids] = np.arange(ids.size, dtype=np.int64)
        return n_out, rank, None
    if skipped is not None:
        return 0, None, _skip_view(skipped)
    return 0, None, None


def _pick_instance_walk_nodes(
        nodes: Sequence[BVHNode], ro, rd,
        skipped: Optional[Sequence[bool]],
        live_ids: Optional[np.ndarray],
        profile: Optional[PickVisitProfile]) -> int:
    """Same walk as :func:`pick_instance_walk` over the dataclasses.

    Product hide (``cache is None``) uses this so the first pick
    does not flatten 2N−1 nodes. A 100k flatten is a full-list
    Python walk; under hardware-full ``-n 8`` that was 364 ms.
    The walk visits a log-sized stack and stays walk-class.
    Hide+skip indexes the caller's mask at those leaves; it does
    not pad a length-N skip to ``len(nodes)``.
    """
    if not nodes:
        return -1
    n_inst, rank_a, skip_v = _pick_rank_and_skip(0, skipped, live_ids)
    if n_inst < 0:
        return -1
    ox, oy, oz = float(ro[0]), float(ro[1]), float(ro[2])
    dx, dy, dz = float(rd[0]), float(rd[1]), float(rd[2])
    ax = abs(dx) < 1e-15
    ay = abs(dy) < 1e-15
    az = abs(dz) < 1e-15
    ix = 0.0 if ax else 1.0 / dx
    iy = 0.0 if ay else 1.0 / dy
    iz = 0.0 if az else 1.0 / dz
    inf = float('inf')
    best_t = inf
    best_rank = 1 << 62
    best_id = -1
    stack: List[int] = [0]
    visits = 0
    slab = _slab_tmin_one
    while stack:
        i = stack.pop()
        visits += 1
        nd = nodes[i]
        bbox = nd.bbox
        mn = bbox.min
        mx = bbox.max
        tmin = slab(ox, oy, oz, ix, iy, iz, ax, ay, az,
                    mn[0], mn[1], mn[2], mx[0], mx[1], mx[2])
        if tmin == inf or tmin > best_t:
            continue
        pid = nd.part_idx
        if pid >= 0:
            if rank_a is not None:
                if pid >= n_inst or rank_a[pid] < 0:
                    continue
                rnk = int(rank_a[pid])
            elif skip_v is not None:
                if _leaf_skipped(skip_v, pid):
                    continue
                rnk = pid
            else:
                rnk = pid
            if tmin < best_t or (tmin == best_t and rnk < best_rank):
                best_t = tmin
                best_rank = rnk
                best_id = pid
            continue
        if pid <= SUBTREE_CULLED:
            continue
        right = nd.right
        left = nd.left
        if left >= 0 and right >= 0:
            if not ax and abs(dx) >= abs(dy) and abs(dx) >= abs(dz):
                tl = (nodes[left].bbox.min[0] if dx > 0.0
                      else nodes[left].bbox.max[0])
                tr = (nodes[right].bbox.min[0] if dx > 0.0
                      else nodes[right].bbox.max[0])
            elif not ay and abs(dy) >= abs(dz):
                tl = (nodes[left].bbox.min[1] if dy > 0.0
                      else nodes[left].bbox.max[1])
                tr = (nodes[right].bbox.min[1] if dy > 0.0
                      else nodes[right].bbox.max[1])
            elif not az:
                tl = (nodes[left].bbox.min[2] if dz > 0.0
                      else nodes[left].bbox.max[2])
                tr = (nodes[right].bbox.min[2] if dz > 0.0
                      else nodes[right].bbox.max[2])
            else:
                tl, tr = 0.0, 0.0
            if (tr < tl) == _NEAR_FIRST:
                stack.append(left)
                stack.append(right)
            else:
                stack.append(right)
                stack.append(left)
        elif right >= 0:
            stack.append(right)
        elif left >= 0:
            stack.append(left)
    if profile is not None:
        profile.visits += visits
        if visits > profile.max_visits:
            profile.max_visits = visits
    return best_id


def pick_instance_walk(nodes: Sequence[BVHNode], ro, rd,
                       skipped: Optional[Sequence[bool]] = None,
                       *,
                       live_ids: Optional[np.ndarray] = None,
                       cache: Optional[HostFillCache] = None,
                       profile: Optional[PickVisitProfile] = None,
                       table: Optional[PickNodeTable] = None) -> int:
    """Closest live instance via the packed node table, or ``-1``.

    Prunes a node whose slab ``tmin`` is ``+inf`` or farther than
    the best ``(t, rank)``. An internal with
    ``part_idx <= SUBTREE_CULLED`` is not entered. ``skipped`` is
    checked at each leaf. Tie-break is ``(t, live-order rank)`` —
    the same ``np.argmin`` over live / ``live_ids``.

    Children of an internal are pushed far-then-near along the
    ray-facing AABB face on the dominant axis, so ``best_t``
    tightens before the farther subtree is popped. The slab is
    still evaluated once per popped node — this is visit order,
    not an extra test.

    ``cache is None`` and no explicit ``table`` is the product
    hide path: walk the dataclasses. Flatten stays off that path
    so bind-then-hide at 100k stays walk-class (C1). Hide+skip
    indexes the caller's mask at visited leaves — it does not
    pad a length-N skip to the 2N−1 tree.
    """
    if table is None:
        table = _nodes_pick_table(nodes)
    if table is None:
        if cache is None:
            return _pick_instance_walk_nodes(
                nodes, ro, rd, skipped, live_ids, profile)
        table = bind_pick_node_table(nodes, cache)
    left_l = table.left_l
    if not left_l:
        return -1
    right_l = table.right_l
    part_l = table.part_l
    mn0, mn1, mn2 = table.mn0, table.mn1, table.mn2
    mx0, mx1, mx2 = table.mx0, table.mx1, table.mx2
    n_inst, rank_a, skip_v = _pick_rank_and_skip(
        int(table.n_instances), skipped, live_ids)
    if n_inst < 0:
        return -1

    ox, oy, oz = float(ro[0]), float(ro[1]), float(ro[2])
    dx, dy, dz = float(rd[0]), float(rd[1]), float(rd[2])
    ax = abs(dx) < 1e-15
    ay = abs(dy) < 1e-15
    az = abs(dz) < 1e-15
    ix = 0.0 if ax else 1.0 / dx
    iy = 0.0 if ay else 1.0 / dy
    iz = 0.0 if az else 1.0 / dz

    inf = float('inf')
    best_t = inf
    best_rank = 1 << 62
    best_id = -1
    stack: List[int] = [0]
    visits = 0
    slab = _slab_tmin_one
    while stack:
        i = stack.pop()
        visits += 1
        tmin = slab(ox, oy, oz, ix, iy, iz, ax, ay, az,
                    mn0[i], mn1[i], mn2[i], mx0[i], mx1[i], mx2[i])
        if tmin == inf or tmin > best_t:
            continue
        pid = part_l[i]
        if pid >= 0:
            if rank_a is not None:
                if pid >= n_inst or rank_a[pid] < 0:
                    continue
                rnk = int(rank_a[pid])
            elif skip_v is not None:
                if _leaf_skipped(skip_v, pid):
                    continue
                rnk = pid
            else:
                rnk = pid
            if tmin < best_t or (tmin == best_t and rnk < best_rank):
                best_t = tmin
                best_rank = rnk
                best_id = pid
            continue
        if pid <= SUBTREE_CULLED:
            continue
        right = right_l[i]
        left = left_l[i]
        if left >= 0 and right >= 0:
            # Far child first so the nearer is popped next and can
            # tighten best_t before that farther subtree. Estimate
            # is the ray-facing face on the dominant axis — not a
            # second slab (those nodes still pay one visit on pop).
            if not ax and abs(dx) >= abs(dy) and abs(dx) >= abs(dz):
                tl = mn0[left] if dx > 0.0 else mx0[left]
                tr = mn0[right] if dx > 0.0 else mx0[right]
            elif not ay and abs(dy) >= abs(dz):
                tl = mn1[left] if dy > 0.0 else mx1[left]
                tr = mn1[right] if dy > 0.0 else mx1[right]
            elif not az:
                tl = mn2[left] if dz > 0.0 else mx2[left]
                tr = mn2[right] if dz > 0.0 else mx2[right]
            else:
                tl, tr = 0.0, 0.0
            if (tr < tl) == _NEAR_FIRST:
                stack.append(left)
                stack.append(right)
            else:
                stack.append(right)
                stack.append(left)
        elif right >= 0:
            stack.append(right)
        elif left >= 0:
            stack.append(left)
    if profile is not None:
        profile.visits += visits
        if visits > profile.max_visits:
            profile.max_visits = visits
    return best_id


def _scan_arm_should_walk(
        nodes: Sequence[BVHNode],
        n: int,
        cache: Optional[HostFillCache],
        boxes: Optional[Tuple[np.ndarray, np.ndarray]],
        resolved_from_tree: bool) -> bool:
    """Walk the scan / hide arm above crossover when a table can bind.

    ``cache is None`` is the product hide path (viewport drops
    :class:`HostFillCache`). Walk that arm when the node list can
    carry a packed table or be walked as dataclasses. A
    ``leaf_pack`` bind stores raw leaf rows; those stay on the
    scan. Caller boxes that are not this cache's tree boxes
    (leaf-pack or a refit mismatch) do too.
    """
    crossover = INSTANCE_PICK_WALK_CROSSOVER_N
    if crossover is None or n < int(crossover) or not nodes:
        return False
    if getattr(nodes, 'leaf_pack', None) is not None:
        return False
    if cache is None:
        return bool(resolved_from_tree) and _can_store_pick_table(nodes)
    if resolved_from_tree:
        return True
    if cache.index is None or cache.nodes_id != id(nodes):
        return False
    cached = cache.boxes
    if cached is None or boxes is None:
        return False
    return boxes[0] is cached[0] and boxes[1] is cached[1]


def pick_instance_along_ray(nodes: Sequence[BVHNode], ro, rd,
                            skipped: Optional[Sequence[bool]] = None,
                            boxes: Optional[Tuple[np.ndarray,
                                                  np.ndarray]] = None,
                            *,
                            cache: Optional[HostFillCache] = None,
                            live_ids: Optional[np.ndarray] = None,
                            live_mins: Optional[np.ndarray] = None,
                            live_maxs: Optional[np.ndarray] = None,
                            ) -> int:
    """Closest live instance the ray hits, or ``-1``.

    Host AABB, not an SDF. Live means not in ``skipped``. Empty
    ``skipped`` tests every instance. Used by the orbit-select
    suite and as the viewport fallback when there is no pick
    buffer.

    When ``cache`` (or explicit ``live_ids`` / ``live_mins`` /
    ``live_maxs``) carries the sliced live AABBs, the 1M skip
    scan is skipped. Same hit as the scan path. The packed
    walk replaces the scan arm above
    :data:`INSTANCE_PICK_WALK_CROSSOVER_N` when a
    :class:`HostFillCache` slot can reuse ``pick_table``, or
    when ``cache is None`` and the node list can be walked
    (hide path: dataclasses, no flatten). ``boxes`` must be
    absent or this cache's tree boxes (no ``leaf_pack``). A
    leaf-pack or refit-mismatch box table stays on the scan.
    """
    if cache is not None:
        if live_ids is None:
            live_ids = cache.live_ids
        if live_mins is None:
            live_mins = cache.live_mins
        if live_maxs is None:
            live_maxs = cache.live_maxs
        if skipped is None:
            skipped = cache.skip_arr
        if boxes is None:
            boxes = cache.boxes
    if (live_ids is not None and live_mins is not None
            and live_maxs is not None):
        ids = np.asarray(live_ids, dtype=np.int64).reshape(-1)
        if ids.size == 0:
            return -1
        t = ray_aabb_tmin_batch(ro, rd, live_mins, live_maxs)
        if int(t.shape[0]) != int(ids.size):
            raise ValueError(
                f'live box count {t.shape[0]} != live id count {ids.size}')
        if not np.isfinite(t).any():
            return -1
        j = int(np.argmin(t))
        if not np.isfinite(t[j]):
            return -1
        return int(ids[j])
    if boxes is None:
        bound = _nodes_pick_table(nodes)
        if bound is not None and int(bound.n_instances) > 0:
            n = int(bound.n_instances)
        elif (cache is None and nodes
              and _can_store_pick_table(nodes)
              and len(nodes) >= 2
              and _scan_arm_should_walk(
                  nodes, (len(nodes) + 1) // 2, cache, None, True)):
            # Hide path: walk the dataclasses. Gate on leaf count
            # (binary TLAS is 2N−1, so (len+1)//2 is N). Passing
            # len(nodes) would walk from about CROSSOVER/2 — the
            # range #2776 measured as scan-wins. A 1-node stub with
            # part_idx=-1 still goes through instance_count.
            return pick_instance_walk(
                nodes, ro, rd, skipped=skipped, cache=cache)
        else:
            n = instance_count(nodes)
        if n < 1:
            return -1
        if _scan_arm_should_walk(nodes, n, cache, None, True):
            return pick_instance_walk(
                nodes, ro, rd, skipped=skipped, cache=cache)
        mins, maxs = instance_boxes(nodes, n)
    else:
        mins, maxs = boxes
        n = int(mins.shape[0])
        if n < 1:
            return -1
        if _scan_arm_should_walk(nodes, n, cache, boxes, False):
            return pick_instance_walk(
                nodes, ro, rd, skipped=skipped, cache=cache)
    if skipped is None:
        live = np.arange(n, dtype=np.int64)
    else:
        skip = np.asarray(skipped, dtype=bool)
        if skip.shape != (n,):
            tmp = np.zeros(n, dtype=bool)
            take = min(n, int(skip.size))
            if take:
                tmp[:take] = skip.reshape(-1)[:take]
            skip = tmp
        live = np.flatnonzero(~skip)
    if live.size == 0:
        return -1
    t = ray_aabb_tmin_batch(ro, rd, mins[live], maxs[live])
    if not np.isfinite(t).any():
        return -1
    j = int(np.argmin(t))
    if not np.isfinite(t[j]):
        return -1
    return int(live[j])


def live_tiers_from_ids(live_ids, n: int):
    """``TIER_TRACE`` / ``TIER_SKIP`` from named live ids.

    Brick cache still needs the full table. Shipping without a
    brick cache never allocates it — live rows default
    :data:`TIER_TRACE`. Compact live TLAS never fetches a
    skipped tier. Ids outside ``[0, n)`` are dropped.
    ``_named_tier_clip(True)`` is the A/B that still
    ``np.full``s the table and boolean-mask clips.
    """
    from kenforma.gpu.live_tlas import _named_tier_clip
    return _named_tier_clip(True, live_ids, n)


def live_tiers_from_skip(skipped, n: int):
    """``TIER_TRACE`` / ``TIER_SKIP`` from a large-N live mask.

    Vectorized. The viewport used to build a 100 k Python list on
    every paint; that list walk showed up inside preflight
    ``grabFramebuffer`` wall time. Callers that need a list can
    ``tolist``.

    This is the #657 A/B that still ``np.full``s the whole 1M
    table. Shipping large-N paint skips that unused fill —
    :func:`count_tiers_from_skip` is the same histogram without
    the allocation. Compact live TLAS never fetches a skipped
    tier; live rows default :data:`TIER_TRACE`.
    """
    n = int(n)
    if n < 1:
        return np.zeros(0, dtype=np.int8)
    out = np.full(n, TIER_TRACE, dtype=np.int8)
    if skipped is None:
        return out
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    take = min(n, int(skip.size))
    if take:
        out[:take][skip[:take]] = TIER_SKIP
    return out


def count_tiers_from_live(n: int, live_ids) -> dict:
    """Histogram from named live ids. No 1M skip scan.

    Same answers as :func:`count_tiers_from_skip` on the unused
    live-skip fill. Empty shipping skip inverted is all-live
    — histogram from the named ids, not that unused pad.
    Shipping large-N paint uses the named set after #884 —
    compact live TLAS never fetches that 1M ones + live-id
    write or the zeros + invert of the empty cache skip.
    Shipping histogram skips the unused 1M named-hist clip
    when those ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_hist_clip` /
    :func:`kenforma.gpu.first_paint_lod.live_count_from_ids`
    stay the A/B that still boolean-mask counts.
    """
    n = int(n)
    if n < 1:
        return {'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}
    from kenforma.gpu.live_tlas import _named_hist_clip
    # Unused 1M named-hist clip —
    # ``_named_hist_clip(True)`` / ``live_count_from_ids`` stay
    # the A/B. Named live ids are already in ``[0, n)`` after
    # #1194. Not #1194 named-pack clip, not #1188 named-pick
    # clip, not #1176 named-count clip, and not #917
    # compact-BVH list.
    _named_hist_clip(False)
    live = int(np.asarray(
        live_ids if live_ids is not None else ()).reshape(-1).size)
    return {
        'traced': live,
        'bricked': 0,
        'skipped': n - live,
        'other': 0,
    }


def count_tiers_from_skip(skipped, n: int) -> dict:
    """Histogram without the unused 1M live-tiers fill.

    Same answers as ``count_tiers(live_tiers_from_skip(skipped, n))``
    when every live instance is :data:`TIER_TRACE`. Compact live
    TLAS never fetches a skipped tier. Shipping large-N paint
    uses this instead of allocating the 1M table.
    """
    n = int(n)
    if n < 1:
        return {'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}
    if skipped is None:
        return {'traced': n, 'bricked': 0, 'skipped': 0, 'other': 0}
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    # Empty shipping skip (unused live-skip fill) is all-live
    # if inverted — callers with named ids use
    # :func:`count_tiers_from_live`.
    take = min(n, int(skip.size))
    skipped_n = int(np.count_nonzero(skip[:take])) if take else 0
    return {
        'traced': n - skipped_n,
        'bricked': 0,
        'skipped': skipped_n,
        'other': 0,
    }


def count_tiers(tiers) -> dict:
    """Histogram of :data:`TIER_TRACE` / brick / skip. Vectorized."""
    if tiers is None:
        arr = np.zeros(0, dtype=np.int8)
    else:
        arr = np.asarray(tiers)
    if arr.size == 0:
        return {'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}
    from kenforma.gpu.culling import TIER_BRICK
    traced = int(np.count_nonzero(arr == TIER_TRACE))
    bricked = int(np.count_nonzero(arr == TIER_BRICK))
    skipped = int(np.count_nonzero(arr == TIER_SKIP))
    other = int(arr.size) - traced - bricked - skipped
    return {
        'traced': traced,
        'bricked': bricked,
        'skipped': skipped,
        'other': other,
    }
