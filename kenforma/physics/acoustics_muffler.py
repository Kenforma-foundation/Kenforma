"""Physics: 4-Pole Transfer-Matrix Muffler, Helmholtz Resonator & Backpressure.

Pure Python + NumPy 1D duct acoustics & exhaust-muffler analyzer:
- Exact 2x2 complex 4-pole acoustic transfer matrices for:
  - Straight duct & simple expansion chamber (reactive TL(f))
  - Side-branch Helmholtz resonator (tuned notch frequency f_0 & TL(f))
  - Perforated concentric-tube dissipative muffler element
- Cascaded multi-element transfer-matrix multiplication `T_tot = T_1 @ T_2 @ ...`
- Exhaust gas steady-flow backpressure (Borda-Carnot expansion/contraction + friction)

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import meter


def _length_m(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m) or val_m <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class ExhaustGasState:
    """Acoustic & steady-flow properties of exhaust or air stream."""

    temperature_c: float = 20.0
    density_kg_m3: float = 1.20
    speed_of_sound_m_s: float = 343.2
    viscosity_pa_s: float = 1.81e-5
    mass_flow_kg_s: float = 0.05

    def __post_init__(self) -> None:
        if not (self.density_kg_m3 > 0.0 and self.speed_of_sound_m_s > 0.0 and self.viscosity_pa_s > 0.0):
            raise ValueError('density, speed_of_sound, and viscosity must be > 0.')
        if not math.isfinite(self.mass_flow_kg_s) or self.mass_flow_kg_s < 0.0:
            raise ValueError('mass_flow_kg_s must be >= 0.')


@dataclass(frozen=True)
class ExpansionChamberSpec:
    """Simple reactive expansion-chamber muffler element (Pint lengths)."""

    inlet_diameter: Any
    chamber_diameter: Any
    chamber_length: Any


@dataclass(frozen=True)
class HelmholtzResonatorSpec:
    """Side-branch Helmholtz resonator acoustic notch element (Pint lengths)."""

    main_duct_diameter: Any
    neck_diameter: Any
    neck_length: Any
    cavity_volume_l: float
    damping_resistance_ratio: float = 0.02


@dataclass(frozen=True)
class PerforatedTubeSpec:
    """Concentric perforated-tube dissipative muffler element (Pint lengths)."""

    tube_diameter: Any
    shell_diameter: Any
    perforated_length: Any
    porosity: float = 0.12
    absorption_coeff: float = 0.35


@dataclass(frozen=True)
class MufflerAcousticResult:
    """4-pole transfer-matrix Transmission Loss TL(f) & backpressure summary."""

    element_summary: tuple[str, ...]
    frequencies_hz: tuple[float, ...]
    transmission_loss_db: tuple[float, ...]
    peak_tl_db: float
    peak_tl_freq_hz: float
    mean_tl_db: float
    helmholtz_tuned_freqs_hz: tuple[float, ...]
    backpressure_pa: float
    backpressure_kpa: float
    mean_duct_mach: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['element_summary'] = list(self.element_summary)
        data['frequencies_hz'] = list(self.frequencies_hz)
        data['transmission_loss_db'] = list(self.transmission_loss_db)
        data['helmholtz_tuned_freqs_hz'] = list(self.helmholtz_tuned_freqs_hz)
        data['warnings'] = list(self.warnings)
        return data


def _tm_straight_duct(k: complex, length_m: float, y_char: float) -> np.ndarray:
    """2x2 acoustic 4-pole transfer matrix for uniform duct of length L & Z_c = rho*c/S."""
    cos_kl = np.cos(k * length_m)
    sin_kl = np.sin(k * length_m)
    return np.array(
        [[cos_kl, 1j * y_char * sin_kl], [1j * (sin_kl / y_char), cos_kl]],
        dtype=complex,
    )


def _tm_shunt_impedance(z_branch: complex) -> np.ndarray:
    """2x2 4-pole transfer matrix for a side-branch acoustic impedance Z_b."""
    return np.array([[1.0 + 0.0j, 0.0j], [1.0 / z_branch, 1.0 + 0.0j]], dtype=complex)


def helmholtz_resonance_hz(spec: HelmholtzResonatorSpec, speed_of_sound_m_s: float = 343.2) -> float:
    """Compute exact Helmholtz resonator tuning frequency f_0 (Hz) with end correction."""
    d_n = _length_m(spec.neck_diameter, 'neck_diameter')
    l_n = _length_m(spec.neck_length, 'neck_length')
    vol_m3 = float(spec.cavity_volume_l) * 1e-3
    if not math.isfinite(vol_m3) or vol_m3 <= 0.0:
        raise ValueError('cavity_volume_l must be finite and > 0.')
    a_n = 0.25 * math.pi * (d_n ** 2)
    l_eff = l_n + 0.85 * d_n
    return (speed_of_sound_m_s / (2.0 * math.pi)) * math.sqrt(a_n / (vol_m3 * l_eff))


def analyze_muffler_system(
    elements: Sequence[ExpansionChamberSpec | HelmholtzResonatorSpec | PerforatedTubeSpec],
    *,
    inlet_diameter: Any,
    gas: ExhaustGasState | None = None,
    frequencies_hz: Sequence[float] | None = None,
) -> MufflerAcousticResult:
    """Cascade 4-pole transfer matrices to compute TL(f) and steady backpressure."""
    if not elements:
        raise ValueError('elements must be a non-empty sequence of acoustic muffler elements.')

    g = ExhaustGasState() if gas is None else gas
    if not isinstance(g, ExhaustGasState):
        raise TypeError('gas must be ExhaustGasState or None.')

    d_ref = _length_m(inlet_diameter, 'inlet_diameter')
    s_ref = 0.25 * math.pi * (d_ref ** 2)
    y_ref = (g.density_kg_m3 * g.speed_of_sound_m_s) / s_ref

    if frequencies_hz is None:
        freq_arr = np.linspace(50.0, 2000.0, 40, dtype=float)
    else:
        freq_arr = np.asarray(frequencies_hz, dtype=float)
        if freq_arr.size == 0 or np.any(freq_arr <= 0.0) or not np.all(np.isfinite(freq_arr)):
            raise ValueError('frequencies_hz must contain finite values > 0.')

    # Pre-validate elements & accumulate steady-flow backpressure
    v_ref = g.mass_flow_kg_s / (g.density_kg_m3 * s_ref)
    q_dyn = 0.5 * g.density_kg_m3 * (v_ref ** 2)
    mach = v_ref / g.speed_of_sound_m_s

    parsed_elems: list[tuple[str, Any]] = []
    summaries: list[str] = []
    helm_freqs: list[float] = []
    dp_pa = 0.0

    for idx, elem in enumerate(elements):
        if isinstance(elem, ExpansionChamberSpec):
            d_in = _length_m(elem.inlet_diameter, f'elements[{idx}].inlet_diameter')
            d_ch = _length_m(elem.chamber_diameter, f'elements[{idx}].chamber_diameter')
            l_ch = _length_m(elem.chamber_length, f'elements[{idx}].chamber_length')
            if d_ch <= d_in:
                raise ValueError('chamber_diameter must exceed inlet_diameter.')
            m_area = (d_ch / d_in) ** 2
            parsed_elems.append(('expansion', (d_ch, l_ch)))
            summaries.append(f'Expansion(D={d_ch * 1000.0:.0f}mm, L={l_ch * 1000.0:.0f}mm, m={m_area:.1f})')
            # Borda-Carnot sudden expansion + contraction minor loss
            k_exp = (1.0 - 1.0 / m_area) ** 2
            k_con = 0.45 * (1.0 - 1.0 / m_area)
            dp_pa += (k_exp + k_con) * q_dyn
        elif isinstance(elem, HelmholtzResonatorSpec):
            _length_m(elem.main_duct_diameter, f'elements[{idx}].main_duct_diameter')
            d_n = _length_m(elem.neck_diameter, f'elements[{idx}].neck_diameter')
            l_n = _length_m(elem.neck_length, f'elements[{idx}].neck_length')
            vol_m3 = float(elem.cavity_volume_l) * 1e-3
            if not math.isfinite(vol_m3) or vol_m3 <= 0.0:
                raise ValueError('cavity_volume_l must be > 0.')
            if not (0.0 <= elem.damping_resistance_ratio <= 1.0):
                raise ValueError('damping_resistance_ratio must be in [0, 1].')
            f0 = helmholtz_resonance_hz(elem, g.speed_of_sound_m_s)
            helm_freqs.append(f0)
            parsed_elems.append(('helmholtz', (d_n, l_n, vol_m3, elem.damping_resistance_ratio)))
            summaries.append(f'Helmholtz(f0={f0:.1f}Hz, V={elem.cavity_volume_l:.2f}L)')
            dp_pa += 0.05 * q_dyn
        elif isinstance(elem, PerforatedTubeSpec):
            d_t = _length_m(elem.tube_diameter, f'elements[{idx}].tube_diameter')
            d_s = _length_m(elem.shell_diameter, f'elements[{idx}].shell_diameter')
            l_p = _length_m(elem.perforated_length, f'elements[{idx}].perforated_length')
            if d_s <= d_t:
                raise ValueError('shell_diameter must exceed tube_diameter.')
            if not (0.01 <= elem.porosity <= 0.60 and 0.0 <= elem.absorption_coeff <= 1.0):
                raise ValueError('porosity must be in [0.01, 0.60] and absorption_coeff in [0, 1].')
            parsed_elems.append(('perforated', (d_t, d_s, l_p, elem.porosity, elem.absorption_coeff)))
            summaries.append(f'Perforated(D={d_t * 1000.0:.0f}/{d_s * 1000.0:.0f}mm, L={l_p * 1000.0:.0f}mm)')
            dp_pa += (0.025 * (l_p / d_t) + 0.12) * q_dyn
        else:
            raise TypeError(f'Unsupported muffler element type: {type(elem).__name__}.')

    tl_list: list[float] = []
    for f_hz in freq_arr:
        omega = 2.0 * math.pi * float(f_hz)
        k_w = omega / g.speed_of_sound_m_s
        t_tot = np.eye(2, dtype=complex)
        for kind, data in parsed_elems:
            if kind == 'expansion':
                d_ch, l_ch = data
                s_ch = 0.25 * math.pi * (d_ch ** 2)
                y_ch = (g.density_kg_m3 * g.speed_of_sound_m_s) / s_ch
                t_el = _tm_straight_duct(k_w, l_ch, y_ch)
            elif kind == 'helmholtz':
                d_n, l_n, vol_m3, r_damp = data
                a_n = 0.25 * math.pi * (d_n ** 2)
                l_eff = l_n + 0.85 * d_n
                r_ac = r_damp * (g.density_kg_m3 * g.speed_of_sound_m_s / a_n)
                inert = omega * g.density_kg_m3 * l_eff / a_n
                comp = (g.density_kg_m3 * (g.speed_of_sound_m_s ** 2)) / (omega * vol_m3)
                z_b = complex(r_ac, inert - comp)
                t_el = _tm_shunt_impedance(z_b)
            else:
                d_t, d_s, l_p, por, alpha_abs = data
                s_eff = 0.25 * math.pi * (d_t ** 2 + por * (d_s ** 2 - d_t ** 2))
                y_p = (g.density_kg_m3 * g.speed_of_sound_m_s) / s_eff
                # Complex wavenumber with dissipative liner attenuation
                alpha_neper = (alpha_abs * math.sqrt(por)) / max(d_t, 1e-3) * min(1.0, float(f_hz) / 500.0)
                k_eff = complex(k_w, -alpha_neper)
                t_el = _tm_straight_duct(k_eff, l_p, y_p)
            t_tot = t_tot @ t_el

        t11, t12, t21, t22 = t_tot[0, 0], t_tot[0, 1], t_tot[1, 0], t_tot[1, 1]
        amp = 0.5 * abs(t11 + t12 / y_ref + t21 * y_ref + t22)
        tl_db = 20.0 * math.log10(max(amp, 1.0))
        tl_list.append(tl_db)

    tl_arr = np.asarray(tl_list, dtype=float)
    peak_idx = int(np.argmax(tl_arr))
    warnings: list[str] = []
    if mach > 0.25:
        warnings.append(f'High exhaust Mach number (M={mach:.2f} > 0.25); flow-generated self-noise risk.')
    if dp_pa > 15000.0:
        warnings.append(f'Elevated muffler backpressure ({dp_pa / 1000.0:.2f} kPa > 15 kPa).')

    return MufflerAcousticResult(
        element_summary=tuple(summaries),
        frequencies_hz=tuple(float(f) for f in freq_arr),
        transmission_loss_db=tuple(float(v) for v in tl_arr),
        peak_tl_db=float(tl_arr[peak_idx]),
        peak_tl_freq_hz=float(freq_arr[peak_idx]),
        mean_tl_db=float(np.mean(tl_arr)),
        helmholtz_tuned_freqs_hz=tuple(helm_freqs),
        backpressure_pa=dp_pa,
        backpressure_kpa=dp_pa / 1000.0,
        mean_duct_mach=mach,
        warnings=tuple(warnings),
    )
