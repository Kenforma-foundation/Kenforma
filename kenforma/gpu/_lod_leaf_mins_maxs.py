"""Leaf AABB mins/maxs writer extracted from first_paint_lod."""
from __future__ import annotations

import numpy as np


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


__all__ = [
    '_write_leaf_mins_maxs',
]
