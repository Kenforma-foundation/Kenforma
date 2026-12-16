"""Live OCC B-Rep sheet-metal enclosure EMC shielding & slot resonance engine.

Extracts wall thickness and cut-out aperture slots from a live OCC B-Rep
enclosure face/solid and evaluates Schelkunoff wall shielding effectiveness
(absorption + reflection) alongside aperture slot leakage and half-wave
resonance frequency. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

C_LIGHT_M_S = 2.99792458e8
MU_0 = 4.0 * math.pi * 1e-7
SIGMA_COPPER_S_M = 5.8e7


@dataclass(frozen=True)
class ShieldWallMaterial:
    name: str
    sigma_rel_copper: float
    mu_rel: float = 1.0


AL_6061_SHIELD = ShieldWallMaterial("Al-6061", sigma_rel_copper=0.43, mu_rel=1.0)
STEEL_CRS_SHIELD = ShieldWallMaterial("Steel-CRS", sigma_rel_copper=0.10, mu_rel=300.0)


def resolve_shield_material(material: Any) -> ShieldWallMaterial:
    """Map a Kenforma Part Material to an EMC shielding wall material."""
    name = str(getattr(material, "name", "") or "").lower()
    if "steel" in name or "iron" in name or "crs" in name or "4140" in name or "304" in name or "316" in name:
        return STEEL_CRS_SHIELD
    return AL_6061_SHIELD


@dataclass(frozen=True)
class EnclosureEMCResult:
    material_name: str
    wall_thickness_mm: float
    frequency_mhz: float
    aperture_count: int
    max_slot_length_mm: float
    skin_depth_mm: float
    wall_absorption_db: float
    wall_reflection_db: float
    wall_se_db: float
    aperture_se_db: float
    effective_se_db: float
    first_slot_resonance_ghz: float
    passed_target: bool


def evaluate_enclosure_emc(
    wall_thickness_mm: float,
    aperture_lengths_mm: Sequence[float],
    frequency_mhz: float = 1000.0,
    target_se_db: float = 40.0,
    material: ShieldWallMaterial = AL_6061_SHIELD,
) -> EnclosureEMCResult:
    """Compute Schelkunoff wall SE and aperture slot leakage SE (dB)."""
    if wall_thickness_mm <= 0.0 or frequency_mhz <= 0.0:
        raise ValueError("wall_thickness_mm and frequency_mhz must be positive")
    f_hz = frequency_mhz * 1e6
    sigma = material.sigma_rel_copper * SIGMA_COPPER_S_M
    mu = material.mu_rel * MU_0

    skin_depth_m = 1.0 / math.sqrt(math.pi * f_hz * mu * sigma)
    skin_depth_mm = skin_depth_m * 1e3

    # Schelkunoff plane-wave absorption & reflection (dB)
    a_db = 8.686 * (wall_thickness_mm / max(skin_depth_mm, 1e-9))
    r_db = 168.0 + 10.0 * math.log10(material.sigma_rel_copper / (material.mu_rel * f_hz))
    wall_se = max(a_db + r_db, 0.0)

    positive_slots = [float(s) for s in aperture_lengths_mm if s > 0.0]
    n_slots = len(positive_slots)
    if n_slots == 0:
        max_slot = 0.0
        aperture_se = wall_se
        f_res_ghz = float("inf")
    else:
        max_slot = max(positive_slots)
        wavelength_mm = (C_LIGHT_M_S / f_hz) * 1e3
        # Ott / Schelkunoff slot SE with multi-slot -10*log10(N) derating
        ratio = wavelength_mm / (2.0 * max_slot)
        single_slot_se = 20.0 * math.log10(max(ratio, 1.0)) if ratio > 1.0 else 0.0
        aperture_se = max(single_slot_se - 10.0 * math.log10(n_slots), 0.0)
        f_res_ghz = (C_LIGHT_M_S / (2.0 * max_slot * 1e-3)) * 1e-9

    effective_se = min(wall_se, aperture_se)
    return EnclosureEMCResult(
        material_name=material.name,
        wall_thickness_mm=wall_thickness_mm,
        frequency_mhz=frequency_mhz,
        aperture_count=n_slots,
        max_slot_length_mm=max_slot,
        skin_depth_mm=skin_depth_mm,
        wall_absorption_db=a_db,
        wall_reflection_db=r_db,
        wall_se_db=wall_se,
        aperture_se_db=aperture_se,
        effective_se_db=effective_se,
        first_slot_resonance_ghz=f_res_ghz,
        passed_target=(effective_se >= target_se_db),
    )


def analyze_brep_enclosure_emc(
    shape: Any,
    frequency_mhz: float = 1000.0,
    target_se_db: float = 40.0,
    material: ShieldWallMaterial = AL_6061_SHIELD,
) -> EnclosureEMCResult:
    """Extract plate thickness & inner wire slot spans from OCC enclosure panel."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([xmax - xmin, ymax - ymin, zmax - zmin])
    t_mm = max(float(dims[0]), 0.5)

    # Detect inner wires (cut-out slots/apertures) on the largest planar face
    best_face = None
    best_area = -1.0
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    fexp = TopExp_Explorer(shape, TopAbs_FACE)
    while fexp.More():
        face = topods.Face(fexp.Current())
        sp = GProp_GProps()
        brepgprop.SurfaceProperties(face, sp)
        area = float(sp.Mass())
        if area > best_area:
            best_area = area
            best_face = face
        fexp.Next()

    slot_lengths: list[float] = []
    if best_face is not None:
        outer = breptools.OuterWire(best_face)
        wexp = TopExp_Explorer(best_face, TopAbs_WIRE)
        while wexp.More():
            wire = topods.Wire(wexp.Current())
            if not wire.IsSame(outer):
                wb = Bnd_Box()
                brepbndlib.AddOptimal(wire, wb, True, False)
                wx0, wy0, wz0, wx1, wy1, wz1 = wb.Get()
                span = max(wx1 - wx0, wy1 - wy0, wz1 - wz0)
                if span > 0.1:
                    slot_lengths.append(float(span))
            wexp.Next()

    return evaluate_enclosure_emc(
        wall_thickness_mm=t_mm,
        aperture_lengths_mm=slot_lengths,
        frequency_mhz=frequency_mhz,
        target_se_db=target_se_db,
        material=material,
    )
