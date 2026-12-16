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


def _face_outward_plane(face: Any) -> tuple[tuple[float, float, float], float] | None:
    """Return ``(outward_unit_normal, offset_d)`` for a planar OCC face, else None."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        return None
    pln = surf.Plane()
    nd = pln.Axis().Direction()
    sign = -1.0 if (face.Orientation() == TopAbs_REVERSED) == bool(pln.Direct()) else 1.0
    nx, ny, nz = sign * nd.X(), sign * nd.Y(), sign * nd.Z()
    loc = pln.Location()
    return ((nx, ny, nz), nx * loc.X() + ny * loc.Y() + nz * loc.Z())


def _boxes_overlap_transverse(
    b1: tuple[float, float, float, float, float, float],
    b2: tuple[float, float, float, float, float, float],
    normal: tuple[float, float, float],
) -> bool:
    axis = max(range(3), key=lambda k: abs(normal[k]))
    for k in range(3):
        if k == axis:
            continue
        if b1[k + 3] < b2[k] - 1e-3 or b2[k + 3] < b1[k] - 1e-3:
            return False
    return True


def _outer_envelope_side(
    normal: tuple[float, float, float],
    offset: float,
    env: tuple[float, float, float, float, float, float],
    tol: float = 0.05,
) -> int | None:
    """Return axis index 0..5 if planar face lies on outer bbox envelope, else None."""
    xmin, ymin, zmin, xmax, ymax, zmax = env
    checks = (
        (0, (-1.0, 0.0, 0.0), -xmin),
        (1, (1.0, 0.0, 0.0), xmax),
        (2, (0.0, -1.0, 0.0), -ymin),
        (3, (0.0, 1.0, 0.0), ymax),
        (4, (0.0, 0.0, -1.0), -zmin),
        (5, (0.0, 0.0, 1.0), zmax),
    )
    for side_idx, ref_n, ref_d in checks:
        dot = normal[0] * ref_n[0] + normal[1] * ref_n[1] + normal[2] * ref_n[2]
        if dot > 0.99 and abs(offset - ref_d) <= tol:
            return side_idx
    return None


def analyze_brep_enclosure_emc(
    shape: Any,
    frequency_mhz: float = 1000.0,
    target_se_db: float = 40.0,
    material: ShieldWallMaterial = AL_6061_SHIELD,
) -> EnclosureEMCResult:
    """Extract hollowed wall thickness & all-wall apertures from an OCC enclosure."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    env = bbox.Get()
    xmin, ymin, zmin, xmax, ymax, zmax = env
    extents = (xmax - xmin, ymax - ymin, zmax - zmin)
    t_fallback = max(float(min(extents)), 0.5)

    planar_faces: list[tuple[Any, tuple[float, float, float], float, tuple[float, ...], int | None]] = []
    fexp = TopExp_Explorer(shape, TopAbs_FACE)
    while fexp.More():
        face = topods.Face(fexp.Current())
        pln = _face_outward_plane(face)
        if pln is not None:
            fb = Bnd_Box()
            brepbndlib.AddOptimal(face, fb, True, False)
            fbox = fb.Get()
            side = _outer_envelope_side(pln[0], pln[1], env)
            planar_faces.append((face, pln[0], pln[1], fbox, side))
        fexp.Next()

    # Measure actual wall thickness from outer-envelope planar faces to opposing inner faces
    wall_candidates: list[float] = []
    for _f1, n1, d1, b1, side1 in planar_faces:
        if side1 is None:
            continue
        for _f2, n2, d2, b2, _side2 in planar_faces:
            if n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2] < -0.99:
                sep = d1 + d2
                if sep > 0.2 and _boxes_overlap_transverse(b1, b2, n1):
                    wall_candidates.append(float(sep))
    t_mm = max(min(wall_candidates), 0.5) if wall_candidates else t_fallback

    # Scan inner wires (through-wall apertures/slots) on ALL 6 outer enclosure walls
    slot_lengths: list[float] = []
    seen_solid_plate_slots: set[tuple[int, int, int, int]] = set()
    for face, _n, _d, _b, side in planar_faces:
        if side is None:
            continue
        axis = side // 2
        is_single_wall_axis = extents[axis] <= t_mm * 1.15
        outer = breptools.OuterWire(face)
        wexp = TopExp_Explorer(face, TopAbs_WIRE)
        while wexp.More():
            wire = topods.Wire(wexp.Current())
            if not wire.IsSame(outer):
                wb = Bnd_Box()
                brepbndlib.AddOptimal(wire, wb, True, False)
                wx0, wy0, wz0, wx1, wy1, wz1 = wb.Get()
                span = max(wx1 - wx0, wy1 - wy0, wz1 - wz0)
                if span > 0.1:
                    if is_single_wall_axis:
                        centers = (0.5 * (wx0 + wx1), 0.5 * (wy0 + wy1), 0.5 * (wz0 + wz1))
                        t_coords = [int(round(centers[k] * 2.0)) for k in range(3) if k != axis]
                        sig = (axis, t_coords[0], t_coords[1], int(round(span * 2.0)))
                        if sig in seen_solid_plate_slots:
                            wexp.Next()
                            continue
                        seen_solid_plate_slots.add(sig)
                    slot_lengths.append(float(span))
            wexp.Next()

    return evaluate_enclosure_emc(
        wall_thickness_mm=t_mm,
        aperture_lengths_mm=slot_lengths,
        frequency_mhz=frequency_mhz,
        target_se_db=target_se_db,
        material=material,
    )
