"""FEM v17: Welded Lug & Clevis Pin-Bearing, Tear-Out & Net-Section Analysis.

Pure Python + NumPy implementation of NASA-STD-5020 / Bruhn C9 / AISC D5
axial and oblique lug-and-clevis joint analysis:
- Axial net-section tension (with width-ratio efficiency knockdown)
- Double-plane 40-deg shear tear-out
- Pin-hole bearing (with e/D and D/t efficiency curves)
- Transverse (90-deg) hoop-tension / bearing via Bruhn 4-section effective area
- Oblique load interaction curve: R_a^1.6 + R_tr^1.6 <= 1.0
- Pin double-shear and plastic bending allowables in a symmetric clevis

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {val_mm:.4f} mm.')
    else:
        if val_mm <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


@dataclass(frozen=True)
class LugMaterial:
    """Isotropic metallic strength allowables for lug or clevis pin (MPa)."""

    name: str
    f_tu_mpa: float
    f_ty_mpa: float
    f_su_mpa: float
    f_bru_mpa: float
    f_bry_mpa: float

    def __post_init__(self) -> None:
        for field_name in (
            'f_tu_mpa',
            'f_ty_mpa',
            'f_su_mpa',
            'f_bru_mpa',
            'f_bry_mpa',
        ):
            val = getattr(self, field_name)
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'{field_name} must be finite and > 0.')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


LUG_MATERIALS: dict[str, LugMaterial] = {
    'al_7075_t6': LugMaterial('Al 7075-T6', 572.0, 503.0, 331.0, 827.0, 655.0),
    'al_6061_t6': LugMaterial('Al 6061-T6', 310.0, 276.0, 207.0, 552.0, 386.0),
    'steel_4130': LugMaterial('4130 Steel', 670.0, 460.0, 415.0, 1100.0, 760.0),
    'steel_17_4ph': LugMaterial('17-4PH H900', 1310.0, 1170.0, 790.0, 2070.0, 1650.0),
    'ti_6al_4v': LugMaterial('Ti-6Al-4V', 950.0, 880.0, 550.0, 1620.0, 1320.0),
    'inconel_718': LugMaterial('Inconel 718', 1240.0, 1035.0, 745.0, 1930.0, 1520.0),
}


@dataclass(frozen=True)
class ClevisLugGeometry:
    """Parametric lug & clevis joint geometry (Pint length Quantities)."""

    hole_diameter: Any
    outer_width: Any
    edge_distance: Any
    lug_thickness: Any
    pin_diameter: Any = None
    clevis_gap: Any = 0.0 * mm
    clevis_ear_thickness: Any = None


@dataclass(frozen=True)
class LugAnalysisResult:
    """Complete NASA/AISC lug & clevis pin-joint strength evaluation."""

    lug_material: str
    pin_material: str
    e_over_d: float
    w_over_d: float
    d_over_t: float
    net_edge_distance_mm: float
    design_load_n: float
    axial_load_n: float
    transverse_load_n: float
    load_angle_deg: float
    p_net_tension_n: float
    p_shear_tearout_n: float
    p_bearing_n: float
    p_axial_allowable_n: float
    p_transverse_allowable_n: float
    p_pin_shear_n: float
    p_pin_bending_n: float
    axial_ratio: float
    transverse_ratio: float
    oblique_interaction_sum: float
    oblique_interaction_ratio: float
    pin_shear_ratio: float
    pin_bending_ratio: float
    governing_mode: str
    margin_of_safety: float
    is_acceptable: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def _resolve_material(material: LugMaterial | str) -> LugMaterial:
    if isinstance(material, LugMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in LUG_MATERIALS:
            return LUG_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. '
            f'Available: {", ".join(sorted(LUG_MATERIALS))}.'
        )
    raise TypeError(
        f'material must be LugMaterial or preset str, got {type(material).__name__}.'
    )


def _axial_tension_efficiency(w_over_d: float) -> float:
    """Bruhn/NASA net-section tension efficiency factor K_t vs W/D."""
    # Smooth piecewise interpolation of Melcon-Hoblit / Bruhn C9 curve
    xp = np.array([1.1, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0], dtype=float)
    fp = np.array([0.74, 0.84, 0.91, 0.94, 0.96, 0.98, 1.00], dtype=float)
    return float(np.interp(w_over_d, xp, fp))


def _bearing_efficiency(e_over_d: float, d_over_t: float) -> float:
    """Bruhn/NASA pin-hole bearing efficiency K_br(e/D, D/t)."""
    xp = np.array([0.6, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0], dtype=float)
    fp = np.array([0.35, 0.95, 1.28, 1.55, 1.85, 1.95, 2.00], dtype=float)
    k_br = float(np.interp(e_over_d, xp, fp))
    # Thin-lug buckling knockdown when D/t > 5
    if d_over_t > 5.0:
        knockdown = max(0.60, 1.0 - 0.04 * (d_over_t - 5.0))
        k_br *= knockdown
    return k_br


def _transverse_efficiency(a_av_over_a_br: float) -> float:
    """Bruhn/NASA transverse lug efficiency K_tru vs A_av / A_br."""
    xp = np.array([0.2, 0.4, 0.6, 0.8, 1.0, 1.4, 2.0], dtype=float)
    fp = np.array([0.28, 0.56, 0.82, 1.02, 1.15, 1.28, 1.35], dtype=float)
    return float(np.interp(a_av_over_a_br, xp, fp))


def analyze_clevis_lug(
    geometry: ClevisLugGeometry,
    lug_material: LugMaterial | str = 'al_7075_t6',
    pin_material: LugMaterial | str = 'steel_17_4ph',
    applied_load_n: float = 10000.0,
    load_angle_deg: float = 0.0,
    safety_factor: float = 1.5,
    fitting_factor: float = 1.15,
) -> LugAnalysisResult:
    """Analyze a welded lug / clevis pin joint under axial or oblique loading.

    All dimensional parameters on ``geometry`` must be Pint length Quantities.
    Forces are in Newtons (N), angles in degrees [0, 90], stresses in MPa
    (1 MPa * 1 mm^2 = 1 N).
    """
    if not isinstance(geometry, ClevisLugGeometry):
        raise TypeError(
            f'geometry must be ClevisLugGeometry, got {type(geometry).__name__}.'
        )
    lug_mat = _resolve_material(lug_material)
    pin_mat = _resolve_material(pin_material)

    d_mm = _length_mm(geometry.hole_diameter, 'hole_diameter')
    w_mm = _length_mm(geometry.outer_width, 'outer_width')
    e_mm = _length_mm(geometry.edge_distance, 'edge_distance')
    t_mm = _length_mm(geometry.lug_thickness, 'lug_thickness')
    dp_mm = (
        d_mm
        if geometry.pin_diameter is None
        else _length_mm(geometry.pin_diameter, 'pin_diameter')
    )
    gap_mm = _length_mm(geometry.clevis_gap, 'clevis_gap', allow_zero=True)
    t2_mm = (
        0.5 * t_mm
        if geometry.clevis_ear_thickness is None
        else _length_mm(geometry.clevis_ear_thickness, 'clevis_ear_thickness')
    )

    if w_mm <= d_mm:
        raise ValueError(
            f'outer_width ({w_mm:.3f} mm) must exceed hole_diameter ({d_mm:.3f} mm).'
        )
    if e_mm <= 0.5 * d_mm:
        raise ValueError(
            f'edge_distance ({e_mm:.3f} mm) must exceed hole radius ({0.5 * d_mm:.3f} mm).'
        )
    if dp_mm > d_mm:
        raise ValueError(
            f'pin_diameter ({dp_mm:.3f} mm) cannot exceed hole_diameter ({d_mm:.3f} mm).'
        )

    load_n = float(applied_load_n)
    angle_deg = float(load_angle_deg)
    sf = float(safety_factor)
    ff = float(fitting_factor)
    if not math.isfinite(load_n) or load_n <= 0.0:
        raise ValueError(f'applied_load_n must be finite and > 0, got {load_n}.')
    if not math.isfinite(angle_deg) or not (0.0 <= angle_deg <= 90.0):
        raise ValueError(
            f'load_angle_deg must be within [0, 90] deg, got {angle_deg}.'
        )
    if not math.isfinite(sf) or sf <= 0.0:
        raise ValueError(f'safety_factor must be > 0, got {sf}.')
    if not math.isfinite(ff) or ff <= 0.0:
        raise ValueError(f'fitting_factor must be > 0, got {ff}.')

    e_over_d = e_mm / d_mm
    w_over_d = w_mm / d_mm
    d_over_t = d_mm / t_mm
    net_edge_mm = e_mm - 0.5 * d_mm

    design_load_n = load_n * sf * ff
    rad = math.radians(angle_deg)
    axial_load_n = design_load_n * math.cos(rad)
    transverse_load_n = design_load_n * math.sin(rad)

    # 1. Axial net-section tension allowable (N = MPa * mm^2)
    k_t = _axial_tension_efficiency(w_over_d)
    a_net_mm2 = (w_mm - d_mm) * t_mm
    p_net_tension_n = k_t * lug_mat.f_tu_mpa * a_net_mm2

    # 2. Double-plane shear tear-out allowable (40-deg shear planes per Bruhn C9)
    l_shear_mm = max(1e-6, e_mm - 0.5 * d_mm * math.cos(math.radians(40.0)))
    a_shear_mm2 = 2.0 * l_shear_mm * t_mm
    p_shear_tearout_n = lug_mat.f_su_mpa * a_shear_mm2

    # 3. Pin-hole bearing allowable (capped by material F_bru * D * t)
    k_br = _bearing_efficiency(e_over_d, d_over_t)
    a_br_mm2 = d_mm * t_mm
    p_bearing_n = min(k_br * lug_mat.f_tu_mpa, lug_mat.f_bru_mpa) * a_br_mm2

    p_axial_allowable_n = min(p_net_tension_n, p_shear_tearout_n, p_bearing_n)

    # 4. Transverse (90-deg) hoop-tension / bearing allowable (Bruhn 4-section)
    r_hole = 0.5 * d_mm
    side_net = 0.5 * (w_mm - d_mm)
    # Effective radial ligaments at 45 deg, 0 deg (end), 90 deg (side), 135 deg
    lig_1 = min(side_net, net_edge_mm) * math.sqrt(2.0)
    lig_1 = max(min(side_net, net_edge_mm), min(lig_1, 1.3 * side_net))
    lig_2 = net_edge_mm
    lig_3 = side_net
    lig_4 = side_net + 0.25 * r_hole
    a1, a2, a3, a4 = lig_1 * t_mm, lig_2 * t_mm, lig_3 * t_mm, lig_4 * t_mm
    a_av_mm2 = 6.0 / (3.0 / a1 + 1.0 / a2 + 1.0 / a3 + 1.0 / a4)
    k_tru = _transverse_efficiency(a_av_mm2 / a_br_mm2)
    p_transverse_allowable_n = min(
        k_tru * lug_mat.f_tu_mpa * a_br_mm2,
        lug_mat.f_bru_mpa * a_br_mm2,
    )

    # 5. Pin double-shear & symmetric clevis plastic bending allowables
    a_pin_mm2 = 0.25 * math.pi * (dp_mm ** 2)
    p_pin_shear_n = 2.0 * a_pin_mm2 * pin_mat.f_su_mpa

    # Symmetric clevis bending moment arm: b = t/4 + t2/2 + gap
    moment_arm_mm = 0.25 * t_mm + 0.5 * t2_mm + gap_mm
    z_plastic_mm3 = (dp_mm ** 3) / 6.0
    m_ult_nmm = pin_mat.f_tu_mpa * z_plastic_mm3
    p_pin_bending_n = (2.0 * m_ult_nmm) / moment_arm_mm

    # 6. Utilization ratios & NASA oblique interaction R_a^1.6 + R_tr^1.6 <= 1.0
    axial_ratio = axial_load_n / p_axial_allowable_n
    transverse_ratio = transverse_load_n / p_transverse_allowable_n
    oblique_sum = (axial_ratio ** 1.6) + (transverse_ratio ** 1.6)
    oblique_ratio = oblique_sum ** (1.0 / 1.6) if oblique_sum > 0.0 else 0.0

    pin_shear_ratio = design_load_n / p_pin_shear_n
    pin_bending_ratio = design_load_n / p_pin_bending_n

    # Determine governing failure mode
    axial_modes = (
        (p_net_tension_n, 'net_section_tension'),
        (p_shear_tearout_n, 'shear_tear_out'),
        (p_bearing_n, 'pin_hole_bearing'),
    )
    gov_axial_mode = min(axial_modes)[1]

    max_util = max(oblique_ratio, pin_shear_ratio, pin_bending_ratio)
    if pin_bending_ratio >= max_util and pin_bending_ratio > oblique_ratio:
        governing_mode = 'pin_bending'
    elif pin_shear_ratio >= max_util and pin_shear_ratio > oblique_ratio:
        governing_mode = 'pin_double_shear'
    elif angle_deg == 0.0:
        governing_mode = gov_axial_mode
    elif angle_deg == 90.0:
        governing_mode = 'transverse_hoop_tension'
    else:
        governing_mode = 'oblique_interaction'

    margin_of_safety = (1.0 / max_util) - 1.0 if max_util > 0.0 else float('inf')

    warnings: list[str] = []
    if e_over_d < 1.5:
        warnings.append(
            f'Low edge-distance ratio e/D={e_over_d:.2f} (< 1.5); high shear tear-out risk.'
        )
    if w_over_d < 2.0:
        warnings.append(
            f'Narrow lug width ratio W/D={w_over_d:.2f} (< 2.0); elevated net-section stress.'
        )
    if d_over_t > 5.0:
        warnings.append(
            f'Thin lug ratio D/t={d_over_t:.2f} (> 5.0); bearing buckling knockdown applied.'
        )
    if margin_of_safety < 0.0:
        warnings.append(
            f'Negative margin of safety (MS={margin_of_safety:.3f}) governed by {governing_mode}.'
        )

    return LugAnalysisResult(
        lug_material=lug_mat.name,
        pin_material=pin_mat.name,
        e_over_d=e_over_d,
        w_over_d=w_over_d,
        d_over_t=d_over_t,
        net_edge_distance_mm=net_edge_mm,
        design_load_n=design_load_n,
        axial_load_n=axial_load_n,
        transverse_load_n=transverse_load_n,
        load_angle_deg=angle_deg,
        p_net_tension_n=p_net_tension_n,
        p_shear_tearout_n=p_shear_tearout_n,
        p_bearing_n=p_bearing_n,
        p_axial_allowable_n=p_axial_allowable_n,
        p_transverse_allowable_n=p_transverse_allowable_n,
        p_pin_shear_n=p_pin_shear_n,
        p_pin_bending_n=p_pin_bending_n,
        axial_ratio=axial_ratio,
        transverse_ratio=transverse_ratio,
        oblique_interaction_sum=oblique_sum,
        oblique_interaction_ratio=oblique_ratio,
        pin_shear_ratio=pin_shear_ratio,
        pin_bending_ratio=pin_bending_ratio,
        governing_mode=governing_mode,
        margin_of_safety=margin_of_safety,
        is_acceptable=margin_of_safety >= 0.0,
        warnings=tuple(warnings),
    )


def sweep_lug_oblique_envelope(
    geometry: ClevisLugGeometry,
    lug_material: LugMaterial | str = 'al_7075_t6',
    pin_material: LugMaterial | str = 'steel_17_4ph',
    applied_load_n: float = 10000.0,
    angles_deg: Sequence[float] = (0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0),
    safety_factor: float = 1.5,
    fitting_factor: float = 1.15,
) -> list[dict[str, Any]]:
    """Sweep load angles from 0 to 90 deg and return oblique interaction points."""
    if not angles_deg:
        raise ValueError('angles_deg must be non-empty.')
    points: list[dict[str, Any]] = []
    for ang in angles_deg:
        res = analyze_clevis_lug(
            geometry=geometry,
            lug_material=lug_material,
            pin_material=pin_material,
            applied_load_n=applied_load_n,
            load_angle_deg=float(ang),
            safety_factor=safety_factor,
            fitting_factor=fitting_factor,
        )
        points.append(
            {
                'load_angle_deg': res.load_angle_deg,
                'axial_ratio': res.axial_ratio,
                'transverse_ratio': res.transverse_ratio,
                'oblique_interaction_sum': res.oblique_interaction_sum,
                'margin_of_safety': res.margin_of_safety,
                'governing_mode': res.governing_mode,
                'is_acceptable': res.is_acceptable,
            }
        )
    return points
