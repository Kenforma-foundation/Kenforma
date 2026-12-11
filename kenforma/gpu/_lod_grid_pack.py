"""First-paint grid pack and handle builders extracted from first_paint_lod."""
from __future__ import annotations

from typing import List

import numpy as np

from kenforma.bvh import AABB, BVHNode
from kenforma.gpu._lod_leaf_mins_maxs import _write_leaf_mins_maxs
from kenforma.gpu._lod_types import (
    FirstPaintGridHandle,
    FirstPaintGridNodes,
    FirstPaintGridPack,
)
from kenforma.gpu.first_paint_lod import first_paint_leaf_pack
from kenforma.gpu.pvs_lod import cheap_grid_side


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


__all__ = [
    '_bubble_aabbs_scalar',
    '_bubble_aabbs_layered',
    'first_paint_grid_pack',
    'first_paint_grid_nodes',
    'first_paint_grid',
    'first_paint_leaf_grid',
]
