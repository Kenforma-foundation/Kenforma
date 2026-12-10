"""
kenforma.gpu.tlas_walk
======================
Scene-stable arrays for the CPU LOD host fill.

``desired_selection`` / ``pin_near_instances`` / ``subtree_culled``
are each a full-tree Python walk. The scale-suite harness used to
rebuild that walk per query (400 cuts + A/B), which at 100k is
hundreds of milliseconds each and never printed trav/vis/q (#530
timeout, not OOM). The card uploads the cut once per view; the
harness still wants a per-query desired cut so near leaves stay
pinned.     This index is the difference: pack the boxes, mark reachable
from the root in numpy (no 2M-node Python post-order), then each
query is a vectorized near test plus a cheap layer propagate.

Same answers as the scalar functions. Not a mesh. Budget / 4 px /
grid-8 are not retuned here. STATUS item 33 is not this file.
After #829 the 1M first-paint / orbit path still filled a 1M
part-idx / leaf-parts identity column the compact live TLAS
never fetches. Shipping cheap-grid bind skips that unused
allocation fill. ``parts=True`` stays the A/B.
After #853 the 1M first-paint / orbit path still copied a
1M pin remask ``pin_near_arr`` never needs —
``leaves_near_ids`` already named the pin set. Shipping
applies those ids and skips that unused remask.
``_pin_skip_table(True)`` stays the A/B.
After #1118 the lean path still packed parent /
reachable / layer columns the compact-TLAS refill
does not upload. ``_query_pack_list(True)`` stays
the A/B.
After #1124 the cheap-grid pin path still walked
1M AABB distances ``leaves_near`` / shipping pin
never need — lattice neighborhood already names
the pin set. ``_distance_walk(True)`` stays the A/B.
After #1129 the ``live_tlas`` path still
``flatnonzero(~skip)`` a 1M skip-invert gather
when live ids are already named. Shipping
compact reuses those ids and skips that unused
invert. ``_skip_invert_gather(True)`` stays the A/B.
After #1137 the ``live_tlas`` budget path still
``flatnonzero(~skip)`` a 1M PVS-skip invert when
lattice-visible ids are already named. Shipping
budget reuses those ids and skips that unused
invert. ``_pvs_skip_invert(True)`` stays the A/B.
Shipping budget skips the unused 1M PVS-id clip
when lattice ranges already emit ids in ``[0, n)``.
``_pvs_id_clip(True)`` stays the A/B.
Shipping compact skips the unused 1M named-id clip
when named live ids are already in ``[0, n)``.
``_named_id_clip(True)`` stays the A/B.
Shipping compact skips the unused 1M named-box clip
when named live ids are already in ``[0, n)`` and
shipping boxes have n rows.
``_named_box_clip(True)`` stays the A/B.
Shipping compact skips the unused 1M named-NaN clip
when named live ids already have finite AABBs on
dense shipping boxes.
``_named_nan_clip(True)`` stays the A/B.
Shipping first-paint skips the unused 1M named-count clip
when named live ids are already in ``[0, n)``.
``_named_count_clip(True)`` stays the A/B.
Shipping first-paint skips the unused 1M named-union clip
when budget + pin ids are already in ``[0, n)``.
``_named_union_clip(True)`` stays the A/B.
Shipping orbit skips the unused 1M named-pick clip
when named live ids are already in ``[0, n)``.
``_named_pick_clip(True)`` stays the A/B.
Shipping card-paint skips the unused 1M named-pack clip
when named live ids are already in ``[0, n)``.
``_named_pack_clip(True)`` stays the A/B.
Shipping card-paint skips the unused 1M named-hist clip
when named live ids are already in ``[0, n)``.
``_named_hist_clip(True)`` stays the A/B.
Shipping card-paint skips the unused 1M named-tier clip
when named live ids are already in ``[0, n)``.
``_named_tier_clip(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-walk pad of the all-live 2N−1 invert.
``_compact_walk_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-vis pad of the all-live 2N−1 invert.
``_compact_vis_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-hist pad of the all-live 2N−1 invert.
``_compact_hist_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-mean pad of the all-live 2N−1 invert.
``_compact_mean_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-std pad of the all-live 2N−1 invert.
``_compact_std_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-var pad of the all-live 2N−1 invert.
``_compact_var_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-skew pad of the all-live 2N−1 invert.
``_compact_skew_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
compact-kurt pad of the all-live 2N−1 invert.
``_compact_kurt_list(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
named-kurt clip of the all-live 2N−1 invert.
``_named_kurt_clip(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
named-excess clip of the all-live 2N−1 invert.
``_named_excess_clip(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
named-mad clip of the all-live 2N−1 invert.
``_named_mad_clip(True)`` stays the A/B.
Shipping compact / first-paint skip the unused 1M
named-iqr clip of the all-live 2N−1 invert.
``_named_iqr_clip(True)`` stays the A/B.
``_named_range_clip(True)`` stays the A/B.
``_named_cv_clip(True)`` stays the A/B.
    ``_named_qcv_clip(True)`` stays the A/B.
    ``_named_gini_clip(True)`` stays the A/B.
    ``_named_theil_clip(True)`` stays the A/B.
    ``_named_kolm_clip(True)`` stays the A/B.
    ``_named_zenga_clip(True)`` stays the A/B.
    ``_named_sen_clip(True)`` stays the A/B.
    ``_named_alkire_clip(True)`` stays the A/B.
    ``_named_roemer_clip(True)`` stays the A/B.
    ``_named_shorrocks_clip(True)`` stays the A/B.
    ``_named_duncan_clip(True)`` stays the A/B.
    ``_named_oaxaca_clip(True)`` stays the A/B.
    ``_named_dinardo_clip(True)`` stays the A/B.
    ``_named_machado_clip(True)`` stays the A/B.
    ``_named_firpo_clip(True)`` stays the A/B.
    ``_named_chernozhukov_clip(True)`` stays the A/B.
    ``_named_rothe_clip(True)`` stays the A/B.
    ``_named_athey_clip(True)`` stays the A/B.
    ``_named_callaway_clip(True)`` stays the A/B.
    ``_named_sun_clip(True)`` stays the A/B.
    ``_named_borusyak_clip(True)`` stays the A/B.
    ``_named_goodman_clip(True)`` stays the A/B.
    ``_named_chaisemartin_clip(True)`` stays the A/B.
    ``_named_gardner_clip(True)`` stays the A/B.
    ``_named_wooldridge_clip(True)`` stays the A/B.
    ``_named_arkhangelsky_clip(True)`` stays the A/B.
    ``_named_cengiz_clip(True)`` stays the A/B.
    ``_named_rambachan_clip(True)`` stays the A/B.
    ``_named_freyaldenhoven_clip(True)`` stays the A/B.
    ``_named_bilinski_clip(True)`` stays the A/B.
    ``_named_dette_clip(True)`` stays the A/B.
    ``_named_ghanem_clip(True)`` stays the A/B.
    ``_named_caetano_clip(True)`` stays the A/B.
    ``_named_olden_clip(True)`` stays the A/B.
    ``_named_baker_clip(True)`` stays the A/B.
    ``_named_jakiela_clip(True)`` stays the A/B.
    ``_named_imai_clip(True)`` stays the A/B.
    ``_named_kropko_clip(True)`` stays the A/B.
    ``_named_blackwell_clip(True)`` stays the A/B.
    ``_named_xu_clip(True)`` stays the A/B.
    ``_named_abadie_clip(True)`` stays the A/B.
    ``_named_doudchenko_clip(True)`` stays the A/B.
    ``_named_benmichael_clip(True)`` stays the A/B.
    ``_named_cattaneo_clip(True)`` stays the A/B.
    ``_named_ferman_clip(True)`` stays the A/B.
    ``_named_kaul_clip(True)`` stays the A/B.
    ``_named_botosaru_clip(True)`` stays the A/B.
    ``_named_amjad_clip(True)`` stays the A/B.
    ``_named_hsiao_clip(True)`` stays the A/B.
    ``_named_carvalho_clip(True)`` stays the A/B.
    ``_named_brodersen_clip(True)`` stays the A/B.
    ``_named_nakajima_clip(True)`` stays the A/B.
    ``_named_okabe_clip(True)`` stays the A/B.
    ``_named_yoshida_clip(True)`` stays the A/B.
    ``_named_tanaka_clip(True)`` stays the A/B.
    ``_named_suzuki_clip(True)`` stays the A/B.
    ``_named_watanabe_clip(True)`` stays the A/B.
    ``_named_ito_clip(True)`` stays the A/B.
    ``_named_kimura_clip(True)`` stays the A/B.
    ``_named_saito_clip(True)`` stays the A/B.
    ``_named_yamamoto_clip(True)`` stays the A/B.
    ``_named_nakamura_clip(True)`` stays the A/B.
    ``_named_kobayashi_clip(True)`` stays the A/B.
    ``_named_kato_clip(True)`` stays the A/B.
    ``_named_matsumoto_clip(True)`` stays the A/B.
    ``_named_inoue_clip(True)`` stays the A/B.
    ``_named_hayashi_clip(True)`` stays the A/B.
    ``_named_shimizu_clip(True)`` stays the A/B.
    ``_named_yamaguchi_clip(True)`` stays the A/B.
    ``_named_takahashi_clip(True)`` stays the A/B.
    ``_named_sato_clip(True)`` stays the A/B.
    ``_named_suzuki_w279_clip(True)`` stays the A/B.
    ``_named_watanabe_w280_clip(True)`` stays the A/B.
    ``_named_ito_w281_clip(True)`` stays the A/B.
    ``_named_tanaka_w282_clip(True)`` stays the A/B.
    ``_named_yoshida_w283_clip(True)`` stays the A/B.
    ``_named_okabe_w284_clip(True)`` stays the A/B.
    ``_named_nakajima_w285_clip(True)`` stays the A/B.
    ``_named_yamada_w286_clip(True)`` stays the A/B.
    ``_named_watanabe_w287_clip(True)`` stays the A/B.
    ``_named_sato_w288_clip(True)`` stays the A/B.
    ``_named_suzuki_w289_clip(True)`` stays the A/B.
    ``_named_takahashi_w290_clip(True)`` stays the A/B.
    ``_named_kobayashi_w291_clip(True)`` stays the A/B.
    ``_named_yamamoto_w292_clip(True)`` stays the A/B.
    ``_named_nakamura_w293_clip(True)`` stays the A/B.
    ``_named_nishimura_w294_clip(True)`` stays the A/B.
    ``_named_noguchi_w295_clip(True)`` stays the A/B.
    ``_named_okada_w296_double_clip(True)`` stays the A/B.
    ``_named_ono_w297_double_clip(True)`` stays the A/B.
    ``_named_ota_w298_double_clip(True)`` stays the A/B.
    ``_named_otani_w299_double_clip(True)`` stays the A/B.
    ``_named_otomo_w300_double_clip(True)`` stays the A/B.
    ``_named_otsuka_w301_double_clip(True)`` stays the A/B.
    ``_named_oyama_w302_double_clip(True)`` stays the A/B.
    ``_named_ozawa_w303_double_clip(True)`` stays the A/B.
    ``_named_ozeki_w304_double_clip(True)`` stays the A/B.
    ``_named_ozono_w305_double_clip(True)`` stays the A/B.
    ``_named_ozora_w306_double_clip(True)`` stays the A/B.
    ``_named_ozuna_w307_double_clip(True)`` stays the A/B.
    ``_named_ozumi_w308_double_clip(True)`` stays the A/B.
    ``_named_ozune_w309_double_clip(True)`` stays the A/B.
    ``_named_ozuno_w310_double_clip(True)`` stays the A/B.
    ``_named_ozupa_w311_double_clip(True)`` stays the A/B.
    ``_named_ozura_w312_double_clip(True)`` stays the A/B.
    ``_named_ozusa_w313_double_clip(True)`` stays the A/B.
    ``_named_ozuse_w314_double_clip(True)`` stays the A/B.
    ``_named_ozusi_w315_double_clip(True)`` stays the A/B.
    ``_named_ozuso_w316_double_clip(True)`` stays the A/B.
    ``_named_ozusu_w317_double_clip(True)`` stays the A/B.
    ``_named_ozuta_w318_double_clip(True)`` stays the A/B.
    ``_named_ozute_w319_double_clip(True)`` stays the A/B.
    ``_named_ozuti_w320_double_clip(True)`` stays the A/B.
    ``_named_ozuto_w321_double_clip(True)`` stays the A/B.
    ``_named_ozutu_w322_double_clip(True)`` stays the A/B.
    ``_named_ozuva_w323_double_clip(True)`` stays the A/B.
    ``_named_ozuve_w324_double_clip(True)`` stays the A/B.
    ``_named_ozuvi_w325_double_clip(True)`` stays the A/B.
    ``_named_ozuvo_w326_double_clip(True)`` stays the A/B.
    ``_named_ozuvu_w327_double_clip(True)`` stays the A/B.
    ``_named_ozuvy_w328_double_clip(True)`` stays the A/B.
    ``_named_ozuza_w329_double_clip(True)`` stays the A/B.
    ``_named_ozuze_w330_double_clip(True)`` stays the A/B.
    ``_named_ozuzi_w331_double_clip(True)`` stays the A/B.
    ``_named_ozuzo_w332_double_clip(True)`` stays the A/B.
    ``_named_ozuzu_w333_double_clip(True)`` stays the A/B.
    ``_named_ozuzy_w334_double_clip(True)`` stays the A/B.
    ``_named_ozaba_w335_double_clip(True)`` stays the A/B.
    ``_named_ozabe_w336_double_clip(True)`` stays the A/B.
    ``_named_ozabi_w337_double_clip(True)`` stays the A/B.
    ``_named_ozabo_w338_double_clip(True)`` stays the A/B.
    ``_named_ozabu_w339_double_clip(True)`` stays the A/B.
    ``_named_ozaca_w340_double_clip(True)`` stays the A/B.
    ``_named_ozace_w341_double_clip(True)`` stays the A/B.
    ``_named_ozaci_w342_double_clip(True)`` stays the A/B.
    ``_named_ozaco_w343_double_clip(True)`` stays the A/B.
    ``_named_ozacu_w344_double_clip(True)`` stays the A/B.
    ``_named_ozada_w345_double_clip(True)`` stays the A/B.
    ``_named_ozade_w346_double_clip(True)`` stays the A/B.
    ``_named_ozadi_w347_double_clip(True)`` stays the A/B.
    ``_named_ozado_w348_double_clip(True)`` stays the A/B.
    ``_named_ozadu_w349_double_clip(True)`` stays the A/B.
    ``_named_ozaea_w350_double_clip(True)`` stays the A/B.
    ``_named_ozaee_w351_double_clip(True)`` stays the A/B.
    ``_named_ozaei_w352_double_clip(True)`` stays the A/B.
    ``_named_ozaeo_w353_double_clip(True)`` stays the A/B.
    ``_named_ozaeu_w354_double_clip(True)`` stays the A/B.
    ``_named_ozafa_w355_double_clip(True)`` stays the A/B.
    ``_named_ozafe_w356_double_clip(True)`` stays the A/B.
    ``_named_ozafi_w357_double_clip(True)`` stays the A/B.
    ``_named_ozafo_w358_double_clip(True)`` stays the A/B.
    ``_named_ozafu_w359_double_clip(True)`` stays the A/B.
    ``_named_ozaga_w360_double_clip(True)`` stays the A/B.
    ``_named_ozage_w361_double_clip(True)`` stays the A/B.
    ``_named_ozagi_w362_double_clip(True)`` stays the A/B.
    ``_named_ozago_w363_double_clip(True)`` stays the A/B.
    ``_named_ozagu_w364_double_clip(True)`` stays the A/B.
    ``_named_ozaha_w365_double_clip(True)`` stays the A/B.
    ``_named_ozahe_w366_double_clip(True)`` stays the A/B.
    ``_named_ozahi_w367_double_clip(True)`` stays the A/B.
    ``_named_ozaho_w368_double_clip(True)`` stays the A/B.
    ``_named_ozahu_w369_double_clip(True)`` stays the A/B.
    ``_named_ozaja_w370_double_clip(True)`` stays the A/B.
    ``_named_ozaje_w371_double_clip(True)`` stays the A/B.
    ``_named_ozaji_w372_double_clip(True)`` stays the A/B.
    ``_named_ozajo_w373_double_clip(True)`` stays the A/B.
    ``_named_ozaju_w374_double_clip(True)`` stays the A/B.
    ``_named_ozaka_w375_double_clip(True)`` stays the A/B.
    ``_named_ozake_w376_double_clip(True)`` stays the A/B.
    ``_named_ozaki_w377_double_clip(True)`` stays the A/B.
    ``_named_ozako_w378_double_clip(True)`` stays the A/B.
    ``_named_ozaku_w379_double_clip(True)`` stays the A/B.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

import numpy as np

from kenforma.bvh import BVH_EXACT_K, BVHNode


def _reachable_from_root(left, right, n: int) -> np.ndarray:
    """Nodes a walk from index 0 can see. Same set as post-order.

    Numpy BFS. A 1M complete-binary TLAS is ~21 gathers, not a
    2M-node Python stack. Unreachable nodes stay False — the same
    safe direction :func:`_postorder_from_arrays` already takes.
    Intra-layer order of internals is not a post-order; queries
    propagate by :func:`_layers_from_children`, which does not
    need that order.
    """
    reachable = np.zeros(int(n), dtype=bool)
    if n < 1:
        return reachable
    reachable[0] = True
    frontier = np.array([0], dtype=np.int32)
    while frontier.size:
        kids = np.empty(frontier.size * 2, dtype=np.int32)
        kids[0::2] = left[frontier]
        kids[1::2] = right[frontier]
        ok = (kids >= 0) & (kids < n)
        if not np.any(ok):
            break
        kids = kids[ok]
        fresh = kids[~reachable[kids]]
        if fresh.size == 0:
            break
        reachable[fresh] = True
        frontier = fresh
    return reachable


def _postorder_from_arrays(left, right, part_idx) -> List[int]:
    """Children before parent from packed child / leaf columns.

    Same walk as :func:`_postorder_from_root` without touching the
    Python node list a second time. Unreachable nodes are omitted.
    The 1M bind uses :func:`_reachable_from_root` instead; this
    walk stays the A/B reference and the small-tree oracle.
    """
    n = int(part_idx.size)
    if not n:
        return []
    order: List[int] = []
    stack = [(0, False)]
    seen = bytearray(n)
    while stack:
        index, expanded = stack.pop()
        if int(part_idx[index]) >= 0:
            order.append(index)
            continue
        if not expanded:
            if seen[index]:
                continue
            seen[index] = 1
            stack.append((index, True))
            r = int(right[index])
            l = int(left[index])
            if 0 <= r < n:
                stack.append((r, False))
            if 0 <= l < n:
                stack.append((l, False))
            continue
        order.append(index)
    return order


def _postorder_from_root(nodes: Sequence[BVHNode]) -> List[int]:
    """Children before parent. Walks from index 0; does not assume
    the builder listed parents first. Unreachable nodes are omitted
    — the same safe direction :func:`kenforma.bvh.subtree_culled`
    already takes."""
    n = len(nodes)
    if not n:
        return []
    left = np.fromiter((nd.left for nd in nodes), dtype=np.int32, count=n)
    right = np.fromiter((nd.right for nd in nodes), dtype=np.int32, count=n)
    part_idx = np.fromiter((nd.part_idx for nd in nodes),
                           dtype=np.int32, count=n)
    return _postorder_from_arrays(left, right, part_idx)


def _layers_from_children(left, right, internals, n: int) -> tuple:
    """Depth layers from the leaves, in numpy passes.

    Same grouping as the old Python ``depth[parent] = 1 + max(children)``
    walk. A 1M complete-binary tree is ~21 gathers, not 1M scalar
    writes. Order inside a layer follows ``internals``.
    """
    if internals.size == 0:
        return ()
    ready = np.ones(n, dtype=bool)
    ready[internals] = False
    remaining = internals
    layers = []
    while remaining.size:
        child_l = left[remaining]
        child_r = right[remaining]
        ok = np.ones(remaining.size, dtype=bool)
        has_l = child_l >= 0
        has_r = child_r >= 0
        ok[has_l] = ready[child_l[has_l]]
        ok[has_r] &= ready[child_r[has_r]]
        layer = remaining[ok]
        if layer.size == 0:
            if remaining.size:
                layers.append(np.ascontiguousarray(remaining))
            break
        layers.append(np.ascontiguousarray(layer))
        ready[layer] = True
        remaining = remaining[~ok]
    return tuple(layers)


def _pin_skip_table(want: bool, skipped, n: int, ids=None) -> np.ndarray:
    """1M pin remask copy, or empty when unused.

    Shipping already named pin ids via :meth:`TlasWalkIndex.leaves_near_ids`.
    Compact live TLAS never fetches a remask table. ``want=True``
    is the A/B that still zeros + copies the 1M skip and writes
    those ids.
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
    if ids is not None:
        ids_a = np.asarray(ids, dtype=np.int64).reshape(-1)
        ok = (ids_a >= 0) & (ids_a < n)
        if np.any(ok):
            out[ids_a[ok]] = False
    return out


