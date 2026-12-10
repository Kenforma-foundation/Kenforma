"""Pure-Python + NumPy 1D thermal heat-transfer engine (zero OCC/Qt imports).

Provides:
1. :class:`ThermalLayer`, :class:`CompositeWallResult`, and :func:`analyze_composite_wall`
   — 1D series conduction + optional hot/cold convection resistances, total heat transfer (W),
   heat flux (W/m^2), and exact interface temperatures (°C).
2. :class:`FinAnalysisResult` and :func:`analyze_cooling_fin` — exact analytical rectangular
   cooling fin parameter ``m``, efficiency ``eta_f``, effectiveness ``epsilon_f``, and
   dissipated heat (W) for insulated or convective tip boundary conditions.
3. :class:`RadiationResult` and :func:`compute_radiation_heat_transfer` — exact
   Stefan-Boltzmann radiation and linearized radiative heat-transfer coefficient ``h_rad``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

STEFAN_BOLTZMANN = 5.670374419e-8  # W / (m^2 * K^4)
ABS_ZERO_C = -273.15


def _req_len_m(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 5.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val!r}')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    mag = float(val)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}')
    return mag


def _req_temp_c(val: Any, name: str) -> float:
    mag = float(val)
    if not math.isfinite(mag) or mag <= ABS_ZERO_C:
        raise ValueError(f'{name} must be finite and > {ABS_ZERO_C} °C, got {val!r}')
    return mag


class ThermalLayer:
    """Single planar solid conduction layer with strict Pint thickness validation."""

    __slots__ = ('name', 'thickness_m', 'thickness_mm', 'conductivity_w_mk')

    def __init__(self, name: str, thickness: Any, conductivity_w_mk: float) -> None:
        if not str(name).strip():
            raise ValueError('ThermalLayer.name must be non-empty.')
        t_m = _req_len_m(thickness, f'{name}.thickness')
        k = _req_pos_float(conductivity_w_mk, f'{name}.conductivity_w_mk')
        self.name: str = str(name)
        self.thickness_m: float = t_m
        self.thickness_mm: float = t_m * 1000.0
        self.conductivity_w_mk: float = k

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'thickness_mm': round(self.thickness_mm, 6),
            'conductivity_w_mk': round(self.conductivity_w_mk, 6),
        }


@dataclass(frozen=True)
class CompositeWallResult:
    """1D multi-layer composite wall heat transfer & interface temperature report."""

    area_mm2: float
    t_hot_c: float
    t_cold_c: float
    layer_resistances_k_w: tuple[tuple[str, float], ...]
    r_conv_hot_k_w: float
    r_conv_cold_k_w: float
    total_resistance_k_w: float
    heat_transfer_w: float
    heat_flux_w_m2: float
    interface_temps_c: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'area_mm2': round(self.area_mm2, 6),
            't_hot_c': round(self.t_hot_c, 6),
            't_cold_c': round(self.t_cold_c, 6),
            'layer_resistances_k_w': [
                {'name': n, 'r_k_w': round(r, 6)} for n, r in self.layer_resistances_k_w
            ],
            'r_conv_hot_k_w': round(self.r_conv_hot_k_w, 6),
            'r_conv_cold_k_w': round(self.r_conv_cold_k_w, 6),
            'total_resistance_k_w': round(self.total_resistance_k_w, 6),
            'heat_transfer_w': round(self.heat_transfer_w, 6),
            'heat_flux_w_m2': round(self.heat_flux_w_m2, 6),
            'interface_temps_c': [round(t, 6) for t in self.interface_temps_c],
        }


def analyze_composite_wall(
    layers: Sequence[ThermalLayer],
    area_mm2: float,
    t_hot_c: float,
    t_cold_c: float,
    h_hot_w_m2k: float | None = None,
    h_cold_w_m2k: float | None = None,
) -> CompositeWallResult:
    """Compute series thermal resistances, heat transfer (W), heat flux, and interface temperatures."""
    if not layers:
        raise ValueError('layers must be non-empty.')
    for idx, layer in enumerate(layers):
        if not isinstance(layer, ThermalLayer):
            raise TypeError(f'layers[{idx}] must be a ThermalLayer, got {type(layer).__name__}.')

    a_mm2 = _req_pos_float(area_mm2, 'area_mm2')
    area_m2 = a_mm2 * 1e-6
    t_hot = _req_temp_c(t_hot_c, 't_hot_c')
    t_cold = _req_temp_c(t_cold_c, 't_cold_c')

    r_hot = 1.0 / (_req_pos_float(h_hot_w_m2k, 'h_hot_w_m2k') * area_m2) if h_hot_w_m2k is not None else 0.0
    r_cold = 1.0 / (_req_pos_float(h_cold_w_m2k, 'h_cold_w_m2k') * area_m2) if h_cold_w_m2k is not None else 0.0

    layer_r = [(ly.name, ly.thickness_m / (ly.conductivity_w_mk * area_m2)) for ly in layers]
    r_tot = r_hot + float(np.sum([r for _, r in layer_r])) + r_cold
    q_w = (t_hot - t_cold) / r_tot
    q_flux = q_w / area_m2

    # Compute exact solid-wall interface temperatures from hot surface to cold surface
    t_cur = t_hot - q_w * r_hot
    temps = [t_cur]
    for _, r_val in layer_r:
        t_cur -= q_w * r_val
        temps.append(t_cur)

    return CompositeWallResult(
        area_mm2=a_mm2,
        t_hot_c=t_hot,
        t_cold_c=t_cold,
        layer_resistances_k_w=tuple(layer_r),
        r_conv_hot_k_w=r_hot,
        r_conv_cold_k_w=r_cold,
        total_resistance_k_w=r_tot,
        heat_transfer_w=q_w,
        heat_flux_w_m2=q_flux,
        interface_temps_c=tuple(temps),
    )


@dataclass(frozen=True)
class FinAnalysisResult:
    """Rectangular convective cooling fin efficiency, effectiveness, and heat dissipation."""

    tip_condition: str
    length_mm: float
    thickness_mm: float
    width_mm: float
    fin_param_m_inv_m: float
    efficiency: float
    effectiveness: float
    heat_dissipated_w: float
    surface_area_mm2: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'tip_condition': self.tip_condition,
            'length_mm': round(self.length_mm, 6),
            'thickness_mm': round(self.thickness_mm, 6),
            'width_mm': round(self.width_mm, 6),
            'fin_param_m_inv_m': round(self.fin_param_m_inv_m, 6),
            'efficiency': round(self.efficiency, 6),
            'effectiveness': round(self.effectiveness, 6),
            'heat_dissipated_w': round(self.heat_dissipated_w, 6),
            'surface_area_mm2': round(self.surface_area_mm2, 6),
        }


def analyze_cooling_fin(
    length: Any,
    thickness: Any,
    width: Any,
    conductivity_w_mk: float,
    h_conv_w_m2k: float,
    t_base_c: float,
    t_ambient_c: float,
    tip_condition: str = 'insulated',
) -> FinAnalysisResult:
    """Analyze a straight rectangular cooling fin (insulated or convective tip)."""
    L = _req_len_m(length, 'length')
    t = _req_len_m(thickness, 'thickness')
    w = _req_len_m(width, 'width')
    k = _req_pos_float(conductivity_w_mk, 'conductivity_w_mk')
    h = _req_pos_float(h_conv_w_m2k, 'h_conv_w_m2k')
    tb = _req_temp_c(t_base_c, 't_base_c')
    ta = _req_temp_c(t_ambient_c, 't_ambient_c')

    tip = str(tip_condition).strip().lower()
    if tip not in ('insulated', 'convective'):
        raise ValueError(f"tip_condition must be 'insulated' or 'convective', got {tip_condition!r}")

    ac = w * t
    perim = 2.0 * (w + t)
    m = math.sqrt((h * perim) / (k * ac))
    mL = m * L
    theta_b = tb - ta
    M_unit = math.sqrt(h * perim * k * ac)  # W / K

    if tip == 'insulated':
        a_f = perim * L
        q_per_k = M_unit * math.tanh(mL)
        eta = math.tanh(mL) / mL
    else:
        a_f = perim * L + ac
        h_mk = h / (m * k)
        sh, ch = math.sinh(mL), math.cosh(mL)
        q_per_k = M_unit * (sh + h_mk * ch) / (ch + h_mk * sh)
        eta = q_per_k / (h * a_f)

    q_w = q_per_k * theta_b
    eps = q_per_k / (h * ac)

    return FinAnalysisResult(
        tip_condition=tip,
        length_mm=L * 1000.0,
        thickness_mm=t * 1000.0,
        width_mm=w * 1000.0,
        fin_param_m_inv_m=m,
        efficiency=eta,
        effectiveness=eps,
        heat_dissipated_w=q_w,
        surface_area_mm2=a_f * 1e6,
    )


@dataclass(frozen=True)
class RadiationResult:
    """Stefan-Boltzmann radiative heat transfer and linearized h_rad report."""

    area_mm2: float
    emissivity: float
    t_surface_c: float
    t_ambient_c: float
    heat_transfer_w: float
    heat_flux_w_m2: float
    h_rad_w_m2k: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'area_mm2': round(self.area_mm2, 6),
            'emissivity': round(self.emissivity, 6),
            't_surface_c': round(self.t_surface_c, 6),
            't_ambient_c': round(self.t_ambient_c, 6),
            'heat_transfer_w': round(self.heat_transfer_w, 6),
            'heat_flux_w_m2': round(self.heat_flux_w_m2, 6),
            'h_rad_w_m2k': round(self.h_rad_w_m2k, 6),
        }


def compute_radiation_heat_transfer(
    area_mm2: float,
    emissivity: float,
    t_surface_c: float,
    t_ambient_c: float,
) -> RadiationResult:
    """Compute exact Stefan-Boltzmann radiation and linearized ``h_rad``."""
    a_mm2 = _req_pos_float(area_mm2, 'area_mm2')
    eps = float(emissivity)
    if not math.isfinite(eps) or not (0.0 < eps <= 1.0):
        raise ValueError(f'emissivity must be in (0, 1], got {emissivity!r}')
    ts_c = _req_temp_c(t_surface_c, 't_surface_c')
    ta_c = _req_temp_c(t_ambient_c, 't_ambient_c')

    ts_k = ts_c - ABS_ZERO_C
    ta_k = ta_c - ABS_ZERO_C
    area_m2 = a_mm2 * 1e-6
    q_flux = STEFAN_BOLTZMANN * eps * (ts_k**4 - ta_k**4)
    q_w = q_flux * area_m2
    h_rad = STEFAN_BOLTZMANN * eps * (ts_k + ta_k) * (ts_k**2 + ta_k**2)

    return RadiationResult(
        area_mm2=a_mm2,
        emissivity=eps,
        t_surface_c=ts_c,
        t_ambient_c=ta_c,
        heat_transfer_w=q_w,
        heat_flux_w_m2=q_flux,
        h_rad_w_m2k=h_rad,
    )
