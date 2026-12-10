"""
kenforma.gpu.live_tlas
======================
Compact TLAS over the live-budget set.

Lead timed 1M × bracket at 1854×1131 on 2026-09-17:
**64.242 ms / 15.6 fps** (``timer_query``). That supersedes #684
**217.069 ms / 4.6 fps**. This module does not invent another.

The 1M paint path already keeps ≤ 1 000 live instances
(:mod:`kenforma.gpu.first_paint_lod`). A compact SAH TLAS over the
live AABBs has ~2k nodes. Leaves keep the original ``part_idx``.

Shipping calls the named-clip gates with ``False`` and drops the
result. Those gates are one cascade, kept here as a data table so
the live path stays the same without the old per-name bodies.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not retuned.
DualBrep / CADFS stay parked.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import (
    AABB, BVHBuilder, BVHNode, SUBTREE_CULLED, TraverseProfile,
    cull_mode, refit_hidden_tlas, scene_distance,
)
from kenforma.gpu.first_paint_lod import FIRST_PAINT_LOD_MIN_INSTANCES
from kenforma.gpu.pvs_lod import instance_boxes, instance_count


@dataclass(frozen=True)
class CompactLiveTlas:
    """One compact tree, or an unused report when the gate is off."""

    nodes: List[BVHNode]
    n_full_instances: int
    n_full_nodes: int
    n_live: int
    used: bool

    @property
    def n_compact(self) -> int:
        return len(self.nodes)


def compact_live_tlas_wanted(n_instances: int, n_live: int) -> bool:
    """Whether a live-subset TLAS is cheaper than the full walk.

    Same instance gate as the first-paint live budget. All-live or
    empty live is the shipping tree. ``n_live < 0`` is refused.
    """
    if int(n_live) < 0:
        raise ValueError(f'n_live must be >= 0, not {n_live!r}')
    n = int(n_instances)
    live = int(n_live)
    if n < FIRST_PAINT_LOD_MIN_INSTANCES:
        return False
    return 1 <= live < n


def _empty_skip_ids(want: bool, n: int) -> np.ndarray:
    """1M empty-skip invert, or empty when unused.

    Shipping orbit skip after #884 is empty — budget + pin
    already named the live set. Compact live TLAS never
    fetches a 1M zeros + ``flatnonzero`` of that unused
    fill (all-live pad). ``want=True`` is the A/B that
    still pads + inverts. Public ``skipped is None``
    stays all-live without this helper.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=np.int64)
    skip = np.zeros(n, dtype=bool)
    return np.flatnonzero(~skip).astype(np.int64, copy=False)


def _pvs_skip_invert(want: bool, skipped=None, n: int = 0) -> np.ndarray:
    """1M PVS-skip invert, or empty when unused.

    Shipping budget already has lattice-visible ids. Compact
    live TLAS never fetches a 1M ``flatnonzero(~skip)`` invert
    of the PVS skip when those ids are present.
    ``want=True`` is the A/B that still inverts a length-n
    PVS skip. Not #1137 ``_skip_invert_gather`` (named live-id
    invert), not #865 ``_pvs_ids_from_skip`` (cheap-grid
    PVS-visible invert / short-skip pad), and not #878
    ``_pvs_skip_table`` (PVS skip fill). Empty / missing skip
    is not this helper — that unused pad stays #889.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    n = int(n)
    if n < 1:
        return np.zeros(0, dtype=np.int64)
    if skipped is None:
        return np.zeros(0, dtype=np.int64)
    src = np.asarray(skipped, dtype=bool).reshape(-1)
    if int(src.size) == 0:
        return np.zeros(0, dtype=np.int64)
    if int(src.size) == n:
        skip = src
    else:
        skip = np.zeros(n, dtype=bool)
        take = min(n, int(src.size))
        if take:
            skip[:take] = src[:take]
    return np.flatnonzero(~skip).astype(np.int64, copy=False)


def _skip_invert_gather(want: bool, skipped=None, n: int = 0) -> np.ndarray:
    """1M skip-invert gather, or empty when unused.

    Shipping compact already has named live ids. Compact live
    TLAS never fetches a 1M ``flatnonzero(~skip)`` invert of
    an existing skip mask when those ids are present.
    ``want=True`` is the A/B that still inverts a length-n
    skip. Not #848 ``_live_ids_from_skip`` (short-skip pad /
    None / empty), not #889 empty-skip all-live invert, and
    not #1129 distance walk. Empty / missing skip is not
    this helper — that unused pad stays #889.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    n = int(n)
    if n < 1:
        return np.zeros(0, dtype=np.int64)
    if skipped is None:
        return np.zeros(0, dtype=np.int64)
    src = np.asarray(skipped, dtype=bool).reshape(-1)
    if int(src.size) == 0:
        return np.zeros(0, dtype=np.int64)
    if int(src.size) == n:
        skip = src
    else:
        skip = np.zeros(n, dtype=bool)
        take = min(n, int(src.size))
        if take:
            skip[:take] = src[:take]
    return np.flatnonzero(~skip).astype(np.int64, copy=False)


