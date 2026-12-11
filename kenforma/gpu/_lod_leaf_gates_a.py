"""Leaf lattice gate helpers (part A) extracted from first_paint_lod."""
from __future__ import annotations

import numpy as np

from kenforma.gpu.pvs_lod import cheap_grid_side


def _leaf_xyz_list(want: bool, n: int = 0, side: int = 0,
                   pitch: float = 0.35, half: float = 0.05):
    """1M cheap-grid xyz / centre temps, or empty when unused.

    Shipping writes mins/maxs directly and skips these unused
    k/ii/jj/mm/cx/cy/cz columns. Compact live TLAS never
    fetches lattice centres. ``want=True`` is the A/B that
    still allocates them.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    k = np.arange(n, dtype=np.float64)
    ii = np.mod(k, side)
    jj = np.mod(np.floor_divide(k, side), side)
    mm = np.floor_divide(k, side * side)
    mid = side / 2.0
    p = float(pitch)
    cx = (ii - mid) * p
    cy = (jj - mid) * p
    cz = (mm - mid) * p
    return [k, ii, jj, mm, cx, cy, cz]


def _leaf_ijm_list(want: bool, n: int = 0, side: int = 0):
    """1M cheap-grid ijm index temps, or empty when unused.

    Shipping tiles 1D lattice axes and skips these unused
    ii/jj/mm columns. Compact live TLAS never fetches a 1M
    index pad. ``want=True`` is the A/B that still allocates
    them. Not the #949 xyz / centre 7-column list.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    k = np.arange(n, dtype=np.float64)
    ii = np.mod(k, side)
    jj = np.mod(np.floor_divide(k, side), side)
    mm = np.floor_divide(k, side * side)
    return [ii, jj, mm]


