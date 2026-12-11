"""Data types and handles for first-paint LOD grid and leaf packs.

Extracted from :mod:`kenforma.gpu.first_paint_lod` to keep the main LOD module
compact and well-scoped. All public symbols are re-exported from
``kenforma.gpu.first_paint_lod``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np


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
        from kenforma.gpu import first_paint_lod as _fpl

        return _fpl._complete_binary_n_nodes(self.n_instances)

    @property
    def side(self) -> int:
        from kenforma.gpu import first_paint_lod as _fpl

        return _fpl.cheap_grid_side(self.n_instances)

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


__all__ = [
    'FirstPaintGridHandle',
    'FirstPaintGridNodes',
    'FirstPaintGridPack',
    'FirstPaintLeafPack',
    'FirstPaintLodReport',
]
