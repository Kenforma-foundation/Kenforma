"""Tests for kenforma.sheet_metal.occ_flange_builder (pure-Python + @pytest.mark.occ)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.sheet_metal.occ_flange_builder import (
    EnclosureFlatPattern,
    MountingHoleSpec,
    SheetMetalEnclosureSpec,
    build_occ_enclosure_solid,
    compute_enclosure_flat_pattern,
    export_flat_pattern_dxf,
)
from kenforma.units import inch, mm


def test_u_channel_flat_pattern_exact_k_factor_math() -> None:
    spec = SheetMetalEnclosureSpec(
        base_width=100.0 * mm,
        base_length=80.0 * mm,
        flange_height=30.0 * mm,
        thickness=2.0 * mm,
        bend_radius=3.0 * mm,
        flange_sides=('left', 'right'),
        bend_angle_deg=90.0,
        k_factor=0.40,
    )
    flat = compute_enclosure_flat_pattern(spec)
    assert isinstance(flat, EnclosureFlatPattern)
    expected_ba = math.radians(90.0) * (3.0 + 0.40 * 2.0)
    expected_ossb = 3.0 + 2.0
    expected_bd = 2.0 * expected_ossb - expected_ba
    assert flat.bend_allowance_mm == pytest.approx(expected_ba, rel=1e-12)
    assert flat.bend_deduction_mm == pytest.approx(expected_bd, rel=1e-12)
    assert flat.flat_width_mm == pytest.approx(100.0 + 2.0 * 30.0 - 2.0 * expected_bd, rel=1e-12)
    assert flat.flat_length_mm == pytest.approx(80.0, rel=1e-12)
    assert len(flat.outer_contour_mm) == 4
    assert len(flat.bend_lines_mm) == 2
    assert len(flat.corner_reliefs_mm) == 0


def test_four_flange_enclosure_flat_pattern_and_dxf_export(tmp_path: Path) -> None:
    holes = (
        MountingHoleSpec(-20.0 * mm, -15.0 * mm, 6.0 * mm),
        MountingHoleSpec(20.0 * mm, 15.0 * mm, 6.0 * mm),
    )
    spec = SheetMetalEnclosureSpec(
        base_width=120.0 * mm,
        base_length=90.0 * mm,
        flange_height=25.0 * mm,
        thickness=1.5 * mm,
        bend_radius=2.0 * mm,
        flange_sides=('left', 'right', 'front', 'back'),
        k_factor=0.42,
        corner_relief_radius=1.5 * mm,
        mounting_holes=holes,
    )
    flat = compute_enclosure_flat_pattern(spec)
    assert len(flat.outer_contour_mm) == 12
    assert len(flat.bend_lines_mm) == 4
    assert len(flat.holes_mm) == 2
    assert len(flat.corner_reliefs_mm) == 4
    assert flat.flat_width_mm == pytest.approx(120.0 + 50.0 - 2.0 * flat.bend_deduction_mm, rel=1e-12)
    assert flat.flat_length_mm == pytest.approx(90.0 + 50.0 - 2.0 * flat.bend_deduction_mm, rel=1e-12)

    payload = json.loads(json.dumps(flat.to_dict()))
    assert payload['n_contour_vertices'] == 12
    assert payload['n_bend_lines'] == 4
    assert payload['n_holes'] == 2
    assert payload['n_corner_reliefs'] == 4

    dxf_res = export_flat_pattern_dxf(flat, tmp_path / 'enclosure_flat.dxf')
    assert Path(dxf_res.path).is_file()
    assert dxf_res.entity_count == 12 + 4 + 2 + 4
    text = Path(dxf_res.path).read_text(encoding='ascii')
    for token in ('AC1009', 'OUTER_CONTOUR', 'BEND_LINES', 'HOLES', 'CORNER_RELIEF', 'LINE', 'CIRCLE', 'EOF'):
        assert token in text


def test_inch_mm_parity_and_refusals() -> None:
    s_mm = SheetMetalEnclosureSpec(101.6 * mm, 76.2 * mm, 25.4 * mm, 2.54 * mm, 2.54 * mm, ('left', 'right'))
    s_in = SheetMetalEnclosureSpec(4.0 * inch, 3.0 * inch, 1.0 * inch, 0.1 * inch, 0.1 * inch, ('left', 'right'))
    f_mm = compute_enclosure_flat_pattern(s_mm)
    f_in = compute_enclosure_flat_pattern(s_in)
    assert f_in.flat_width_mm == pytest.approx(f_mm.flat_width_mm, rel=1e-12)
    assert f_in.blank_area_mm2 == pytest.approx(f_mm.blank_area_mm2, rel=1e-12)

    with pytest.raises(TypeError):
        compute_enclosure_flat_pattern(
            SheetMetalEnclosureSpec(100.0, 80.0 * mm, 25.0 * mm, 2.0 * mm, 3.0 * mm)
        )
    with pytest.raises(ValueError, match='outside setback'):
        compute_enclosure_flat_pattern(
            SheetMetalEnclosureSpec(100.0 * mm, 80.0 * mm, 4.0 * mm, 2.0 * mm, 3.0 * mm)
        )
    with pytest.raises(ValueError, match='k_factor'):
        compute_enclosure_flat_pattern(
            SheetMetalEnclosureSpec(100.0 * mm, 80.0 * mm, 25.0 * mm, 2.0 * mm, 3.0 * mm, k_factor=1.2)
        )
    with pytest.raises(ValueError, match='outside flat base web'):
        compute_enclosure_flat_pattern(
            SheetMetalEnclosureSpec(
                100.0 * mm, 80.0 * mm, 25.0 * mm, 2.0 * mm, 3.0 * mm,
                mounting_holes=(MountingHoleSpec(48.0 * mm, 0.0 * mm, 6.0 * mm),),
            )
        )


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.sheet_metal.occ_flange_builder as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "build_occ_enclosure_solid")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.occ
def test_occ_u_channel_solid_validity_bbox_and_volume() -> None:
    spec = SheetMetalEnclosureSpec(
        base_width=100.0 * mm,
        base_length=80.0 * mm,
        flange_height=30.0 * mm,
        thickness=2.0 * mm,
        bend_radius=3.0 * mm,
        flange_sides=('left', 'right'),
        k_factor=0.40,
    )
    res = build_occ_enclosure_solid(spec)
    assert res.is_valid is True
    assert res.bbox_max_mm[0] - res.bbox_min_mm[0] == pytest.approx(100.0, abs=0.05)
    assert res.bbox_max_mm[1] - res.bbox_min_mm[1] == pytest.approx(80.0, abs=0.05)
    assert res.bbox_max_mm[2] - res.bbox_min_mm[2] == pytest.approx(30.0, abs=0.05)
    approx_vol = res.flat_pattern.blank_area_mm2 * 2.0
    assert res.volume_mm3 == pytest.approx(approx_vol, rel=0.03)
    assert json.loads(json.dumps(res.to_dict()))['is_valid'] is True


@pytest.mark.occ
def test_occ_four_flange_enclosure_with_holes_and_corner_reliefs() -> None:
    base_spec = SheetMetalEnclosureSpec(
        base_width=120.0 * mm,
        base_length=90.0 * mm,
        flange_height=25.0 * mm,
        thickness=2.0 * mm,
        bend_radius=3.0 * mm,
        flange_sides=('left', 'right', 'front', 'back'),
        corner_relief_radius=1.5 * mm,
    )
    hole_spec = SheetMetalEnclosureSpec(
        base_width=120.0 * mm,
        base_length=90.0 * mm,
        flange_height=25.0 * mm,
        thickness=2.0 * mm,
        bend_radius=3.0 * mm,
        flange_sides=('left', 'right', 'front', 'back'),
        corner_relief_radius=1.5 * mm,
        mounting_holes=(
            MountingHoleSpec(-25.0 * mm, -15.0 * mm, 8.0 * mm),
            MountingHoleSpec(25.0 * mm, 15.0 * mm, 8.0 * mm),
        ),
    )
    r_no_holes = build_occ_enclosure_solid(base_spec)
    r_holes = build_occ_enclosure_solid(hole_spec)
    assert r_no_holes.is_valid is True
    assert r_holes.is_valid is True
    assert r_holes.bbox_max_mm[0] - r_holes.bbox_min_mm[0] == pytest.approx(120.0, abs=0.05)
    assert r_holes.bbox_max_mm[1] - r_holes.bbox_min_mm[1] == pytest.approx(90.0, abs=0.05)
    assert r_holes.bbox_max_mm[2] - r_holes.bbox_min_mm[2] == pytest.approx(25.0, abs=0.05)
    expected_removed = 2.0 * math.pi * (4.0 ** 2) * 2.0
    assert (r_no_holes.volume_mm3 - r_holes.volume_mm3) == pytest.approx(expected_removed, rel=1e-3)