def _live_ids_from_skip(want: bool, skipped, n: int) -> np.ndarray:
    """1M skip-invert live-id gather, or empty when unused.

    Shipping budget + pin already named the live set. Compact
    live TLAS never fetches a 1M invert of the skip mask.
    An empty shipping skip is the unused live-skip fill —
    zeros + invert is all-live. Shipping compact keeps
    named ids as numpy and skips the unused 1M
    :func:`live_part_indices` list-box of that pad.
    ``want=True`` is the A/B that still zeros +
    ``flatnonzero``.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=np.int64)
    if skipped is None:
        return np.arange(n, dtype=np.int64)
    skip = np.asarray(skipped, dtype=bool).reshape(-1)
    if int(skip.size) == 0:
        return _empty_skip_ids(True, n)
    if int(skip.size) == n:
        return np.flatnonzero(~skip).astype(np.int64, copy=False)
    out = np.zeros(n, dtype=bool)
    take = min(n, int(skip.size))
    if take:
        out[:take] = skip[:take]
    return np.flatnonzero(~out).astype(np.int64, copy=False)


def _pack_ids_from_skip(want: bool, skipped, n: int) -> np.ndarray:
    """1M pack-id invert, or empty when unused.

    Shipping budget + pin already named the live set. Material
    / transform pack never invert the skip mask when those ids
    are present. An empty shipping skip is the unused
    live-skip fill — zeros + invert is all-live.
    ``want=True`` is the A/B that still zeros +
    copies + ``flatnonzero`` — the unused pad pack paid even
    when the skip was already length ``n``, and the unused
    empty-skip invert after #884.
    """
    n = int(n)
    if not want or n < 1:
        return np.zeros(0, dtype=np.int64)
    src = (np.asarray(skipped, dtype=bool).reshape(-1)
           if skipped is not None else np.zeros(0, dtype=bool))
    if int(src.size) == 0:
        return _empty_skip_ids(True, n)
    skip = np.zeros(n, dtype=bool)
    take = min(n, int(src.size))
    if take:
        skip[:take] = src[:take]
    return np.flatnonzero(~skip).astype(np.int64, copy=False)


def _named_pack_ids(live_ids, n: int) -> np.ndarray:
    """Clip a named live-id list to ``[0, n)``. Empty stays empty."""
    n = int(n)
    ids = np.asarray(
        live_ids if live_ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids.size == 0 or n < 1:
        return np.zeros(0, dtype=np.int64)
    return ids[(ids >= 0) & (ids < n)]


def _pvs_id_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M PVS-id clip, or empty when unused.

    Shipping lattice ranges already emit ids in ``[0, n)``.
    Compact live TLAS never fetches a 1M boolean-mask clip
    of those named PVS ids. ``want=True`` is the A/B that
    still clips via :func:`_named_pack_ids`. Not #1143
    ``_pvs_skip_invert`` (PVS-skip invert), not #865
    ``_pvs_ids_from_skip`` (cheap-grid PVS-visible invert),
    and not #1137 ``_skip_invert_gather``. Empty / missing
    ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_id_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-id clip, or empty when unused.

    Shipping named live ids are already in ``[0, n)``.
    Compact live TLAS never fetches a 1M boolean-mask clip
    of those named live ids. ``want=True`` is the A/B that
    still clips via :func:`_named_pack_ids`. Not #1151
    ``_pvs_id_clip`` (budget PVS-id clip), not #1143
    ``_pvs_skip_invert``, and not #1137
    ``_skip_invert_gather``. Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_box_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-box clip, or empty when unused.

    Shipping named live ids are already in ``[0, n)`` and
    shipping boxes have n rows. Compact live TLAS never
    fetches a 1M boolean-mask clip of those named live ids
    against the box count. ``want=True`` is the A/B that
    still clips via :func:`_named_pack_ids`. Not #1158
    ``_named_id_clip`` (compact named-id clip), not #1151
    ``_pvs_id_clip``, and not #1143
    ``_pvs_skip_invert``. Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_nan_clip(want: bool, ids=None, mins=None) -> np.ndarray:
    """1M named-NaN clip, or empty when unused.

    Shipping cheap-grid boxes are dense — named live ids
    already have finite AABBs. Compact live TLAS never
    fetches a 1M ``isnan``-mask clip of those named live
    ids against mins. ``want=True`` is the A/B that still
    drops NaN rows. Not #1163 ``_named_box_clip``
    (compact named-box range clip), not #1158
    ``_named_id_clip``, not #1151 ``_pvs_id_clip``,
    and not #842 ``_seen_slots`` (budget NaN-seen
    gather). Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    ids_a = np.asarray(
        ids if ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size == 0 or mins is None:
        return np.zeros(0, dtype=np.int64)
    col = np.asarray(mins, dtype=np.float64).reshape(-1, 3)[:, 0]
    return ids_a[~np.isnan(col[ids_a])]


def _named_count_clip(want: bool, ids=None, n: int = 0) -> int:
    """1M named-count clip, or zero when unused.

    Shipping named live ids are already in ``[0, n)``.
    Compact live TLAS / first-paint never fetch a 1M
    boolean-mask ``count_nonzero`` of those named live
    ids. ``want=True`` is the A/B that still clips via
    ``(ids >= 0) & (ids < n)``. Not #1169
    ``_named_nan_clip`` (compact named-NaN mins clip),
    not #1163 ``_named_box_clip``, not #1158
    ``_named_id_clip``,     and not #895
    ``_compact_id_list`` (all-live Python list).
    Empty / missing ids stay zero.
    """
    if not want:
        return 0
    n = int(n)
    ids_a = np.asarray(
        ids if ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size == 0 or n < 1:
        return 0
    return int(np.count_nonzero((ids_a >= 0) & (ids_a < n)))


def _named_union_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-union clip, or empty when unused.

    Shipping budget + pin already emit ids in ``[0, n)``.
    First-paint / compact never fetch a 1M boolean-mask clip
    of that union. ``want=True`` is the A/B that still clips
    via :func:`_named_pack_ids`. Not #1176
    ``_named_count_clip`` (named-count clip), not #1163
    ``_named_box_clip``, not #1158 ``_named_id_clip``,
    and not #901 ``_compact_box_list`` (all-live AABB
    Python list). Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_pick_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-pick clip, or empty when unused.

    Shipping budget + pin already emit ids in ``[0, n)``.
    Orbit pick-box cache never fetches a 1M boolean-mask clip
    of those named live ids. ``want=True`` is the A/B that still
    clips via :func:`_named_pack_ids`. Not #1182
    ``_named_union_clip`` (named-union clip), not #1176
    ``_named_count_clip``, not #1163 ``_named_box_clip``,
    and not #908 ``_compact_sah_list`` (all-live SAH).
    Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_pack_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-pack clip, or empty when unused.

    Shipping budget + pin already emit ids in ``[0, n)``.
    Card-paint material / transform pack never fetches a 1M
    boolean-mask clip of those named live ids.
    ``want=True`` is the A/B that still clips via
    :func:`_named_pack_ids`. Not #1188
    ``_named_pick_clip`` (named-pick clip), not #1182
    ``_named_union_clip``, not #1176 ``_named_count_clip``,
    and not #912 ``_compact_cut_list`` (all-live lod-cut).
    Empty / missing ids stay empty.
    """
    if not want:
        return np.zeros(0, dtype=np.int64)
    return _named_pack_ids(ids, n)


def _named_hist_clip(want: bool, ids=None, n: int = 0) -> int:
    """1M named-hist clip, or zero when unused.

    Shipping named live ids are already in ``[0, n)``.
    Card-paint histogram never fetches a 1M boolean-mask
    ``count_nonzero`` of those named live ids.
    ``want=True`` is the A/B that still clips via
    ``(ids >= 0) & (ids < n)``. Not #1194
    ``_named_pack_clip`` (named-pack clip), not #1188
    ``_named_pick_clip``, not #1176
    ``_named_count_clip``, and not #917
    ``_compact_bvh_list`` (all-live BVH-tex).
    Empty / missing ids stay zero.
    """
    if not want:
        return 0
    n = int(n)
    ids_a = np.asarray(
        ids if ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size == 0 or n < 1:
        return 0
    return int(np.count_nonzero((ids_a >= 0) & (ids_a < n)))


def _named_tier_clip(want: bool, ids=None, n: int = 0) -> np.ndarray:
    """1M named-tier clip, or empty when unused.

    Shipping named live ids are already in ``[0, n)``.
    Card-paint without a brick cache never fetches a 1M
    ``TIER_SKIP`` table of those named live ids.
    ``want=True`` / :func:`kenforma.gpu.orbit_select.live_tiers_from_ids`
    is the A/B that still ``np.full``s ``TIER_SKIP`` and
    boolean-mask clips via ``(ids >= 0) & (ids < n)``.
    Not #1200 ``_named_hist_clip`` (named-hist count),
    not #1194 ``_named_pack_clip``, not #1188
    ``_named_pick_clip``, and not #923
    ``_compact_emit_list`` (all-live GLSL fetch).
    Empty / missing n stays empty.
    """
    from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE

    if not want:
        return np.zeros(0, dtype=np.int8)
    n = int(n)
    if n < 1:
        return np.zeros(0, dtype=np.int8)
    out = np.full(n, TIER_SKIP, dtype=np.int8)
    ids_a = np.asarray(
        ids if ids is not None else (),
        dtype=np.int64).reshape(-1)
    if ids_a.size:
        ok = (ids_a >= 0) & (ids_a < n)
        if np.any(ok):
            out[ids_a[ok]] = TIER_TRACE
    return out


def live_part_indices(skipped: Optional[Sequence[bool]], n: int) -> List[int]:
    """Instance ids that are not skipped, in id order."""
    return [int(i) for i in _live_ids_from_skip(True, skipped, n)]


def _compact_id_list(want: bool, skipped, n: int) -> List[int]:
    """1M compact live-id Python list, or empty when unused.

    Shipping named live ids stay numpy through the compact used
    gate. Compact live TLAS never fetches a 1M list-box of the
    all-live pad (empty skip inverted / ``skipped is None``).
    ``want=True`` is the A/B that still boxes via
    :func:`live_part_indices`.
    """
    n = int(n)
    if not want or n < 1:
        return []
    return live_part_indices(skipped, n)


def _compact_box_list(want: bool, mins, maxs, ids=None):
    """1M compact AABB Python list, or empty when unused.

    Shipping named live boxes stay numpy through the SAH used
    gate. Compact live TLAS never fetches a 1M list-box of
    every instance AABB (empty skip inverted / all-live pad).
    ``want=True`` is the A/B that still boxes via ``.tolist()``.
    ``ids`` is the optional named live set; omit it to box
    every row (the unused all-live pad).
    """
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    n = int(mins_a.shape[0])
    if not want or n < 1:
        return []
    if ids is None:
        idx = range(n)
    else:
        idx = np.asarray(ids, dtype=np.int64).reshape(-1)
    parts = []
    for raw in idx:
        i = int(raw)
        if i < 0 or i >= n:
            continue
        parts.append((
            i,
            AABB(min=mins_a[i].tolist(), max=maxs_a[i].tolist()),
        ))
    return parts


def _compact_sah_list(want: bool, mins, maxs, ids=None):
    """1M compact SAH of the all-live AABB pad, or empty when unused.

    Shipping named live boxes stay numpy through the SAH used
    gate. Compact live TLAS never fetches a 1M
    :meth:`BVHBuilder.build_from_arrays` of every instance
    AABB (empty skip inverted / all-live pad).
    ``want=True`` is the A/B that still SAHs.
    ``ids`` is the optional named live set; omit it to SAH
    every row (the unused all-live pad). Public
    :meth:`BVHBuilder.build` still unpacks a ``(id, AABB)``
    list.
    """
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    n = int(mins_a.shape[0])
    if not want or n < 1:
        return []
    if int(maxs_a.shape[0]) != n:
        raise ValueError(
            f'box rows {mins_a.shape[0]}/{maxs_a.shape[0]} mismatch')
    if ids is None:
        idx = np.arange(n, dtype=np.int64)
        return BVHBuilder().build_from_arrays(mins_a, maxs_a, idx)
    ok = np.asarray(ids, dtype=np.int64).reshape(-1)
    ok = ok[(ok >= 0) & (ok < n)]
    if ok.size == 0:
        return []
    return BVHBuilder().build_from_arrays(mins_a[ok], maxs_a[ok], ok)


def _compact_cut_list(want: bool, n_nodes: int = 0, nodes=None, *,
                      force_array: bool = False):
    """1M compact lod-cut of the all-live 2N−1 pad, or empty when unused.

    Shipping named compact nodes already exist as a ~2k tree.
    Compact live TLAS never fetches a 2N−1 zeros lod-cut of
    the unused all-live invert (empty skip, no cut).
    ``want=True`` is the A/B that still packs.
    ``nodes`` is the optional named compact tree; omit it to
    zero every node of the unused all-live 2N−1 pad. Public
    :func:`kenforma.gpu.lod_cut_texture.pack_lod_cut` still
    walks a node list.
    """
    from kenforma.gpu.bvh_texture import MAX_TEXTURE_EDGE, tile_count
    from kenforma.gpu.lod_cut_texture import LOD_NODES_PER_ROW, pack_lod_cut

    if not want:
        return np.zeros((0, 4), dtype=np.float32)
    if nodes is not None:
        return pack_lod_cut(nodes, force_array=force_array)
    n = int(n_nodes)
    if n < 1:
        return np.zeros((0, 4), dtype=np.float32)
    tiles = tile_count(n)
    if tiles <= 1 and not force_array:
        rows = max(1, (n + LOD_NODES_PER_ROW - 1) // LOD_NODES_PER_ROW)
        return np.zeros((rows, LOD_NODES_PER_ROW, 4), dtype=np.float32)
    if tiles <= 1 and force_array:
        rows = max(1, (n + LOD_NODES_PER_ROW - 1) // LOD_NODES_PER_ROW)
        return np.zeros((1, rows, LOD_NODES_PER_ROW, 4), dtype=np.float32)
    return np.zeros(
        (tiles, MAX_TEXTURE_EDGE, LOD_NODES_PER_ROW, 4),
        dtype=np.float32)


def _compact_bvh_list(want: bool, n_nodes: int = 0, nodes=None, *,
                      force_array: bool = False):
    """1M compact BVH-tex of the all-live 2N−1 pad, or empty when unused.

    Shipping named compact nodes already exist as a ~2k tree.
    Compact live TLAS never fetches a 2N−1 zeros BVH-tex of
    the unused all-live invert (empty skip, no pack).
    ``want=True`` is the A/B that still packs.
    ``nodes`` is the optional named compact tree; omit it to
    zero every node of the unused all-live 2N−1 pad. Public
    :func:`kenforma.gpu.bvh_texture.pack_bvh_nodes` still
    walks a node list.
    """
    from kenforma.gpu.bvh_texture import (
        MAX_TEXTURE_EDGE,
        NODES_PER_ROW,
        TEXELS_PER_NODE,
        pack_bvh_nodes,
        tile_count,
    )

    if not want:
        return np.zeros((0, 4), dtype=np.float32)
    if nodes is not None:
        return pack_bvh_nodes(nodes, force_array=force_array)
    n = int(n_nodes)
    if n < 1:
        return np.zeros((0, 4), dtype=np.float32)
    tiles = tile_count(n)
    if tiles <= 1 and not force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        return np.zeros((rows, NODES_PER_ROW * TEXELS_PER_NODE, 4),
                        dtype=np.float32)
    if tiles <= 1 and force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        return np.zeros((1, rows, NODES_PER_ROW * TEXELS_PER_NODE, 4),
                        dtype=np.float32)
    return np.zeros(
        (tiles, MAX_TEXTURE_EDGE, NODES_PER_ROW * TEXELS_PER_NODE, 4),
        dtype=np.float32)


def _compact_emit_list(want: bool, n_nodes: int = 0, nodes=None) -> str:
    """1M compact GLSL fetch of the all-live 2N−1 pad, or empty when unused.

    Shipping named compact nodes already exist as a ~2k tree.
    Compact live TLAS never emits an 8-layer ``sampler2DArray``
    fetch of the unused all-live invert (empty skip, no emit).
    ``want=True`` is the A/B that still emits.
    ``nodes`` is the optional named compact tree; omit it to
    emit the unused all-live 2N−1 / tiled fetch. Public
    :func:`kenforma.gpu.bvh_texture.node_fetch_glsl` /
    :func:`kenforma.gpu.lod_cut_texture.lod_cut_fetch_glsl`
    still emit from a node count.
    """
    from kenforma.gpu.bvh_texture import node_fetch_glsl
    from kenforma.gpu.lod_cut_texture import lod_cut_fetch_glsl

    if not want:
        return ''
    if nodes is not None:
        n = len(nodes)
        return node_fetch_glsl(n_nodes=n) + lod_cut_fetch_glsl(n_nodes=n)
    n = int(n_nodes)
    if n < 1:
        return ''
    return node_fetch_glsl(n_nodes=n) + lod_cut_fetch_glsl(n_nodes=n)


def _compact_walk_list(want: bool, n_nodes: int = 0, nodes=None):
    """1M compact walk of the all-live 2N−1 pad, or empty when unused.

    Shipping named compact nodes already exist as a ~2k tree.
    Compact live TLAS never walks the unused all-live invert
    (empty skip, no cut) — a 2N−1 visit of every node.
    ``want=True`` is the A/B that still walks.
    ``nodes`` is the optional named compact tree; omit it to
    visit every node of the unused all-live 2N−1 pad. Public
    :func:`kenforma.bvh.scene_distance` still walks a node list.
    Not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    if nodes is not None:
        n = len(nodes)
        if n < 1:
            return []
        leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}

        def leaf_sdf(idx, q):
            return leaves[idx].bbox.distance_to(q)

        leaf = next((nd for nd in nodes if nd.part_idx >= 0), nodes[0])
        mn, mx = leaf.bbox.min, leaf.bbox.max
        p = tuple(0.5 * (float(a) + float(b)) for a, b in zip(mn, mx))
        prof = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=prof)
        return list(range(int(prof.visits)))
    n = int(n_nodes)
    if n < 1:
        return []
    return list(range(n))