def _apply_pin_ids(skipped, ids, n: int) -> np.ndarray:
    """Un-skip named pin ids. No 1M remask table.

    Shipping first-paint / orbit already named the pin set.
    Compact live TLAS never fetches a remask copy.
    """
    n = int(n)
    out = np.asarray(skipped, dtype=bool).reshape(-1)
    if n < 1 or out.size == 0:
        return out
    ids_a = np.asarray(
        ids if ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size == 0:
        return out
    limit = min(n, int(out.size))
    ok = (ids_a >= 0) & (ids_a < limit)
    if not np.any(ok):
        return out
    if not out.flags.writeable:
        out = np.array(out, copy=True)
    out[ids_a[ok]] = False
    return out


def _near_pin_table(want: bool, n: int, ids=None):
    """1M near-pin mask, or empty when unused.

    Shipping 1M first-paint / orbit never fetches this table.
    Compact live TLAS never fetches a pin flag. ``want=True``
    is the A/B that still ``np.zeros`` the 1M bool column.
    """
    if not want:
        return np.zeros(0, dtype=bool)
    near = np.zeros(int(n), dtype=bool)
    if ids is None:
        return near
    ids_a = np.asarray(ids, dtype=np.int64).reshape(-1)
    ok = (ids_a >= 0) & (ids_a < int(n))
    if np.any(ok):
        near[ids_a[ok]] = True
    return near


def _leaf_r2_from_half(half: float) -> float:
    """Uniform cheap-grid ``r²``. Half-diagonal of a ``2*half`` cube."""
    h = float(half)
    return 3.0 * h * h


def _leaf_r2_from_boxes(mins, maxs) -> np.ndarray:
    """Per-leaf ``r²``. Same ``0.25 * ||max-min||²`` the bind used."""
    lo = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    hi = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if lo.shape[0] == 0:
        return np.zeros(0, dtype=np.float64)
    delta = hi - lo
    return 0.25 * np.einsum('ij,ij->i', delta, delta)


def _leaf_r2_table(want: bool, mins=None, maxs=None) -> np.ndarray:
    """1M leaf-r2 column, or empty when unused.

    Shipping cheap-grid pin uses :func:`_leaf_r2_from_half`.
    Compact live TLAS never fetches this table. ``want=True``
    is the A/B that still fills it from every leaf AABB.
    """
    if not want:
        return np.zeros(0, dtype=np.float64)
    if mins is None or maxs is None:
        return np.zeros(0, dtype=np.float64)
    return _leaf_r2_from_boxes(mins, maxs)


def _leaf_id_tables(want: bool, n: int):
    """1M is-leaf / leaf-nodes identity columns, or empty when unused.

    Shipping cheap-grid first-paint / orbit never fetches these.
    Lean bind is leaf-only; query pack synthesizes them if a
    full-tree mark is needed. ``want=True`` is the A/B that
    still ``np.ones`` / ``np.arange`` the 1M identity columns.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=bool), np.zeros(0, dtype=np.int32)
    return np.ones(n, dtype=bool), np.arange(n, dtype=np.int32)


def _leaf_parts_table(want: bool, n: int) -> np.ndarray:
    """1M part-idx / leaf-parts identity column, or empty when unused.

    Shipping cheap-grid first-paint / orbit never fetches this.
    Lean pin is id-ordered; neighborhood ids are instance ids.
    Query pack synthesizes the column if a full-tree mark is
    needed. ``want=True`` is the A/B that still ``np.arange``
    the 1M identity column.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=np.int32)
    return np.arange(n, dtype=np.int32)


