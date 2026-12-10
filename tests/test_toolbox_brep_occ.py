"""Tests for real OCC B-Rep involute spur gear & helical spring builders."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.brep_builders import (
    GearBRepResult,
    SpringBRepResult,
    build_helical_spring_solid,
    build_involute_spur_gear_solid,
    compute_involute_gear_profile_xy,
    write_shape_step,
)
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain (non-OCC) tests
# ---------------------------------------------------------------------------


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.toolbox.brep_builders must pull ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.brep_builders as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "build_involute_spur_gear_solid")\n'
        'assert hasattr(m, "build_helical_spring_solid")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_gear_pint_type_error_refusals() -> None:
    """Bare floats/ints and non-length Quantities must raise TypeError."""
    with pytest.raises(TypeError, match='module'):
        build_involute_spur_gear_solid(2.0, 12, 10.0 * mm)
    with pytest.raises(TypeError, match='face_width'):
        build_involute_spur_gear_solid(2.0 * mm, 12, 10.0)
    with pytest.raises(TypeError, match='bore_diameter'):
        build_involute_spur_gear_solid(2.0 * mm, 12, 10.0 * mm, bore_diameter=8.0)
    with pytest.raises(TypeError, match='length Quantity'):
        build_involute_spur_gear_solid(20.0 * degree, 12, 10.0 * mm)


def test_spring_pint_type_error_refusals() -> None:
    """Bare floats/ints and non-length Quantities must raise TypeError."""
    with pytest.raises(TypeError, match='wire_diameter'):
        build_helical_spring_solid(2.0, 16.0 * mm, 4, 24.0 * mm)
    with pytest.raises(TypeError, match='mean_diameter'):
        build_helical_spring_solid(2.0 * mm, 16.0, 4, 24.0 * mm)
    with pytest.raises(TypeError, match='free_length'):
        build_helical_spring_solid(2.0 * mm, 16.0 * mm, 4, 24.0)
    with pytest.raises(TypeError, match='length Quantity'):
        build_helical_spring_solid(2.0 * mm, 16.0 * mm, 4, 20.0 * degree)


def test_parameter_domain_validation() -> None:
    """Invalid geometric combinations raise ValueError before touching OCC."""
    with pytest.raises(ValueError, match='Tooth count'):
        build_involute_spur_gear_solid(2.0 * mm, 4, 10.0 * mm)
    with pytest.raises(ValueError, match='bore_diameter'):
        # m=2, z=12 -> root dia = 24 - 5 = 19 mm; bore=20 mm must fail
        build_involute_spur_gear_solid(2.0 * mm, 12, 10.0 * mm, bore_diameter=20.0 * mm)
    with pytest.raises(ValueError, match='mean_diameter'):
        build_helical_spring_solid(4.0 * mm, 4.0 * mm, 4, 30.0 * mm)
    with pytest.raises(ValueError, match='Helix pitch'):
        # 4 coils in 8 mm -> pitch 2 mm <= wire_diameter 2 mm
        build_helical_spring_solid(2.0 * mm, 16.0 * mm, 4, 8.0 * mm)


def test_involute_gear_profile_xy_properties() -> None:
    """Pure-Python 2D involute profile is CCW with radii in [r_f, r_a]."""
    pts = compute_involute_gear_profile_xy(module_mm=2.0, z=12, pressure_angle_deg=20.0, involute_samples=6)
    assert len(pts) >= 12 * 10
    r_f = 12.0 - 2.5
    r_a = 12.0 + 2.0
    radii = [math.hypot(x, y) for x, y in pts]
    assert min(radii) == pytest.approx(r_f, rel=1e-6)
    assert max(radii) == pytest.approx(r_a, rel=1e-6)
    # Shoelace signed area must be positive (CCW) and bracketed by root/tip disks
    area = 0.5 * sum(
        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        for i in range(len(pts))
    )
    assert math.pi * r_f ** 2 < area < math.pi * r_a ** 2


# ---------------------------------------------------------------------------
# Real OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_spur_gear_12t_with_bore_and_step(tmp_path) -> None:
    """Build 12-tooth m=2mm spur gear with 8mm bore, verify BRepCheck, volume, bbox & STEP."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    res = build_involute_spur_gear_solid(
        module=2.0 * mm,
        z=12,
        face_width=10.0 * mm,
        bore_diameter=8.0 * mm,
        pressure_angle_deg=20.0,
        involute_samples=6,
    )
    assert isinstance(res, GearBRepResult)
    assert res.is_valid is True
    assert BRepCheck_Analyzer(res.shape).IsValid() is True

    # Geometry dimensions
    assert res.pitch_diameter_mm == pytest.approx(24.0, rel=1e-6)
    assert res.addendum_diameter_mm == pytest.approx(28.0, rel=1e-6)
    assert res.root_diameter_mm == pytest.approx(19.0, rel=1e-6)

    # Volume bracketed by root annulus and tip annulus, close to pitch annulus
    r_f, r_p, r_a, r_bore = 9.5, 12.0, 14.0, 4.0
    v_root = math.pi * (r_f ** 2 - r_bore ** 2) * 10.0
    v_pitch = math.pi * (r_p ** 2 - r_bore ** 2) * 10.0
    v_tip = math.pi * (r_a ** 2 - r_bore ** 2) * 10.0
    assert v_root < res.volume_mm3 < v_tip
    assert res.volume_mm3 == pytest.approx(v_pitch, rel=0.08)

    # Bounding box: [-14, 14] x [-14, 14] x [0, 10]
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmin == pytest.approx(-14.0, abs=0.25)
    assert xmax == pytest.approx(14.0, abs=0.25)
    assert ymin == pytest.approx(-14.0, abs=0.25)
    assert ymax == pytest.approx(14.0, abs=0.25)
    assert zmin == pytest.approx(0.0, abs=1e-4)
    assert zmax == pytest.approx(10.0, abs=1e-4)

    # JSON summary
    payload = json.dumps(res.to_dict())
    assert '"is_valid": true' in payload

    # STEP export verification
    step_path = write_shape_step(res.shape, tmp_path / 'spur_gear_12t.step')
    assert step_path.exists()
    text = step_path.read_text(encoding='utf-8', errors='replace')
    assert 'ISO-10303-21' in text
    assert 'MANIFOLD_SOLID_BREP' in text


