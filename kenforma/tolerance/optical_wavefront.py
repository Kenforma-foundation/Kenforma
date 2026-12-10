"""Tolerance v12: Optical Mirror Wavefront RMS, Zernike Modal Fit & Strehl Ratio.

Pure-Python + NumPy optical metrology engine covering:
- Orthonormal Noll Zernike basis (Z1 piston through Z11 primary spherical) on
  the unit circular aperture.
- Discrete least-squares Zernike modal decomposition of measured mirror surface
  sag maps (reflective 2x OPD or direct wavefront).
- Raw, piston/tip/tilt-removed, and piston/tip/tilt/defocus-removed PV & RMS
  wavefront error in nm and waves at ``wavelength_nm``.
- Maréchal Strehl ratio ``S = exp(-(2*pi*sigma_waves)^2)`` & diffraction-limited
  check (``S >= 0.80``).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

NOLL_MODE_NAMES: dict[int, str] = {
    1: 'piston',
    2: 'tip_x',
    3: 'tilt_y',
    4: 'defocus',
    5: 'astigmatism_oblique',
    6: 'astigmatism_vertical',
    7: 'coma_y',
    8: 'coma_x',
    9: 'trefoil_y',
    10: 'trefoil_x',
    11: 'primary_spherical',
}


def _pos(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def evaluate_noll_zernike_basis(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Evaluate orthonormal Noll Zernike modes Z1..Z11 at normalized disk coords (u, v)."""
    u_arr = np.asarray(u, dtype=float)
    v_arr = np.asarray(v, dtype=float)
    if u_arr.shape != v_arr.shape or u_arr.ndim != 1:
        raise ValueError('u and v must be 1D arrays of identical length.')
    rho2 = u_arr * u_arr + v_arr * v_arr
    rho = np.sqrt(rho2)
    theta = np.arctan2(v_arr, u_arr)

    z1 = np.ones_like(rho)
    z2 = 2.0 * u_arr
    z3 = 2.0 * v_arr
    z4 = math.sqrt(3.0) * (2.0 * rho2 - 1.0)
    z5 = math.sqrt(6.0) * rho2 * np.sin(2.0 * theta)
    z6 = math.sqrt(6.0) * rho2 * np.cos(2.0 * theta)
    z7 = math.sqrt(8.0) * (3.0 * rho2 * rho - 2.0 * rho) * np.sin(theta)
    z8 = math.sqrt(8.0) * (3.0 * rho2 * rho - 2.0 * rho) * np.cos(theta)
    z9 = math.sqrt(8.0) * (rho2 * rho) * np.sin(3.0 * theta)
    z10 = math.sqrt(8.0) * (rho2 * rho) * np.cos(3.0 * theta)
    z11 = math.sqrt(5.0) * (6.0 * rho2 * rho2 - 6.0 * rho2 + 1.0)
    return np.column_stack([z1, z2, z3, z4, z5, z6, z7, z8, z9, z10, z11])


def marechal_strehl_ratio(rms_waves: float) -> float:
    """Compute Maréchal approximation Strehl ratio S = exp(-(2*pi*sigma_waves)^2)."""
    sig = float(rms_waves)
    if not math.isfinite(sig) or sig < 0.0:
        raise ValueError(f'rms_waves must be finite and >= 0, got {rms_waves!r}.')
    return float(math.exp(-((2.0 * math.pi * sig) ** 2)))