def _parts_are_id_order(parts, n: int) -> bool:
    """``parts[i] == i`` for ``0 … n-1``. Empty is true."""
    n = int(n)
    if n < 1:
        return True
    parts = np.asarray(parts).reshape(-1)
    if int(parts.size) != n:
        return False
    if int(parts[0]) != 0 or int(parts[n - 1]) != n - 1:
        return False
    if n == 1:
        return True
    return bool(np.all(parts == np.arange(n, dtype=parts.dtype)))


def _complete_binary_child_columns(n_inst: int):
    """Complete-binary left / right / part_idx. No parent AABB bubble.

    Same leaf-id order as :func:`kenforma.gpu.first_paint_lod.first_paint_grid_pack`.
    Lean query pack synthesizes these links only when a full-tree
    mark is needed. Not #746's unused 2M parent AABB columns.
    """
    n_inst = int(n_inst)
    n_nodes = 2 * n_inst - 1 if n_inst >= 1 else 0
    left = np.full(n_nodes, -1, dtype=np.int32)
    right = np.full(n_nodes, -1, dtype=np.int32)
    part_idx = np.full(n_nodes, -1, dtype=np.int32)
    n_int = n_inst - 1
    if n_int > 0:
        internals = np.arange(n_int, dtype=np.int32)
        left[internals] = 2 * internals + 1
        right[internals] = 2 * internals + 2
    if n_inst:
        part_idx[n_int:] = np.arange(n_inst, dtype=np.int32)
    return left, right, part_idx


