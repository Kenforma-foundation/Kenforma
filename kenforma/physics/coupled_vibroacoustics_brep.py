"""Live OCC B-Rep Panel Vibro-Acoustics Engine (Coincidence Freq, Radiation Efficiency & dB SPL).

Extracts the largest radiating panel area & effective wall thickness directly
from an OCC ``TopoDS_Shape`` and computes:
  - Bending stiffness ``D = E * h^3 / (12 * (1 - nu^2))`` & critical coincidence frequency ``f_c``
  - Maidanik/Leppington acoustic radiation efficiency ``sigma_rad(f)``
  - Radiated sound power ``W_rad`` (Watts), SWL (dB re 1 pW) & free-field SPL (dB re 20 uPa)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class VibroAcousticSpec:
    """Panel material, excitation frequency, RMS velocity & acoustic medium spec."""

    e_mpa: float = 68_900.0
    nu: float = 0.33
    density_kg_m3: float = 2700.0
    excitation_freq_hz: float = 1000.0
    rms_surface_velocity_m_s: float = 0.005
    air_density_kg_m3: float = 1.225
    speed_of_sound_m_s: float = 343.0
    observer_distance_m: float = 1.0
    max_allowable_spl_db: float = 85.0

    def __post_init__(self) -> None:
        if self.e_mpa <= 0.0 or self.density_kg_m3 <= 0.0 or self.excitation_freq_hz <= 0.0:
            raise ValueError('Material and excitation frequency must be > 0.')
        if self.rms_surface_velocity_m_s < 0.0 or self.observer_distance_m <= 0.0:
            raise ValueError('Velocity must be >= 0 and observer_distance_m > 0.')


@dataclass(frozen=True)
class ExtractedRadiatingPanel:
    """Radiating panel dimensions extracted from a live OCC solid."""

    panel_length_mm: float
    panel_width_mm: float
    thickness_mm: float
    radiating_area_m2: float
    perimeter_m: float


@dataclass(frozen=True)
class CoupledVibroAcousticResult:
    """Coincidence frequency, radiation efficiency & radiated dB SPL report."""

    panel: ExtractedRadiatingPanel
    bending_stiffness_nm: float
    coincidence_freq_hz: float
    radiation_efficiency: float
    radiated_power_w: float
    sound_power_level_db: float
    sound_pressure_level_db: float
    passes_spl_limit: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['panel'] = asdict(self.panel)
        return data


def extract_radiating_panel_from_brep(shape: Any) -> ExtractedRadiatingPanel:
    """Extract dominant panel span, width & thickness from live OCC bounding box."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([max(xmax - xmin, 0.5), max(ymax - ymin, 0.5), max(zmax - zmin, 0.5)])
    h_mm, w_mm, l_mm = dims[0], dims[1], dims[2]
    area_m2 = (w_mm * 1e-3) * (l_mm * 1e-3)
    perim_m = 2.0 * (w_mm + l_mm) * 1e-3
    return ExtractedRadiatingPanel(
        panel_length_mm=round(l_mm, 3),
        panel_width_mm=round(w_mm, 3),
        thickness_mm=round(h_mm, 3),
        radiating_area_m2=round(area_m2, 6),
        perimeter_m=round(perim_m, 4),
    )


def solve_coupled_vibroacoustics(
    panel: ExtractedRadiatingPanel,
    spec: VibroAcousticSpec | None = None,
) -> CoupledVibroAcousticResult:
    """Solve panel critical coincidence frequency, radiation efficiency & dB SPL."""
    cfg = spec or VibroAcousticSpec()
    e_pa = cfg.e_mpa * 1e6
    h_m = panel.thickness_mm * 1e-3
    d_bend = e_pa * (h_m ** 3) / (12.0 * (1.0 - cfg.nu ** 2))
    surf_mass = cfg.density_kg_m3 * h_m

    # Critical coincidence frequency f_c = (c^2 / (2*pi)) * sqrt(m'' / D)
    f_c = (cfg.speed_of_sound_m_s ** 2 / (2.0 * math.pi)) * math.sqrt(surf_mass / max(d_bend, 1e-12))

    # Radiation efficiency sigma_rad(f / f_c)
    ratio = cfg.excitation_freq_hz / max(f_c, 1e-6)
    if ratio >= 1.05:
        sigma_rad = min(1.0 / math.sqrt(max(1.0 - 1.0 / ratio, 0.05)), 2.5)
    elif ratio >= 0.95:
        sigma_rad = 1.4
    else:
        # Sub-critical edge-mode Maidanik estimate
        lam_c = cfg.speed_of_sound_m_s / max(f_c, 1.0)
        sigma_rad = min(
            max((panel.perimeter_m * lam_c / max(panel.radiating_area_m2, 1e-6)) * 0.06 * math.sqrt(ratio), 0.005),
            1.0,
        )

    z_air = cfg.air_density_kg_m3 * cfg.speed_of_sound_m_s
    w_rad = z_air * panel.radiating_area_m2 * sigma_rad * (cfg.rms_surface_velocity_m_s ** 2)
    swl_db = 10.0 * math.log10(max(w_rad, 1e-18) / 1e-12)
    # Hemispherical free-field radiation at observer_distance_m
    spl_db = swl_db - 10.0 * math.log10(2.0 * math.pi * (cfg.observer_distance_m ** 2))

    return CoupledVibroAcousticResult(
        panel=panel,
        bending_stiffness_nm=round(d_bend, 4),
        coincidence_freq_hz=round(f_c, 2),
        radiation_efficiency=round(sigma_rad, 4),
        radiated_power_w=w_rad,
        sound_power_level_db=round(swl_db, 2),
        sound_pressure_level_db=round(spl_db, 2),
        passes_spl_limit=(spl_db <= cfg.max_allowable_spl_db),
    )


def analyze_brep_vibroacoustics(
    shape: Any,
    spec: VibroAcousticSpec | None = None,
) -> CoupledVibroAcousticResult:
    """Extract live OCC panel dimensions and solve radiated acoustic dB SPL."""
    panel = extract_radiating_panel_from_brep(shape)
    return solve_coupled_vibroacoustics(panel, spec)
