"""Leaf lattice gate helpers (part C) extracted from first_paint_lod."""
from __future__ import annotations

import numpy as np

from kenforma.gpu._lod_leaf_gates_a import _leaf_tile_list, _leaf_xyz_list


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


__all__ = [
    '_leaf_itile_list',
    '_leaf_iroot_list',
    '_leaf_ixyz_list',
    '_leaf_iarea_list',
    '_leaf_idiag_list',
    '_leaf_iperi_list',
    '_leaf_root_list',
    '_leaf_root_from_lattice',
]
