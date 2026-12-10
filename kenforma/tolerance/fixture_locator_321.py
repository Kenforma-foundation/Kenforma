"""Tolerance v8: 3-2-1 Kinematic Fixture-Locator Sensitivity & Pin-Clearance Propagation.

Pure Python + NumPy module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_fixture_321` — exact 6x6 rigid-body kinematic Jacobian ``J``
   mapping 6 locator tolerances / pin clearances to 6-DOF part pose errors
   ``(dx, dy, dz, rx, ry, rz)`` and 3D feature position worst-case / RSS errors
   at arbitrary target coordinates, with variance-contribution Pareto.
2. :func:`build_round_diamond_pin_fixture` — convenience 3-2-1 datum builder
   (3 primary Z-pads + 1 round datum pin + 1 diamond datum pin) converting
   diametral hole/pin clearances into kinematic constraints.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np
from pint import Quantity

from kenforma.units import mm

__all__ = [
    'FixtureLocatorSpec',
    'FeatureTargetSpec',
    'FeatureErrorResult',
    'Fixture321Result',
    'analyze_fixture_321',
    'build_round_diamond_pin_fixture',
]

VALID_DATUM_TIERS = ('primary', 'secondary', 'tertiary')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 0.02 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_vec3(val: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(val, (tuple, list, np.ndarray)) or len(val) != 3:
        raise ValueError(f'{name} must be a 3-element vector.')
    out: list[float] = []
    for c in val:
        if isinstance(c, Quantity):
            if not c.check('[length]'):
                raise TypeError(f'{name} Quantity element must have [length] dimensionality.')
            v = float(c.to('mm').magnitude)
        elif isinstance(c, bool) or not isinstance(c, (int, float, np.floating, np.integer)):
            raise TypeError(f'{name} elements must be real numbers or length Quantities.')
        else:
            v = float(c)
        if not math.isfinite(v):
            raise ValueError(f'{name} elements must be finite.')
        out.append(v)
    return (out[0], out[1], out[2])


@dataclass(frozen=True)
class FixtureLocatorSpec:
    """One kinematic point-contact locator (pad, stop, or pin DOF) in a 3-2-1 fixture."""

    name: str
    position_mm: tuple[Any, Any, Any]
    normal: tuple[float, float, float]
    tolerance: Any
    datum_tier: str = 'primary'

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        if self.datum_tier not in VALID_DATUM_TIERS:
            raise ValueError(f'datum_tier must be one of {VALID_DATUM_TIERS}, got {self.datum_tier!r}.')
        _req_vec3(self.position_mm, 'position_mm')
        n = _req_vec3(self.normal, 'normal')
        if math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) <= 1e-9:
            raise ValueError(f'Locator {self.name!r} normal must be non-zero.')
        _req_len_mm(self.tolerance, 'tolerance', allow_zero=True)

    @property
    def pos_xyz_mm(self) -> tuple[float, float, float]:
        return _req_vec3(self.position_mm, 'position_mm')

    @property
    def unit_normal(self) -> tuple[float, float, float]:
        nx, ny, nz = _req_vec3(self.normal, 'normal')
        mag = math.sqrt(nx * nx + ny * ny + nz * nz)
        return (nx / mag, ny / mag, nz / mag)

    @property
    def tolerance_mm(self) -> float:
        return _req_len_mm(self.tolerance, 'tolerance', allow_zero=True)


@dataclass(frozen=True)
class FeatureTargetSpec:
    """3D target feature coordinate whose induced positioning error is evaluated."""

    name: str
    position_mm: tuple[Any, Any, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        _req_vec3(self.position_mm, 'position_mm')

    @property
    def pos_xyz_mm(self) -> tuple[float, float, float]:
        return _req_vec3(self.position_mm, 'position_mm')


@dataclass(frozen=True)
class FeatureErrorResult:
    """Propagated worst-case & RSS 3D positioning error at one target feature."""

    name: str
    position_mm: tuple[float, float, float]
    wc_xyz_mm: tuple[float, float, float]
    rss_xyz_mm: tuple[float, float, float]
    wc_3d_mm: float
    rss_3d_mm: float
    variance_pareto_pct: tuple[tuple[str, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'position_mm': [round(v, 4) for v in self.position_mm],
            'wc_xyz_mm': [round(v, 6) for v in self.wc_xyz_mm],
            'rss_xyz_mm': [round(v, 6) for v in self.rss_xyz_mm],
            'wc_3d_mm': round(self.wc_3d_mm, 6),
            'rss_3d_mm': round(self.rss_3d_mm, 6),
            'variance_pareto_pct': [[n, round(p, 4)] for n, p in self.variance_pareto_pct],
        }


@dataclass(frozen=True)
class Fixture321Result:
    """6-DOF pose error sensitivity, condition number, and target feature errors."""

    locator_names: tuple[str, ...]
    condition_number: float
    pose_jacobian: tuple[tuple[float, ...], ...]
    pose_wc_translation_mm: tuple[float, float, float]
    pose_rss_translation_mm: tuple[float, float, float]
    pose_wc_rotation_mrad: tuple[float, float, float]
    pose_rss_rotation_mrad: tuple[float, float, float]
    feature_errors: tuple[FeatureErrorResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'locator_names': list(self.locator_names),
            'condition_number': round(self.condition_number, 4),
            'pose_wc_translation_mm': [round(v, 6) for v in self.pose_wc_translation_mm],
            'pose_rss_translation_mm': [round(v, 6) for v in self.pose_rss_translation_mm],
            'pose_wc_rotation_mrad': [round(v, 6) for v in self.pose_wc_rotation_mrad],
            'pose_rss_rotation_mrad': [round(v, 6) for v in self.pose_rss_rotation_mrad],
            'feature_errors': [f.to_dict() for f in self.feature_errors],
        }


def analyze_fixture_321(
    locators: Sequence[FixtureLocatorSpec],
    targets: Sequence[FeatureTargetSpec] = (),
) -> Fixture321Result:
    """Solve 6x6 kinematic locator Jacobian and propagate errors to 6-DOF pose & features."""
    locs = list(locators)
    if len(locs) != 6 or not all(isinstance(loc, FixtureLocatorSpec) for loc in locs):
        raise ValueError(f'Exactly 6 FixtureLocatorSpec entries are required for 3-2-1, got {len(locs)}.')
    targs = list(targets)
    if not all(isinstance(t, FeatureTargetSpec) for t in targs):
        raise TypeError('targets must contain FeatureTargetSpec instances.')

    a_mat = np.zeros((6, 6), dtype=float)
    tols = np.zeros(6, dtype=float)
    for i, loc in enumerate(locs):
        p = np.array(loc.pos_xyz_mm, dtype=float)
        n = np.array(loc.unit_normal, dtype=float)
        a_mat[i, :3] = n
        a_mat[i, 3:] = np.cross(p, n)
        tols[i] = loc.tolerance_mm

    cond = float(np.linalg.cond(a_mat))
    if not math.isfinite(cond) or cond > 1.0e8:
        raise ValueError(
            f'3-2-1 locator layout is kinematically singular/under-constrained (cond={cond:.2e}).'
        )
    j_pose = np.linalg.inv(a_mat)

    pose_wc = np.abs(j_pose) @ tols
    pose_rss = np.sqrt((j_pose ** 2) @ (tols ** 2))

    feat_results: list[FeatureErrorResult] = []
    for tgt in targs:
        px, py, pz = tgt.pos_xyz_mm
        # d_feat = t + theta x p = t - p x theta -> [I_3, -[p]_x]
        t_feat = np.array([
            [1.0, 0.0, 0.0, 0.0, pz, -py],
            [0.0, 1.0, 0.0, -pz, 0.0, px],
            [0.0, 0.0, 1.0, py, -px, 0.0],
        ], dtype=float)
        s_feat = t_feat @ j_pose  # 3 x 6
        wc_xyz = np.abs(s_feat) @ tols
        rss_xyz = np.sqrt((s_feat ** 2) @ (tols ** 2))
        wc_3d = float(np.linalg.norm(wc_xyz))
        rss_3d = float(np.linalg.norm(rss_xyz))

        # Per-locator total 3D variance contribution
        loc_vars = [float(np.sum((s_feat[:, k] * tols[k]) ** 2)) for k in range(6)]
        tot_var = sum(loc_vars)
        if tot_var > 0.0:
            pareto = tuple(
                sorted(
                    ((locs[k].name, 100.0 * loc_vars[k] / tot_var) for k in range(6)),
                    key=lambda kv: kv[1],
                    reverse=True,
                )
            )
        else:
            pareto = tuple((locs[k].name, 0.0) for k in range(6))

        feat_results.append(FeatureErrorResult(
            name=tgt.name,
            position_mm=(px, py, pz),
            wc_xyz_mm=(float(wc_xyz[0]), float(wc_xyz[1]), float(wc_xyz[2])),
            rss_xyz_mm=(float(rss_xyz[0]), float(rss_xyz[1]), float(rss_xyz[2])),
            wc_3d_mm=wc_3d,
            rss_3d_mm=rss_3d,
            variance_pareto_pct=pareto,
        ))

    return Fixture321Result(
        locator_names=tuple(loc.name for loc in locs),
        condition_number=cond,
        pose_jacobian=tuple(tuple(float(v) for v in row) for row in j_pose),
        pose_wc_translation_mm=(float(pose_wc[0]), float(pose_wc[1]), float(pose_wc[2])),
        pose_rss_translation_mm=(float(pose_rss[0]), float(pose_rss[1]), float(pose_rss[2])),
        pose_wc_rotation_mrad=(float(pose_wc[3] * 1e3), float(pose_wc[4] * 1e3), float(pose_wc[5] * 1e3)),
        pose_rss_rotation_mrad=(float(pose_rss[3] * 1e3), float(pose_rss[4] * 1e3), float(pose_rss[5] * 1e3)),
        feature_errors=tuple(feat_results),
    )


def build_round_diamond_pin_fixture(
    pad_xy_mm: Sequence[tuple[Any, Any]],
    pad_tolerance: Any,
    round_pin_xy_mm: tuple[Any, Any],
    round_pin_diametral_clearance: Any,
    diamond_pin_xy_mm: tuple[Any, Any],
    diamond_pin_diametral_clearance: Any,
    *,
    targets: Sequence[FeatureTargetSpec] = (),
) -> Fixture321Result:
    """Build & analyze a standard 3-pad + round-pin + diamond-pin 3-2-1 datum fixture."""
    if len(pad_xy_mm) != 3:
        raise ValueError(f'Exactly 3 primary Z-pad XY coordinates are required, got {len(pad_xy_mm)}.')
    pad_tol_mm = _req_len_mm(pad_tolerance, 'pad_tolerance', allow_zero=True)
    r_clear_rad = 0.5 * _req_len_mm(round_pin_diametral_clearance, 'round_pin_diametral_clearance', allow_zero=True)
    d_clear_rad = 0.5 * _req_len_mm(diamond_pin_diametral_clearance, 'diamond_pin_diametral_clearance', allow_zero=True)

    rp = _req_vec3((round_pin_xy_mm[0], round_pin_xy_mm[1], 0.0), 'round_pin_xy_mm')
    dp = _req_vec3((diamond_pin_xy_mm[0], diamond_pin_xy_mm[1], 0.0), 'diamond_pin_xy_mm')
    dx, dy = dp[0] - rp[0], dp[1] - rp[1]
    span = math.hypot(dx, dy)
    if span <= 1e-6:
        raise ValueError('Round pin and diamond pin must be at distinct XY coordinates.')
    # Diamond pin constrains perpendicular to the pin-to-pin axis
    perp_n = (-dy / span, dx / span, 0.0)

    locs: list[FixtureLocatorSpec] = []
    for idx, (px, py) in enumerate(pad_xy_mm, start=1):
        locs.append(FixtureLocatorSpec(f'Z_pad_{idx}', (px, py, 0.0), (0.0, 0.0, 1.0), pad_tol_mm * mm, 'primary'))
    locs.append(FixtureLocatorSpec('RoundPin_X', rp, (1.0, 0.0, 0.0), r_clear_rad * mm, 'secondary'))
    locs.append(FixtureLocatorSpec('RoundPin_Y', rp, (0.0, 1.0, 0.0), r_clear_rad * mm, 'secondary'))
    locs.append(FixtureLocatorSpec('DiamondPin_Perp', dp, perp_n, d_clear_rad * mm, 'tertiary'))
    return analyze_fixture_321(locs, targets=targets)