@pytest.mark.occ
def test_occ_spur_gear_no_bore_and_inch_equivalence() -> None:
    """Solid gear without bore and inch/mm unit equivalence."""
    res_mm = build_involute_spur_gear_solid(
        module=2.0 * mm,
        z=12,
        face_width=10.0 * mm,
        bore_diameter=None,
    )
    res_in = build_involute_spur_gear_solid(
        module=(2.0 / 25.4) * inch,
        z=12,
        face_width=(10.0 / 25.4) * inch,
        bore_diameter=None,
    )
    assert res_mm.is_valid is True
    assert res_in.is_valid is True
    assert res_mm.volume_mm3 == pytest.approx(res_in.volume_mm3, rel=1e-5)

    # Difference between no-bore and 8mm-bore gear equals bore cylinder volume
    res_bore = build_involute_spur_gear_solid(
        module=2.0 * mm,
        z=12,
        face_width=10.0 * mm,
        bore_diameter=8.0 * mm,
    )
    expected_bore_vol = math.pi * (4.0 ** 2) * 10.0
    assert (res_mm.volume_mm3 - res_bore.volume_mm3) == pytest.approx(expected_bore_vol, rel=1e-4)


@pytest.mark.occ
def test_occ_helical_spring_4_coils_volume_and_step(tmp_path) -> None:
    """Build 2mm wire / 16mm mean-dia / 4-coil helical spring & check BRepCheck + volume."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    res = build_helical_spring_solid(
        wire_diameter=2.0 * mm,
        mean_diameter=16.0 * mm,
        active_coils=4,
        free_length=24.0 * mm,
        samples_per_turn=16,
    )
    assert isinstance(res, SpringBRepResult)
    assert res.is_valid is True
    assert BRepCheck_Analyzer(res.shape).IsValid() is True

    # Exact volume matches analytical pi * (d/2)^2 * L_wire within 2%
    expected_l_wire = 4.0 * math.hypot(math.pi * 16.0, 6.0)
    expected_vol = math.pi * (1.0 ** 2) * expected_l_wire
    assert res.wire_length_mm == pytest.approx(expected_l_wire, rel=1e-6)
    assert res.analytical_volume_mm3 == pytest.approx(expected_vol, rel=1e-6)
    assert res.volume_rel_error < 0.02
    assert res.volume_mm3 == pytest.approx(expected_vol, rel=0.02)

    # Bounding box spans approximately [-9, 9] in XY and [-1, 25] in Z
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmin == pytest.approx(-9.0, abs=0.5)
    assert xmax == pytest.approx(9.0, abs=0.5)
    assert ymin == pytest.approx(-9.0, abs=0.5)
    assert ymax == pytest.approx(9.0, abs=0.5)
    assert zmin >= -1.2
    assert zmax <= 25.2

    # JSON summary & STEP write
    payload = json.dumps(res.to_dict())
    assert '"is_valid": true' in payload
    step_path = write_shape_step(res.shape, tmp_path / 'helical_spring.step')
    assert step_path.exists()
    assert 'ISO-10303-21' in step_path.read_text(encoding='utf-8', errors='replace')


@pytest.mark.occ
def test_occ_helical_spring_inch_equivalence() -> None:
    """Helical spring built in inches matches millimeter build volume."""
    res_mm = build_helical_spring_solid(
        wire_diameter=2.0 * mm,
        mean_diameter=16.0 * mm,
        active_coils=3.0,
        free_length=18.0 * mm,
    )
    res_in = build_helical_spring_solid(
        wire_diameter=(2.0 / 25.4) * inch,
        mean_diameter=(16.0 / 25.4) * inch,
        active_coils=3.0,
        free_length=(18.0 / 25.4) * inch,
    )
    assert res_mm.is_valid is True
    assert res_in.is_valid is True
    assert res_mm.volume_mm3 == pytest.approx(res_in.volume_mm3, rel=1e-5)
