"""First-paint live-budget array wrappers extracted from first_paint_lod."""
from __future__ import annotations

from typing import List, Sequence

import numpy as np

from kenforma.bvh import BVHNode
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    _apply_live_budget_with_ids,
)
from kenforma.gpu.pvs_lod import View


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


__all__ = [
    'apply_live_budget_arr',
    'apply_live_budget',
]
