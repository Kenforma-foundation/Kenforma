"""Leaf lattice gate helpers (part B) extracted from first_paint_lod."""
from __future__ import annotations

import numpy as np


def _leaf_farea_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx*sy) / (sy*sz) / (sz*sx) copies. Uniform
    (2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M face-area pad. ``want=True``
    is the A/B that still allocates them. Not the #1015 face-diagonal
    3-column list and not the #997 summed surface-area 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx * sy, sy * sz, sz * sx]


def _leaf_fperi_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid face-perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2*(sx + sy) / 2*(sy + sz) / 2*(sz + sx) copies.
    Uniform 4*(2*half) already exists as a scalar — compact live
    TLAS / lattice PVS / pick never fetch a 1M face-perimeter
    pad. ``want=True`` is the A/B that still allocates them. Not
    the #1021 face-area 3-column list and not the #1010 summed
    box-perimeter 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 4.0 * two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [2.0 * (sx + sy), 2.0 * (sy + sz), 2.0 * (sz + sx)]


def _leaf_fasp_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid face-aspect temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sx/sy) / (sy/sz) / (sz/sx) copies. Uniform
    1 already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M face-aspect pad. ``want=True``
    is the A/B that still allocates them. Not the #1027
    face-perimeter 3-column list and not the #1021 face-area
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sx / sy, sy / sz, sz / sx]


def _leaf_iasp_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-face-aspect temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance (sy/sx) / (sz/sy) / (sx/sz) copies. Uniform
    1 already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-aspect pad. ``want=True``
    is the A/B that still allocates them. Not the #1033
    face-aspect 3-column list and not the #1027 face-perimeter
    3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, two_h / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [sy / sx, sz / sy, sx / sz]


def _leaf_ifperi_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-perimeter temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(2*(sx + sy)) / 1/(2*(sy + sz)) /
    1/(2*(sz + sx)) copies. Uniform 1/(4*(2*half))
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-perimeter pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1039 inverse-face-aspect 3-column list and not the #1027
    face-perimeter 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (4.0 * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        1.0 / (2.0 * (sx + sy)),
        1.0 / (2.0 * (sy + sz)),
        1.0 / (2.0 * (sz + sx)),
    ]


def _leaf_ifarea_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-area temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(sx*sy) / 1/(sy*sz) / 1/(sz*sx) copies. Uniform
    1/(2*half)^2 already exists as a scalar — compact live TLAS /
    lattice PVS / pick never fetch a 1M inverse-face-area pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1045 inverse-face-perimeter 3-column list and not the #1021
    face-area 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (two_h * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (sx * sy), 1.0 / (sy * sz), 1.0 / (sz * sx)]


def _leaf_ifdiag_list(want: bool, mins=None, maxs=None, n: int = 0,
                      half: float = 0.05):
    """1M cheap-grid inverse-face-diagonal temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/sqrt(sx*sx + sy*sy) / 1/sqrt(sy*sy + sz*sz) /
    1/sqrt(sz*sz + sx*sx) copies. Uniform 1/(sqrt(2)*(2*half))
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-face-diagonal pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1050 inverse-face-area 3-column list and not the #1015
    face-diagonal 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (np.sqrt(2.0) * two_h), dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [
        1.0 / np.sqrt(sx * sx + sy * sy),
        1.0 / np.sqrt(sy * sy + sz * sz),
        1.0 / np.sqrt(sz * sz + sx * sx),
    ]


def _leaf_ispan_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-span temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/sx / 1/sy / 1/sz copies. Uniform 1/(2*half)
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-span pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1058 inverse-face-diagonal 3-column list and not the #986
    span / extent 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / two_h, dtype=np.float64)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / sx, 1.0 / sy, 1.0 / sz]


def _leaf_ivol_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-volume temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/(sx*sy*sz) copies. Uniform 1/(2*half)^3
    already exists as a scalar — compact live TLAS / lattice
    PVS / pick never fetch a 1M inverse-volume pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1064 inverse-span 3-column list and not the #992
    volume 1-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        two_h = 2.0 * float(half)
        col = np.full(n, 1.0 / (two_h * two_h * two_h), dtype=np.float64)
        return [col]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    sx = maxs_a[:, 0] - mins_a[:, 0]
    sy = maxs_a[:, 1] - mins_a[:, 1]
    sz = maxs_a[:, 2] - mins_a[:, 2]
    return [1.0 / (sx * sy * sz)]


def _leaf_imid_list(want: bool, mins=None, maxs=None, n: int = 0,
                    half: float = 0.05):
    """1M cheap-grid inverse-mid temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 2/(mins+maxs) inverse-midpoint copies. Compact
    live TLAS / lattice PVS / pick never fetch a 1M inverse-mid
    pad — pick centres one live id. ``want=True`` is the A/B that
    still allocates them. Not the #1068 inverse-volume 1-column
    list and not the #981 midpoint 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 2.0 / (np.arange(n, dtype=np.float64) + 1.0)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    # Origin-centred cheap-grid cubes have mid=0; unused A/B
    # inverse-mid is then inf. Shipping never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            2.0 / (mins_a[:, 0] + maxs_a[:, 0]),
            2.0 / (mins_a[:, 1] + maxs_a[:, 1]),
            2.0 / (mins_a[:, 2] + maxs_a[:, 2]),
        ]


def _leaf_imaxs_list(want: bool, mins=None, maxs=None, n: int = 0,
                     half: float = 0.05):
    """1M cheap-grid inverse-maxs temps, or empty when unused.

    Shipping already wrote named mins/maxs and skips these unused
    per-instance 1/maxs inverse-max copies. Compact live TLAS /
    lattice PVS / pick never fetch a 1M inverse-maxs pad.
    ``want=True`` is the A/B that still allocates them. Not the
    #1075 inverse-mid 3-column list and not the #973
    maxs add 3-column list.
    """
    if not want:
        return []
    if mins is None or maxs is None:
        n = int(n)
        if n < 1:
            return []
        col = 1.0 / (np.arange(n, dtype=np.float64) + 1.0)
        return [col, col + 0.0, col + 0.0]
    mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
    maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
    if int(mins_a.shape[0]) < 1 or int(maxs_a.shape[0]) < 1:
        return []
    # Origin-centred cheap-grid cubes can have maxs=0 on an
    # axis; unused A/B inverse-maxs is then inf. Shipping
    # never keeps this pad.
    with np.errstate(divide='ignore', invalid='ignore'):
        return [
            1.0 / maxs_a[:, 0],
            1.0 / maxs_a[:, 1],
            1.0 / maxs_a[:, 2],
        ]


__all__ = [
    '_leaf_farea_list',
    '_leaf_fperi_list',
    '_leaf_fasp_list',
    '_leaf_iasp_list',
    '_leaf_ifperi_list',
    '_leaf_ifarea_list',
    '_leaf_ifdiag_list',
    '_leaf_ispan_list',
    '_leaf_ivol_list',
    '_leaf_imid_list',
    '_leaf_imaxs_list',
]
