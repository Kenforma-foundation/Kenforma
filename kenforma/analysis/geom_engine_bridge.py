"""Geometry-Coupled Engine Bridge: Live OCC B-Rep -> Flange, LCA, ERP BOM & AS9102 FAIR.

Extracts live geometric & mass properties directly from an OCC ``TopoDS_Shape``
(volume, surface area, bounding box, center of mass, mass, planar faces,
cylindrical bolt holes, bolt-circle diameter, minimum wall thickness) and
feeds them automatically into downstream Kenforma engineering & PLM engines.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from kenforma.export.as9102_fair_export import (
    As9102FairPackage,
    As9102Form1,
    As9102Form2Item,
    As9102Form3Char,
    CertificateOfConformance,
    evaluate_fair_package,
)
from kenforma.export.erp_bom_exporter import BOMNode, ERPBOMSummary, rollup_erp_bom
from kenforma.fem.bolted_flange_gasket import (
    BoltedFlangeGasketResult,
    BoltedFlangeGasketSpec,
    analyze_bolted_flange_gasket,
)
from kenforma.plm.lifecycle_lca import BomLcaItem, LifecycleLcaReport, evaluate_lifecycle_lca

MATERIAL_DENSITY_KG_M3: dict[str, float] = {
    'aluminum_6061': 2700.0,
    'steel_4130': 7850.0,
    'steel_4140': 7850.0,
    'steel_304': 8000.0,
    'titanium_ti64': 4430.0,
    'inconel_718': 8190.0,
    'cfrp': 1600.0,
}

MATERIAL_TO_LCI_KEY: dict[str, str] = {
    'aluminum_6061': 'aluminum_6061',
    'steel_4130': 'steel_carbon',
    'steel_4140': 'steel_carbon',
    'steel_304': 'stainless_304',
    'titanium_ti64': 'titanium_ti6al4v',
    'inconel_718': 'stainless_304',
    'cfrp': 'cfrp_epoxy',
}


@dataclass(frozen=True)
class CylindricalHoleInfo:
    """Extracted cylindrical bore/bolt-hole feature from a live B-Rep solid."""

    diameter_mm: float
    center_xy_mm: tuple[float, float]
    radial_offset_mm: float


@dataclass(frozen=True)
class LiveBRepFeatures:
    """Geometric & mass properties extracted directly from an OCC B-Rep shape."""

    part_name: str
    material: str
    is_valid: bool
    volume_mm3: float
    surface_area_mm2: float
    mass_kg: float
    bbox_size_mm: tuple[float, float, float]
    center_of_mass_mm: tuple[float, float, float]
    planar_face_count: int
    cylindrical_face_count: int
    bolt_holes: tuple[CylindricalHoleInfo, ...]
    bolt_circle_diameter_mm: float
    min_wall_thickness_mm: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['bolt_holes'] = [asdict(h) for h in self.bolt_holes]
        return data


@dataclass(frozen=True)
class GeometryCoupledBundle:
    """Downstream engineering & PLM results automatically fed from live B-Rep geometry."""

    features: LiveBRepFeatures
    lca: LifecycleLcaReport
    erp_bom: ERPBOMSummary
    fair_passed: bool
    fair_total_chars: int
    flange_result: BoltedFlangeGasketResult | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            'features': self.features.to_dict(),
            'lca_net_kgco2e': self.lca.net_lifecycle_kgco2e,
            'erp_total_mass_kg': self.erp_bom.total_mass_kg,
            'erp_total_cost_usd': self.erp_bom.total_make_cost_usd + self.erp_bom.total_buy_cost_usd,
            'fair_passed': self.fair_passed,
            'fair_total_chars': self.fair_total_chars,
            'flange_seating_mpa': self.flange_result.seating_gasket_stress_mpa if self.flange_result else None,
        }


def _compute_bore_wall_candidates(
    internal_bores: list[tuple[tuple[float, float, float], tuple[float, float, float], float, float, float]],
    bbox: tuple[float, float, float, float, float, float],
    outer_z_cyl: tuple[float, float, float] | None,
) -> list[float]:
    """Compute positive wall thicknesses from internal bores to outer bounds & parallel bores."""
    xmin, ymin, zmin, xmax, ymax, zmax = bbox
    candidates: list[float] = []

    for (bx, by, bz), (ux, uy, uz), r, _t0, _t1 in internal_bores:
        if abs(uz) > 0.9:
            if outer_z_cyl is not None:
                cx_o, cy_o, r_o = outer_z_cyl
                dists: tuple[float, ...] = (r_o - (math.hypot(bx - cx_o, by - cy_o) + r),)
            else:
                dists = ((bx - xmin) - r, (xmax - bx) - r, (by - ymin) - r, (ymax - by) - r)
        elif abs(ux) > 0.9:
            dists = ((by - ymin) - r, (ymax - by) - r, (bz - zmin) - r, (zmax - bz) - r)
        elif abs(uy) > 0.9:
            dists = ((bx - xmin) - r, (xmax - bx) - r, (bz - zmin) - r, (zmax - bz) - r)
        else:
            dists = ()
        candidates.extend(d for d in dists if d > 1e-3)

    for i, (p1, u1, r1, a1_min, a1_max) in enumerate(internal_bores):
        for p2, u2, r2, a2_min, a2_max in internal_bores[i + 1:]:
            dot_u = u1[0] * u2[0] + u1[1] * u2[1] + u1[2] * u2[2]
            if abs(dot_u) < 0.99:
                continue
            if dot_u < 0.0:
                a2_min, a2_max = -a2_max, -a2_min
            if min(a1_max, a2_max) - max(a1_min, a2_min) <= 1e-3:
                continue
            dxp, dyp, dzp = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
            proj = dxp * u1[0] + dyp * u1[1] + dzp * u1[2]
            px, py, pz = dxp - proj * u1[0], dyp - proj * u1[1], dzp - proj * u1[2]
            web = math.sqrt(px * px + py * py + pz * pz) - (r1 + r2)
            if web > 1e-3:
                candidates.append(web)
    return candidates


def _min_opposing_planar_wall(
    planes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float, float, float, float]]],
) -> float | None:
    """Return smallest positive separation between anti-parallel overlapping planar faces."""
    min_wall: float | None = None
    for i, (ni, ci, bi) in enumerate(planes):
        best_sep: float | None = None
        for j, (nj, cj, bj) in enumerate(planes):
            if i == j or (ni[0] * nj[0] + ni[1] * nj[1] + ni[2] * nj[2]) >= -0.98:
                continue
            sep = ni[0] * (ci[0] - cj[0]) + ni[1] * (ci[1] - cj[1]) + ni[2] * (ci[2] - cj[2])
            if sep <= 1e-3:
                continue
            if abs(ni[0]) > 0.9:
                ov = min(bi[4], bj[4]) - max(bi[1], bj[1]) > 1e-3 and min(bi[5], bj[5]) - max(bi[2], bj[2]) > 1e-3
            elif abs(ni[1]) > 0.9:
                ov = min(bi[3], bj[3]) - max(bi[0], bj[0]) > 1e-3 and min(bi[5], bj[5]) - max(bi[2], bj[2]) > 1e-3
            else:
                ov = min(bi[3], bj[3]) - max(bi[0], bj[0]) > 1e-3 and min(bi[4], bj[4]) - max(bi[1], bj[1]) > 1e-3
            if ov and (best_sep is None or sep < best_sep):
                best_sep = sep
        if best_sep is not None and (min_wall is None or best_sep < min_wall):
            min_wall = best_sep
    return min_wall


def extract_live_brep_features(
    shape: Any,
    *,
    part_name: str = 'FlangePlate',
    material: str = 'aluminum_6061',
    density_kg_m3: float | None = None,
) -> LiveBRepFeatures:
    """Extract live mass, bounding box, planar faces, bolt holes & wall thickness from OCC."""
    if material not in MATERIAL_DENSITY_KG_M3:
        raise KeyError(f'Unknown material {material!r}; expected one of {sorted(MATERIAL_DENSITY_KG_M3)}.')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import BRepGProp_Face, brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    vol = float(vp.Mass())
    area = float(sp.Mass())
    com = vp.CentreOfMass()
    com_xyz = (round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4))

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dx, dy, dz = max(xmax - xmin, 0.0), max(ymax - ymin, 0.0), max(zmax - zmin, 0.0)
    cx_box = 0.5 * (xmin + xmax)
    cy_box = 0.5 * (ymin + ymax)
    outer_r = 0.5 * min(dx, dy)
    max_xy = max(dx, dy, 1.0)

    planar_count = 0
    cyl_count = 0
    raw_holes: list[CylindricalHoleInfo] = []
    outer_z_cyl: tuple[float, float, float] | None = None
    bore_map: dict[tuple[Any, ...], tuple[tuple[float, float, float], tuple[float, float, float], float, float, float]] = {}
    planes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float, float, float, float]]] = []

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        if stype == GeomAbs_Plane:
            planar_count += 1
            gf = BRepGProp_Face(face)
            u0, u1, v0, v1 = gf.Bounds()
            pt, nv = gp_Pnt(), gp_Vec()
            gf.Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), pt, nv)
            nmag = nv.Magnitude()
            if nmag > 1e-9:
                fb = Bnd_Box()
                brepbndlib.AddOptimal(face, fb, True, False)
                fx0, fy0, fz0, fx1, fy1, fz1 = fb.Get()
                planes.append((
                    (nv.X() / nmag, nv.Y() / nmag, nv.Z() / nmag),
                    (0.5 * (fx0 + fx1), 0.5 * (fy0 + fy1), 0.5 * (fz0 + fz1)),
                    (fx0, fy0, fz0, fx1, fy1, fz1),
                ))
        elif stype == GeomAbs_Cylinder:
            cyl_count += 1
            cyl = surf.Cylinder()
            r = float(cyl.Radius())
            loc = cyl.Location()
            lx, ly, lz = float(loc.X()), float(loc.Y()), float(loc.Z())
            adir = cyl.Axis().Direction()
            ux, uy, uz = float(adir.X()), float(adir.Y()), float(adir.Z())
            if (ux, uy, uz) < (0.0, 0.0, 0.0):
                ux, uy, uz = -ux, -uy, -uz
            is_internal = (face.Orientation() == TopAbs_REVERSED) == bool(cyl.Direct())

            if (not is_internal and abs(uz) > 0.9 and abs(dx - dy) < 0.02 * max_xy
                    and math.hypot(lx - cx_box, ly - cy_box) < 0.02 * max_xy and abs(r - outer_r) < 0.02 * max_xy):
                outer_z_cyl = (lx, ly, r)

            if is_internal:
                fb = Bnd_Box()
                brepbndlib.AddOptimal(face, fb, True, False)
                fx0, fy0, fz0, fx1, fy1, fz1 = fb.Get()
                projs = [x * ux + y * uy + z * uz for x in (fx0, fx1) for y in (fy0, fy1) for z in (fz0, fz1)]
                t0, t1 = min(projs), max(projs)
                dot_lp = lx * ux + ly * uy + lz * uz
                px0, py0, pz0 = lx - dot_lp * ux, ly - dot_lp * uy, lz - dot_lp * uz
                bkey = (round(ux, 2), round(uy, 2), round(uz, 2), round(px0, 2), round(py0, 2), round(pz0, 2), round(r, 2))
                prev = bore_map.get(bkey)
                bore_map[bkey] = ((lx, ly, lz), (ux, uy, uz), r, t0, t1) if prev is None else (
                    prev[0], prev[1], prev[2], min(prev[3], t0), max(prev[4], t1)
                )

                if abs(uz) > 0.9:
                    hx, hy = lx - cx_box, ly - cy_box
                    roff = math.hypot(hx, hy)
                    if roff > 1.0 and r < 0.35 * outer_r:
                        raw_holes.append(CylindricalHoleInfo(round(2.0 * r, 4), (round(hx, 4), round(hy, 4)), round(roff, 4)))
        exp.Next()

    dedup = {(round(h.center_xy_mm[0], 2), round(h.center_xy_mm[1], 2)): h for h in raw_holes}
    bolt_holes = tuple(dedup.values())

    bcd = 2.0 * (sum(h.radial_offset_mm for h in bolt_holes) / len(bolt_holes)) if bolt_holes else 0.0
    wall_candidates = [min(dx, dy, dz)] if min(dx, dy, dz) > 0.0 else []
    wall_candidates.extend(_compute_bore_wall_candidates(list(bore_map.values()), (xmin, ymin, zmin, xmax, ymax, zmax), outer_z_cyl))
    planar_wall = _min_opposing_planar_wall(planes)
    if planar_wall is not None:
        wall_candidates.append(planar_wall)
    min_edge_wall = min(wall_candidates) if wall_candidates else min(dx, dy, dz)

    rho = float(density_kg_m3) if density_kg_m3 is not None else MATERIAL_DENSITY_KG_M3[material]
    mass_kg = vol * 1e-9 * rho
    return LiveBRepFeatures(
        part_name=part_name,
        material=material,
        is_valid=valid,
        volume_mm3=vol,
        surface_area_mm2=area,
        mass_kg=mass_kg,
        bbox_size_mm=(round(dx, 4), round(dy, 4), round(dz, 4)),
        center_of_mass_mm=com_xyz,
        planar_face_count=planar_count,
        cylindrical_face_count=cyl_count,
        bolt_holes=bolt_holes,
        bolt_circle_diameter_mm=round(bcd, 4),
        min_wall_thickness_mm=round(min_edge_wall, 4),
    )


def run_geometry_coupled_analysis(
    features: LiveBRepFeatures,
    *,
    design_pressure_mpa: float = 4.0,
    unit_cost_usd: float = 125.0,
) -> GeometryCoupledBundle:
    """Feed live B-Rep features automatically into Flange, LCA, ERP BOM & AS9102 FAIR."""
    lci_key = MATERIAL_TO_LCI_KEY.get(features.material, 'aluminum_6061')
    lca = evaluate_lifecycle_lca(
        product_name=features.part_name,
        items=(
            BomLcaItem(
                part_id='PN-001',
                name=features.part_name,
                material_key=lci_key,
                mass_kg=max(features.mass_kg, 1e-4),
                recycled_content_frac=0.30,
                process_energy_kwh=max(features.mass_kg * 3.5, 0.5),
            ),
        ),
    )

    erp_bom = rollup_erp_bom(
        BOMNode(
            part_number='PN-001',
            description=features.part_name,
            revision='A',
            quantity=1,
            make_or_buy='MAKE',
            unit_cost_usd=unit_cost_usd,
            lead_time_days=10,
            unit_mass_kg=features.mass_kg,
        )
    )

    dx, dy, dz = features.bbox_size_mm
    chars = [
        As9102Form3Char(1, 'BBOX-X', f'Overall X = {dx:.2f} +/- 0.25', 'STANDARD', dx, -0.25, 0.25, 'mm', measured=dx),
        As9102Form3Char(2, 'BBOX-Z', f'Thickness Z = {dz:.2f} +/- 0.15', 'STANDARD', dz, -0.15, 0.15, 'mm', measured=dz),
    ]
    if features.bolt_holes:
        d_hole = features.bolt_holes[0].diameter_mm
        chars.append(
            As9102Form3Char(
                3, 'BOLT-PATTERN', f'{len(features.bolt_holes)}x DIA {d_hole:.2f} +/- 0.10',
                'KEY', d_hole, -0.10, 0.10, 'mm', measured=d_hole,
            )
        )

    fair_pkg = As9102FairPackage(
        form1=As9102Form1(
            part_number='PN-001',
            part_name=features.part_name,
            part_revision='A',
            serial_number='SN-0001',
            fair_identifier='FAIR-GEOM-001',
            organization_name='Kenforma Aero',
            supplier_code='SUP-01',
            po_number='PO-1001',
        ),
        form2=(
            As9102Form2Item('material', features.material, 'AMS-QQ-A-250', 'Mill-A', 'LOT-01', True, True),
        ),
        form3=tuple(chars),
        coc=CertificateOfConformance(
            coc_number='COC-001',
            lot_number='LOT-01',
            quantity=1,
            compliance_statement='Conforms to live B-Rep nominal dimensions.',
            quality_rep='QA-Auto',
            date_iso='2026-12-08',
        ),
    )
    fair_eval = evaluate_fair_package(fair_pkg)

    flange_res: BoltedFlangeGasketResult | None = None
    if len(features.bolt_holes) >= 4 and features.bolt_circle_diameter_mm > 20.0:
        bcd = features.bolt_circle_diameter_mm
        bolt_d = max(features.bolt_holes[0].diameter_mm - 1.5, 6.0)
        flange_od = max(min(dx, dy), bcd + 2.0 * bolt_d)
        gasket_od = max(
            0.4 * bcd,
            min(bcd - 1.6 * features.bolt_holes[0].diameter_mm, 0.85 * bcd),
        )
        gasket_id = 0.72 * gasket_od
        root_area = 0.7854 * (0.82 * bolt_d) ** 2
        flange_res = analyze_bolted_flange_gasket(
            BoltedFlangeGasketSpec(
                gasket='spiral_wound_ss_graphite',
                gasket_od_mm=gasket_od,
                gasket_id_mm=gasket_id,
                bolt_circle_dia_mm=bcd,
                flange_od_mm=flange_od,
                flange_thickness_mm=max(dz, 8.0),
                num_bolts=len(features.bolt_holes),
                bolt_nominal_dia_mm=bolt_d,
                bolt_root_area_mm2=root_area,
                design_pressure_mpa=design_pressure_mpa,
            )
        )

    return GeometryCoupledBundle(
        features=features,
        lca=lca,
        erp_bom=erp_bom,
        fair_passed=(fair_eval.overall_status == 'PASS'),
        fair_total_chars=fair_eval.total_characteristics,
        flange_result=flange_res,
    )