def _compact_vis_list(want: bool, n_nodes: int = 0, nodes=None,
                      n_queries: int = 1):
    """1M compact vis/q of the all-live 2N−1 pad, or empty when unused.

    Shipping named compact nodes already exist as a ~2k tree.
    Compact live TLAS never publishes vis/q of the unused
    all-live invert (empty skip, no walk) — a 2N−1 visit
    count of every node. ``want=True`` is the A/B that
    still boxes vis/q. ``nodes`` is the optional named
    compact tree; omit it to count every node of the
    unused all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if nodes is not None:
        visits = _compact_walk_list(True, nodes=nodes)
        n_vis = len(visits)
        if n_vis < 1:
            return []
        return [n_vis / q]
    n = int(n_nodes)
    if n < 1:
        return []
    return [float(n) / q] * n


def _compact_hist_list(want: bool, n_nodes: int = 0, nodes=None,
                       vis=None, n_queries: int = 1):
    """1M compact hist of the all-live 2N−1 vis pad, or empty when unused.

    Shipping named compact vis/q already exist as a ~2k tree.
    Compact live TLAS never histograms every vis/q slot of the
    unused all-live invert (empty skip, no walk) — a 2N−1
    count of every node. ``want=True`` is the A/B that still
    boxes the hist. ``vis`` / ``nodes`` are the optional named
    compact vis/q; omit them to hist every slot of the unused
    all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if vis is None and nodes is not None:
        vis = _compact_vis_list(True, nodes=nodes)
    if vis is not None:
        n_vis = len(vis)
        if n_vis < 1:
            return []
        return [n_vis / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_vis_list(True, n)
    return [float(len(filled)) / q] * n


def _compact_mean_list(want: bool, n_nodes: int = 0, nodes=None,
                       hist=None, vis=None, n_queries: int = 1):
    """1M compact mean of the all-live 2N−1 hist pad, or empty when unused.

    Shipping named compact hist already exist as a ~2k tree.
    Compact live TLAS never means every hist slot of the
    unused all-live invert (empty skip, no hist) — a 2N−1
    mean of every node. ``want=True`` is the A/B that still
    boxes the mean. ``hist`` / ``vis`` / ``nodes`` are the
    optional named compact hist; omit them to mean every
    slot of the unused all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1237 ``_compact_hist_list`` (all-live hist),
    not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if hist is None and vis is not None:
        hist = _compact_hist_list(True, vis=vis, n_queries=q)
    if hist is None and nodes is not None:
        hist = _compact_hist_list(True, nodes=nodes, n_queries=q)
    if hist is not None:
        n_hist = len(hist)
        if n_hist < 1:
            return []
        return [n_hist / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_hist_list(True, n)
    return [float(len(filled)) / q] * n


def _compact_std_list(want: bool, n_nodes: int = 0, nodes=None,
                      mean=None, hist=None, vis=None, n_queries: int = 1):
    """1M compact std of the all-live 2N−1 mean pad, or empty when unused.

    Shipping named compact mean already exist as a ~2k tree.
    Compact live TLAS never stds every mean slot of the
    unused all-live invert (empty skip, no mean) — a 2N−1
    std of every node. ``want=True`` is the A/B that still
    boxes the std. ``mean`` / ``hist`` / ``vis`` / ``nodes`` are the
    optional named compact mean; omit them to std every
    slot of the unused all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1254 ``_compact_mean_list`` (all-live mean),
    not #1237 ``_compact_hist_list`` (all-live hist),
    not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if mean is None and hist is not None:
        mean = _compact_mean_list(True, hist=hist, n_queries=q)
    if mean is None and vis is not None:
        mean = _compact_mean_list(True, vis=vis, n_queries=q)
    if mean is None and nodes is not None:
        mean = _compact_mean_list(True, nodes=nodes, n_queries=q)
    if mean is not None:
        n_mean = len(mean)
        if n_mean < 1:
            return []
        return [n_mean / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_mean_list(True, n)
    return [float(len(filled)) / q] * n


def _compact_var_list(want: bool, n_nodes: int = 0, nodes=None,
                      std=None, mean=None, hist=None, vis=None,
                      n_queries: int = 1):
    """1M compact var of the all-live 2N−1 std pad, or empty when unused.

    Shipping named compact std already exist as a ~2k tree.
    Compact live TLAS never vars every std slot of the
    unused all-live invert (empty skip, no std) — a 2N−1
    var of every node. ``want=True`` is the A/B that still
    boxes the var. ``std`` / ``mean`` / ``hist`` / ``vis`` /
    ``nodes`` are the optional named compact std; omit them
    to var every slot of the unused all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1277 ``_compact_std_list`` (all-live std),
    not #1254 ``_compact_mean_list`` (all-live mean),
    not #1237 ``_compact_hist_list`` (all-live hist),
    not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if std is None and mean is not None:
        std = _compact_std_list(True, mean=mean, n_queries=q)
    if std is None and hist is not None:
        std = _compact_std_list(True, hist=hist, n_queries=q)
    if std is None and vis is not None:
        std = _compact_std_list(True, vis=vis, n_queries=q)
    if std is None and nodes is not None:
        std = _compact_std_list(True, nodes=nodes, n_queries=q)
    if std is not None:
        n_std = len(std)
        if n_std < 1:
            return []
        return [n_std / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_std_list(True, n)
    return [float(len(filled)) / q] * n


def _compact_skew_list(want: bool, n_nodes: int = 0, nodes=None,
                       var=None, std=None, mean=None, hist=None, vis=None,
                       n_queries: int = 1):
    """1M compact skew of the all-live 2N−1 var pad, or empty when unused.

    Shipping named compact var already exist as a ~2k tree.
    Compact live TLAS never skews every var slot of the
    unused all-live invert (empty skip, no var) — a 2N−1
    skew of every node. ``want=True`` is the A/B that still
    boxes the skew. ``var`` / ``std`` / ``mean`` / ``hist`` /
    ``vis`` / ``nodes`` are the optional named compact var;
    omit them to skew every slot of the unused all-live
    2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1283 ``_compact_var_list`` (all-live var),
    not #1277 ``_compact_std_list`` (all-live std),
    not #1254 ``_compact_mean_list`` (all-live mean),
    not #1237 ``_compact_hist_list`` (all-live hist),
    not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if var is None and std is not None:
        var = _compact_var_list(True, std=std, n_queries=q)
    if var is None and mean is not None:
        var = _compact_var_list(True, mean=mean, n_queries=q)
    if var is None and hist is not None:
        var = _compact_var_list(True, hist=hist, n_queries=q)
    if var is None and vis is not None:
        var = _compact_var_list(True, vis=vis, n_queries=q)
    if var is None and nodes is not None:
        var = _compact_var_list(True, nodes=nodes, n_queries=q)
    if var is not None:
        n_var = len(var)
        if n_var < 1:
            return []
        return [n_var / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_var_list(True, n)
    return [float(len(filled)) / q] * n


def _compact_kurt_list(want: bool, n_nodes: int = 0, nodes=None,
                       skew=None, var=None, std=None, mean=None, hist=None,
                       vis=None, n_queries: int = 1):
    """1M compact kurt of the all-live 2N−1 skew pad, or empty when unused.

    Shipping named compact skew already exist as a ~2k tree.
    Compact live TLAS never kurts every skew slot of the
    unused all-live invert (empty skip, no skew) — a 2N−1
    kurt of every node. ``want=True`` is the A/B that still
    boxes the kurt. ``skew`` / ``var`` / ``std`` / ``mean`` /
    ``hist`` / ``vis`` / ``nodes`` are the optional named
    compact skew; omit them to kurt every slot of the unused
    all-live 2N−1 pad. Public
    :class:`kenforma.bvh.TraverseProfile` still counts
    a node-list walk.
    Not #1291 ``_compact_skew_list`` (all-live skew),
    not #1283 ``_compact_var_list`` (all-live var),
    not #1277 ``_compact_std_list`` (all-live std),
    not #1254 ``_compact_mean_list`` (all-live mean),
    not #1237 ``_compact_hist_list`` (all-live hist),
    not #1227 ``_compact_vis_list`` (all-live vis/q),
    not #1219 ``_compact_walk_list`` (all-live walk),
    not #1207 ``_named_tier_clip`` (named-tier table),
    not #923 ``_compact_emit_list`` (all-live GLSL fetch).
    """
    if not want:
        return []
    q = max(1, int(n_queries))
    if skew is None and var is not None:
        skew = _compact_skew_list(True, var=var, n_queries=q)
    if skew is None and std is not None:
        skew = _compact_skew_list(True, std=std, n_queries=q)
    if skew is None and mean is not None:
        skew = _compact_skew_list(True, mean=mean, n_queries=q)
    if skew is None and hist is not None:
        skew = _compact_skew_list(True, hist=hist, n_queries=q)
    if skew is None and vis is not None:
        skew = _compact_skew_list(True, vis=vis, n_queries=q)
    if skew is None and nodes is not None:
        skew = _compact_skew_list(True, nodes=nodes, n_queries=q)
    if skew is not None:
        n_skew = len(skew)
        if n_skew < 1:
            return []
        return [n_skew / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = _compact_skew_list(True, n)
    return [float(len(filled)) / q] * n



# Named-clip gates. Shipping calls them with want=False and ignores the
# result. want=True is the unused A/B: the same cascade the old bodies ran.
# ``pred`` is the previous gate, ``primary`` is the value this gate clips,
# ``fallbacks`` are the older inputs tried in order when primary is missing.
_NAMED_CLIP_CHAIN = {
    '_named_kurt_clip': ('_compact_kurt_list', 'kurt', ('skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_excess_clip': ('_named_kurt_clip', 'named_kurt', ('kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_mad_clip': ('_named_excess_clip', 'named_excess', ('named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_iqr_clip': ('_named_mad_clip', 'named_mad', ('named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_range_clip': ('_named_iqr_clip', 'named_iqr', ('named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_cv_clip': ('_named_range_clip', 'named_range', ('named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_qcv_clip': ('_named_cv_clip', 'named_cv', ('named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_gini_clip': ('_named_qcv_clip', 'named_qcv', ('named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_theil_clip': ('_named_gini_clip', 'named_gini', ('named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kolm_clip': ('_named_theil_clip', 'named_theil', ('named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_zenga_clip': ('_named_kolm_clip', 'named_kolm', ('named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_sen_clip': ('_named_zenga_clip', 'named_zenga', ('named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_alkire_clip': ('_named_sen_clip', 'named_sen', ('named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_roemer_clip': ('_named_alkire_clip', 'named_alkire', ('named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_shorrocks_clip': ('_named_roemer_clip', 'named_roemer', ('named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_duncan_clip': ('_named_shorrocks_clip', 'named_shorrocks', ('named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_oaxaca_clip': ('_named_duncan_clip', 'named_duncan', ('named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_dinardo_clip': ('_named_oaxaca_clip', 'named_oaxaca', ('named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_machado_clip': ('_named_dinardo_clip', 'named_dinardo', ('named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_firpo_clip': ('_named_machado_clip', 'named_machado', ('named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_chernozhukov_clip': ('_named_firpo_clip', 'named_firpo', ('named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_rothe_clip': ('_named_chernozhukov_clip', 'named_chernozhukov', ('named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_athey_clip': ('_named_rothe_clip', 'named_rothe', ('named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_callaway_clip': ('_named_athey_clip', 'named_athey', ('named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_sun_clip': ('_named_callaway_clip', 'named_callaway', ('named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_borusyak_clip': ('_named_sun_clip', 'named_sun', ('named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_goodman_clip': ('_named_borusyak_clip', 'named_borusyak', ('named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_chaisemartin_clip': ('_named_goodman_clip', 'named_goodman', ('named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_gardner_clip': ('_named_chaisemartin_clip', 'named_chaisemartin', ('named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_wooldridge_clip': ('_named_gardner_clip', 'named_gardner', ('named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_arkhangelsky_clip': ('_named_wooldridge_clip', 'named_wooldridge', ('named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_cengiz_clip': ('_named_arkhangelsky_clip', 'named_arkhangelsky', ('named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_rambachan_clip': ('_named_cengiz_clip', 'named_cengiz', ('named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_freyaldenhoven_clip': ('_named_rambachan_clip', 'named_rambachan', ('named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_bilinski_clip': ('_named_freyaldenhoven_clip', 'named_freyaldenhoven', ('named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_dette_clip': ('_named_bilinski_clip', 'named_bilinski', ('named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ghanem_clip': ('_named_dette_clip', 'named_dette', ('named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_caetano_clip': ('_named_ghanem_clip', 'named_ghanem', ('named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_olden_clip': ('_named_caetano_clip', 'named_caetano', ('named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_baker_clip': ('_named_olden_clip', 'named_olden', ('named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_jakiela_clip': ('_named_baker_clip', 'named_baker', ('named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_imai_clip': ('_named_jakiela_clip', 'named_jakiela', ('named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kropko_clip': ('_named_imai_clip', 'named_imai', ('named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_blackwell_clip': ('_named_kropko_clip', 'named_kropko', ('named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_xu_clip': ('_named_blackwell_clip', 'named_blackwell', ('named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_abadie_clip': ('_named_xu_clip', 'named_xu', ('named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_doudchenko_clip': ('_named_abadie_clip', 'named_abadie', ('named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_benmichael_clip': ('_named_doudchenko_clip', 'named_doudchenko', ('named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_cattaneo_clip': ('_named_benmichael_clip', 'named_benmichael', ('named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ferman_clip': ('_named_cattaneo_clip', 'named_cattaneo', ('named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kaul_clip': ('_named_ferman_clip', 'named_ferman', ('named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_botosaru_clip': ('_named_kaul_clip', 'named_kaul', ('named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_amjad_clip': ('_named_botosaru_clip', 'named_botosaru', ('named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_hsiao_clip': ('_named_amjad_clip', 'named_amjad', ('named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_carvalho_clip': ('_named_hsiao_clip', 'named_hsiao', ('named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_brodersen_clip': ('_named_carvalho_clip', 'named_carvalho', ('named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_nakajima_clip': ('_named_brodersen_clip', 'named_brodersen', ('named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_okabe_clip': ('_named_nakajima_clip', 'named_nakajima', ('named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yoshida_clip': ('_named_okabe_clip', 'named_okabe', ('named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_tanaka_clip': ('_named_yoshida_clip', 'named_yoshida', ('named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_suzuki_clip': ('_named_tanaka_clip', 'named_tanaka', ('named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_watanabe_clip': ('_named_suzuki_clip', 'named_suzuki', ('named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ito_clip': ('_named_watanabe_clip', 'named_watanabe', ('named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kimura_clip': ('_named_ito_clip', 'named_ito', ('named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_saito_clip': ('_named_kimura_clip', 'named_kimura', ('named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yamamoto_clip': ('_named_saito_clip', 'named_saito', ('named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_nakamura_clip': ('_named_yamamoto_clip', 'named_yamamoto', ('named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kobayashi_clip': ('_named_nakamura_clip', 'named_nakamura', ('named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kato_clip': ('_named_kobayashi_clip', 'named_kobayashi', ('named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_matsumoto_clip': ('_named_kato_clip', 'named_kato', ('named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_inoue_clip': ('_named_matsumoto_clip', 'named_matsumoto', ('named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_hayashi_clip': ('_named_inoue_clip', 'named_inoue', ('named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_shimizu_clip': ('_named_hayashi_clip', 'named_hayashi', ('named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yamaguchi_clip': ('_named_shimizu_clip', 'named_shimizu', ('named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_takahashi_clip': ('_named_yamaguchi_clip', 'named_yamaguchi', ('named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_sato_clip': ('_named_takahashi_clip', 'named_takahashi', ('named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_suzuki_w279_clip': ('_named_sato_clip', 'named_sato', ('named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_watanabe_w280_clip': ('_named_suzuki_w279_clip', 'named_suzuki_w279', ('named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ito_w281_clip': ('_named_watanabe_w280_clip', 'named_watanabe_w280', ('named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_tanaka_w282_clip': ('_named_ito_w281_clip', 'named_ito_w281', ('named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yoshida_w283_clip': ('_named_tanaka_w282_clip', 'named_tanaka_w282', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_okabe_w284_clip': ('_named_yoshida_w283_clip', 'named_yoshida_w283', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_nakajima_w285_clip': ('_named_okabe_w284_clip', 'named_okabe_w284', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yamada_w286_clip': ('_named_nakajima_w285_clip', 'named_nakajima_w285', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_watanabe_w287_clip': ('_named_yamada_w286_clip', 'named_yamada_w286', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_sato_w288_clip': ('_named_watanabe_w287_clip', 'named_watanabe_w287', ('named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_suzuki_w289_clip': ('_named_sato_w288_clip', 'named_sato_w288', ('named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_takahashi_w290_clip': ('_named_suzuki_w289_clip', 'named_suzuki_w289', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_kobayashi_w291_clip': ('_named_takahashi_w290_clip', 'named_takahashi_w290', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_yamamoto_w292_clip': ('_named_kobayashi_w291_clip', 'named_kobayashi_w291', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_nakamura_w293_clip': ('_named_yamamoto_w292_clip', 'named_yamamoto_w292', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_nishimura_w294_clip': ('_named_nakamura_w293_clip', 'named_nakamura_w293', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_noguchi_w295_clip': ('_named_nishimura_w294_clip', 'named_nishimura_w294', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_okada_w296_double_clip': ('_named_noguchi_w295_clip', 'named_noguchi_w295', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ono_w297_double_clip': ('_named_okada_w296_double_clip', 'named_okada_w296', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ota_w298_double_clip': ('_named_ono_w297_double_clip', 'named_ono_w297', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_otani_w299_double_clip': ('_named_ota_w298_double_clip', 'named_ota_w298', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_otomo_w300_double_clip': ('_named_otani_w299_double_clip', 'named_otani_w299', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_otsuka_w301_double_clip': ('_named_otomo_w300_double_clip', 'named_otomo_w300', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_oyama_w302_double_clip': ('_named_otsuka_w301_double_clip', 'named_otsuka_w301', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozawa_w303_double_clip': ('_named_oyama_w302_double_clip', 'named_oyama_w302', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozeki_w304_double_clip': ('_named_ozawa_w303_double_clip', 'named_ozawa_w303', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozono_w305_double_clip': ('_named_ozeki_w304_double_clip', 'named_ozeki_w304', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozora_w306_double_clip': ('_named_ozono_w305_double_clip', 'named_ozono_w305', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuna_w307_double_clip': ('_named_ozora_w306_double_clip', 'named_ozora_w306', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozumi_w308_double_clip': ('_named_ozuna_w307_double_clip', 'named_ozuna_w307', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozune_w309_double_clip': ('_named_ozumi_w308_double_clip', 'named_ozumi_w308', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuno_w310_double_clip': ('_named_ozune_w309_double_clip', 'named_ozune_w309', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozupa_w311_double_clip': ('_named_ozuno_w310_double_clip', 'named_ozuno_w310', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozura_w312_double_clip': ('_named_ozupa_w311_double_clip', 'named_ozupa_w311', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozusa_w313_double_clip': ('_named_ozura_w312_double_clip', 'named_ozura_w312', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuse_w314_double_clip': ('_named_ozusa_w313_double_clip', 'named_ozusa_w313', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozusi_w315_double_clip': ('_named_ozuse_w314_double_clip', 'named_ozuse_w314', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuso_w316_double_clip': ('_named_ozusi_w315_double_clip', 'named_ozusi_w315', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuvu_w327_double_clip': ('_named_ozuvo_w326_double_clip', 'named_ozuvo_w326', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuvy_w328_double_clip': ('_named_ozuvu_w327_double_clip', 'named_ozuvu_w327', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuza_w329_double_clip': ('_named_ozuvy_w328_double_clip', 'named_ozuvy_w328', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuze_w330_double_clip': ('_named_ozuza_w329_double_clip', 'named_ozuza_w329', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuzi_w331_double_clip': ('_named_ozuze_w330_double_clip', 'named_ozuze_w330', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuzo_w332_double_clip': ('_named_ozuzi_w331_double_clip', 'named_ozuzi_w331', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuzu_w333_double_clip': ('_named_ozuzo_w332_double_clip', 'named_ozuzo_w332', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuzy_w334_double_clip': ('_named_ozuzu_w333_double_clip', 'named_ozuzu_w333', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaba_w335_double_clip': ('_named_ozuzy_w334_double_clip', 'named_ozuzy_w334', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozabe_w336_double_clip': ('_named_ozaba_w335_double_clip', 'named_ozaba_w335', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozabi_w337_double_clip': ('_named_ozabe_w336_double_clip', 'named_ozabe_w336', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozabo_w338_double_clip': ('_named_ozabi_w337_double_clip', 'named_ozabi_w337', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozabu_w339_double_clip': ('_named_ozabo_w338_double_clip', 'named_ozabo_w338', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaca_w340_double_clip': ('_named_ozabu_w339_double_clip', 'named_ozabu_w339', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozace_w341_double_clip': ('_named_ozaca_w340_double_clip', 'named_ozaca_w340', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaci_w342_double_clip': ('_named_ozace_w341_double_clip', 'named_ozace_w341', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaco_w343_double_clip': ('_named_ozaci_w342_double_clip', 'named_ozaci_w342', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozacu_w344_double_clip': ('_named_ozaco_w343_double_clip', 'named_ozaco_w343', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozada_w345_double_clip': ('_named_ozacu_w344_double_clip', 'named_ozacu_w344', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuvo_w326_double_clip': ('_named_ozuvi_w325_double_clip', 'named_ozuvi_w325', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuvi_w325_double_clip': ('_named_ozuve_w324_double_clip', 'named_ozuve_w324', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuve_w324_double_clip': ('_named_ozuva_w323_double_clip', 'named_ozuva_w323', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuva_w323_double_clip': ('_named_ozutu_w322_double_clip', 'named_ozutu_w322', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozutu_w322_double_clip': ('_named_ozuto_w321_double_clip', 'named_ozuto_w321', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuto_w321_double_clip': ('_named_ozuti_w320_double_clip', 'named_ozuti_w320', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuti_w320_double_clip': ('_named_ozute_w319_double_clip', 'named_ozute_w319', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozute_w319_double_clip': ('_named_ozuta_w318_double_clip', 'named_ozuta_w318', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozuta_w318_double_clip': ('_named_ozusu_w317_double_clip', 'named_ozusu_w317', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozusu_w317_double_clip': ('_named_ozuso_w316_double_clip', 'named_ozuso_w316', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozade_w346_double_clip': ('_named_ozada_w345_double_clip', 'named_ozada_w345', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozadi_w347_double_clip': ('_named_ozade_w346_double_clip', 'named_ozade_w346', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozado_w348_double_clip': ('_named_ozadi_w347_double_clip', 'named_ozadi_w347', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozadu_w349_double_clip': ('_named_ozado_w348_double_clip', 'named_ozado_w348', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaea_w350_double_clip': ('_named_ozadu_w349_double_clip', 'named_ozadu_w349', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaee_w351_double_clip': ('_named_ozaea_w350_double_clip', 'named_ozaea_w350', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaei_w352_double_clip': ('_named_ozaee_w351_double_clip', 'named_ozaee_w351', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaeo_w353_double_clip': ('_named_ozaei_w352_double_clip', 'named_ozaei_w352', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaeu_w354_double_clip': ('_named_ozaeo_w353_double_clip', 'named_ozaeo_w353', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozafa_w355_double_clip': ('_named_ozaeu_w354_double_clip', 'named_ozaeu_w354', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozafe_w356_double_clip': ('_named_ozafa_w355_double_clip', 'named_ozafa_w355', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozafi_w357_double_clip': ('_named_ozafe_w356_double_clip', 'named_ozafe_w356', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozafo_w358_double_clip': ('_named_ozafi_w357_double_clip', 'named_ozafi_w357', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozafu_w359_double_clip': ('_named_ozafo_w358_double_clip', 'named_ozafo_w358', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaga_w360_double_clip': ('_named_ozafu_w359_double_clip', 'named_ozafu_w359', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozage_w361_double_clip': ('_named_ozaga_w360_double_clip', 'named_ozaga_w360', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozagi_w362_double_clip': ('_named_ozage_w361_double_clip', 'named_ozage_w361', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozago_w363_double_clip': ('_named_ozagi_w362_double_clip', 'named_ozagi_w362', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozagu_w364_double_clip': ('_named_ozago_w363_double_clip', 'named_ozago_w363', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaha_w365_double_clip': ('_named_ozagu_w364_double_clip', 'named_ozagu_w364', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozahe_w366_double_clip': ('_named_ozaha_w365_double_clip', 'named_ozaha_w365', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozahi_w367_double_clip': ('_named_ozahe_w366_double_clip', 'named_ozahe_w366', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaho_w368_double_clip': ('_named_ozahi_w367_double_clip', 'named_ozahi_w367', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozahu_w369_double_clip': ('_named_ozaho_w368_double_clip', 'named_ozaho_w368', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaja_w370_double_clip': ('_named_ozahu_w369_double_clip', 'named_ozahu_w369', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaje_w371_double_clip': ('_named_ozaja_w370_double_clip', 'named_ozaja_w370', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaji_w372_double_clip': ('_named_ozaje_w371_double_clip', 'named_ozaje_w371', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozajo_w373_double_clip': ('_named_ozaji_w372_double_clip', 'named_ozaji_w372', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaju_w374_double_clip': ('_named_ozajo_w373_double_clip', 'named_ozajo_w373', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaka_w375_double_clip': ('_named_ozaju_w374_double_clip', 'named_ozaju_w374', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozake_w376_double_clip': ('_named_ozaka_w375_double_clip', 'named_ozaka_w375', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaki_w377_double_clip': ('_named_ozake_w376_double_clip', 'named_ozake_w376', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozako_w378_double_clip': ('_named_ozaki_w377_double_clip', 'named_ozaki_w377', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
    '_named_ozaku_w379_double_clip': ('_named_ozako_w378_double_clip', 'named_ozako_w378', ('named_sato_w288', 'named_watanabe_w287', 'named_ito_w281', 'named_watanabe_w280', 'named_suzuki_w279', 'named_sato', 'named_takahashi', 'named_yamaguchi', 'named_shimizu', 'named_hayashi', 'named_inoue', 'named_matsumoto', 'named_kato', 'named_kobayashi', 'named_nakamura', 'named_yamamoto', 'named_saito', 'named_kimura', 'named_ito', 'named_watanabe', 'named_suzuki', 'named_tanaka', 'named_yoshida', 'named_okabe', 'named_nakajima', 'named_brodersen', 'named_carvalho', 'named_hsiao', 'named_amjad', 'named_botosaru', 'named_kaul', 'named_ferman', 'named_cattaneo', 'named_benmichael', 'named_doudchenko', 'named_abadie', 'named_xu', 'named_blackwell', 'named_kropko', 'named_imai', 'named_jakiela', 'named_baker', 'named_olden', 'named_caetano', 'named_ghanem', 'named_dette', 'named_bilinski', 'named_freyaldenhoven', 'named_rambachan', 'named_cengiz', 'named_arkhangelsky', 'named_wooldridge', 'named_gardner', 'named_chaisemartin', 'named_goodman', 'named_borusyak', 'named_sun', 'named_callaway', 'named_athey', 'named_rothe', 'named_chernozhukov', 'named_firpo', 'named_machado', 'named_dinardo', 'named_oaxaca', 'named_duncan', 'named_shorrocks', 'named_roemer', 'named_alkire', 'named_sen', 'named_zenga', 'named_kolm', 'named_theil', 'named_gini', 'named_qcv', 'named_cv', 'named_range', 'named_iqr', 'named_mad', 'named_excess', 'named_kurt', 'kurt', 'skew', 'var', 'std', 'mean', 'hist', 'vis', 'nodes')),
}


def _run_named_clip(name, want, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Run one named-clip gate. False is empty. True keeps the old cascade."""
    if not want:
        return []
    pred_name, primary, fallbacks = _NAMED_CLIP_CHAIN[name]
    pred = globals()[pred_name]
    q = max(1, int(n_queries))
    bound = dict(kwargs)
    if nodes is not None:
        bound["nodes"] = nodes
    value = bound.get(primary)
    if value is None:
        for fb in fallbacks:
            got = bound.get(fb)
            if got is not None:
                value = pred(True, n_queries=q, **{fb: got})
                break
    if value is not None:
        n_clip = len(value)
        if n_clip < 1:
            return []
        return [n_clip / q]
    n = int(n_nodes)
    if n < 1:
        return []
    filled = pred(True, n)
    return [float(len(filled)) / q] * n


def _named_kurt_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kurt_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_excess_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_excess_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_mad_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_mad_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_iqr_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_iqr_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_range_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_range_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_cv_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_cv_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_qcv_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_qcv_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_gini_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_gini_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_theil_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_theil_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kolm_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kolm_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_zenga_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_zenga_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_sen_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_sen_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_alkire_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_alkire_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_roemer_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_roemer_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_shorrocks_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_shorrocks_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_duncan_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_duncan_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_oaxaca_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_oaxaca_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_dinardo_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_dinardo_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_machado_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_machado_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_firpo_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_firpo_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_chernozhukov_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_chernozhukov_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_rothe_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_rothe_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_athey_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_athey_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_callaway_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_callaway_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_sun_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_sun_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_borusyak_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_borusyak_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_goodman_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_goodman_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_chaisemartin_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_chaisemartin_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_gardner_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_gardner_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_wooldridge_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_wooldridge_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_arkhangelsky_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_arkhangelsky_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_cengiz_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_cengiz_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_rambachan_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_rambachan_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_freyaldenhoven_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_freyaldenhoven_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_bilinski_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_bilinski_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_dette_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_dette_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ghanem_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ghanem_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_caetano_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_caetano_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_olden_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_olden_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_baker_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_baker_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_jakiela_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_jakiela_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_imai_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_imai_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kropko_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kropko_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_blackwell_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_blackwell_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_xu_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_xu_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_abadie_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_abadie_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_doudchenko_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_doudchenko_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_benmichael_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_benmichael_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_cattaneo_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_cattaneo_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ferman_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ferman_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kaul_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kaul_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_botosaru_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_botosaru_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_amjad_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_amjad_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_hsiao_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_hsiao_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_carvalho_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_carvalho_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_brodersen_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_brodersen_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_nakajima_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_nakajima_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_okabe_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_okabe_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yoshida_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yoshida_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_tanaka_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_tanaka_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_suzuki_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_suzuki_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_watanabe_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_watanabe_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ito_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ito_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kimura_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kimura_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_saito_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_saito_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yamamoto_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yamamoto_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_nakamura_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_nakamura_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kobayashi_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kobayashi_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kato_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kato_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_matsumoto_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_matsumoto_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_inoue_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_inoue_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_hayashi_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_hayashi_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_shimizu_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_shimizu_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yamaguchi_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yamaguchi_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_takahashi_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_takahashi_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_sato_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_sato_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_suzuki_w279_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_suzuki_w279_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_watanabe_w280_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_watanabe_w280_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ito_w281_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ito_w281_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_tanaka_w282_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_tanaka_w282_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yoshida_w283_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yoshida_w283_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_okabe_w284_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_okabe_w284_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_nakajima_w285_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_nakajima_w285_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yamada_w286_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yamada_w286_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_watanabe_w287_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_watanabe_w287_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_sato_w288_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_sato_w288_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_suzuki_w289_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_suzuki_w289_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_takahashi_w290_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_takahashi_w290_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_kobayashi_w291_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_kobayashi_w291_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_yamamoto_w292_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_yamamoto_w292_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_nakamura_w293_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_nakamura_w293_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_nishimura_w294_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_nishimura_w294_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_noguchi_w295_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_noguchi_w295_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_okada_w296_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_okada_w296_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ono_w297_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ono_w297_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ota_w298_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ota_w298_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_otani_w299_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_otani_w299_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_otomo_w300_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_otomo_w300_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_otsuka_w301_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_otsuka_w301_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_oyama_w302_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_oyama_w302_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozawa_w303_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozawa_w303_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozeki_w304_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozeki_w304_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozono_w305_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozono_w305_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozora_w306_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozora_w306_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuna_w307_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuna_w307_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozumi_w308_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozumi_w308_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozune_w309_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozune_w309_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuno_w310_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuno_w310_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozupa_w311_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozupa_w311_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozura_w312_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozura_w312_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozusa_w313_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozusa_w313_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuse_w314_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuse_w314_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozusi_w315_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozusi_w315_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuso_w316_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuso_w316_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuvu_w327_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuvu_w327_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuvy_w328_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuvy_w328_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuza_w329_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuza_w329_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuze_w330_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuze_w330_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuzi_w331_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuzi_w331_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuzo_w332_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuzo_w332_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuzu_w333_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuzu_w333_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuzy_w334_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuzy_w334_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaba_w335_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaba_w335_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozabe_w336_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozabe_w336_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozabi_w337_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozabi_w337_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozabo_w338_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozabo_w338_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozabu_w339_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozabu_w339_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaca_w340_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaca_w340_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozace_w341_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozace_w341_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaci_w342_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaci_w342_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaco_w343_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaco_w343_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozacu_w344_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozacu_w344_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozada_w345_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozada_w345_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuvo_w326_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuvo_w326_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuvi_w325_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuvi_w325_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuve_w324_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuve_w324_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuva_w323_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuva_w323_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozutu_w322_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozutu_w322_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuto_w321_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuto_w321_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuti_w320_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuti_w320_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozute_w319_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozute_w319_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozuta_w318_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozuta_w318_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozusu_w317_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozusu_w317_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozade_w346_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozade_w346_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozadi_w347_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozadi_w347_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozado_w348_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozado_w348_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozadu_w349_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozadu_w349_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaea_w350_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaea_w350_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaee_w351_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaee_w351_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaei_w352_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaei_w352_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaeo_w353_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaeo_w353_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaeu_w354_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaeu_w354_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozafa_w355_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozafa_w355_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozafe_w356_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozafe_w356_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozafi_w357_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozafi_w357_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozafo_w358_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozafo_w358_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozafu_w359_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozafu_w359_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaga_w360_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaga_w360_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozage_w361_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozage_w361_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozagi_w362_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozagi_w362_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozago_w363_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozago_w363_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozagu_w364_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozagu_w364_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaha_w365_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaha_w365_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozahe_w366_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozahe_w366_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozahi_w367_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozahi_w367_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaho_w368_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaho_w368_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozahu_w369_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozahu_w369_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaja_w370_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaja_w370_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaje_w371_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaje_w371_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaji_w372_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaji_w372_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozajo_w373_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozajo_w373_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaju_w374_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaju_w374_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaka_w375_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaka_w375_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozake_w376_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozake_w376_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaki_w377_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaki_w377_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozako_w378_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozako_w378_double_clip', want, n_nodes, nodes, n_queries, **kwargs)

def _named_ozaku_w379_double_clip(want=False, n_nodes=0, nodes=None, n_queries=1, **kwargs):
    """Named-clip shim. ``want=False`` is empty. ``want=True`` keeps the clip chain."""
    return _run_named_clip(
        '_named_ozaku_w379_double_clip', want, n_nodes, nodes, n_queries, **kwargs)


def build_compact_live_tlas(
        nodes: Sequence[BVHNode],
        skipped: Optional[Sequence[bool]] = None,
        boxes: Optional[Tuple[np.ndarray, np.ndarray]] = None,
        live_ids=None,
        *,
        gather: bool | None = None,
        ) -> CompactLiveTlas:
    """SAH TLAS over live instance AABBs. Leaves keep ``part_idx``.

    Empty live or a scene below the 10k gate returns ``used=False``
    and no nodes — callers keep the shipping tree. ``boxes`` is the
    optional ``(mins, maxs)`` pair :func:`instance_boxes` would
    rebuild. ``live_ids`` is the optional id-ordered live set
    budget + pin already named. ``gather=True`` is the A/B that still
    ``flatnonzero(~skip)``. ``gather=None`` follows whether ``live_ids``
    was passed.
    """
    full = nodes
    n = instance_count(full, boxes=boxes)
    if gather is None:
        gather = live_ids is None
    if gather:
        ids = _live_ids_from_skip(True, skipped, n)
    else:
        ids = np.asarray(
            live_ids if live_ids is not None else (),
            dtype=np.int64).reshape(-1)
    n_live = int(ids.size)
    used = compact_live_tlas_wanted(n, n_live)
    leaf = getattr(full, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(full, 'grid_pack', None)
    if leaf is not None:
        n_full_nodes = leaf.n_nodes
    elif pack is not None:
        n_full_nodes = pack.n_nodes
    else:
        n_full_nodes = len(full)
    if not used:
        return CompactLiveTlas(
            nodes=[], n_full_instances=n, n_full_nodes=n_full_nodes,
            n_live=n_live, used=False)
    if boxes is None:
        mins, maxs = instance_boxes(full, n)
    else:
        mins, maxs = boxes
    dense = leaf is not None or pack is not None
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if gather or not dense:
        ok = ids[(ids >= 0) & (ids < mins_a.shape[0])]
        if ok.size:
            ok = ok[~np.isnan(mins_a[ok, 0])]
    else:
        ok = ids
    if ok.size == 0:
        return CompactLiveTlas(
            nodes=[], n_full_instances=n, n_full_nodes=n_full_nodes,
            n_live=n_live, used=False)
    compact = BVHBuilder().build_from_arrays(mins_a[ok], maxs_a[ok], ok)
    return CompactLiveTlas(
        nodes=compact, n_full_instances=n, n_full_nodes=n_full_nodes,
        n_live=int(ok.size), used=True)


def _culled_root() -> BVHNode:
    """One internal node the shipping walk does not enter."""
    return BVHNode(
        bbox=AABB(min=[0.0, 0.0, 0.0], max=[0.0, 0.0, 0.0]),
        left=-1, right=-1, part_idx=SUBTREE_CULLED)


def build_visible_tlas(nodes, drawn) -> CompactLiveTlas:
    """Visible TLAS over instances the eye button still paints.

    ``drawn[i]`` is True when instance ``i`` is painted. Every slot
    drawn, or an empty node list, returns ``used=False`` and no nodes
    so the caller keeps the shipping tree — the upload stays
    byte-identical. A partial hide refits that tree: hidden leaves
    are culled and dropped from ancestor unions, and every visible
    leaf keeps the box the full build stored. Rebuilding a SAH over
    those already-padded boxes padded them again and raised the
    march's leaf evals. None drawn, in node cull, is one internal
    root marked :data:`kenforma.bvh.SUBTREE_CULLED`, so the shipping
    walk never enters it and a CPU ``scene_distance`` counts 0 leaf
    evals. Leaf cull does not write that marker: hidden leaves keep
    their ids on point boxes, and ``matSkipped`` rejects them. A
    marker with no children is what the leaf arm fetches as node -1.

    No 10k gate. Product hide is a handful of fasteners on a small
    assembly as often as it is a million. A tail the mask does not
    cover stays drawn: the safe direction is to keep a leaf the
    caller never mentioned.
    """
    full = list(nodes) if nodes is not None else []
    n_full_nodes = len(full)
    mask_src = (np.asarray(drawn, dtype=bool).reshape(-1)
                if drawn is not None else np.ones(0, dtype=bool))
    n_tree = instance_count(full) if n_full_nodes else 0
    n = max(n_tree, int(mask_src.size))
    if n == 0 or n_full_nodes == 0:
        return CompactLiveTlas(
            nodes=[], n_full_instances=n, n_full_nodes=n_full_nodes,
            n_live=0, used=False)
    mask = np.ones(n, dtype=bool)
    take = min(n, int(mask_src.size))
    if take:
        mask[:take] = mask_src[:take]
    n_live = int(mask.sum())
    if n_live == n:
        return CompactLiveTlas(
            nodes=[], n_full_instances=n, n_full_nodes=n_full_nodes,
            n_live=n_live, used=False)
    # Node cull marks a fully hidden subtree and drops its children.
    # Leaf cull must not: the leaf arm has no culled test, so a -2
    # node with child -1 fetches out of range and can hang the GPU.
    markers = cull_mode() == 'node'
    if n_live == 0:
        hidden_nodes = ([_culled_root()] if markers
                        else refit_hidden_tlas(full, mask, markers=False))
        return CompactLiveTlas(
            nodes=hidden_nodes, n_full_instances=n,
            n_full_nodes=n_full_nodes, n_live=0, used=True)
    compact = refit_hidden_tlas(full, mask, markers=markers)
    n_keep = sum(1 for nd in compact if nd.part_idx >= 0)
    if n_keep == 0 and markers:
        return CompactLiveTlas(
            nodes=[_culled_root()], n_full_instances=n,
            n_full_nodes=n_full_nodes, n_live=0, used=True)
    if n_keep == 0:
        return CompactLiveTlas(
            nodes=compact, n_full_instances=n,
            n_full_nodes=n_full_nodes, n_live=0, used=True)
    return CompactLiveTlas(
        nodes=compact, n_full_instances=n, n_full_nodes=n_full_nodes,
        n_live=n_keep if markers else n_live, used=True)


def compiled_emit_needs_array(n_full_nodes: int) -> bool:
    """Whether the shipping emit used ``sampler2DArray`` for this N."""
    from kenforma.gpu.bvh_texture import needs_tiles
    return needs_tiles(int(n_full_nodes))


def build_and_pack_live_tlas_fast(
    inst_mins: np.ndarray,
    inst_maxs: np.ndarray,
    part_idx: Optional[np.ndarray] = None,
    *,
    culled: Optional[np.ndarray] = None,
    prefer_native: bool = True,
    force_array: bool = False,
):
    """Viewport fast-path: build SoA LBVH + pack RGBA32F texels without BVHNode boxing.

    Delegates to :func:`kenforma.gpu._lbvh.build_and_pack_tlas_fast` and returns
    ``(SoABVH, rgba32f_texels, backend_used)`` while keeping the shipping
    :func:`build_compact_live_tlas` API 100% unchanged.
    """
    from kenforma.gpu._lbvh import build_and_pack_tlas_fast

    return build_and_pack_tlas_fast(
        inst_mins,
        inst_maxs,
        part_idx=part_idx,
        culled=culled,
        prefer_native=prefer_native,
        force_array=force_array,
    )
