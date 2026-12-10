"""Tests for OpenCASCADE B-Rep mold core & cavity solid splitting."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.mold.brep_tooling import MoldSplitBRepResult, build_core_cavity_solids
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain-tier (zero-OCC) tests
# ---------------------------------------------------------------------------


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.mold.brep_tooling must not pull OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.mold.brep_tooling; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    'kwargs',
    [
        {'parting_z': 10.0},
        {'parting_z': 10.0 * degree},
        {'parting_z': 10.0 * mm, 'core_margin': 15.0},
        {'parting_z': 10.0 * mm, 'cavity_margin': 15},
        {'parting_z': 10.0 * mm, 'xy_margin': 15.0},
        {'parting_z': 10.0 * mm, 'xy_margin': 5.0 * degree},
    ],
)
def test_pint_length_type_refusals(kwargs):
    """Bare numbers and non-length Quantities must raise TypeError before OCC loads."""
    with pytest.raises(TypeError):
        build_core_cavity_solids(object(), **kwargs)


def test_margin_and_none_shape_value_refusals():
    """Non-positive margins and None part_shape must raise ValueError."""
    with pytest.raises(ValueError):
        build_core_cavity_solids(object(), 5.0 * mm, core_margin=0.0 * mm)
    with pytest.raises(ValueError):
        build_core_cavity_solids(object(), 5.0 * mm, cavity_margin=-2.0 * mm)
    with pytest.raises(ValueError):
        build_core_cavity_solids(object(), 5.0 * mm, xy_margin=0.0 * mm)
    with pytest.raises(ValueError):
        build_core_cavity_solids(None, 5.0 * mm)


# ---------------------------------------------------------------------------
# OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_core_cavity_split_solid_box_volume_conservation():
    """Splitting a 40x30x20 mm box at z=10 mm produces valid halves with exact volume."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    part_box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(40.0, 30.0, 20.0)).Shape()
    res = build_core_cavity_solids(
        part_box,
        parting_z=10.0 * mm,
        core_margin=15.0 * mm,
        cavity_margin=15.0 * mm,
        xy_margin=10.0 * mm,
    )
    assert isinstance(res, MoldSplitBRepResult)
    assert res.core_valid is True
    assert res.cavity_valid is True
    assert res.parting_z_mm == pytest.approx(10.0, abs=1e-9)

    # Mold block: (40 + 20) * (30 + 20) * (20 + 30) = 60 * 50 * 50 = 150000 mm^3
    # Part: 40 * 30 * 20 = 24000 mm^3
    # Symmetric split at z=10: each half block is 75000 - 12000 = 63000 mm^3
    assert res.mold_block_volume_mm3 == pytest.approx(150000.0, abs=1e-3)
    assert res.part_volume_mm3 == pytest.approx(24000.0, abs=1e-3)
    assert res.core_volume_mm3 == pytest.approx(63000.0, abs=1e-2)
    assert res.cavity_volume_mm3 == pytest.approx(63000.0, abs=1e-2)
    assert abs(res.volume_conservation_error_mm3) < 1e-2

    payload = res.to_dict()
    encoded = json.dumps(payload)
    assert json.loads(encoded)['core_valid'] is True
    assert json.loads(encoded)['cavity_valid'] is True


@pytest.mark.occ
def test_core_cavity_split_stepped_housing_union():
    """Core/cavity split of a stepped housing (union of two boxes) conserves volume."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(50.0, 40.0, 12.0)).Shape()
    boss = BRepPrimAPI_MakeBox(gp_Pnt(13.0, 10.0, 12.0), gp_Pnt(37.0, 30.0, 26.0)).Shape()
    fuse = BRepAlgoAPI_Fuse(base, boss)
    fuse.Build()
    assert fuse.IsDone()
    housing = fuse.Shape()

    # Split at z=12 mm (the step interface)
    res = build_core_cavity_solids(
        housing,
        parting_z=12.0 * mm,
        core_margin=12.0 * mm,
        cavity_margin=14.0 * mm,
        xy_margin=12.0 * mm,
    )
    assert res.core_valid is True
    assert res.cavity_valid is True
    # Part volume = 50*40*12 + 24*20*14 = 24000 + 6720 = 30720 mm^3
    assert res.part_volume_mm3 == pytest.approx(30720.0, abs=1e-2)
    assert res.core_volume_mm3 > 0.0
    assert res.cavity_volume_mm3 > 0.0
    assert abs(res.volume_conservation_error_mm3) < 1e-2


@pytest.mark.occ
def test_core_cavity_inch_mm_equivalence_and_parting_bounds():
    """Inch and mm dimensional inputs yield identical B-Rep volumes; out-of-bounds fails."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    part_box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(25.4, 25.4, 25.4)).Shape()
    r_in = build_core_cavity_solids(
        part_box,
        parting_z=0.5 * inch,
        core_margin=0.5 * inch,
        cavity_margin=0.5 * inch,
        xy_margin=0.5 * inch,
    )
    r_mm = build_core_cavity_solids(
        part_box,
        parting_z=12.7 * mm,
        core_margin=12.7 * mm,
        cavity_margin=12.7 * mm,
        xy_margin=12.7 * mm,
    )
    assert r_in.core_valid is True and r_in.cavity_valid is True
    assert r_in.core_volume_mm3 == pytest.approx(r_mm.core_volume_mm3, rel=1e-6)
    assert r_in.cavity_volume_mm3 == pytest.approx(r_mm.cavity_volume_mm3, rel=1e-6)
    assert abs(r_in.volume_conservation_error_mm3) < 1e-2

    # parting_z outside (zmin - core_margin, zmax + cavity_margin) raises ValueError
    with pytest.raises(ValueError, match='parting_z'):
        build_core_cavity_solids(part_box, parting_z=-20.0 * mm, core_margin=10.0 * mm)
    with pytest.raises(ValueError, match='parting_z'):
        build_core_cavity_solids(part_box, parting_z=40.0 * mm, cavity_margin=10.0 * mm)
