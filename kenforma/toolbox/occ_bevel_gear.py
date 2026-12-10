"""OCC Straight/Spiral Bevel Gear & Right-Angle Mesh Builder.

All OpenCASCADE (``OCC.Core.*``) imports are strictly lazy inside OCC build
functions so importing this module requires ZERO OCC, PyQt6, or OpenGL.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'BevelGearBRepResult',
    'BevelGearMeshResult',
    'BevelGearPairSpec',
    'analyze_bevel_gear_pair',
    'build_bevel_gear_solid_occ',
]


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 3.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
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


def _req_int(val: Any, name: str, *, min_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    iv = int(val)
    if iv < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {iv}.')
    return iv


@dataclass(frozen=True)
class BevelGearPairSpec:
    """Straight or spiral bevel gear pair specification (strict Pint lengths)."""

    outer_module: Any
    z_pinion: int
    z_gear: int
    face_width: Any
    pressure_angle_deg: float = 20.0
    spiral_angle_deg: float = 0.0
    shaft_angle_deg: float = 90.0
    pinion_torque_nm: float = 50.0
    pinion_rpm: float = 1200.0
    hand: str = 'right'
    driving_direction: str = 'ccw'
    bore_diameter: Any = None
    hub_length: Any = None
    mounting_distance_pinion: Any = None
    mounting_distance_gear: Any = None


@dataclass(frozen=True)
class BevelGearMeshResult:
    """Pure-Python bevel gear pair geometry, forces, and AGMA stress analysis."""

    outer_module_mm: float
    mean_module_mm: float
    z_pinion: int
    z_gear: int
    gear_ratio: float
    pinion_pitch_diameter_mm: float
    gear_pitch_diameter_mm: float
    pinion_pitch_cone_deg: float
    gear_pitch_cone_deg: float
    outer_cone_distance_mm: float
    mean_cone_distance_mm: float
    face_width_mm: float
    max_recommended_face_width_mm: float
    face_width_ok: bool
    spiral_angle_deg: float
    pitch_line_velocity_m_s: float
    tangential_force_n: float
    pinion_radial_force_n: float
    pinion_axial_force_n: float
    gear_radial_force_n: float
    gear_axial_force_n: float
    agma_bending_stress_mpa: float
    agma_contact_stress_mpa: float
    min_mounting_distance_pinion_mm: float
    min_mounting_distance_gear_mm: float
    mounting_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BevelGearBRepResult:
    """Result of building a 3D OCC B-Rep bevel gear solid."""

    shape: Any
    is_gear: bool
    z_teeth: int
    pitch_cone_deg: float
    outer_pitch_radius_mm: float
    is_valid: bool
    volume_mm3: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_gear': self.is_gear,
            'z_teeth': self.z_teeth,
            'pitch_cone_deg': round(self.pitch_cone_deg, 4),
            'outer_pitch_radius_mm': round(self.outer_pitch_radius_mm, 4),
            'is_valid': self.is_valid,
            'volume_mm3': round(self.volume_mm3, 4),
            'bbox_min_mm': [round(v, 4) for v in self.bbox_min_mm],
            'bbox_max_mm': [round(v, 4) for v in self.bbox_max_mm],
        }


def analyze_bevel_gear_pair(spec: BevelGearPairSpec) -> BevelGearMeshResult:
    """Compute bevel gear pitch cones, cone distance, 3D separating forces, and AGMA stresses."""
    m = _req_len_mm(spec.outer_module, 'outer_module')
    b = _req_len_mm(spec.face_width, 'face_width')
    zp = _req_int(spec.z_pinion, 'z_pinion', min_val=10)
    zg = _req_int(spec.z_gear, 'z_gear', min_val=10)
    phi_deg = _req_float(spec.pressure_angle_deg, 'pressure_angle_deg', min_val=14.0)
    psi_deg = _req_float(spec.spiral_angle_deg, 'spiral_angle_deg', min_val=0.0)
    sigma_deg = _req_float(spec.shaft_angle_deg, 'shaft_angle_deg', min_val=30.0)
    t_p = _req_float(spec.pinion_torque_nm, 'pinion_torque_nm', min_val=0.0, strict_min=True)
    rpm_p = _req_float(spec.pinion_rpm, 'pinion_rpm', min_val=0.0, strict_min=True)
    if phi_deg > 30.0:
        raise ValueError(f'pressure_angle_deg must be in [14, 30], got {phi_deg}.')
    if psi_deg > 45.0:
        raise ValueError(f'spiral_angle_deg must be in [0, 45], got {psi_deg}.')
    if sigma_deg > 150.0:
        raise ValueError(f'shaft_angle_deg must be in [30, 150], got {sigma_deg}.')
    hand = str(spec.hand).strip().lower()
    rot = str(spec.driving_direction).strip().lower()
    if hand not in ('right', 'left'):
        raise ValueError(f"hand must be 'right' or 'left', got {spec.hand!r}.")
    if rot not in ('cw', 'ccw'):
        raise ValueError(f"driving_direction must be 'cw' or 'ccw', got {spec.driving_direction!r}.")

    u = zg / zp
    dp, dg = m * zp, m * zg
    sigma = math.radians(sigma_deg)
    gamma_p = math.atan2(math.sin(sigma), u + math.cos(sigma))
    gamma_g = sigma - gamma_p
    a0 = dp / (2.0 * math.sin(gamma_p))
    if b >= 0.9 * a0:
        raise ValueError(f'face_width ({b} mm) must be < 0.9 * outer_cone_distance ({0.9 * a0:.3f} mm).')

    b_max = min(a0 / 3.0, 10.0 * m)
    am = a0 - 0.5 * b
    m_mean = m * (am / a0)
    r_mp = am * math.sin(gamma_p)
    d_mp = 2.0 * r_mp
    v_m = (2.0 * math.pi * (r_mp * 1e-3) * rpm_p) / 60.0

    wt = (t_p * 1000.0) / r_mp
    phi = math.radians(phi_deg)
    psi = math.radians(psi_deg)
    # Sign convention: +1 for RH/CCW or LH/CW (thrust tends to separate pinion from cone apex)
    sign = 1.0 if ((hand == 'right') == (rot == 'ccw')) else -1.0
    cos_psi = math.cos(psi)
    w_rp = (wt / cos_psi) * (math.tan(phi) * math.cos(gamma_p) - sign * math.sin(psi) * math.sin(gamma_p))
    w_ap = (wt / cos_psi) * (math.tan(phi) * math.sin(gamma_p) + sign * math.sin(psi) * math.cos(gamma_p))

    if abs(sigma_deg - 90.0) <= 1e-9:
        w_rg, w_ag = w_ap, w_rp
    else:
        w_rg = (wt / cos_psi) * (math.tan(phi) * math.cos(gamma_g) + sign * math.sin(psi) * math.sin(gamma_g))
        w_ag = (wt / cos_psi) * (math.tan(phi) * math.sin(gamma_g) - sign * math.sin(psi) * math.cos(gamma_g))

    z_vp = zp / math.cos(gamma_p)
    j_fac = min(0.38, 0.24 + 0.002 * min(z_vp, 70.0))
    kv = (6.1 + v_m) / 6.1
    sigma_b = (wt * kv) / (b * m_mean * j_fac)
    i_fac = 0.5 * math.cos(phi) * math.sin(phi) * (u / (u + 1.0))
    cp_steel = 191.0
    sigma_c = cp_steel * math.sqrt((wt * kv) / (b * d_mp * i_fac))

    min_md_p = a0 * math.cos(gamma_p)
    min_md_g = a0 * math.cos(gamma_g)
    mounting_ok = True
    if spec.mounting_distance_pinion is not None:
        if _req_len_mm(spec.mounting_distance_pinion, 'mounting_distance_pinion') < min_md_p:
            mounting_ok = False
    if spec.mounting_distance_gear is not None:
        if _req_len_mm(spec.mounting_distance_gear, 'mounting_distance_gear') < min_md_g:
            mounting_ok = False

    return BevelGearMeshResult(
        outer_module_mm=m, mean_module_mm=m_mean, z_pinion=zp, z_gear=zg, gear_ratio=u,
        pinion_pitch_diameter_mm=dp, gear_pitch_diameter_mm=dg,
        pinion_pitch_cone_deg=math.degrees(gamma_p), gear_pitch_cone_deg=math.degrees(gamma_g),
        outer_cone_distance_mm=a0, mean_cone_distance_mm=am,
        face_width_mm=b, max_recommended_face_width_mm=b_max, face_width_ok=(b <= b_max + 1e-9),
        spiral_angle_deg=psi_deg, pitch_line_velocity_m_s=v_m,
        tangential_force_n=wt, pinion_radial_force_n=w_rp, pinion_axial_force_n=w_ap,
        gear_radial_force_n=w_rg, gear_axial_force_n=w_ag,
        agma_bending_stress_mpa=sigma_b, agma_contact_stress_mpa=sigma_c,
        min_mounting_distance_pinion_mm=min_md_p, min_mounting_distance_gear_mm=min_md_g,
        mounting_ok=mounting_ok,
    )


def _toothed_profile_wire_occ(z_teeth: int, r_pitch: float, m_local: float, z_plane: float, twist_rad: float) -> Any:
    """Build a closed polygonal bevel-gear tooth wire on plane ``z = z_plane``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    r_root = max(0.3 * r_pitch, r_pitch - 1.15 * m_local)
    r_tip = r_pitch + 0.85 * m_local
    pitch_step = 2.0 * math.pi / z_teeth
    poly = BRepBuilderAPI_MakePolygon()
    for i in range(z_teeth):
        th0 = i * pitch_step + twist_rad
        for frac, rad in (
            (0.00, r_root),
            (0.18, r_root),
            (0.32, r_tip),
            (0.56, r_tip),
            (0.70, r_root),
        ):
            ang = th0 + frac * pitch_step
            poly.Add(gp_Pnt(rad * math.cos(ang), rad * math.sin(ang), z_plane))
    poly.Close()
    return poly.Wire()


