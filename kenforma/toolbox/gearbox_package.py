"""End-to-End Hero Engineering Package Generator: Planetary Gearbox.

Orchestrates:
1. Real multi-body OCC B-Rep assembly generation
   (:func:`kenforma.toolbox.planetary_gearbox_occ.build_planetary_gearbox_assembly`)
2. ASME A2 manufacturing drawing sheet SVG composition with BOM, Revision
   Table, and ASME Y14.5 GD&T callouts
   (:func:`kenforma.drawing.package_composer.compose_engineering_sheet_svg`)
3. Sun-gear tessellation & export to binary ``.stl`` and ``.3mf``
   (:mod:`kenforma.additive.export_3mf_stl`)
4. Deterministic JSON package manifest (``manifest.json``).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from kenforma.additive.export_3mf_stl import (
    export_3mf,
    export_binary_stl,
    tessellate_occ_shape,
)
from kenforma.drawing.gdt_symbols import (
    DatumRef,
    FeatureControlFrame,
    GDTCharacteristic,
    SurfaceFinishSymbol,
)
from kenforma.drawing.package_composer import (
    TitleBlockMetadata,
    compose_engineering_sheet_svg,
)
from kenforma.drawing.tables import RevisionEntry, RevisionTable
from kenforma.toolbox.planetary_gearbox_occ import (
    PlanetaryGearboxSpec,
    build_planetary_gearbox_assembly,
)
from kenforma.units import mm

__all__ = [
    'GearboxPackageManifest',
    'generate_planetary_gearbox_package',
]


@dataclass(frozen=True)
class GearboxPackageManifest:
    """Manifest summarizing a generated planetary gearbox manufacturing package."""

    part_number: str
    revision: str
    reduction_ratio: float
    total_mass_kg: float
    body_count: int
    all_bodies_valid: bool
    drawing_svg_path: str
    sun_stl_path: str
    sun_3mf_path: str
    manifest_json_path: str
    bom_item_count: int
    lewis_bending_mpa: float
    hertz_contact_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'revision': self.revision,
            'reduction_ratio': round(self.reduction_ratio, 6),
            'total_mass_kg': round(self.total_mass_kg, 6),
            'body_count': self.body_count,
            'all_bodies_valid': self.all_bodies_valid,
            'drawing_svg_path': self.drawing_svg_path,
            'sun_stl_path': self.sun_stl_path,
            'sun_3mf_path': self.sun_3mf_path,
            'manifest_json_path': self.manifest_json_path,
            'bom_item_count': self.bom_item_count,
            'lewis_bending_mpa': round(self.lewis_bending_mpa, 3),
            'hertz_contact_mpa': round(self.hertz_contact_mpa, 3),
        }


def generate_planetary_gearbox_package(
    spec: PlanetaryGearboxSpec,
    out_dir: str | Path,
    part_number: str = 'KF-PGB-001',
    revision: str = 'A',
    *,
    linear_deflection_mm: float = 0.15,
) -> GearboxPackageManifest:
    """Generate a full planetary gearbox manufacturing package in ``out_dir``."""
    if not isinstance(spec, PlanetaryGearboxSpec):
        raise TypeError(
            f'spec must be a PlanetaryGearboxSpec, got {type(spec).__name__}.'
        )
    if not str(part_number).strip():
        raise ValueError('part_number must be non-empty.')
    if not str(revision).strip():
        raise ValueError('revision must be non-empty.')

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)

    # 1. Build real multi-body OCC B-Rep planetary gearbox assembly
    gb = build_planetary_gearbox_assembly(spec)

    # 2. Compose ASME A2 engineering drawing sheet SVG
    title_block = TitleBlockMetadata(
        title=f'PLANETARY GEARBOX ({spec.z_sun}T/{spec.z_planet}T/{gb.z_ring}T)',
        part_number=part_number,
        revision=revision,
        material='4140 ALLOY STEEL (HARDENED)',
        scale='1:1',
        drawn_by='KENFORMA',
        units='MM',
        projection='third_angle',
    )
    rev_table = RevisionTable(
        entries=(
            RevisionEntry(
                rev=revision,
                description='Initial manufacturing release',
                author='KF',
                date='2026-12-05',
                approved_by='QA',
                zone='B4',
            ),
        ),
        order='top_down',
    )
    gdt_frames = (
        FeatureControlFrame(
            GDTCharacteristic.CIRCULAR_RUNOUT,
            0.025 * mm,
            datums=(DatumRef('A'),),
        ),
        FeatureControlFrame(
            GDTCharacteristic.CONCENTRICITY,
            0.03 * mm,
            diameter_zone=True,
            datums=(DatumRef('A'),),
        ),
        FeatureControlFrame(
            GDTCharacteristic.PERPENDICULARITY,
            0.02 * mm,
            datums=(DatumRef('A'),),
        ),
    )
    surface_symbols = (SurfaceFinishSymbol(ra_um=0.8, machining_required=True),)
    notes = (
        f'REDUCTION RATIO: {gb.reduction_ratio:.4f}:1 (Z_SUN={spec.z_sun}, Z_PLANET={spec.z_planet}, Z_RING={gb.z_ring}).',
        f'SUN-PLANET AGMA LEWIS BENDING: {gb.sun_planet_stress.lewis_bending_stress_mpa:.1f} MPA; '
        f'HERTZ CONTACT: {gb.sun_planet_stress.hertz_contact_stress_mpa:.1f} MPA.',
        'CARBURIZE & GRIND GEAR TEETH TO 58-62 HRC.',
    )

    sheet = compose_engineering_sheet_svg(
        'A2',
        title_block,
        bom_table=gb.bom_table,
        revision_table=rev_table,
        gdt_frames=gdt_frames,
        surface_symbols=surface_symbols,
        general_notes=notes,
    )
    svg_path = sheet.write_svg(root / f'{part_number}_drawing.svg')

    # 3. Tessellate sun gear and export to binary STL & 3MF
    verts_mm, tris = tessellate_occ_shape(
        gb.sun_gear, linear_deflection_mm=float(linear_deflection_mm)
    )
    stl_res = export_binary_stl(verts_mm, tris, root / f'{part_number}_sun.stl')
    threemf_res = export_3mf(verts_mm, tris, root / f'{part_number}_sun.3mf')

    manifest_path = root / 'manifest.json'
    manifest = GearboxPackageManifest(
        part_number=part_number,
        revision=revision,
        reduction_ratio=gb.reduction_ratio,
        total_mass_kg=gb.total_steel_mass_kg,
        body_count=len(gb.body_validity),
        all_bodies_valid=gb.all_bodies_valid,
        drawing_svg_path=str(svg_path),
        sun_stl_path=stl_res.path,
        sun_3mf_path=threemf_res.path,
        manifest_json_path=str(manifest_path),
        bom_item_count=len(gb.bom_table.rows),
        lewis_bending_mpa=gb.sun_planet_stress.lewis_bending_stress_mpa,
        hertz_contact_mpa=gb.sun_planet_stress.hertz_contact_stress_mpa,
    )
    manifest_path.write_text(json.dumps(manifest.to_dict(), indent=2) + '\n', encoding='utf-8')
    return manifest
