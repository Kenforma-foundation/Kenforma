"""Live OCC B-Rep Modal & Random Vibration (PSD Grms) Solver.

Extracts exact 3D mass & principal inertia tensor (`I_1, I_2, I_3`) directly
from an OCC ``TopoDS_Shape`` via ``brepgprop.VolumeProperties`` and solves:
  - 6-DOF rigid-body mounted natural frequencies (3 translational + 3 rotational)
  - First elastic bending Rayleigh-Ritz fundamental frequency
  - Miles' equation 3-sigma random vibration PSD response (`G_rms`)
  - Excitation-frequency separation margin audit
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ModalMountSpec:
    """Mounting stiffness, damping & random-vibration PSD environment."""

    density_kg_m3: float = 2700.0
    modulus_e_mpa: float = 68_900.0
    mount_kx_n_per_m: float = 1.5e6
    mount_ky_n_per_m: float = 1.5e6
    mount_kz_n_per_m: float = 2.4e6
    mount_span_mm: float = 80.0
    damping_ratio_zeta: float = 0.03
    psd_asd_g2_per_hz: float = 0.04
    excitation_freq_hz: float = 120.0
    min_separation_pct: float = 20.0

    def __post_init__(self) -> None:
        if self.density_kg_m3 <= 0.0 or self.modulus_e_mpa <= 0.0:
            raise ValueError('density_kg_m3 and modulus_e_mpa must be > 0.')
        if min(self.mount_kx_n_per_m, self.mount_ky_n_per_m, self.mount_kz_n_per_m) <= 0.0:
            raise ValueError('Mount stiffnesses must be > 0.')
        if not (0.001 <= self.damping_ratio_zeta < 1.0):
            raise ValueError('damping_ratio_zeta must be in [0.001, 1.0).')


@dataclass(frozen=True)
class ExtractedInertiaProps:
    """Mass, principal moments of inertia & envelope extracted from live OCC B-Rep."""

    volume_mm3: float
    mass_kg: float
    center_of_mass_mm: tuple[float, float, float]
    principal_inertia_kg_m2: tuple[float, float, float]
    bbox_mm: tuple[float, float, float]


@dataclass(frozen=True)
class ModalModeInfo:
    """Single natural frequency mode summary."""

    mode_index: int
    kind: str
    frequency_hz: float
    miles_grms: float


@dataclass(frozen=True)
class CoupledModalResult:
    """First 6 natural frequencies, Rayleigh-Ritz elastic mode & PSD Grms report."""

    inertia: ExtractedInertiaProps
    modes_hz: tuple[float, ...]
    modes: tuple[ModalModeInfo, ...]
    fundamental_hz: float
    elastic_bending_hz: float
    peak_miles_grms: float
    rss_total_grms: float
    min_separation_pct: float
    passes_separation_margin: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['inertia'] = asdict(self.inertia)
        data['modes'] = [asdict(m) for m in self.modes]
        return data


def extract_inertia_from_brep(shape: Any, *, density_kg_m3: float = 2700.0) -> ExtractedInertiaProps:
    """Extract live volume, mass, CoM & principal inertia tensor from OCC B-Rep."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())
    mass_kg = vol_mm3 * 1e-9 * density_kg_m3
    com = vp.CentreOfMass()

    pprops = vp.PrincipalProperties()
    ixx_raw, iyy_raw, izz_raw = pprops.Moments()
    # OCC returns volume-weighted moments in mm^5 -> convert to kg*m^2 via density * 1e-15
    scale = density_kg_m3 * 1e-15
    inertias = tuple(sorted([max(float(ixx_raw) * scale, 1e-9), max(float(iyy_raw) * scale, 1e-9), max(float(izz_raw) * scale, 1e-9)]))

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = (round(max(xmax - xmin, 1e-3), 4), round(max(ymax - ymin, 1e-3), 4), round(max(zmax - zmin, 1e-3), 4))

    return ExtractedInertiaProps(
        volume_mm3=round(vol_mm3, 4),
        mass_kg=round(mass_kg, 6),
        center_of_mass_mm=(round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4)),
        principal_inertia_kg_m2=(inertias[0], inertias[1], inertias[2]),
        bbox_mm=dims,
    )