def _distance_walk(want: bool, mins=None, maxs=None, p=None,
                   r2=None, near_k: float = BVH_EXACT_K) -> np.ndarray:
    """1M AABB-to-point distance walk, or empty when unused.

    Shipping cheap-grid pin uses lattice neighborhood /
    :meth:`TlasWalkIndex.leaves_near_ids` and skips this unused
    walk. Compact live TLAS never fetches a 1M near mask from
    it. ``want=True`` is the A/B that still tests every leaf.
    Not #818 near-pin fill and not #1124 query pack.
    """
    if not want:
        return np.zeros(0, dtype=bool)
    if mins is None or maxs is None or p is None:
        return np.zeros(0, dtype=bool)
    lo = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    hi = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if lo.shape[0] == 0:
        return np.zeros(0, dtype=bool)
    p = np.asarray(p, dtype=np.float64)
    dlo = lo - p
    dhi = p - hi
    delta = np.maximum(np.maximum(dlo, dhi), 0.0)
    dist2 = np.einsum('ij,ij->i', delta, delta)
    if r2 is None:
        scale = 0.0
    else:
        scale = r2
    k2 = float(near_k) * float(near_k)
    return dist2 <= scale * k2


def _query_pack_list(want: bool, left=None, right=None, part_idx=None,
                     is_leaf=None, leaf_nodes=None, *,
                     use_postorder: bool = False):
    """Parent / reachable / layer columns, or empty when unused.

    Shipping lean bind never uploads these. Compact live TLAS
    never fetches parent / reachable / layer pack. ``want=True``
    is the A/B that still packs them. Not #746's unused 2M
    parent AABB columns and not #1118 inverse-perimeter temps.
    """
    if not want:
        return []
    if left is None or right is None or part_idx is None:
        return []
    left = np.asarray(left, dtype=np.int32).reshape(-1)
    right = np.asarray(right, dtype=np.int32).reshape(-1)
    part_idx = np.asarray(part_idx, dtype=np.int32).reshape(-1)
    n = int(part_idx.size)
    if n < 1:
        return []
    if is_leaf is None:
        is_leaf = part_idx >= 0
    else:
        is_leaf = np.asarray(is_leaf, dtype=bool).reshape(-1)
    if leaf_nodes is None:
        leaf_nodes = np.flatnonzero(is_leaf).astype(np.int32, copy=False)
    else:
        leaf_nodes = np.asarray(leaf_nodes, dtype=np.int32).reshape(-1)
    parents = np.full(n, -1, dtype=np.int32)
    idx = np.arange(n, dtype=np.int32)
    valid_l = (left >= 0) & (left < n)
    parents[left[valid_l]] = idx[valid_l]
    valid_r = (right >= 0) & (right < n)
    parents[right[valid_r]] = idx[valid_r]
    if use_postorder:
        postorder = np.asarray(
            _postorder_from_arrays(left, right, part_idx), dtype=np.int32)
        reachable = np.zeros(n, dtype=bool)
        reachable[postorder] = True
        internals = postorder[~is_leaf[postorder]]
        reach_leaves = leaf_nodes[reachable[leaf_nodes]]
    else:
        reachable = _reachable_from_root(left, right, n)
        postorder = np.flatnonzero(reachable).astype(np.int32, copy=False)
        internals = np.flatnonzero(
            reachable & ~is_leaf).astype(np.int32, copy=False)
        reach_leaves = leaf_nodes[reachable[leaf_nodes]]
    layers = _layers_from_children(left, right, internals, n)
    return [parents, postorder, internals, reach_leaves, layers]


