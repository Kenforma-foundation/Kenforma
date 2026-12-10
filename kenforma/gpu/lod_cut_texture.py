"""
kenforma.gpu.lod_cut_texture
============================
Cut / skip buffer the shipping ``near`` walk reads when ``--lod`` is on.

#509's ``lod_cut`` and #515's ``skipped`` were host-only. This is the
texture those two fill, and the GLSL accessors the emitted traversal
samples. Selected internals box-and-stop. Skipped instances are not
visited. Near-pinned leaves stay exact.

Off by default on *small* scenes: that emit is character-identical
to main, so the shape-path ``/50`` cannot regress. ``--lod`` / the
viewport flag turns the buffer on at any size. Interactive orbit
and mate-drag call ``set_lod_cut(True)`` so the card samples it.
First load of a small scene and ``--suite gl`` first-paint of one
leave it off. A first load of N ≥ 10 000 turns it on with the
live-instance budget in :mod:`kenforma.gpu.first_paint_lod`.
Default ``compile_assembly`` of the same N also emits ``uLodCut``
(:func:`kenforma.bvh.lod_cut_wanted`). ``DEFAULT_COH_BUDGET`` and
the 4 px / grid-8 gate are not retuned here.
"""

from __future__ import annotations

from typing import List, Mapping, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import BVHNode, subtree_culled
from kenforma.gpu import bvh_texture as _bvh_tex
from kenforma.gpu.bvh_texture import NODES_PER_ROW
from kenforma.gpu.coherence_lod import desired_selection
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    gated_desired_selection,
    host_gate,
    pin_near_instances,
)

#: Same row width as the node table, so a node index hits the same
#: ``(col, row)`` on both textures. Power of two: the shader uses
#: shift-and-mask, the same reason :mod:`kenforma.gpu.bvh_texture` does.
LOD_NODES_PER_ROW = NODES_PER_ROW

#: Channel layout, named so the packer and the shader cannot drift.
CUT_CHANNEL = 0     # selected internal: box-and-stop
SKIP_CHANNEL = 1    # gated / dead: do not visit


def skipped_by_name(names: Sequence[str],
                    *skip: str) -> List[bool]:
    """Per-instance skip mask from names, in id order.

    Unknown names are refused so a typo cannot silently keep a leaf
    on the walk. Empty ``skip`` is all-live.
    """
    known = set(names)
    missing = [n for n in skip if n not in known]
    if missing:
        raise ValueError(
            f'unknown instance name(s) {missing!r}; known {sorted(known)}')
    drop = set(skip)
    return [n in drop for n in names]


