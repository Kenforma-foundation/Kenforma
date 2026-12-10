"""Physics: Acoustic Duct Silencer, Expansion Chamber & Helmholtz Resonator.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :func:`analyze_expansion_chamber` — reactive expansion-chamber muffler
   transmission loss ``TL(f)``, peak/passband frequencies, and plane-wave cutoff.
2. :func:`analyze_helmholtz_resonator` & :func:`size_helmholtz_cavity_volume` —
   Helmholtz side-branch resonator tuning frequency (flanged/unflanged end
   correction), narrowband ``TL(f)``, and cavity volume sizing.
3. :func:`analyze_quarter_wave_stub` — quarter-wave side-branch stub resonator
   ``f_n = (2n-1)*c / (4*L_eff)`` and plane-wave ``TL(f)``.
4. :func:`analyze_combined_silencer` — multi-stage cascaded insertion-loss sweep.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'CombinedSilencerResult',
    'ExpansionChamberResult',
    'HelmholtzResonatorResult',
    'QuarterWaveStubResult',
    'analyze_combined_silencer',
    'analyze_expansion_chamber',
    'analyze_helmholtz_resonator',
    'analyze_quarter_wave_stub',
    'size_helmholtz_cavity_volume',
]


def _req_len_m(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _resolve_freqs(freqs_hz: Sequence[float] | None, f_lo: float, f_hi: float, n: int = 101) -> np.ndarray:
    if freqs_hz is None:
        return np.linspace(f_lo, f_hi, n)
    if len(freqs_hz) == 0:
        raise ValueError('freqs_hz must be non-empty.')
    arr = np.array([_req_float(f, 'freqs_hz[]', min_val=0.0, strict_min=True) for f in freqs_hz], dtype=float)
    return arr


@dataclass(frozen=True)
class ExpansionChamberResult:
    """Reactive expansion-chamber muffler transmission-loss analysis."""

    duct_diameter_mm: float
    chamber_diameter_mm: float
    chamber_length_mm: float
    expansion_ratio_m: float
    speed_of_sound_m_s: float
    peak_tl_db: float
    first_peak_freq_hz: float
    first_passband_freq_hz: float
    plane_wave_cutoff_hz: float
    freqs_hz: tuple[float, ...]
    tl_db: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['tl_db'] = [round(v, 4) for v in self.tl_db]
        return payload


def analyze_expansion_chamber(
    duct_diameter: Any,
    chamber_diameter: Any,
    chamber_length: Any,
    freqs_hz: Sequence[float] | None = None,
    speed_of_sound_m_s: float = 343.0,
) -> ExpansionChamberResult:
    """Compute reactive expansion-chamber muffler ``TL(f)`` and modal cutoff."""
    d1 = _req_len_m(duct_diameter, 'duct_diameter')
    d2 = _req_len_m(chamber_diameter, 'chamber_diameter')
    l_m = _req_len_m(chamber_length, 'chamber_length')
    c = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)
    if d2 <= d1:
        raise ValueError(f'chamber_diameter ({d2} m) must exceed duct_diameter ({d1} m).')

    m_ratio = (d2 / d1) ** 2
    coeff = 0.25 * ((m_ratio - 1.0 / m_ratio) ** 2)
    f_peak1 = c / (4.0 * l_m)
    f_pass1 = c / (2.0 * l_m)
    f_cutoff = 1.8412 * c / (math.pi * d2)
    peak_tl = 10.0 * math.log10(1.0 + coeff)

    f_arr = _resolve_freqs(freqs_hz, max(10.0, 0.1 * f_peak1), 4.0 * f_peak1)
    kl = (2.0 * math.pi * f_arr / c) * l_m
    tl_arr = 10.0 * np.log10(1.0 + coeff * (np.sin(kl) ** 2))

    return ExpansionChamberResult(
        duct_diameter_mm=d1 * 1e3, chamber_diameter_mm=d2 * 1e3, chamber_length_mm=l_m * 1e3,
        expansion_ratio_m=m_ratio, speed_of_sound_m_s=c, peak_tl_db=peak_tl,
        first_peak_freq_hz=f_peak1, first_passband_freq_hz=f_pass1,
        plane_wave_cutoff_hz=f_cutoff,
        freqs_hz=tuple(float(v) for v in f_arr),
        tl_db=tuple(float(v) for v in tl_arr),
    )


def _helmholtz_l_eff(neck_len_m: float, neck_dia_m: float, flanged: bool) -> float:
    return neck_len_m + (0.85 if flanged else 0.61) * neck_dia_m


def size_helmholtz_cavity_volume(
    target_freq_hz: float,
    neck_diameter: Any,
    neck_length: Any,
    *,
    flanged: bool = True,
    speed_of_sound_m_s: float = 343.0,
) -> float:
    """Solve required Helmholtz resonator cavity volume in ``cm^3`` for ``target_freq_hz``."""
    f0 = _req_float(target_freq_hz, 'target_freq_hz', min_val=0.0, strict_min=True)
    d_n = _req_len_m(neck_diameter, 'neck_diameter')
    l_n = _req_len_m(neck_length, 'neck_length')
    c = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)

    s_n = 0.25 * math.pi * d_n * d_n
    l_eff = _helmholtz_l_eff(l_n, d_n, bool(flanged))
    v_m3 = (s_n / l_eff) * ((c / (2.0 * math.pi * f0)) ** 2)
    return v_m3 * 1e6


@dataclass(frozen=True)
class HelmholtzResonatorResult:
    """Helmholtz side-branch resonator tuning frequency & narrowband TL(f)."""

    duct_diameter_mm: float
    neck_diameter_mm: float
    neck_length_mm: float
    effective_neck_length_mm: float
    cavity_volume_cm3: float
    flanged: bool
    tuning_freq_hz: float
    conductivity_param_k: float
    peak_tl_db: float
    freqs_hz: tuple[float, ...]
    tl_db: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['tl_db'] = [round(v, 4) for v in self.tl_db]
        return payload


def analyze_helmholtz_resonator(
    duct_diameter: Any,
    neck_diameter: Any,
    neck_length: Any,
    cavity_volume_cm3: float,
    freqs_hz: Sequence[float] | None = None,
    *,
    flanged: bool = True,
    neck_loss_factor: float = 0.02,
    speed_of_sound_m_s: float = 343.0,
) -> HelmholtzResonatorResult:
    """Compute Helmholtz side-branch tuning frequency and narrowband ``TL(f)``."""
    d_d = _req_len_m(duct_diameter, 'duct_diameter')
    d_n = _req_len_m(neck_diameter, 'neck_diameter')
    l_n = _req_len_m(neck_length, 'neck_length')
    v_cm3 = _req_float(cavity_volume_cm3, 'cavity_volume_cm3', min_val=0.0, strict_min=True)
    loss = _req_float(neck_loss_factor, 'neck_loss_factor', min_val=0.0)
    c = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)

    s_d = 0.25 * math.pi * d_d * d_d
    s_n = 0.25 * math.pi * d_n * d_n
    v_m3 = v_cm3 * 1e-6
    l_eff = _helmholtz_l_eff(l_n, d_n, bool(flanged))
    f0 = (c / (2.0 * math.pi)) * math.sqrt(s_n / (v_m3 * l_eff))
    k_h = math.sqrt(s_n * v_m3 / l_eff) / (2.0 * s_d)

    f_arr = _resolve_freqs(freqs_hz, max(5.0, 0.25 * f0), 2.5 * f0)
    x_react = (f_arr / f0) - (f0 / f_arr)
    denom = np.maximum(x_react * x_react + loss * loss, 1e-12)
    tl_arr = 10.0 * np.log10(1.0 + (k_h * k_h) / denom)
    peak_tl = 10.0 * math.log10(1.0 + (k_h * k_h) / max(loss * loss, 1e-12))

    return HelmholtzResonatorResult(
        duct_diameter_mm=d_d * 1e3, neck_diameter_mm=d_n * 1e3, neck_length_mm=l_n * 1e3,
        effective_neck_length_mm=l_eff * 1e3, cavity_volume_cm3=v_cm3, flanged=bool(flanged),
        tuning_freq_hz=f0, conductivity_param_k=k_h, peak_tl_db=peak_tl,
        freqs_hz=tuple(float(v) for v in f_arr),
        tl_db=tuple(float(v) for v in tl_arr),
    )


@dataclass(frozen=True)
class QuarterWaveStubResult:
    """Quarter-wave side-branch stub resonator notch frequencies & TL(f)."""

    duct_diameter_mm: float
    stub_diameter_mm: float
    stub_length_mm: float
    effective_length_mm: float
    area_ratio: float
    resonant_freqs_hz: tuple[float, ...]
    freqs_hz: tuple[float, ...]
    tl_db: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['resonant_freqs_hz'] = [round(v, 3) for v in self.resonant_freqs_hz]
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['tl_db'] = [round(v, 4) for v in self.tl_db]
        return payload


def analyze_quarter_wave_stub(
    duct_diameter: Any,
    stub_diameter: Any,
    stub_length: Any,
    freqs_hz: Sequence[float] | None = None,
    *,
    include_end_correction: bool = True,
    n_harmonics: int = 3,
    stub_loss_factor: float = 0.01,
    speed_of_sound_m_s: float = 343.0,
) -> QuarterWaveStubResult:
    """Compute quarter-wave side-branch stub ``f_n = (2n-1)*c/(4*L_eff)`` & ``TL(f)``."""
    d_d = _req_len_m(duct_diameter, 'duct_diameter')
    d_s = _req_len_m(stub_diameter, 'stub_diameter')
    l_s = _req_len_m(stub_length, 'stub_length')
    loss = _req_float(stub_loss_factor, 'stub_loss_factor', min_val=0.0)
    c = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)
    if isinstance(n_harmonics, bool) or not isinstance(n_harmonics, int) or n_harmonics < 1:
        raise ValueError(f'n_harmonics must be an integer >= 1, got {n_harmonics!r}.')

    l_eff = l_s + (0.3 * d_s if include_end_correction else 0.0)
    area_ratio = (d_s / d_d) ** 2
    harmonics = tuple((2 * n - 1) * c / (4.0 * l_eff) for n in range(1, n_harmonics + 1))

    f_arr = _resolve_freqs(freqs_hz, max(10.0, 0.2 * harmonics[0]), 2.5 * harmonics[0])
    kl = (2.0 * math.pi * f_arr / c) * l_eff
    sin_sq = np.sin(kl) ** 2
    cos_sq = np.maximum(np.cos(kl) ** 2 + loss * loss, 1e-12)
    tl_arr = 10.0 * np.log10(1.0 + 0.25 * (area_ratio ** 2) * (sin_sq / cos_sq))

    return QuarterWaveStubResult(
        duct_diameter_mm=d_d * 1e3, stub_diameter_mm=d_s * 1e3, stub_length_mm=l_s * 1e3,
        effective_length_mm=l_eff * 1e3, area_ratio=area_ratio, resonant_freqs_hz=harmonics,
        freqs_hz=tuple(float(v) for v in f_arr),
        tl_db=tuple(float(v) for v in tl_arr),
    )


@dataclass(frozen=True)
class CombinedSilencerResult:
    """Multi-stage cascaded acoustic silencer insertion-loss sweep."""

    stage_names: tuple[str, ...]
    freqs_hz: tuple[float, ...]
    total_tl_db: tuple[float, ...]
    mean_tl_db: float
    min_tl_db: float
    peak_tl_db: float
    peak_freq_hz: float

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['stage_names'] = list(self.stage_names)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['total_tl_db'] = [round(v, 4) for v in self.total_tl_db]
        return payload


def analyze_combined_silencer(
    stages: Sequence[ExpansionChamberResult | HelmholtzResonatorResult | QuarterWaveStubResult],
) -> CombinedSilencerResult:
    """Sum stage transmission losses (dB) on a shared frequency grid."""
    if not stages:
        raise ValueError('stages must contain at least one silencer stage.')
    ref_freqs = np.array(stages[0].freqs_hz, dtype=float)
    total_tl = np.zeros_like(ref_freqs)
    names: list[str] = []
    for st in stages:
        st_freqs = np.array(st.freqs_hz, dtype=float)
        if st_freqs.shape != ref_freqs.shape or not np.allclose(st_freqs, ref_freqs, rtol=1e-6, atol=1e-6):
            raise ValueError('All silencer stages must be evaluated on the same freqs_hz grid.')
        total_tl += np.array(st.tl_db, dtype=float)
        names.append(type(st).__name__)

    peak_idx = int(np.argmax(total_tl))
    return CombinedSilencerResult(
        stage_names=tuple(names),
        freqs_hz=tuple(float(v) for v in ref_freqs),
        total_tl_db=tuple(float(v) for v in total_tl),
        mean_tl_db=float(np.mean(total_tl)),
        min_tl_db=float(np.min(total_tl)),
        peak_tl_db=float(total_tl[peak_idx]),
        peak_freq_hz=float(ref_freqs[peak_idx]),
    )