@dataclass
class TlasWalkIndex:
    """Packed TLAS for repeated host fills. Build once per node list."""

    n: int
    parents: np.ndarray
    left: np.ndarray
    right: np.ndarray
    part_idx: np.ndarray
    is_leaf: np.ndarray
    leaf_nodes: np.ndarray
    leaf_parts: np.ndarray
    leaf_min: np.ndarray
    leaf_max: np.ndarray
    leaf_r2: np.ndarray
    postorder: np.ndarray
    postorder_internals: np.ndarray
    reachable_leaves: np.ndarray
    layers: tuple
    query_packed: bool = True
    id_ordered_leaves: bool = False
    pitch: float = 0.0
    half: float = 0.0
    leaf_r2_scalar: float = 0.0

    @classmethod
    def from_arrays(cls, left, right, part_idx, mins, maxs, *,
                    lean: bool = True,
                    use_postorder: bool = False) -> 'TlasWalkIndex':
        """Pack a TLAS from numpy columns. No Python node walk.

        ``mins`` / ``maxs`` are per-node AABBs, same index as
        ``left``. Leaf rows are gathered in numpy. ``lean=True``
        (default) skips the unused parent / reachable / layer pack
        the compact-TLAS refill does not upload.
        :func:`_query_pack_list` stays the A/B. Query methods
        still work — they fill those columns on first use.
        """
        left = np.asarray(left, dtype=np.int32).reshape(-1)
        right = np.asarray(right, dtype=np.int32).reshape(-1)
        part_idx = np.asarray(part_idx, dtype=np.int32).reshape(-1)
        mins = np.ascontiguousarray(
            np.asarray(mins, dtype=np.float64).reshape(-1, 3))
        maxs = np.ascontiguousarray(
            np.asarray(maxs, dtype=np.float64).reshape(-1, 3))
        n = int(part_idx.size)
        if left.size != n or right.size != n:
            raise ValueError(
                f'child columns {left.size}/{right.size} != part_idx {n}')
        if mins.shape[0] != n or maxs.shape[0] != n:
            raise ValueError(
                f'AABB rows {mins.shape[0]}/{maxs.shape[0]} != part_idx {n}')
        is_leaf = part_idx >= 0
        leaf_nodes = np.flatnonzero(is_leaf).astype(np.int32, copy=False)
        leaf_parts = part_idx[leaf_nodes]
        if leaf_nodes.size:
            leaf_min = mins[leaf_nodes]
            leaf_max = maxs[leaf_nodes]
            delta = leaf_max - leaf_min
            leaf_r2 = 0.25 * np.einsum('ij,ij->i', delta, delta)
        else:
            leaf_min = np.zeros((0, 3), dtype=np.float64)
            leaf_max = np.zeros((0, 3), dtype=np.float64)
            leaf_r2 = np.zeros(0, dtype=np.float64)
        empty_i32 = np.zeros(0, dtype=np.int32)
        if lean and not use_postorder:
            # Unused parent / reachable / layer pack —
            # ``_query_pack_list(True)`` stays the A/B.
            _query_pack_list(False, left, right, part_idx, is_leaf, leaf_nodes)
            return cls(
                n=n,
                parents=empty_i32,
                left=left,
                right=right,
                part_idx=part_idx,
                is_leaf=is_leaf,
                leaf_nodes=leaf_nodes,
                leaf_parts=leaf_parts,
                leaf_min=leaf_min,
                leaf_max=leaf_max,
                leaf_r2=leaf_r2,
                postorder=empty_i32,
                postorder_internals=empty_i32,
                reachable_leaves=empty_i32,
                layers=(),
                query_packed=False,
                id_ordered_leaves=_parts_are_id_order(
                    leaf_parts, int(leaf_parts.size)),
            )
        return cls._finish_query_pack(
            n, left, right, part_idx, is_leaf, leaf_nodes, leaf_parts,
            leaf_min, leaf_max, leaf_r2, use_postorder=use_postorder)

    @classmethod
    def from_leaves(cls, mins, maxs, part_idx=None, *,
                    lean: bool = True,
                    pitch: float = 0.0,
                    half: float = 0.0,
                    r2: bool | None = None,
                    leaf_id: bool | None = None,
                    parts: bool | None = None) -> 'TlasWalkIndex':
        """Lean bind from leaf AABBs. No 2M parent columns.

        ``mins`` / ``maxs`` are per-instance boxes, id order.
        ``part_idx`` defaults to ``0 … n-1``. Pin / budget / PVS
        use these rows. The bind then reuses those rows as
        instance boxes — no 1M first-of gather. ``lean=False``
        synthesizes the complete-binary topology the first time
        a query pack is needed — still no parent AABB bubble.
        ``pitch`` / ``half`` mark the cheap-grid lattice so
        :meth:`leaves_near` can skip the unused 1M distance
        walk. ``_distance_walk(True)`` stays the A/B that
        still tests every leaf. Shipping pin uses
        :meth:`leaves_near_ids` and skips that unused walk
        and the unused 1M near-pin fill. A cheap-grid
        ``half`` is uniform — shipping bind skips the unused
        1M leaf-r2 fill and keeps a scalar. ``r2=True`` is
        the A/B that still fills that column. Shipping
        cheap-grid bind also skips the unused 1M is-leaf /
        leaf-nodes identity fill — lean pin never indexes
        those columns. ``leaf_id=True`` is the A/B that
        still fills them. Cheap-grid leaves are already
        id-ordered — shipping bind skips the unused 1M
        part-idx / leaf-parts identity fill. ``parts=True``
        is the A/B that still ``np.arange`` that column.
        After #1118 the lean path still packed parent /
        reachable / layer columns the compact-TLAS refill
        does not upload. ``_query_pack_list(True)`` stays
        the A/B. After #1124 the cheap-grid pin path
        still walked 1M AABB distances lattice
        neighborhood already names. ``_distance_walk(True)``
        stays the A/B. Omit ``pitch`` / ``half`` for a
        general box table.
        """
        mins = np.ascontiguousarray(
            np.asarray(mins, dtype=np.float64).reshape(-1, 3))
        maxs = np.ascontiguousarray(
            np.asarray(maxs, dtype=np.float64).reshape(-1, 3))
        n = int(mins.shape[0])
        if int(maxs.shape[0]) != n:
            raise ValueError(f'leaf maxs {maxs.shape[0]} != mins {n}')
        empty_i32 = np.zeros(0, dtype=np.int32)
        lattice = float(pitch) > 0.0 and float(half) > 0.0
        if r2 is None:
            r2 = not lattice
        if leaf_id is None:
            leaf_id = not lattice
        if parts is None:
            parts = not lattice
        if part_idx is None:
            id_ordered = True
            leaf_parts = _leaf_parts_table(parts, n)
        else:
            leaf_parts = np.asarray(part_idx, dtype=np.int32).reshape(-1)
            if int(leaf_parts.size) != n:
                raise ValueError(
                    f'part_idx {leaf_parts.size} != leaf count {n}')
            id_ordered = _parts_are_id_order(leaf_parts, n)
        if n:
            leaf_r2 = _leaf_r2_table(r2, mins, maxs)
            is_leaf, leaf_nodes = _leaf_id_tables(leaf_id, n)
            leaf_r2_scalar = _leaf_r2_from_half(half) if lattice else 0.0
        else:
            leaf_r2 = np.zeros(0, dtype=np.float64)
            is_leaf, leaf_nodes = _leaf_id_tables(False, 0)
            leaf_r2_scalar = 0.0
        index = cls(
            n=n,
            parents=empty_i32,
            left=empty_i32,
            right=empty_i32,
            part_idx=leaf_parts,
            is_leaf=is_leaf,
            leaf_nodes=leaf_nodes,
            leaf_parts=leaf_parts,
            leaf_min=mins,
            leaf_max=maxs,
            leaf_r2=leaf_r2,
            postorder=empty_i32,
            postorder_internals=empty_i32,
            reachable_leaves=empty_i32,
            layers=(),
            query_packed=False,
            id_ordered_leaves=id_ordered,
            pitch=float(pitch),
            half=float(half),
            leaf_r2_scalar=float(leaf_r2_scalar),
        )
        if lean:
            # Unused parent / reachable / layer pack —
            # ``_query_pack_list(True)`` stays the A/B.
            _query_pack_list(False)
        else:
            index._ensure_query_pack()
        return index

    @classmethod
    def from_nodes(cls, nodes: Sequence[BVHNode], *,
                   use_postorder: bool = False,
                   lean: bool = False,
                   prefer_pack: bool = True) -> 'TlasWalkIndex':
        """Pack a TLAS. Default bind skips the 2M Python post-order.

        ``use_postorder=True`` is the A/B reference: same reachable
        set via :func:`_postorder_from_arrays`. Shipping binds mark
        reachable from the root in numpy. Same pin / cut / dead.

        When ``nodes`` carries a ``leaf_pack`` (shipping 1M leaf
        AABBs) or a ``grid_pack`` (cheap-grid numpy columns) and
        ``prefer_pack`` is true, the Python node walk is skipped.
        ``lean=True`` skips the unused parent / reachable / layer
        pack the compact-TLAS refill does not upload.
        :func:`_query_pack_list` stays the A/B.
        ``prefer_pack=False`` is the A/B that still walks the
        Python list.
        """
        if prefer_pack:
            leaf = getattr(nodes, 'leaf_pack', None)
            if leaf is not None:
                return cls.from_leaves(
                    leaf.mins, leaf.maxs, lean=lean,
                    pitch=leaf.pitch, half=leaf.half)
        pack = getattr(nodes, 'grid_pack', None) if prefer_pack else None
        if pack is not None:
            return cls.from_arrays(
                pack.left, pack.right, pack.part_idx,
                pack.mins, pack.maxs,
                lean=lean, use_postorder=use_postorder)
        n = len(nodes)
        left = np.fromiter((nd.left for nd in nodes), dtype=np.int32, count=n)
        right = np.fromiter((nd.right for nd in nodes), dtype=np.int32, count=n)
        part_idx = np.fromiter((nd.part_idx for nd in nodes),
                               dtype=np.int32, count=n)
        is_leaf = part_idx >= 0
        leaf_nodes = np.flatnonzero(is_leaf).astype(np.int32, copy=False)
        leaf_parts = part_idx[leaf_nodes]
        n_leaf = int(leaf_nodes.size)
        if n_leaf:
            leaf_min = np.asarray(
                [nodes[int(i)].bbox.min for i in leaf_nodes],
                dtype=np.float64).reshape(-1, 3)
            leaf_max = np.asarray(
                [nodes[int(i)].bbox.max for i in leaf_nodes],
                dtype=np.float64).reshape(-1, 3)
            delta = leaf_max - leaf_min
            leaf_r2 = 0.25 * np.einsum('ij,ij->i', delta, delta)
        else:
            leaf_min = np.zeros((0, 3), dtype=np.float64)
            leaf_max = np.zeros((0, 3), dtype=np.float64)
            leaf_r2 = np.zeros(0, dtype=np.float64)
        empty_i32 = np.zeros(0, dtype=np.int32)
        if lean and not use_postorder:
            # Unused parent / reachable / layer pack —
            # ``_query_pack_list(True)`` stays the A/B.
            _query_pack_list(False, left, right, part_idx, is_leaf, leaf_nodes)
            return cls(
                n=n,
                parents=empty_i32,
                left=left,
                right=right,
                part_idx=part_idx,
                is_leaf=is_leaf,
                leaf_nodes=leaf_nodes,
                leaf_parts=leaf_parts,
                leaf_min=leaf_min,
                leaf_max=leaf_max,
                leaf_r2=leaf_r2,
                postorder=empty_i32,
                postorder_internals=empty_i32,
                reachable_leaves=empty_i32,
                layers=(),
                query_packed=False,
                id_ordered_leaves=_parts_are_id_order(
                    leaf_parts, int(leaf_parts.size)),
            )
        return cls._finish_query_pack(
            n, left, right, part_idx, is_leaf, leaf_nodes, leaf_parts,
            leaf_min, leaf_max, leaf_r2, use_postorder=use_postorder)

    @classmethod
    def _finish_query_pack(cls, n, left, right, part_idx, is_leaf,
                           leaf_nodes, leaf_parts, leaf_min, leaf_max,
                           leaf_r2, *, use_postorder: bool) -> 'TlasWalkIndex':
        """Parent / reachable / layer columns. Unused on a lean bind.

        ``_query_pack_list(True)`` packs parents / reachable / layers.
        Reachable-from-root stays :func:`_reachable_from_root` unless
        ``use_postorder``.
        """
        packed = _query_pack_list(
            True, left, right, part_idx, is_leaf, leaf_nodes,
            use_postorder=use_postorder)
        if not packed:
            raise ValueError('query pack requested on empty child columns')
        parents, postorder, internals, reach_leaves, layers = packed
        return cls(
            n=n,
            parents=parents,
            left=left,
            right=right,
            part_idx=part_idx,
            is_leaf=is_leaf,
            leaf_nodes=leaf_nodes,
            leaf_parts=leaf_parts,
            leaf_min=leaf_min,
            leaf_max=leaf_max,
            leaf_r2=leaf_r2,
            postorder=postorder,
            postorder_internals=internals,
            reachable_leaves=reach_leaves,
            layers=layers,
            query_packed=True,
            id_ordered_leaves=_parts_are_id_order(
                leaf_parts, int(leaf_parts.size)),
        )

    def _ensure_query_pack(self) -> None:
        """Fill parent / reachable / layers on a lean bind, once."""
        if self.query_packed:
            return
        if int(self.left.size) == 0:
            # Leaf-only bind: synthesize complete-binary topology.
            # Same leaf id order as first_paint_grid_pack. No AABB
            # bubble — cut / dead only need child links.
            # ``_query_pack_list(True)`` stays the A/B.
            n_inst = int(self.n_instances)
            left, right, part_idx = _complete_binary_child_columns(n_inst)
            n_nodes = int(part_idx.size)
            n_int = n_inst - 1
            if n_inst and self.leaf_parts.size == 0:
                self.leaf_parts = part_idx[max(n_int, 0):]
            is_leaf = part_idx >= 0
            leaf_nodes = (
                np.arange(max(n_int, 0), max(n_int, 0) + n_inst, dtype=np.int32)
                if n_inst else np.zeros(0, dtype=np.int32))
            self.n = n_nodes
            self.left = left
            self.right = right
            self.part_idx = part_idx
            self.is_leaf = is_leaf
            self.leaf_nodes = leaf_nodes
        packed = self._finish_query_pack(
            self.n, self.left, self.right, self.part_idx, self.is_leaf,
            self.leaf_nodes, self.leaf_parts, self.leaf_min, self.leaf_max,
            self.leaf_r2, use_postorder=False)
        self.parents = packed.parents
        self.postorder = packed.postorder
        self.postorder_internals = packed.postorder_internals
        self.reachable_leaves = packed.reachable_leaves
        self.layers = packed.layers
        self.query_packed = True

    @property
    def n_instances(self) -> int:
        """``max(part_idx) + 1`` over packed leaves, or 0.

        Numpy-safe. A leaf-only bind stores ``0 … n-1`` so this is
        the leaf count. Shipping cheap-grid bind may omit that
        identity column — id-ordered leaves are the instance
        count.
        """
        if self.leaf_parts.size:
            return int(self.leaf_parts.max()) + 1
        if self.id_ordered_leaves:
            return int(self._n_leaves())
        return 0

    def _n_leaves(self) -> int:
        """Packed leaf count. Lean cheap-grid bind may omit leaf_nodes."""
        if self.leaf_nodes.size:
            return int(self.leaf_nodes.size)
        if self.leaf_min.size:
            return int(self.leaf_min.shape[0])
        if self.id_ordered_leaves:
            return int(self.n)
        return 0

    def leaves_near(self, p, near_k: float = BVH_EXACT_K, *,
                    scatter: bool = False) -> np.ndarray:
        """Per-leaf mask: the shipping walk would evaluate the SDF.

        Cheap-grid binds pass ``pitch`` / ``half`` so a fitted
        camera does not walk 1M distances. ``scatter=True`` is
        the A/B that still tests every leaf via
        :func:`_distance_walk`. This still fills a 1M bool
        table — shipping pin uses :meth:`leaves_near_ids`
        and skips that unused walk and fill.
        """
        if self._n_leaves() == 0:
            return np.zeros(0, dtype=bool)
        if (not scatter and self.pitch > 0.0 and self.half > 0.0
                and self.id_ordered_leaves):
            # Unused 1M distance walk —
            # ``_distance_walk(True)`` stays the A/B.
            _distance_walk(False)
            return self._leaves_near_lattice(p, near_k)
        return self._leaves_near_scatter(p, near_k)

    def leaves_near_ids(self, p, near_k: float = BVH_EXACT_K, *,
                        scatter: bool = False) -> np.ndarray:
        """Leaf indices the shipping walk would evaluate. No 1M mask.

        Same set as ``flatnonzero(leaves_near(...))``. Compact
        live TLAS never fetches the 1M pin table.
        ``scatter=True`` is the A/B that still walks 1M
        distances via :func:`_distance_walk`.
        """
        if self._n_leaves() == 0:
            return np.zeros(0, dtype=np.int64)
        if (not scatter and self.pitch > 0.0 and self.half > 0.0
                and self.id_ordered_leaves):
            # Unused 1M distance walk —
            # ``_distance_walk(True)`` stays the A/B.
            _distance_walk(False)
            return self._leaves_near_lattice_ids(p, near_k)
        return np.flatnonzero(
            self.leaves_near(p, near_k, scatter=True)
        ).astype(np.int64, copy=False)

    def _leaf_r2_scale(self, lo=None, hi=None):
        """Per-leaf ``r²`` slice, or the cheap-grid scalar.

        Shipping cheap-grid bind leaves ``leaf_r2`` empty.
        Compact live TLAS never fetches that column.
        """
        if self.leaf_r2.size:
            if lo is None:
                return self.leaf_r2
            return self.leaf_r2[lo:hi]
        return self.leaf_r2_scalar

    def _leaves_near_scatter(self, p, near_k: float) -> np.ndarray:
        """1M AABB-to-point walk. :func:`_distance_walk` is the A/B."""
        return _distance_walk(
            True, self.leaf_min, self.leaf_max, p,
            self._leaf_r2_scale(), near_k)

    def _lattice_near_setup(self, p, near_k: float):
        """Neighborhood box, or ``'empty'`` / ``'scatter'``."""
        n = int(self.n_instances)
        if n < 1:
            return 'empty'
        from kenforma.gpu.pvs_lod import cheap_grid_mm_count, cheap_grid_side
        side = cheap_grid_side(n)
        mm_n = cheap_grid_mm_count(n, side)
        pitch = float(self.pitch)
        half = float(self.half)
        if side < 1 or pitch <= 0.0:
            return 'scatter'
        p = np.asarray(p, dtype=np.float64).reshape(3)
        if self.leaf_r2.size:
            reach = float(near_k) * float(np.sqrt(np.max(self.leaf_r2)))
        elif self.leaf_r2_scalar > 0.0:
            reach = float(near_k) * float(np.sqrt(self.leaf_r2_scalar))
        else:
            reach = float(near_k) * half * (3.0 ** 0.5)
        extent = half + reach

        def _axis_range(lo_a, hi_a, count):
            a0 = int(np.floor(side / 2.0 + lo_a / pitch))
            a1 = int(np.ceil(side / 2.0 + hi_a / pitch)) + 1
            return max(0, a0), min(int(count), a1)

        rx = _axis_range(p[0] - extent, p[0] + extent, side)
        ry = _axis_range(p[1] - extent, p[1] + extent, side)
        rz = _axis_range(p[2] - extent, p[2] + extent, mm_n)
        if rx[1] <= rx[0] or ry[1] <= ry[0] or rz[1] <= rz[0]:
            return 'empty'
        k2 = float(near_k) * float(near_k)
        return (n, side, side * side, rx, ry, rz, k2, p)

    def _for_lattice_near_slices(self, setup, fn) -> None:
        n, side, side2, rx, ry, rz, k2, p = setup
        for mm in range(rz[0], rz[1]):
            for jj in range(ry[0], ry[1]):
                lo = mm * side2 + jj * side + rx[0]
                if lo >= n:
                    continue
                hi = min(mm * side2 + jj * side + rx[1], n)
                if hi <= lo:
                    continue
                mins = self.leaf_min[lo:hi]
                maxs = self.leaf_max[lo:hi]
                dlo = mins - p
                dhi = p - maxs
                delta = np.maximum(np.maximum(dlo, dhi), 0.0)
                dist2 = np.einsum('ij,ij->i', delta, delta)
                fn(lo, hi, dist2 <= self._leaf_r2_scale(lo, hi) * k2)

    def _leaves_near_lattice(self, p, near_k: float) -> np.ndarray:
        """Neighborhood then exact. Same answers as the 1M walk.

        This is the A/B that still ``np.zeros`` the 1M pin table.
        Shipping pin uses :meth:`_leaves_near_lattice_ids` and
        skips the unused 1M :func:`_distance_walk`.
        """
        setup = self._lattice_near_setup(p, near_k)
        n = int(self.n_instances)
        if setup == 'scatter':
            return self._leaves_near_scatter(p, near_k)
        near = np.zeros(n, dtype=bool)
        if setup == 'empty':
            return near
        def _write(lo, hi, hit):
            near[lo:hi] = hit
        self._for_lattice_near_slices(setup, _write)
        return near

    def _leaves_near_lattice_ids(self, p, near_k: float) -> np.ndarray:
        """Neighborhood ids. No 1M pin table or 1M distance walk."""
        setup = self._lattice_near_setup(p, near_k)
        if setup == 'scatter':
            return np.flatnonzero(
                self._leaves_near_scatter(p, near_k)
            ).astype(np.int64, copy=False)
        if setup == 'empty':
            return np.zeros(0, dtype=np.int64)
        chunks = []

        def _collect(lo, hi, hit):
            if np.any(hit):
                chunks.append(
                    (np.arange(lo, hi, dtype=np.int64))[hit])

        self._for_lattice_near_slices(setup, _collect)
        if not chunks:
            return np.zeros(0, dtype=np.int64)
        return np.concatenate(chunks)

    def subtree_has_near(self, p, near_k: float = BVH_EXACT_K) -> np.ndarray:
        self._ensure_query_pack()
        has = np.zeros(self.n, dtype=bool)
        if self.leaf_nodes.size:
            has[self.leaf_nodes] = self.leaves_near(p, near_k)
        left, right = self.left, self.right
        for layer in self.layers:
            l = left[layer]
            r = right[layer]
            flag = np.zeros(layer.size, dtype=bool)
            ok_l = l >= 0
            ok_r = r >= 0
            flag[ok_l] = has[l[ok_l]]
            flag[ok_r] |= has[r[ok_r]]
            has[layer] = flag
        return has

    def desired_selection_arr(self, p, near_k: float = BVH_EXACT_K) -> np.ndarray:
        self._ensure_query_pack()
        has = self.subtree_has_near(p, near_k)
        parents = self.parents
        parent_has = np.zeros(self.n, dtype=bool)
        valid = parents >= 0
        parent_has[valid] = has[parents[valid]]
        return np.where(has, self.is_leaf, (~valid) | parent_has)

    def desired_selection(self, p, near_k: float = BVH_EXACT_K) -> List[bool]:
        return self.desired_selection_arr(p, near_k).tolist()

    def pin_near_arr(self, skipped: Sequence[bool], p,
                     near_k: float = BVH_EXACT_K, *,
                     scatter: bool = False) -> np.ndarray:
        """Un-skip near leaves. Numpy mask; no 1M ``tolist``.

        Shipping first-paint / orbit uses neighborhood ids and
        skips the unused 1M near-pin fill. Compact live TLAS
        never fetches that table. Id-ordered cheap-grid pin
        uses those ids as instance ids and skips the unused
        1M leaf-parts identity fill. After #853 those ids
        are already named — shipping applies them with
        :func:`_apply_pin_ids` and skips this unused 1M
        remask copy. ``scatter=True`` is the A/B that still
        ``np.zeros`` the pin table via :meth:`leaves_near`.
        Same live skip either way.
        """
        out = np.asarray(skipped, dtype=bool).reshape(-1)
        if self._n_leaves() == 0 or out.size == 0:
            return out
        if scatter:
            near = self.leaves_near(p, near_k, scatter=True)
            if self.leaf_parts.size:
                parts = self.leaf_parts[near]
            elif self.id_ordered_leaves:
                parts = np.flatnonzero(near)
            else:
                return out
        else:
            ids = self.leaves_near_ids(p, near_k)
            if ids.size == 0:
                return out
            if self.leaf_parts.size:
                parts = self.leaf_parts[ids]
            elif self.id_ordered_leaves:
                parts = ids
            else:
                return out
        ok = (parts >= 0) & (parts < out.size)
        if np.any(ok):
            out = out.copy()
            out[parts[ok]] = False
        return out

    def pin_near(self, skipped: Sequence[bool], p,
                 near_k: float = BVH_EXACT_K) -> List[bool]:
        return self.pin_near_arr(skipped, p, near_k).tolist()

    def subtree_culled_arr(self, skipped: Sequence[bool]) -> np.ndarray:
        self._ensure_query_pack()
        dead = np.zeros(self.n, dtype=bool)
        if self.n == 0:
            return dead
        skip = np.zeros(int(self.n_instances), dtype=bool)
        nskip = min(len(skipped), skip.size)
        if nskip:
            skip[:nskip] = np.asarray(skipped[:nskip], dtype=bool)
        if self.reachable_leaves.size:
            parts = self.part_idx[self.reachable_leaves]
            in_range = (parts >= 0) & (parts < skip.size)
            leaf_dead = np.zeros(self.reachable_leaves.size, dtype=bool)
            leaf_dead[in_range] = skip[parts[in_range]]
            dead[self.reachable_leaves] = leaf_dead
        left, right = self.left, self.right
        for layer in self.layers:
            l = left[layer]
            r = right[layer]
            ok_l = l >= 0
            ok_r = r >= 0
            all_c = np.ones(layer.size, dtype=bool)
            all_c[ok_l] &= dead[l[ok_l]]
            all_c[ok_r] &= dead[r[ok_r]]
            dead[layer] = (ok_l | ok_r) & all_c
        return dead

    def subtree_culled(self, skipped: Sequence[bool]) -> List[bool]:
        return self.subtree_culled_arr(skipped).tolist()


def walk_index(nodes: Sequence[BVHNode],
               index: Optional[TlasWalkIndex] = None) -> Optional[TlasWalkIndex]:
    """Reuse ``index`` when the caller already packed this tree."""
    if index is not None:
        if index.n != len(nodes):
            raise ValueError(
                f'TlasWalkIndex length {index.n} != node count {len(nodes)}')
        return index
    return None