@dataclass(frozen=True)
class OpticalWavefrontResult:
    """Zernike modal fit, PV/RMS wavefront error & Maréchal Strehl summary."""

    n_samples: int
    aperture_radius_mm: float
    wavelength_nm: float
    opd_multiplier: float
    zernike_coeffs_nm: dict[str, float]
    raw_pv_nm: float
    raw_rms_nm: float
    raw_rms_waves: float
    ptt_removed_pv_nm: float
    ptt_removed_rms_nm: float
    ptt_removed_rms_waves: float
    pttd_removed_pv_nm: float
    pttd_removed_rms_nm: float
    pttd_removed_rms_waves: float
    fit_residual_rms_nm: float
    strehl_ptt_removed: float
    strehl_pttd_removed: float
    is_diffraction_limited: bool
    dominant_aberration_mode: str
    dominant_aberration_nm: float
    max_rms_waves_spec: float
    passes_wavefront_spec: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_samples': self.n_samples,
            'aperture_radius_mm': round(self.aperture_radius_mm, 4),
            'wavelength_nm': round(self.wavelength_nm, 2),
            'opd_multiplier': round(self.opd_multiplier, 4),
            'zernike_coeffs_nm': {k: round(v, 4) for k, v in self.zernike_coeffs_nm.items()},
            'raw_pv_nm': round(self.raw_pv_nm, 4), 'raw_rms_nm': round(self.raw_rms_nm, 4),
            'raw_rms_waves': round(self.raw_rms_waves, 5),
            'ptt_removed_pv_nm': round(self.ptt_removed_pv_nm, 4),
            'ptt_removed_rms_nm': round(self.ptt_removed_rms_nm, 4),
            'ptt_removed_rms_waves': round(self.ptt_removed_rms_waves, 5),
            'pttd_removed_pv_nm': round(self.pttd_removed_pv_nm, 4),
            'pttd_removed_rms_nm': round(self.pttd_removed_rms_nm, 4),
            'pttd_removed_rms_waves': round(self.pttd_removed_rms_waves, 5),
            'fit_residual_rms_nm': round(self.fit_residual_rms_nm, 4),
            'strehl_ptt_removed': round(self.strehl_ptt_removed, 5),
            'strehl_pttd_removed': round(self.strehl_pttd_removed, 5),
            'is_diffraction_limited': self.is_diffraction_limited,
            'dominant_aberration_mode': self.dominant_aberration_mode,
            'dominant_aberration_nm': round(self.dominant_aberration_nm, 4),
            'max_rms_waves_spec': round(self.max_rms_waves_spec, 5),
            'passes_wavefront_spec': self.passes_wavefront_spec,
        }


def _pv_rms(arr: np.ndarray) -> tuple[float, float]:
    pv = float(np.max(arr) - np.min(arr))
    rms = float(np.sqrt(np.mean((arr - np.mean(arr)) ** 2)))
    return pv, rms


