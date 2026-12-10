"""CMM Sampling Plan & Least-Squares Circle/Plane/Cylinder Form-Error Engine.

Pure-Python + NumPy GD&T metrology engine covering:
- Nyquist harmonic lobe-count sampling adequacy (``N_pts >= 2 * k_max + 1``).
- Kasa + Gauss-Newton least-squares circle fit -> roundness (circularity) error.
- SVD least-squares plane fit -> flatness error.
- 3D SVD / axis-guided least-squares cylinder fit -> cylindricity error.
- Form-tolerance pass/fail audit rollup with JSON-serializable ``.to_dict()``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from operator import attrgetter
from typing import Any, Sequence

import numpy as np


def _pos(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _to_points(points: Sequence[Sequence[float]] | np.ndarray, dim: int, min_n: int, name: str) -> np.ndarray:
    arr = np.asarray(points, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != dim:
        raise ValueError(f'{name} must have shape (N, {dim}), got {arr.shape}.')
    if arr.shape[0] < min_n:
        raise ValueError(f'{name} requires at least {min_n} points, got {arr.shape[0]}.')
    if not np.all(np.isfinite(arr)):
        raise ValueError(f'{name} contains non-finite coordinates.')
    return arr


@dataclass(frozen=True)
class CMMSamplingPlanResult:
    """Nyquist harmonic lobe-count sampling adequacy check."""

    n_points: int
    max_lobe_harmonic: int
    min_points_nyquist: int
    recommended_points: int
    angular_step_deg: float
    nyquist_adequate: bool
    aliasing_risk: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_points': self.n_points, 'max_lobe_harmonic': self.max_lobe_harmonic,
            'min_points_nyquist': self.min_points_nyquist,
            'recommended_points': self.recommended_points,
            'angular_step_deg': round(self.angular_step_deg, 4),
            'nyquist_adequate': self.nyquist_adequate, 'aliasing_risk': self.aliasing_risk,
        }


@dataclass(frozen=True)
class CircleRoundnessResult:
    """Least-squares circle fit and circularity (roundness) form-error result."""

    feature_name: str
    n_points: int
    center_mm: tuple[float, float]
    radius_mm: float
    roundness_error_mm: float
    max_positive_deviation_mm: float
    max_negative_deviation_mm: float
    rms_residual_mm: float
    tolerance_mm: float
    utilization_ratio: float
    passes_tolerance: bool
    sampling: CMMSamplingPlanResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_name': self.feature_name, 'form_type': 'circularity', 'n_points': self.n_points,
            'center_mm': (round(self.center_mm[0], 6), round(self.center_mm[1], 6)),
            'radius_mm': round(self.radius_mm, 6), 'roundness_error_mm': round(self.roundness_error_mm, 6),
            'max_positive_deviation_mm': round(self.max_positive_deviation_mm, 6),
            'max_negative_deviation_mm': round(self.max_negative_deviation_mm, 6),
            'rms_residual_mm': round(self.rms_residual_mm, 6),
            'tolerance_mm': round(self.tolerance_mm, 6), 'utilization_ratio': round(self.utilization_ratio, 4),
            'passes_tolerance': self.passes_tolerance, 'sampling': self.sampling.to_dict(),
        }


@dataclass(frozen=True)
class PlaneFlatnessResult:
    """SVD least-squares plane fit and flatness form-error result."""

    feature_name: str
    n_points: int
    centroid_mm: tuple[float, float, float]
    normal: tuple[float, float, float]
    flatness_error_mm: float
    max_positive_deviation_mm: float
    max_negative_deviation_mm: float
    rms_residual_mm: float
    tolerance_mm: float
    utilization_ratio: float
    passes_tolerance: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_name': self.feature_name, 'form_type': 'flatness', 'n_points': self.n_points,
            'centroid_mm': tuple(round(v, 6) for v in self.centroid_mm),
            'normal': tuple(round(v, 6) for v in self.normal),
            'flatness_error_mm': round(self.flatness_error_mm, 6),
            'max_positive_deviation_mm': round(self.max_positive_deviation_mm, 6),
            'max_negative_deviation_mm': round(self.max_negative_deviation_mm, 6),
            'rms_residual_mm': round(self.rms_residual_mm, 6),
            'tolerance_mm': round(self.tolerance_mm, 6), 'utilization_ratio': round(self.utilization_ratio, 4),
            'passes_tolerance': self.passes_tolerance,
        }


@dataclass(frozen=True)
class CylinderCylindricityResult:
    """3D SVD/axis-guided least-squares cylinder fit and cylindricity result."""

    feature_name: str
    n_points: int
    axis_point_mm: tuple[float, float, float]
    axis_direction: tuple[float, float, float]
    radius_mm: float
    axial_span_mm: float
    cylindricity_error_mm: float
    max_positive_deviation_mm: float
    max_negative_deviation_mm: float
    rms_residual_mm: float
    tolerance_mm: float
    utilization_ratio: float
    passes_tolerance: bool
    sampling: CMMSamplingPlanResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_name': self.feature_name, 'form_type': 'cylindricity', 'n_points': self.n_points,
            'axis_point_mm': tuple(round(v, 6) for v in self.axis_point_mm),
            'axis_direction': tuple(round(v, 6) for v in self.axis_direction),
            'radius_mm': round(self.radius_mm, 6), 'axial_span_mm': round(self.axial_span_mm, 6),
            'cylindricity_error_mm': round(self.cylindricity_error_mm, 6),
            'max_positive_deviation_mm': round(self.max_positive_deviation_mm, 6),
            'max_negative_deviation_mm': round(self.max_negative_deviation_mm, 6),
            'rms_residual_mm': round(self.rms_residual_mm, 6),
            'tolerance_mm': round(self.tolerance_mm, 6), 'utilization_ratio': round(self.utilization_ratio, 4),
            'passes_tolerance': self.passes_tolerance, 'sampling': self.sampling.to_dict(),
        }


@dataclass(frozen=True)
class CMMFormAuditResult:
    """Aggregated CMM form-tolerance inspection dossier."""

    n_features: int
    n_passed: int
    n_failed: int
    all_passed: bool
    all_sampling_adequate: bool
    worst_feature: str
    worst_utilization_ratio: float
    features: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_features': self.n_features, 'n_passed': self.n_passed, 'n_failed': self.n_failed,
            'all_passed': self.all_passed, 'all_sampling_adequate': self.all_sampling_adequate,
            'worst_feature': self.worst_feature,
            'worst_utilization_ratio': round(self.worst_utilization_ratio, 4),
            'features': list(self.features),
        }


def check_cmm_sampling_adequacy(
    n_points: int,
    *,
    max_lobe_harmonic: int = 7,
) -> CMMSamplingPlanResult:
    """Verify Nyquist sampling criterion N_pts >= 2 * k_max + 1 against lobing aliasing."""
    n_pts = _pos_int(n_points, 'n_points', minimum=3)
    k_max = _pos_int(max_lobe_harmonic, 'max_lobe_harmonic', minimum=1)
    min_nyq = 2 * k_max + 1
    rec = max(min_nyq, 4 * k_max)
    adequate = n_pts >= min_nyq
    return CMMSamplingPlanResult(
        n_points=n_pts, max_lobe_harmonic=k_max, min_points_nyquist=min_nyq,
        recommended_points=rec, angular_step_deg=360.0 / n_pts,
        nyquist_adequate=adequate, aliasing_risk=not adequate,
    )


def _fit_circle_2d_raw(pts: np.ndarray) -> tuple[float, float, float]:
    """Kasa algebraic seed + Gauss-Newton geometric least-squares circle fit."""
    mean_xy = pts.mean(axis=0)
    u = pts[:, 0] - mean_xy[0]
    v = pts[:, 1] - mean_xy[1]
    a_mat = np.column_stack([2.0 * u, 2.0 * v, np.ones_like(u)])
    b_vec = u * u + v * v
    sol, _, rank, _ = np.linalg.lstsq(a_mat, b_vec, rcond=None)
    if rank < 3:
        raise ValueError('Points are collinear or degenerate; cannot fit a circle.')
    xc, yc = float(sol[0]), float(sol[1])
    rad_sq = float(sol[2]) + xc * xc + yc * yc
    if rad_sq <= 0.0:
        raise ValueError('Degenerate point set produced non-positive circle radius.')
    r = math.sqrt(rad_sq)

    # Gauss-Newton orthogonal refinement minimizing sum((dist_i - r)^2)
    for _ in range(15):
        du = u - xc
        dv = v - yc
        dist = np.hypot(du, dv)
        if np.any(dist < 1e-12):
            break
        res = dist - r
        jac = np.column_stack([-du / dist, -dv / dist, -np.ones_like(dist)])
        step, _, _, _ = np.linalg.lstsq(jac, -res, rcond=None)
        xc += float(step[0])
        yc += float(step[1])
        r += float(step[2])
        if float(np.linalg.norm(step)) < 1e-12:
            break
    if r <= 0.0:
        raise ValueError('Circle fit diverged to non-positive radius.')
    return xc + float(mean_xy[0]), yc + float(mean_xy[1]), r


def fit_circle_roundness(
    points_2d: Sequence[Sequence[float]] | np.ndarray,
    *,
    tolerance_mm: float = 0.05,
    max_lobe_harmonic: int = 7,
    feature_name: str = 'circle_1',
) -> CircleRoundnessResult:
    """Fit least-squares circle and compute roundness (circularity) form error."""
    pts = _to_points(points_2d, 2, 3, 'points_2d')
    tol = _pos(tolerance_mm, 'tolerance_mm')
    cx, cy, r = _fit_circle_2d_raw(pts)
    radii = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
    dev = radii - r
    max_pos, max_neg = float(np.max(dev)), float(np.min(dev))
    err = max_pos - max_neg
    rms = float(np.sqrt(np.mean(dev * dev)))
    sampling = check_cmm_sampling_adequacy(int(pts.shape[0]), max_lobe_harmonic=max_lobe_harmonic)
    return CircleRoundnessResult(
        feature_name=feature_name, n_points=int(pts.shape[0]), center_mm=(cx, cy), radius_mm=r,
        roundness_error_mm=err, max_positive_deviation_mm=max_pos,
        max_negative_deviation_mm=max_neg, rms_residual_mm=rms,
        tolerance_mm=tol, utilization_ratio=err / tol, passes_tolerance=err <= tol,
        sampling=sampling,
    )


def _orient_unit_vector(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-12:
        raise ValueError('Zero-length direction vector.')
    unit = vec / norm
    dom = int(np.argmax(np.abs(unit)))
    if unit[dom] < 0.0:
        unit = -unit
    return unit


def fit_plane_flatness(
    points_3d: Sequence[Sequence[float]] | np.ndarray,
    *,
    tolerance_mm: float = 0.05,
    feature_name: str = 'plane_1',
) -> PlaneFlatnessResult:
    """Fit SVD least-squares plane and compute flatness form error."""
    pts = _to_points(points_3d, 3, 3, 'points_3d')
    tol = _pos(tolerance_mm, 'tolerance_mm')
    centroid = pts.mean(axis=0)
    centered = pts - centroid
    _, s_vals, vt = np.linalg.svd(centered, full_matrices=False)
    if s_vals[1] < 1e-10:
        raise ValueError('Points are collinear; cannot define a unique plane.')
    normal = _orient_unit_vector(vt[2])
    signed = centered @ normal
    max_pos, max_neg = float(np.max(signed)), float(np.min(signed))
    err = max_pos - max_neg
    rms = float(np.sqrt(np.mean(signed * signed)))
    return PlaneFlatnessResult(
        feature_name=feature_name, n_points=int(pts.shape[0]),
        centroid_mm=(float(centroid[0]), float(centroid[1]), float(centroid[2])),
        normal=(float(normal[0]), float(normal[1]), float(normal[2])),
        flatness_error_mm=err, max_positive_deviation_mm=max_pos,
        max_negative_deviation_mm=max_neg, rms_residual_mm=rms,
        tolerance_mm=tol, utilization_ratio=err / tol, passes_tolerance=err <= tol,
    )


def _orthonormal_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(axis, ref)
    u = u / float(np.linalg.norm(u))
    v = np.cross(axis, u)
    return u, v


def fit_cylinder_cylindricity(
    points_3d: Sequence[Sequence[float]] | np.ndarray,
    *,
    tolerance_mm: float = 0.05,
    axis_hint: Sequence[float] | None = None,
    max_lobe_harmonic: int = 7,
    feature_name: str = 'cylinder_1',
) -> CylinderCylindricityResult:
    """Fit 3D least-squares cylinder (SVD or axis-guided) and compute cylindricity."""
    pts = _to_points(points_3d, 3, 5, 'points_3d')
    tol = _pos(tolerance_mm, 'tolerance_mm')
    centroid = pts.mean(axis=0)
    centered = pts - centroid

    if axis_hint is not None:
        axis_arr = np.asarray(axis_hint, dtype=float)
        if axis_arr.shape != (3,) or not np.all(np.isfinite(axis_arr)):
            raise ValueError('axis_hint must be a finite 3-vector.')
        axis = _orient_unit_vector(axis_arr)
    else:
        _, s_vals, vt = np.linalg.svd(centered, full_matrices=False)
        if s_vals[0] < 1e-10:
            raise ValueError('Degenerate point cloud; cannot determine cylinder axis.')
        axis = _orient_unit_vector(vt[0])

    # Project onto plane normal to axis and fit 2D circle; refine axis tilt if free
    u_vec, v_vec = _orthonormal_basis(axis)
    proj_2d = np.column_stack([centered @ u_vec, centered @ v_vec])
    cu, cv, radius = _fit_circle_2d_raw(proj_2d)

    if axis_hint is None:
        # Refine small axis-tilt angles (alpha, beta) via damped Gauss-Newton
        for _ in range(10):
            u_vec, v_vec = _orthonormal_basis(axis)
            w = centered @ axis
            pu = centered @ u_vec - cu
            pv = centered @ v_vec - cv
            dist = np.hypot(pu, pv)
            if np.any(dist < 1e-12):
                break
            res = dist - radius
            # d(axis) = alpha * u + beta * v -> d(pu) = -w*alpha, d(pv) = -w*beta
            jac = np.column_stack([
                -pu / dist, -pv / dist, -(pu * w) / dist, -(pv * w) / dist, -np.ones_like(dist),
            ])
            step, _, _, _ = np.linalg.lstsq(jac, -res, rcond=None)
            cu += float(step[0])
            cv += float(step[1])
            axis = _orient_unit_vector(axis + float(step[2]) * u_vec + float(step[3]) * v_vec)
            radius += float(step[4])
            if float(np.linalg.norm(step)) < 1e-11:
                break

    u_vec, v_vec = _orthonormal_basis(axis)
    axis_pt = centroid + cu * u_vec + cv * v_vec
    rel = pts - axis_pt
    axial_coords = rel @ axis
    axial_span = float(np.max(axial_coords) - np.min(axial_coords))
    radial_vecs = rel - np.outer(axial_coords, axis)
    radii = np.linalg.norm(radial_vecs, axis=1)
    dev = radii - radius
    max_pos, max_neg = float(np.max(dev)), float(np.min(dev))
    err = max_pos - max_neg
    rms = float(np.sqrt(np.mean(dev * dev)))
    sampling = check_cmm_sampling_adequacy(int(pts.shape[0]), max_lobe_harmonic=max_lobe_harmonic)

    return CylinderCylindricityResult(
        feature_name=feature_name, n_points=int(pts.shape[0]),
        axis_point_mm=(float(axis_pt[0]), float(axis_pt[1]), float(axis_pt[2])),
        axis_direction=(float(axis[0]), float(axis[1]), float(axis[2])),
        radius_mm=radius, axial_span_mm=axial_span, cylindricity_error_mm=err,
        max_positive_deviation_mm=max_pos, max_negative_deviation_mm=max_neg,
        rms_residual_mm=rms, tolerance_mm=tol, utilization_ratio=err / tol,
        passes_tolerance=err <= tol, sampling=sampling,
    )


def audit_cmm_form_inspection(
    results: Sequence[CircleRoundnessResult | PlaneFlatnessResult | CylinderCylindricityResult],
) -> CMMFormAuditResult:
    """Aggregate multiple CMM form-error results into a pass/fail audit dossier."""
    if not results:
        raise ValueError('results must be non-empty.')
    n_pass = sum(1 for r in results if r.passes_tolerance)
    n_fail = len(results) - n_pass
    all_samp = all(
        (r.sampling.nyquist_adequate if hasattr(r, 'sampling') else True) for r in results
    )
    worst = max(results, key=attrgetter('utilization_ratio'))
    return CMMFormAuditResult(
        n_features=len(results), n_passed=n_pass, n_failed=n_fail,
        all_passed=(n_fail == 0), all_sampling_adequate=all_samp,
        worst_feature=worst.feature_name, worst_utilization_ratio=worst.utilization_ratio,
        features=tuple(r.to_dict() for r in results),
    )


__all__ = [
    'CMMFormAuditResult', 'CMMSamplingPlanResult', 'CircleRoundnessResult',
    'CylinderCylindricityResult', 'PlaneFlatnessResult', 'audit_cmm_form_inspection',
    'check_cmm_sampling_adequacy', 'fit_circle_roundness', 'fit_cylinder_cylindricity',
    'fit_plane_flatness',
]
