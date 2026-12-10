"""Tests for End-to-End Planetary Gearbox Engineering Package Generator."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.additive.export_3mf_stl import read_3mf_summary, read_binary_stl
from kenforma.toolbox.gearbox_package import (
    GearboxPackageManifest,
    generate_planetary_gearbox_package,
)
from kenforma.toolbox.planetary_gearbox_occ import PlanetaryGearboxSpec
from kenforma.units import mm


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.toolbox.gearbox_package pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.gearbox_package as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "generate_planetary_gearbox_package")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_invalid_spec_and_metadata_refused(tmp_path: Path) -> None:
    """Non-PlanetaryGearboxSpec or blank part_number/revision raise TypeError/ValueError."""
    with pytest.raises(TypeError, match='PlanetaryGearboxSpec'):
        generate_planetary_gearbox_package({'z_sun': 18}, tmp_path)  # type: ignore[arg-type]

    spec = PlanetaryGearboxSpec(
        module=2.0 * mm,
        z_sun=18,
        z_planet=12,
        face_width=12.0 * mm,
        num_planets=3,
    )
    with pytest.raises(ValueError, match='part_number'):
        generate_planetary_gearbox_package(spec, tmp_path, part_number='   ')
    with pytest.raises(ValueError, match='revision'):
        generate_planetary_gearbox_package(spec, tmp_path, revision='')


@pytest.mark.occ
def test_occ_planetary_gearbox_full_package_generation(tmp_path: Path) -> None:
    """End-to-end m=2mm, z_sun=18, z_planet=12, N=3 gearbox -> OCC + SVG + STL + 3MF + manifest."""
    spec = PlanetaryGearboxSpec(
        module=2.0 * mm,
        z_sun=18,
        z_planet=12,
        face_width=12.0 * mm,
        num_planets=3,
        input_torque_nm=30.0,
    )
    manifest = generate_planetary_gearbox_package(
        spec,
        tmp_path / 'pkg',
        part_number='KF-PGB-18-12',
        revision='B',
    )
    assert isinstance(manifest, GearboxPackageManifest)
    assert manifest.reduction_ratio == pytest.approx(10.0 / 3.0, rel=1e-6)
    assert manifest.body_count == 6
    assert manifest.all_bodies_valid is True
    assert manifest.total_mass_kg > 0.0
    assert manifest.bom_item_count >= 4
    assert manifest.lewis_bending_mpa > 0.0
    assert manifest.hertz_contact_mpa > 0.0

    # Drawing SVG exists & is strict valid XML with BOM, Revision, GD&T
    svg_path = Path(manifest.drawing_svg_path)
    assert svg_path.exists()
    svg_text = svg_path.read_text(encoding='utf-8')
    root = ET.fromstring(svg_text)
    assert root.tag.endswith('svg')
    assert 'KF-PGB-18-12' in svg_text
    assert 'kenforma-bom-table' in svg_text
    assert 'kenforma-revision-table' in svg_text
    assert 'kenforma-callout-strip' in svg_text

    # Binary STL & 3MF roundtrip verification
    stl_info = read_binary_stl(manifest.sun_stl_path)
    assert stl_info['triangle_count'] >= 100
    mf_info = read_3mf_summary(manifest.sun_3mf_path)
    assert mf_info.triangle_count == stl_info['triangle_count']
    assert mf_info.vertex_count >= 50

    # manifest.json roundtrip
    m_path = Path(manifest.manifest_json_path)
    assert m_path.exists()
    parsed = json.loads(m_path.read_text(encoding='utf-8'))
    assert parsed['part_number'] == 'KF-PGB-18-12'
    assert parsed['all_bodies_valid'] is True
    assert parsed['body_count'] == 6