def analyze_optical_wavefront(
    samples_xy_sag: Sequence[Sequence[float]] | np.ndarray,
    *,
    aperture_radius_mm: float,
    wavelength_nm: float = 632.8,
    is_reflective: bool = True,
    opd_multiplier: float | None = None,
    max_rms_waves_spec: float = 1.0 / 14.0,
) -> OpticalWavefrontResult:
    """Fit Noll Zernike modes Z1..Z11 to mirror sag map and compute RMS & Strehl."""
    arr = np.asarray(samples_xy_sag, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError(f'samples_xy_sag must have shape (N, 3) of (x_mm, y_mm, sag_nm), got {arr.shape}.')
    if arr.shape[0] < 15:
        raise ValueError(f'At least 15 samples required for 11-mode Zernike fit, got {arr.shape[0]}.')
    if not np.all(np.isfinite(arr)):
        raise ValueError('samples_xy_sag contains non-finite values.')

    r_ap = _pos(aperture_radius_mm, 'aperture_radius_mm')
    wl = _pos(wavelength_nm, 'wavelength_nm')
    max_rms_w = _pos(max_rms_waves_spec, 'max_rms_waves_spec')
    mult = (2.0 if is_reflective else 1.0) if opd_multiplier is None else _pos(opd_multiplier, 'opd_multiplier')

    u = arr[:, 0] / r_ap
    v = arr[:, 1] / r_ap
    rho = np.hypot(u, v)
    if float(np.max(rho)) > 1.0 + 1e-6:
        raise ValueError(f'Sample point lies outside aperture radius ({r_ap} mm): max rho={float(np.max(rho)):.4f}.')

    opd_nm = arr[:, 2] * mult
    basis = evaluate_noll_zernike_basis(u, v)
    coeffs, _, rank, _ = np.linalg.lstsq(basis, opd_nm, rcond=None)
    if rank < 11:
        raise ValueError(f'Sample geometry is rank-deficient ({rank} < 11) for Z1..Z11 Zernike fit.')

    raw_pv, raw_rms = _pv_rms(opd_nm)
    ptt_removed = opd_nm - basis[:, :3] @ coeffs[:3]
    ptt_pv, ptt_rms = _pv_rms(ptt_removed)
    pttd_removed = opd_nm - basis[:, :4] @ coeffs[:4]
    pttd_pv, pttd_rms = _pv_rms(pttd_removed)
    fit_res = opd_nm - basis @ coeffs
    fit_res_rms = float(np.sqrt(np.mean(fit_res * fit_res)))

    raw_w = raw_rms / wl
    ptt_w = ptt_rms / wl
    pttd_w = pttd_rms / wl
    strehl_ptt = marechal_strehl_ratio(ptt_w)
    strehl_pttd = marechal_strehl_ratio(pttd_w)

    coeff_map = {NOLL_MODE_NAMES[j]: float(coeffs[j - 1]) for j in range(1, 12)}
    # Dominant aberration among Z4..Z11 (indices 3..10)
    ho_abs = np.abs(coeffs[3:])
    dom_idx = int(np.argmax(ho_abs)) + 4
    dom_name = NOLL_MODE_NAMES[dom_idx]
    dom_val = float(coeffs[dom_idx - 1])

    return OpticalWavefrontResult(
        n_samples=int(arr.shape[0]), aperture_radius_mm=r_ap, wavelength_nm=wl,
        opd_multiplier=mult, zernike_coeffs_nm=coeff_map,
        raw_pv_nm=raw_pv, raw_rms_nm=raw_rms, raw_rms_waves=raw_w,
        ptt_removed_pv_nm=ptt_pv, ptt_removed_rms_nm=ptt_rms, ptt_removed_rms_waves=ptt_w,
        pttd_removed_pv_nm=pttd_pv, pttd_removed_rms_nm=pttd_rms, pttd_removed_rms_waves=pttd_w,
        fit_residual_rms_nm=fit_res_rms, strehl_ptt_removed=strehl_ptt,
        strehl_pttd_removed=strehl_pttd, is_diffraction_limited=(strehl_pttd >= 0.80),
        dominant_aberration_mode=dom_name, dominant_aberration_nm=dom_val,
        max_rms_waves_spec=max_rms_w, passes_wavefront_spec=(pttd_w <= max_rms_w),
    )


def generate_zernike_surface_map(
    aperture_radius_mm: float,
    mode_coeffs_nm: Mapping[str, float],
    *,
    grid_n: int = 17,
    is_reflective: bool = True,
) -> np.ndarray:
    """Generate synthetic (x_mm, y_mm, sag_nm) samples inside circular aperture from Noll modes."""
    r_ap = _pos(aperture_radius_mm, 'aperture_radius_mm')
    name_to_idx = {name: j - 1 for j, name in NOLL_MODE_NAMES.items()}
    vec = np.zeros(11, dtype=float)
    for key, val in mode_coeffs_nm.items():
        if key not in name_to_idx:
            raise KeyError(f'Unknown Zernike mode {key!r}; expected one of {sorted(name_to_idx)}.')
        vec[name_to_idx[key]] = float(val)

    lin = np.linspace(-1.0, 1.0, int(grid_n))
    gx, gy = np.meshgrid(lin, lin)
    u_all, v_all = gx.ravel(), gy.ravel()
    mask = (u_all * u_all + v_all * v_all) <= 1.0 + 1e-12
    u, v = u_all[mask], v_all[mask]
    opd_nm = evaluate_noll_zernike_basis(u, v) @ vec
    sag_nm = opd_nm / (2.0 if is_reflective else 1.0)
    return np.column_stack([u * r_ap, v * r_ap, sag_nm])


__all__ = [
    'NOLL_MODE_NAMES', 'OpticalWavefrontResult', 'analyze_optical_wavefront',
    'evaluate_noll_zernike_basis', 'generate_zernike_surface_map', 'marechal_strehl_ratio',
]