def _leaf_tile_list(want: bool, n: int = 0, side: int = 0,
                    pitch: float = 0.35, half: float = 0.05):
    """1M cheap-grid tile / repeat temps, or empty when unused.

    Shipping writes mins via strided 1D-axis broadcast and skips
    these unused tiled x/y/z copies. Compact live TLAS never
    fetches a 1M tile pad. ``want=True`` is the A/B that still
    allocates them. Not the #963 ijm index 3-column list.
    """
    if not want:
        return []
    n = int(n)
    if n < 1:
        return []
    side = int(side) if int(side) else cheap_grid_side(n)
    mid = side / 2.0
    p = float(pitch)
    h = float(half)
    axis = (np.arange(side, dtype=np.float64) - mid) * p - h
    tiled_x = np.tile(axis, (n + side - 1) // side)[:n]
    y_plane = np.repeat(axis, side)
    tiled_y = np.tile(y_plane, (n + y_plane.size - 1) // y_plane.size)[:n]
    mm_n = (n + side * side - 1) // (side * side)
    z_axis = (np.arange(mm_n, dtype=np.float64) - mid) * p - h
    tiled_z = np.repeat(z_axis, side * side)[:n]
    return [tiled_x, tiled_y, tiled_z]


def _leaf_maxs_list(want: bool, mins=None, half: float = 0.05, n: int = 0):
    """1M cheap-grid maxs add temps, or empty when unused.

    Shipping writes maxs via in-place add of named 2*half and skips
    these unused per-column mins+2h copies. Compact live TLAS never
    fetches a 1M maxs-add pad. ``want=True`` is the A/B that still
    allocates them. Not the #969 tile / repeat 3-column list.
    """
    if not want:
        return []
    two_h = 2.0 * float(half)
    if mins is None:
        n = int(n)
        if n < 1:
            return []
        col = np.arange(n, dtype=np.float64) + two_h
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1:
        return []
    return [mins_a[:, 0] + two_h, mins_a[:, 1] + two_h, mins_a[:, 2] + two_h]


def _leaf_mid_list(want: bool, mins=None, maxs=None, n: int = 0):
    """1M cheap-grid midpoint / centre-add temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-column (mins+maxs)/2 copies. Compact live TLAS / lattice
    PVS never fetch a 1M midpoint pad — pick centres one live id.
    ``want=True`` is the A/B that still allocates them. Not the
    #949 xyz / centre 7-column list and not the #973 maxs add
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 0.5 * np.arange(n, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    return [
        0.5 * (mins_a[:, 0] + maxs_a[:, 0]),
        0.5 * (mins_a[:, 1] + maxs_a[:, 1]),
        0.5 * (mins_a[:, 2] + maxs_a[:, 2]),
    ]


def _leaf_span_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid span / extent temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-column (maxs-mins) copies. Uniform 2*half already exists
    as a scalar — compact live TLAS / lattice PVS / pick never
    fetch a 1M span pad. ``_origin_span`` is the 3-float root
    span, not 1M per-instance extents. ``want=True`` is the A/B
    that still allocates them. Not the #981 midpoint 3-column
    list and not the #973 maxs add 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = np.full(n, 2.0 * float(half), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    return [
        maxs_a[:, 0] - mins_a[:, 0],
        maxs_a[:, 1] - mins_a[:, 1],
        maxs_a[:, 2] - mins_a[:, 2],
    ]


def _leaf_vol_list(want: bool, mins=None, maxs=None, n: int = 0,
                   half: float = 0.05):
    """1M cheap-grid volume temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx*sy*sz) copies. Uniform (2*half)^3 already
    exists as a scalar — compact live TLAS / lattice PVS / pick
    never fetch a 1M volume pad. ``want=True`` is the A/B that
    still allocates them. Not the #986 span 3-column list and
    not the #981 midpoint 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h * two_h * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx * sy * sz]


def _leaf_area_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid surface-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2*(sx*sy + sy*sz + sz*sx) copies. Uniform
    6*(2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M area pad. ``want=True`` is
    the A/B that still allocates them. Not the #992 volume
    1-column list and not the #986 span 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 6.0 * two_h * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [2.0 * (sx * sy + sy * sz + sz * sx)]


def _leaf_diag_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid space-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance sqrt(sx*sx + sy*sy + sz*sz) copies. Uniform
    sqrt(3)*(2*half) already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M diagonal pad. ``want=True`` is
    the A/B that still allocates them. Not the #997 area
    1-column list and not the #992 volume 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, np.sqrt(3.0) * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [np.sqrt(sx * sx + sy * sy + sz * sz)]


def _leaf_peri_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 4*(sx + sy + sz) copies. Uniform 12*(2*half)
    already exists as a scalar — compact live TLAS / lattice PVS /
    pick never fetch a 1M perimeter pad. ``want=True`` is the A/B
    that still allocates them. Not the #1002 space-diagonal
    1-column list and not the #997 surface-area 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 12.0 * two_h, dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [4.0 * (sx + sy + sz)]


def _leaf_fdiag_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance sqrt(sx*sx + sy*sy) / sqrt(sy*sy + sz*sz) /
    sqrt(sz*sz + sx*sx) copies. Uniform sqrt(2)*(2*half)
    already exists as a scalar — compact live TLAS / lattice PVS /
    pick never fetch a 1M face-diagonal pad. ``want=True`` is the A/B
    that still allocates them. Not the #1010 perimeter
    1-column list and not the #1002 space-diagonal 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, np.sqrt(2.0) * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        np.sqrt(sx * sx + sy * sy),
        np.sqrt(sy * sy + sz * sz),
        np.sqrt(sz * sz + sx * sx),
    ]


__all__ = [
    '_leaf_xyz_list',
    '_leaf_ijm_list',
    '_leaf_tile_list',
    '_leaf_maxs_list',
    '_leaf_mid_list',
    '_leaf_span_list',
    '_leaf_vol_list',
    '_leaf_area_list',
    '_leaf_diag_list',
    '_leaf_peri_list',
    '_leaf_fdiag_list',
]