def build_bevel_gear_solid_occ(spec: BevelGearPairSpec, *, is_gear: bool = False) -> BevelGearBRepResult:
    """Build a valid 3D OCC B-Rep tapered bevel gear solid with hub and central bore."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    mesh = analyze_bevel_gear_pair(spec)
    z_teeth = mesh.z_gear if is_gear else mesh.z_pinion
    gamma_deg = mesh.gear_pitch_cone_deg if is_gear else mesh.pinion_pitch_cone_deg
    gamma = math.radians(gamma_deg)
    a0, b, m0 = mesh.outer_cone_distance_mm, mesh.face_width_mm, mesh.outer_module_mm

    r0 = a0 * math.sin(gamma)
    scale_toe = (a0 - b) / a0
    r_toe = r0 * scale_toe
    m_toe = m0 * scale_toe
    h_cone = max(1.0, b * math.cos(gamma))
    r_mean = 0.5 * (r0 + r_toe)
    twist = (b * math.tan(math.radians(mesh.spiral_angle_deg))) / r_mean if mesh.spiral_angle_deg > 0.0 else 0.0

    w_heel = _toothed_profile_wire_occ(z_teeth, r0, m0, 0.0, 0.0)
    w_toe = _toothed_profile_wire_occ(z_teeth, r_toe, m_toe, h_cone, twist)

    loft = BRepOffsetAPI_ThruSections(True, True)
    loft.AddWire(w_heel)
    loft.AddWire(w_toe)
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError('Failed to loft bevel gear frustum solid.')
    solid = loft.Shape()

    r_root_toe = max(0.3 * r_toe, r_toe - 1.15 * m_toe)
    r_hub = min(0.75 * r_root_toe, max(0.45 * r0, 0.5 * r_root_toe))
    h_hub = 0.35 * b if spec.hub_length is None else _req_len_mm(spec.hub_length, 'hub_length')
    overlap = min(0.5, 0.25 * h_cone)
    hub = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -h_hub), gp_Dir(0.0, 0.0, 1.0)), r_hub, h_hub + overlap
    ).Shape()
    solid = BRepAlgoAPI_Fuse(solid, hub).Shape()

    bore_d = min(0.5 * r_hub, 0.35 * r_root_toe) if spec.bore_diameter is None else _req_len_mm(spec.bore_diameter, 'bore_diameter')
    if bore_d >= 1.8 * r_hub:
        raise ValueError(f'bore_diameter ({bore_d} mm) too large for hub diameter ({2.0 * r_hub:.2f} mm).')
    bore_cyl = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -h_hub - 2.0), gp_Dir(0.0, 0.0, 1.0)),
        0.5 * bore_d,
        h_hub + h_cone + 4.0,
    ).Shape()
    solid = BRepAlgoAPI_Cut(solid, bore_cyl).Shape()

    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    box = Bnd_Box()
    brepbndlib.AddOptimal(solid, box, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return BevelGearBRepResult(
        shape=solid, is_gear=is_gear, z_teeth=z_teeth, pitch_cone_deg=gamma_deg,
        outer_pitch_radius_mm=r0, is_valid=valid, volume_mm3=float(props.Mass()),
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
    )
