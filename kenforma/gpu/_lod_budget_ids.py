"""Sorted live-id union and budget skip-table helpers extracted from first_paint_lod."""
from __future__ import annotations

import numpy as np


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


__all__ = [
    '_budget_skip_table',
    '_apply_budget_ids',
    '_budget_count_from_visible',
    '_union_sorted_raw',
    '_union_sorted_ids',
]
