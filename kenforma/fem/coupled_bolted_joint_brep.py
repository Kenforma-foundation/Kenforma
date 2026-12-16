"""Live OCC B-Rep VDI 2230 bolted flange joint stiffness & safety-margin engine.

Extracts flange clamping thickness and bolt-circle hole count/diameter directly
from a live OCC B-Rep flange solid and evaluates VDI 2230 joint stiffness ratio
``phi``, embedding preload loss, bolt axial stress, joint separation margin,
shear slip margin, and plate bearing margin. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BoltedJointSpec:
    bolt_nominal_dia_mm: float = 10.0
    bolt_proof_strength_mpa: float = 830.0  # ISO 898-1 Class 10.9
    bolt_e_mpa: float = 205000.0
    flange_e_mpa: float = 70000.0  # Al-6061-T6 default
    flange_bearing_allow_mpa: float = 380.0
    friction_coeff: float = 0.20
    preload_utilization: float = 0.70
    embedding_loss_um: float = 8.0


@dataclass(frozen=True)
class BoltedJointResult:
    bolt_count: int
    clamp_thickness_mm: float
    bolt_tensile_area_mm2: float
    stiffness_ratio_phi: float
    initial_preload_per_bolt_n: float
    effective_preload_per_bolt_n: float
    max_bolt_force_n: float
    bolt_yield_sf: float
    separation_sf: float
    slip_sf: float
    bearing_sf: float
    passed: bool


def evaluate_vdi2230_bolted_joint(
    clamp_thickness_mm: float,
    bolt_count: int,
    external_axial_load_n: float,
    external_shear_load_n: float,
    spec: BoltedJointSpec | None = None,
) -> BoltedJointResult:
    """Evaluate VDI 2230 stiffness factor phi, preload loss & 4 safety margins."""
    if clamp_thickness_mm <= 0.0 or bolt_count <= 0:
        raise ValueError("clamp_thickness_mm and bolt_count must be positive")
    cfg = spec or BoltedJointSpec()
    d = cfg.bolt_nominal_dia_mm
    # Approximate ISO metric tensile stress area A_s ~ 0.74 * pi/4 * d^2
    a_s = 0.74 * 0.25 * math.pi * d * d

    # Bolt stiffness k_b (N/mm) and Rotscher frustum flange stiffness k_p (N/mm)
    # Standard ISO 7089 hardened flat washer OD ~ 2.0 * d
    k_b = (cfg.bolt_e_mpa * a_s) / clamp_thickness_mm
    d_w = 2.0 * d
    d_h = 1.1 * d
    t_eff = clamp_thickness_mm
    # Equivalent frustum area approximation
    a_p = 0.25 * math.pi * (((d_w + 0.5 * t_eff) ** 2) - (d_h ** 2))
    k_p = (cfg.flange_e_mpa * max(a_p, a_s)) / clamp_thickness_mm
    phi = k_b / (k_b + k_p)

    f_pre_init = cfg.preload_utilization * cfg.bolt_proof_strength_mpa * a_s
    # Embedding preload loss delta_F_z = f_z * (k_b * k_p) / (k_b + k_p)
    f_z_mm = cfg.embedding_loss_um * 1e-3
    delta_f_emb = f_z_mm * (k_b * k_p) / (k_b + k_p)
    f_pre_eff = max(f_pre_init - delta_f_emb, 0.1 * f_pre_init)

    f_ax_bolt = max(external_axial_load_n, 0.0) / bolt_count
    f_sh_bolt = max(external_shear_load_n, 0.0) / bolt_count

    f_bolt_max = f_pre_eff + phi * f_ax_bolt
    f_clamp_residual = f_pre_eff - (1.0 - phi) * f_ax_bolt

    bolt_yield_sf = (cfg.bolt_proof_strength_mpa * a_s) / max(f_bolt_max, 1e-6)
    sep_sf = f_pre_eff / max((1.0 - phi) * f_ax_bolt, 1e-6)
    slip_sf = (cfg.friction_coeff * max(f_clamp_residual, 0.0)) / max(f_sh_bolt, 1e-6)
    # Bearing stress under washer head
    a_bearing = 0.25 * math.pi * ((d_w ** 2) - (d_h ** 2))
    bearing_stress = f_bolt_max / max(a_bearing, 1.0)
    bearing_sf = cfg.flange_bearing_allow_mpa / max(bearing_stress, 1e-6)

    passed = (
        bolt_yield_sf >= 1.15
        and sep_sf >= 1.25
        and slip_sf >= 1.2
        and bearing_sf >= 1.2
    )
    return BoltedJointResult(
        bolt_count=bolt_count,
        clamp_thickness_mm=clamp_thickness_mm,
        bolt_tensile_area_mm2=a_s,
        stiffness_ratio_phi=phi,
        initial_preload_per_bolt_n=f_pre_init,
        effective_preload_per_bolt_n=f_pre_eff,
        max_bolt_force_n=f_bolt_max,
        bolt_yield_sf=bolt_yield_sf,
        separation_sf=sep_sf,
        slip_sf=slip_sf,
        bearing_sf=bearing_sf,
        passed=passed,
    )


def analyze_brep_bolted_flange(
    flange_shape: Any,
    external_axial_load_n: float,
    external_shear_load_n: float,
    spec: BoltedJointSpec | None = None,
    *,
    clamp_multiplier: float = 1.0,
) -> BoltedJointResult:
    """Extract flange thickness & bolt-circle holes from OCC B-Rep -> VDI 2230 report."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(flange_shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([xmax - xmin, ymax - ymin, zmax - zmin])
    flange_t = max(float(dims[0]), 2.0)

    # Count through-bolt holes (reversed cylindrical faces with diameter 3..30 mm)
    seen: set[tuple[float, float]] = set()
    hole_dias: list[float] = []
    exp = TopExp_Explorer(flange_shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder and face.Orientation() == TopAbs_REVERSED:
            cyl = surf.Cylinder()
            dia = 2.0 * float(cyl.Radius())
            loc = cyl.Location()
            key = (round(float(loc.X()), 2), round(float(loc.Y()), 2))
            if 3.0 <= dia <= 30.0 and key not in seen:
                seen.add(key)
                hole_dias.append(dia)
        exp.Next()

    n_bolts = max(len(hole_dias), 1)
    cfg = spec
    if cfg is None and hole_dias:
        avg_h = sum(hole_dias) / len(hole_dias)
        cfg = BoltedJointSpec(bolt_nominal_dia_mm=max(avg_h / 1.1, 3.0))

    return evaluate_vdi2230_bolted_joint(
        clamp_thickness_mm=clamp_multiplier * flange_t,
        bolt_count=n_bolts,
        external_axial_load_n=external_axial_load_n,
        external_shear_load_n=external_shear_load_n,
        spec=cfg,
    )