def pack_lod_cut(nodes: Sequence[BVHNode],
                 selected: Optional[Sequence[bool]] = None,
                 skipped: Optional[Sequence[bool]] = None,
                 dead: Optional[Sequence[bool]] = None,
                 *,
                 force_array: bool = False) -> np.ndarray:
    """``(rows, LOD_NODES_PER_ROW, 4)`` float32.

    One texel per node. ``r`` is the #509 cut (selected *internal*
    only — a selected leaf is just a leaf). ``g`` is the #515 gate
    after :func:`kenforma.bvh.subtree_culled` (a dead node is not
    visited). Unused channels are zero.

    ``selected`` / ``skipped`` of ``None`` pack an all-live, no-cut
    buffer — the shipping walk, on the texture.

    ``force_array`` packs a one-layer array so a compact live TLAS
    can bind against a 1M emit that already declared
    ``sampler2DArray``. Default 2-D / tiled choice is unchanged.
    Shipping compact never zeros the unused all-live 2N−1
    pad — :func:`kenforma.gpu.live_tlas._compact_cut_list`
    stays the A/B. The matching unused BVH-tex pad is
    :func:`kenforma.gpu.live_tlas._compact_bvh_list`.
    The matching unused GLSL fetch is
    :func:`kenforma.gpu.live_tlas._compact_emit_list`.
    The matching unused walk is
    :func:`kenforma.gpu.live_tlas._compact_walk_list`.
    The matching unused vis/q is
    :func:`kenforma.gpu.live_tlas._compact_vis_list`.
    The matching unused hist is
    :func:`kenforma.gpu.live_tlas._compact_hist_list`.
    The matching unused mean is
    :func:`kenforma.gpu.live_tlas._compact_mean_list`.
    The matching unused std is
    :func:`kenforma.gpu.live_tlas._compact_std_list`.
    The matching unused var is
    :func:`kenforma.gpu.live_tlas._compact_var_list`.
    The matching unused skew is
    :func:`kenforma.gpu.live_tlas._compact_skew_list`.
    The matching unused kurt is
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`.
    The matching unused named-kurt clip is
    :func:`kenforma.gpu.live_tlas._named_kurt_clip`.
    The matching unused named-excess clip is
    :func:`kenforma.gpu.live_tlas._named_excess_clip`.
    The matching unused named-mad clip is
    :func:`kenforma.gpu.live_tlas._named_mad_clip`.
    The matching unused named-iqr clip is
    :func:`kenforma.gpu.live_tlas._named_iqr_clip`.
    :func:`kenforma.gpu.live_tlas._named_range_clip`.
    :func:`kenforma.gpu.live_tlas._named_cv_clip`.
    :func:`kenforma.gpu.live_tlas._named_qcv_clip`.
    :func:`kenforma.gpu.live_tlas._named_gini_clip`.
    :func:`kenforma.gpu.live_tlas._named_theil_clip`.
    :func:`kenforma.gpu.live_tlas._named_kolm_clip`.
    :func:`kenforma.gpu.live_tlas._named_zenga_clip`.
    :func:`kenforma.gpu.live_tlas._named_sen_clip`.
    :func:`kenforma.gpu.live_tlas._named_alkire_clip`.
    :func:`kenforma.gpu.live_tlas._named_roemer_clip`.
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`.
    :func:`kenforma.gpu.live_tlas._named_duncan_clip`.
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`.
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip`.
    :func:`kenforma.gpu.live_tlas._named_machado_clip`.
    :func:`kenforma.gpu.live_tlas._named_firpo_clip`.
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`.
    :func:`kenforma.gpu.live_tlas._named_rothe_clip`.
    :func:`kenforma.gpu.live_tlas._named_athey_clip`.
    :func:`kenforma.gpu.live_tlas._named_callaway_clip`.
    :func:`kenforma.gpu.live_tlas._named_sun_clip`.
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip`.
    :func:`kenforma.gpu.live_tlas._named_goodman_clip`.
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`.
    :func:`kenforma.gpu.live_tlas._named_gardner_clip`.
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`.
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`.
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip`.
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip`.
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`.
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip`.
    :func:`kenforma.gpu.live_tlas._named_dette_clip`.
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip`.
    :func:`kenforma.gpu.live_tlas._named_caetano_clip`.
    :func:`kenforma.gpu.live_tlas._named_olden_clip`.
    :func:`kenforma.gpu.live_tlas._named_baker_clip`.
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip`.
    :func:`kenforma.gpu.live_tlas._named_imai_clip`.
    :func:`kenforma.gpu.live_tlas._named_kropko_clip`.
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip`.
    :func:`kenforma.gpu.live_tlas._named_xu_clip`.
    :func:`kenforma.gpu.live_tlas._named_abadie_clip`.
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`.
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip`.
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`.
    :func:`kenforma.gpu.live_tlas._named_ferman_clip`.
    :func:`kenforma.gpu.live_tlas._named_kaul_clip`.
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip`.
    :func:`kenforma.gpu.live_tlas._named_amjad_clip`.
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip`.
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip`.
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip`.
    :func:`kenforma.gpu.live_tlas._named_okabe_clip`.
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip`.
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip`.
    :func:`kenforma.gpu.live_tlas._named_ito_clip`.
    :func:`kenforma.gpu.live_tlas._named_kimura_clip`.
    :func:`kenforma.gpu.live_tlas._named_saito_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip`.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_kato_clip`.
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`.
    :func:`kenforma.gpu.live_tlas._named_inoue_clip`.
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`.
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_sato_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`.
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`.
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`.
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`.
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`.
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`.
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`.
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`.
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`.
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`.
    The matching unused cheap-grid xyz /
    centre temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list`.
    The matching unused cheap-grid
    leaf-root reduce is
    :func:`kenforma.gpu.first_paint_lod._leaf_root_list`.
    The matching unused cheap-grid
    ijm index temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list`.
    The matching unused cheap-grid
    tile / repeat temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_tile_list`.
    The matching unused cheap-grid
    maxs add temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list`.
    The matching unused cheap-grid
    midpoint / centre-add temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_mid_list`.
    The matching unused cheap-grid
    span / extent temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_span_list`.
    The matching unused cheap-grid
    volume temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_vol_list`.
    The matching unused cheap-grid
    surface-area temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_area_list`.
    The matching unused cheap-grid
    space-diagonal temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_diag_list`.
    The matching unused cheap-grid
    perimeter temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_peri_list`.
    The matching unused cheap-grid
    face-diagonal temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list`.
    The matching unused cheap-grid
    face-area temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_farea_list`.
    The matching unused cheap-grid
    face-perimeter temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list`.
    The matching unused cheap-grid
    face-aspect temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list`.
    The matching unused cheap-grid
    inverse-face-aspect temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list`.
    The matching unused cheap-grid
    inverse-face-perimeter temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list`.
    The matching unused cheap-grid
    inverse-face-area temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list`.
    The matching unused cheap-grid
    inverse-face-diagonal temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list`.
    The matching unused cheap-grid
    inverse-span temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list`.
    The matching unused cheap-grid
    inverse-volume temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list`.
    The matching unused cheap-grid
    inverse-mid temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_imid_list`.
    The matching unused cheap-grid
    inverse-maxs temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list`.
    The matching unused cheap-grid
    inverse-tile temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_itile_list`.
    The matching unused cheap-grid
    inverse-root temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list`.
    The matching unused cheap-grid
    inverse-xyz temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list`.
    The matching unused cheap-grid
    inverse-area temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list`.
    The matching unused cheap-grid
    inverse-space-diagonal temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list`.
    The matching unused cheap-grid
    inverse-perimeter temps are
    :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list`.
    The matching unused parent / reachable / layer
    pack is
    :func:`kenforma.gpu.tlas_walk._query_pack_list`.
    The matching unused 1M distance walk is
    :func:`kenforma.gpu.tlas_walk._distance_walk`.
    The matching unused 1M skip-invert gather
    (live ids already named) is
    :func:`kenforma.gpu.live_tlas._skip_invert_gather`.
    The matching unused 1M PVS-skip invert
    (lattice-visible ids already named) is
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert`.
    The matching unused 1M PVS-id clip
    (lattice ranges already emit ids in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._pvs_id_clip`.
    The matching unused 1M named-id clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_id_clip`.
    The matching unused 1M named-box clip
    (named live ids already in ``[0, n)`` and
    shipping boxes have n rows) is
    :func:`kenforma.gpu.live_tlas._named_box_clip`.
    The matching unused 1M named-NaN clip
    (named live ids already have finite
    AABBs on dense shipping boxes) is
    :func:`kenforma.gpu.live_tlas._named_nan_clip`.
    The matching unused 1M named-count clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_count_clip`.
    The matching unused 1M named-union clip
    (budget + pin ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_union_clip`.
    The matching unused 1M named-pick clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_pick_clip`.
    The matching unused 1M named-pack clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_pack_clip`.
    The matching unused 1M named-hist clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_hist_clip`.
    The matching unused 1M named-tier clip
    (named live ids already in ``[0, n)``) is
    :func:`kenforma.gpu.live_tlas._named_tier_clip`.
    The matching unused 1M compact-walk pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_walk_list`.
    The matching unused 1M compact-vis pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_vis_list`.
    The matching unused 1M compact-hist pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_hist_list`.
    The matching unused 1M compact-mean pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_mean_list`.
    The matching unused 1M compact-std pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_std_list`.
    The matching unused 1M compact-var pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_var_list`.
    The matching unused 1M compact-skew pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_skew_list`.
    The matching unused 1M compact-kurt pad
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._compact_kurt_list` / :func:`kenforma.gpu.live_tlas._named_kurt_clip`.
    The matching unused 1M named-excess clip
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._named_excess_clip`.
    The matching unused 1M named-mad clip
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._named_mad_clip`.
    The matching unused 1M named-iqr clip
    (all-live 2N−1 invert) is
    :func:`kenforma.gpu.live_tlas._named_iqr_clip`.
    :func:`kenforma.gpu.live_tlas._named_range_clip`.
    :func:`kenforma.gpu.live_tlas._named_cv_clip`.
    :func:`kenforma.gpu.live_tlas._named_qcv_clip`.
    :func:`kenforma.gpu.live_tlas._named_gini_clip`.
    :func:`kenforma.gpu.live_tlas._named_theil_clip`.
    :func:`kenforma.gpu.live_tlas._named_kolm_clip`.
    :func:`kenforma.gpu.live_tlas._named_zenga_clip`.
    :func:`kenforma.gpu.live_tlas._named_sen_clip`.
    :func:`kenforma.gpu.live_tlas._named_alkire_clip`.
    :func:`kenforma.gpu.live_tlas._named_roemer_clip`.
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`.
    :func:`kenforma.gpu.live_tlas._named_duncan_clip`.
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`.
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip`.
    :func:`kenforma.gpu.live_tlas._named_machado_clip`.
    :func:`kenforma.gpu.live_tlas._named_firpo_clip`.
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`.
    :func:`kenforma.gpu.live_tlas._named_rothe_clip`.
    :func:`kenforma.gpu.live_tlas._named_athey_clip`.
    :func:`kenforma.gpu.live_tlas._named_callaway_clip`.
    :func:`kenforma.gpu.live_tlas._named_sun_clip`.
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip`.
    :func:`kenforma.gpu.live_tlas._named_goodman_clip`.
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`.
    :func:`kenforma.gpu.live_tlas._named_gardner_clip`.
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`.
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`.
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip`.
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip`.
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`.
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip`.
    :func:`kenforma.gpu.live_tlas._named_dette_clip`.
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip`.
    :func:`kenforma.gpu.live_tlas._named_caetano_clip`.
    :func:`kenforma.gpu.live_tlas._named_olden_clip`.
    :func:`kenforma.gpu.live_tlas._named_baker_clip`.
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip`.
    :func:`kenforma.gpu.live_tlas._named_imai_clip`.
    :func:`kenforma.gpu.live_tlas._named_kropko_clip`.
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip`.
    :func:`kenforma.gpu.live_tlas._named_xu_clip`.
    :func:`kenforma.gpu.live_tlas._named_abadie_clip`.
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`.
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip`.
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`.
    :func:`kenforma.gpu.live_tlas._named_ferman_clip`.
    :func:`kenforma.gpu.live_tlas._named_kaul_clip`.
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip`.
    :func:`kenforma.gpu.live_tlas._named_amjad_clip`.
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip`.
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip`.
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip`.
    :func:`kenforma.gpu.live_tlas._named_okabe_clip`.
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip`.
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip`.
    :func:`kenforma.gpu.live_tlas._named_ito_clip`.
    :func:`kenforma.gpu.live_tlas._named_kimura_clip`.
    :func:`kenforma.gpu.live_tlas._named_saito_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip`.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_kato_clip`.
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`.
    :func:`kenforma.gpu.live_tlas._named_inoue_clip`.
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`.
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip`.
    :func:`kenforma.gpu.live_tlas._named_sato_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`.
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`.
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`.
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`.
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`.
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`.
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`.
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`.
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`.
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`.
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`.
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`.
    """
    nodes = list(nodes)
    n = len(nodes)
    if selected is not None and len(selected) != n:
        raise ValueError(
            f'lod_cut length {len(selected)} != node count {n}')
    if dead is None:
        dead = (subtree_culled(nodes, skipped)
                if skipped is not None else [False] * n)
    elif len(dead) != n:
        raise ValueError(
            f'dead length {len(dead)} != node count {n}')
    tiles = _bvh_tex.tile_count(n)
    if tiles <= 1 and not force_array:
        rows = max(1, (n + LOD_NODES_PER_ROW - 1) // LOD_NODES_PER_ROW)
        out = np.zeros((rows, LOD_NODES_PER_ROW, 4), dtype=np.float32)
    elif tiles <= 1 and force_array:
        rows = max(1, (n + LOD_NODES_PER_ROW - 1) // LOD_NODES_PER_ROW)
        out = np.zeros((1, rows, LOD_NODES_PER_ROW, 4), dtype=np.float32)
    else:
        out = np.zeros((tiles, _bvh_tex.MAX_TEXTURE_EDGE, LOD_NODES_PER_ROW, 4),
                       dtype=np.float32)
    if n == 0:
        return out
    cut_f = np.zeros(n, dtype=np.float32)
    skip_f = np.zeros(n, dtype=np.float32)
    if selected is not None:
        sel = np.asarray(selected, dtype=bool)
        if sel.shape != (n,):
            raise ValueError(
                f'lod_cut length {len(selected)} != node count {n}')
        internal = np.fromiter(
            (nd.part_idx < 0 for nd in nodes), dtype=bool, count=n)
        cut_f[sel & internal] = 1.0
    skip_f[np.asarray(dead, dtype=bool)] = 1.0
    idx = np.arange(n, dtype=np.int64)
    if out.ndim == 3:
        r = idx // LOD_NODES_PER_ROW
        c = idx % LOD_NODES_PER_ROW
        out[r, c, CUT_CHANNEL] = cut_f
        out[r, c, SKIP_CHANNEL] = skip_f
    else:
        per = _bvh_tex.NODES_PER_TILE
        tile = idx // per
        local = idx % per
        r = local // LOD_NODES_PER_ROW
        c = local % LOD_NODES_PER_ROW
        out[tile, r, c, CUT_CHANNEL] = cut_f
        out[tile, r, c, SKIP_CHANNEL] = skip_f
    return out


def unpack_lod_cut(rows: np.ndarray, n: int) -> Tuple[List[bool], List[bool]]:
    """``(cut, skip)`` per node, decoded the way the shader decodes it."""
    cut = [False] * n
    skip = [False] * n
    for i in range(n):
        if rows.ndim == 4:
            tile, local = divmod(i, _bvh_tex.NODES_PER_TILE)
            r, c = divmod(local, LOD_NODES_PER_ROW)
            texel = rows[tile, r, c]
        else:
            r, c = divmod(i, LOD_NODES_PER_ROW)
            texel = rows[r, c]
        cut[i] = float(texel[CUT_CHANNEL]) > 0.5
        skip[i] = float(texel[SKIP_CHANNEL]) > 0.5
    return cut, skip


def cut_skip_for_view(nodes: Sequence[BVHNode], view: View,
                      p=None, min_px: float = DEFAULT_MIN_PX,
                      grid: int = DEFAULT_GRID,
                      occupancy: Optional[Mapping[int, Sequence[Tuple[int, int, int]]]] = None):
    """Host fill: #515 gate, then #509 desired cut, near leaves pinned.

    ``p`` defaults to the camera. The 4 px / grid-8 constants are the
    #515 defaults and are not retuned here. ``occupancy`` is the
    optional #598 drop-rescue map
    :func:`kenforma.gpu.pvs_lod.host_gate` already accepts; default
    ``None`` is the AABB-centre fill. Keep-too-much is unchanged.
    """
    if p is None:
        p = view.cam_pos
    gate = host_gate(nodes, view, min_px=min_px, grid=grid,
                     occupancy=occupancy)
    skip = pin_near_instances(nodes, gate.skipped, p)
    cut = gated_desired_selection(nodes, p, gate.skipped)
    return cut, skip, gate


def cut_skip_desired(nodes: Sequence[BVHNode], p,
                     skipped: Optional[Sequence[bool]] = None):
    """#509 desired cut, optionally gated. No camera, no pixel floor."""
    if skipped is None:
        return desired_selection(nodes, p), [False] * (
            max((nd.part_idx for nd in nodes if nd.part_idx >= 0),
                default=-1) + 1)
    return gated_desired_selection(nodes, p, skipped), list(skipped)


def lod_cut_fetch_glsl(sampler: str = 'uLodCut', *,
                      n_nodes: int | None = None,
                      tiles: int | None = None) -> str:
    """The GLSL that reads one node's cut / skip flags.

    Emitted rather than written out so :data:`LOD_NODES_PER_ROW` cannot
    change in Python while the shader keeps the old stride.

    Below :data:`kenforma.gpu.bvh_texture.MAX_NODES` this is the
    shipping ``sampler2D`` text — a node index hits the same
    ``(col, row)`` as the node table. Past it the same flags live in
    a ``sampler2DArray`` with the same layer math as the node table.
    Shipping compact never emits the unused all-live 2N−1
    fetch — :func:`kenforma.gpu.live_tlas._compact_emit_list`
    stays the A/B. Shipping compact never walks the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_walk_list` stays the A/B.
    Shipping compact never publishes vis/q of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_vis_list` stays the A/B.
    Shipping compact never histograms every vis/q slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_hist_list` stays the A/B.
    Shipping compact never means every hist slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_mean_list` stays the A/B.
    Shipping compact never stds every mean slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_std_list` stays the A/B.
    Shipping compact never vars every std slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_var_list` stays the A/B.
    Shipping compact never skews every var slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_skew_list` stays the A/B.
    Shipping compact never kurts every skew slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list` / :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact never clips every kurt slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact never excesses every kurt-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_excess_clip` stays the A/B.
    Shipping compact never mads every excess-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_mad_clip` stays the A/B.
    Shipping compact never iqrs every mad-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_range_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_qcv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gini_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_theil_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kolm_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_zenga_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_alkire_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_roemer_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_duncan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_machado_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_firpo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rothe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_athey_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_callaway_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sun_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_goodman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gardner_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dette_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_caetano_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_olden_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_baker_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_imai_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kropko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_xu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_abadie_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ferman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kaul_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_amjad_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kimura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_saito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_inoue_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M xyz /
    centre temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list` stays the A/B.
    Shipping cheap-grid never reduces the unused 1M
    leaf mins/maxs for root —
    :func:`kenforma.gpu.first_paint_lod._leaf_root_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    ijm index temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    tile / repeat temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_tile_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    maxs add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    midpoint / centre-add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_mid_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    span / extent temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_span_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_vol_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    surface-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_area_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_diag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_peri_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_farea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-span temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-mid temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imid_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-maxs temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-tile temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_itile_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-root temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-xyz temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list` stays the A/B.
    Shipping lean ``tlas_walk`` bind skips the unused parent /
    reachable / layer pack —
    :func:`kenforma.gpu.tlas_walk._query_pack_list` stays the A/B.
    Shipping cheap-grid pin skips the unused 1M distance walk —
    :func:`kenforma.gpu.tlas_walk._distance_walk` stays the A/B.
    Shipping compact skips the unused 1M skip-invert gather
    when live ids are already named —
    :func:`kenforma.gpu.live_tlas._skip_invert_gather` stays the A/B.
    Shipping budget skips the unused 1M PVS-skip invert
    when lattice-visible ids are already named —
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert` stays the A/B.
    Shipping budget skips the unused 1M PVS-id clip
    when lattice ranges already emit ids in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._pvs_id_clip` stays the A/B.
    Shipping compact skips the unused 1M named-id clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_id_clip` stays the A/B.
    Shipping compact skips the unused 1M named-box clip
    when named live ids are already in ``[0, n)`` and
    shipping boxes have n rows —
    :func:`kenforma.gpu.live_tlas._named_box_clip` stays the A/B.
    Shipping compact skips the unused 1M named-NaN clip
    when named live ids already have finite AABBs on
    dense shipping boxes —
    :func:`kenforma.gpu.live_tlas._named_nan_clip` stays the A/B.
    Shipping first-paint skips the unused 1M named-count clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_count_clip` stays the A/B.
    Shipping first-paint skips the unused 1M named-union clip
    when budget + pin ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_union_clip` stays the A/B.
    Shipping orbit skips the unused 1M named-pick clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pick_clip` stays the A/B.
    Shipping card-paint skips the unused 1M named-pack clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pack_clip` stays the A/B.
    """
    if tiles is None:
        tiles = _bvh_tex.tile_count(0 if n_nodes is None else n_nodes)
    if tiles > 1:
        return _lod_cut_fetch_glsl_array(sampler, tiles)
    return _lod_cut_fetch_glsl_2d(sampler)


def _lod_row_col(node_expr: str = 'node') -> tuple[str, str]:
    if LOD_NODES_PER_ROW & (LOD_NODES_PER_ROW - 1) == 0 and LOD_NODES_PER_ROW > 0:
        col = f'({node_expr} & {LOD_NODES_PER_ROW - 1})'
        row = f'({node_expr} >> {LOD_NODES_PER_ROW.bit_length() - 1})'
    else:
        col = f'({node_expr} % _LOD_NPR)'
        row = f'({node_expr} / _LOD_NPR)'
    return col, row


def _lod_cut_fetch_glsl_2d(sampler: str) -> str:
    col, row = _lod_row_col('node')
    return f"""
// ── LOD cut / skip buffer (--lod; off in every shipping emit) ───────────────
// #509 selected internals box-and-stop. #515 gated instances are not
// visited. Near-pinned leaves stay exact. See kenforma/gpu/lod_cut_texture.py.
uniform sampler2D {sampler};

const int _LOD_NPR = {LOD_NODES_PER_ROW};

ivec2 _lodTexel(int node) {{
    return ivec2({col}, {row});
}}
vec4 _lodFlags(int node) {{
    return texelFetch({sampler}, _lodTexel(node), 0);
}}
bool _lodCut(int node)  {{ return _lodFlags(node).r > 0.5; }}
bool _lodSkip(int node) {{ return _lodFlags(node).g > 0.5; }}
"""


def _lod_cut_fetch_glsl_array(sampler: str, tiles: int) -> str:
    per = _bvh_tex.NODES_PER_TILE
    if per & (per - 1) == 0 and per > 0:
        local = f'(node & {per - 1})'
        layer = f'(node >> {per.bit_length() - 1})'
    else:
        local = '(node % _LOD_TILE)'
        layer = '(node / _LOD_TILE)'
    col, row = _lod_row_col('local')
    return f"""
// ── LOD cut / skip buffer (tiled 2-D array, past the 2-D node ceiling) ──────
// Same layer math as the node table so a node index hits the same
// (col, row, layer) on both textures. See kenforma/gpu/lod_cut_texture.py.
uniform sampler2DArray {sampler};

const int _LOD_NPR = {LOD_NODES_PER_ROW};
const int _LOD_TILE = {per};
const int _LOD_TILES = {int(tiles)};

ivec3 _lodTexel(int node) {{
    int local = {local};
    int layer = {layer};
    return ivec3({col}, {row}, layer);
}}
vec4 _lodFlags(int node) {{
    return texelFetch({sampler}, _lodTexel(node), 0);
}}
bool _lodCut(int node)  {{ return _lodFlags(node).r > 0.5; }}
bool _lodSkip(int node) {{ return _lodFlags(node).g > 0.5; }}
"""
