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
    'steel_304': 8000.0,
    'titanium_ti64': 4430.0,
    'inconel_718': 8190.0,
}

MATERIAL_TO_LCI_KEY: dict[str, str] = {
    'aluminum_6061': 'aluminum_6061',
    'steel_304': 'stainless_304',
    'titanium_ti64': 'titanium_ti6al4v',
    'inconel_718': 'stainless_304',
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


def extract_live_brep_features(
    shape: Any,
    *,
    part_name: str = 'FlangePlate',
    material: str = 'aluminum_6061',
) -> LiveBRepFeatures:
    """Extract live mass, bounding box, planar faces, bolt holes & wall thickness from OCC."""
    if material not in MATERIAL_DENSITY_KG_M3:
        raise KeyError(f'Unknown material {material!r}; expected one of {sorted(MATERIAL_DENSITY_KG_M3)}.')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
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

    planar_count = 0
    cyl_count = 0
    raw_holes: list[CylindricalHoleInfo] = []

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        if stype == GeomAbs_Plane:
            planar_count += 1
        elif stype == GeomAbs_Cylinder:
            cyl_count += 1
            cyl = surf.Cylinder()
            r = float(cyl.Radius())
            loc = cyl.Location()
            hx = float(loc.X()) - cx_box
            hy = float(loc.Y()) - cy_box
            roff = math.hypot(hx, hy)
            # Off-center small cylindrical faces represent bolt holes
            if roff > 1.0 and r < 0.35 * outer_r:
                raw_holes.append(
                    CylindricalHoleInfo(
                        diameter_mm=round(2.0 * r, 4),
                        center_xy_mm=(round(hx, 4), round(hy, 4)),
                        radial_offset_mm=round(roff, 4),
                    )
                )
        exp.Next()

    # Deduplicate split seam cylinders by (hx, hy)
    dedup: dict[tuple[float, float], CylindricalHoleInfo] = {}
    for h in raw_holes:
        key = (round(h.center_xy_mm[0], 2), round(h.center_xy_mm[1], 2))
        dedup[key] = h
    bolt_holes = tuple(dedup.values())

    bcd = 2.0 * (sum(h.radial_offset_mm for h in bolt_holes) / len(bolt_holes)) if bolt_holes else 0.0
    if bolt_holes:
        min_edge_wall = min(max(outer_r - (h.radial_offset_mm + 0.5 * h.diameter_mm), 0.1) for h in bolt_holes)
    else:
        min_edge_wall = min(dx, dy, dz)

    mass_kg = vol * 1e-9 * MATERIAL_DENSITY_KG_M3[material]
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