def solve_coupled_modal(
    inertia: ExtractedInertiaProps,
    spec: ModalMountSpec | None = None,
) -> CoupledModalResult:
    """Solve 6-DOF mounted modes, Rayleigh-Ritz elastic mode & Miles PSD Grms."""
    cfg = spec or ModalMountSpec()
    m = max(inertia.mass_kg, 1e-6)
    i1, i2, i3 = inertia.principal_inertia_kg_m2
    arm_m = 0.5 * cfg.mount_span_mm * 1e-3

    # Rotational mount stiffnesses derived from translational mounts at +/- arm_m
    k_rx = cfg.mount_kz_n_per_m * (arm_m ** 2)
    k_ry = cfg.mount_kz_n_per_m * (arm_m ** 2)
    k_rz = 0.5 * (cfg.mount_kx_n_per_m + cfg.mount_ky_n_per_m) * (arm_m ** 2)

    raw_modes = [
        ('trans_x', math.sqrt(cfg.mount_kx_n_per_m / m) / (2.0 * math.pi)),
        ('trans_y', math.sqrt(cfg.mount_ky_n_per_m / m) / (2.0 * math.pi)),
        ('trans_z', math.sqrt(cfg.mount_kz_n_per_m / m) / (2.0 * math.pi)),
        ('rot_x', math.sqrt(k_rx / max(i1, 1e-9)) / (2.0 * math.pi)),
        ('rot_y', math.sqrt(k_ry / max(i2, 1e-9)) / (2.0 * math.pi)),
        ('rot_z', math.sqrt(k_rz / max(i3, 1e-9)) / (2.0 * math.pi)),
    ]
    raw_modes.sort(key=_second_item)

    q_factor = 1.0 / (2.0 * cfg.damping_ratio_zeta)
    mode_infos: list[ModalModeInfo] = []
    for idx, (kind, fn) in enumerate(raw_modes, start=1):
        grms = math.sqrt(0.5 * math.pi * fn * q_factor * cfg.psd_asd_g2_per_hz)
        mode_infos.append(ModalModeInfo(idx, kind, round(fn, 3), round(grms, 4)))

    # Rayleigh-Ritz first elastic bending mode of simply-supported equivalent span
    dims_sorted = sorted(inertia.bbox_mm)
    h_m, b_m, l_m = dims_sorted[0] * 1e-3, dims_sorted[1] * 1e-3, dims_sorted[2] * 1e-3
    i_bend = b_m * (h_m ** 3) / 12.0
    e_pa = cfg.modulus_e_mpa * 1e6
    f_elastic = (math.pi / (2.0 * max(l_m ** 2, 1e-9))) * math.sqrt(e_pa * i_bend / max(m / max(l_m, 1e-6), 1e-9))

    freqs = tuple(mi.frequency_hz for mi in mode_infos)
    rss_grms = math.sqrt(sum(mi.miles_grms ** 2 for mi in mode_infos))
    seps = [abs(fn - cfg.excitation_freq_hz) / max(cfg.excitation_freq_hz, 1e-6) * 100.0 for fn in freqs]
    min_sep = min(seps)

    return CoupledModalResult(
        inertia=inertia,
        modes_hz=freqs,
        modes=tuple(mode_infos),
        fundamental_hz=freqs[0],
        elastic_bending_hz=round(f_elastic, 2),
        peak_miles_grms=max(mi.miles_grms for mi in mode_infos),
        rss_total_grms=round(rss_grms, 4),
        min_separation_pct=round(min_sep, 2),
        passes_separation_margin=(min_sep >= cfg.min_separation_pct),
    )


def _second_item(pair: tuple[str, float]) -> float:
    return pair[1]


def analyze_brep_modal(shape: Any, spec: ModalMountSpec | None = None) -> CoupledModalResult:
    """Extract live OCC mass/inertia and solve 6-DOF modal & PSD vibration response."""
    cfg = spec or ModalMountSpec()
    inertia = extract_inertia_from_brep(shape, density_kg_m3=cfg.density_kg_m3)
    return solve_coupled_modal(inertia, cfg)
