"""Tests for the OCC B-Rep Structural Weldment Frame Builder."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.drawing.tables import BOMTable
from kenforma.toolbox.occ_weldment_frame import (
    FrameMemberSpec,
    WeldmentFrameBRepResult,
    build_structural_frame_assembly,
)
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain-tier (zero-OCC) tests
# ---------------------------------------------------------------------------


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.toolbox.occ_weldment_frame must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.toolbox.occ_weldment_frame; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_pint_and_geometry_validation_refusals():
    """Bare numbers, wrong units, zero-length members, and thick walls raise before OCC loads."""
    with pytest.raises(TypeError):
        FrameMemberSpec('m1', (0, 0, 0), (100, 0, 0), 40.0, 40.0 * mm, 3.0 * mm)
    with pytest.raises(TypeError):
        FrameMemberSpec('m1', (0, 0, 0), (100, 0, 0), 40.0 * degree, 40.0 * mm, 3.0 * mm)
    with pytest.raises(ValueError, match='zero length'):
        FrameMemberSpec('m1', (10, 10, 10), (10, 10, 10), 40.0 * mm, 40.0 * mm, 3.0 * mm)
    with pytest.raises(ValueError, match='wall_thickness'):
        FrameMemberSpec('m1', (0, 0, 0), (100, 0, 0), 20.0 * mm, 20.0 * mm, 10.0 * mm)

    valid_m = FrameMemberSpec('m1', (0, 0, 0), (100, 0, 0), 40.0 * mm, 40.0 * mm, 3.0 * mm)
    with pytest.raises(TypeError):
        build_structural_frame_assembly([valid_m], weld_leg_size=5.0)
    with pytest.raises(ValueError):
        build_structural_frame_assembly([], weld_leg_size=5.0 * mm)


# ---------------------------------------------------------------------------
# OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_four_member_portal_frame_occ_solids_bom_and_weld_stress():
    """Build a 4-member 40x40x3 mm SHS portal frame with valid B-Rep solids, BOM, and AWS D1.1 SF > 1."""
    members = (
        FrameMemberSpec('col_left', (0.0, 0.0, 0.0), (0.0, 0.0, 500.0), 40.0 * mm, 40.0 * mm, 3.0 * mm),
        FrameMemberSpec('col_right', (600.0, 0.0, 0.0), (600.0, 0.0, 500.0), 40.0 * mm, 40.0 * mm, 3.0 * mm),
        FrameMemberSpec('top_beam', (0.0, 0.0, 500.0), (600.0, 0.0, 500.0), 40.0 * mm, 40.0 * mm, 3.0 * mm),
        FrameMemberSpec('brace', (0.0, 0.0, 0.0), (600.0, 0.0, 500.0), 40.0 * mm, 40.0 * mm, 3.0 * mm),
    )
    res = build_structural_frame_assembly(
        members,
        weld_leg_size=5.0 * mm,
        joint_shear_load_n=12000.0,
        electrode='E70XX',
        density_kg_m3=7850.0,
    )
    assert isinstance(res, WeldmentFrameBRepResult)
    assert len(res.member_shapes) == 4
    assert res.all_valid is True

    # Exact analytical hollow-section volume parity within 1e-3
    expected_vol = sum(m.section_area_mm2 * m.length_mm for m in members)
    assert res.total_volume_mm3 == pytest.approx(expected_vol, rel=1e-3)
    assert res.total_mass_kg == pytest.approx(expected_vol * 7850.0 * 1e-9, rel=1e-3)

    # BOMTable cut-list and AWS D1.1 weld safety factor
    assert isinstance(res.bom_table, BOMTable)
    assert len(res.bom_table.rows) == 4
    assert res.weld_joint_result.passes is True
    assert res.weld_joint_result.safety_factor > 1.0

    # Inch-specified cross-section parity on a single member
    m_in = FrameMemberSpec('bar_in', (0, 0, 0), (100, 0, 0), 1.0 * inch, 1.0 * inch, 0.1 * inch)
    r_in = build_structural_frame_assembly([m_in], weld_leg_size=0.2 * inch)
    assert r_in.all_valid is True
    assert r_in.total_volume_mm3 == pytest.approx(m_in.section_area_mm2 * 100.0, rel=1e-3)

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['all_valid'] is True
    assert decoded['member_count'] == 4
