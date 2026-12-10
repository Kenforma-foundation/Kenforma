"""Tests for OCC B-Rep sheet metal bent L-bracket & K-factor flat-pattern blank."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.sheet_metal.brep_flange import (
    BentFlangeBRepResult,
    build_l_bracket_and_flat_blank,
)
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain (non-OCC) tests
# ---------------------------------------------------------------------------


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.sheet_metal.brep_flange pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.sheet_metal.brep_flange as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "build_l_bracket_and_flat_blank")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_pint_type_error_refusals() -> None:
    """Bare floats/ints and non-length Quantities must raise TypeError."""
    with pytest.raises(TypeError, match='base_length'):
        build_l_bracket_and_flat_blank(50.0, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm)
    with pytest.raises(TypeError, match='flange_height'):
        build_l_bracket_and_flat_blank(50.0 * mm, 30.0, 40.0 * mm, 2.0 * mm, 3.0 * mm)
    with pytest.raises(TypeError, match='width'):
        build_l_bracket_and_flat_blank(50.0 * mm, 30.0 * mm, 40.0, 2.0 * mm, 3.0 * mm)
    with pytest.raises(TypeError, match='thickness'):
        build_l_bracket_and_flat_blank(50.0 * mm, 30.0 * mm, 40.0 * mm, 2.0, 3.0 * mm)
    with pytest.raises(TypeError, match='inner_radius'):
        build_l_bracket_and_flat_blank(50.0 * mm, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0)
    with pytest.raises(TypeError, match='length Quantity'):
        build_l_bracket_and_flat_blank(90.0 * degree, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm)


def test_invalid_angle_dimension_and_material_refusals() -> None:
    """Invalid bend angles, flange lengths <= OSSB, and unknown materials raise ValueError."""
    with pytest.raises(ValueError, match='bend_angle_deg'):
        build_l_bracket_and_flat_blank(
            50.0 * mm, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm, bend_angle_deg=0.0
        )
    with pytest.raises(ValueError, match='bend_angle_deg'):
        build_l_bracket_and_flat_blank(
            50.0 * mm, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm, bend_angle_deg=180.0
        )
    with pytest.raises(ValueError, match='base_length'):
        # 90 deg OSSB = R + t = 5 mm -> base_length = 4 mm must fail
        build_l_bracket_and_flat_blank(
            4.0 * mm, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm, bend_angle_deg=90.0
        )
    with pytest.raises(ValueError, match='flange_height'):
        build_l_bracket_and_flat_blank(
            50.0 * mm, 4.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm, bend_angle_deg=90.0
        )
    with pytest.raises(ValueError, match='Unknown sheet-metal material'):
        build_l_bracket_and_flat_blank(
            50.0 * mm, 30.0 * mm, 40.0 * mm, 2.0 * mm, 3.0 * mm, material='unobtainium'
        )


# ---------------------------------------------------------------------------
# Real OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_90deg_steel_l_bracket_and_flat_blank() -> None:
    """90-degree mild steel L-bracket: BRepCheck, flat_length, volume parity, JSON."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    res = build_l_bracket_and_flat_blank(
        base_length=50.0 * mm,
        flange_height=30.0 * mm,
        width=40.0 * mm,
        thickness=2.0 * mm,
        inner_radius=3.0 * mm,
        bend_angle_deg=90.0,
        material='steel_mild_1018',
    )
    assert isinstance(res, BentFlangeBRepResult)
    assert res.bent_valid is True
    assert res.flat_valid is True
    assert BRepCheck_Analyzer(res.bent_shape).IsValid() is True
    assert BRepCheck_Analyzer(res.flat_blank_shape).IsValid() is True

    # Exact K-factor flat length: base + flange - BD
    assert res.flat_length_mm == pytest.approx(80.0 - res.bend_deduction_mm, rel=1e-9)
    assert res.press_tonnage_kn > 0.0

    # Exact flat blank volume = flat_length * width * thickness
    assert res.flat_volume_mm3 == pytest.approx(res.flat_length_mm * 40.0 * 2.0, rel=1e-6)

    # Exact volume conservation parity: V_bent - V_flat = alpha * (0.5 - K) * t^2 * width
    alpha = math.radians(90.0)
    expected_delta = alpha * (0.5 - res.k_factor) * (2.0 ** 2) * 40.0
    assert (res.bent_volume_mm3 - res.flat_volume_mm3) == pytest.approx(expected_delta, rel=1e-5)

    # At K=0.5 (neutral axis at mid-thickness), bent & flat volumes are identical
    res_k05 = build_l_bracket_and_flat_blank(
        base_length=50.0 * mm,
        flange_height=30.0 * mm,
        width=40.0 * mm,
        thickness=2.0 * mm,
        inner_radius=3.0 * mm,
        bend_angle_deg=90.0,
        material='steel_mild_1018',
        k_factor=0.5,
    )
    assert res_k05.bent_volume_mm3 == pytest.approx(res_k05.flat_volume_mm3, rel=1e-6)

    payload = json.dumps(res.to_dict())
    assert '"bent_valid": true' in payload
    assert '"flat_valid": true' in payload


@pytest.mark.occ
def test_occ_60deg_aluminum_l_bracket_and_inch_equivalence() -> None:
    """60-degree 5052-H32 aluminum L-bracket + inch/mm unit equivalence."""
    res_mm = build_l_bracket_and_flat_blank(
        base_length=60.0 * mm,
        flange_height=35.0 * mm,
        width=25.0 * mm,
        thickness=2.5 * mm,
        inner_radius=3.0 * mm,
        bend_angle_deg=60.0,
        material='aluminum_5052_h32',
    )
    assert res_mm.bent_valid is True
    assert res_mm.flat_valid is True
    assert res_mm.flat_length_mm == pytest.approx(95.0 - res_mm.bend_deduction_mm, rel=1e-9)

    alpha = math.radians(60.0)
    expected_delta = alpha * (0.5 - res_mm.k_factor) * (2.5 ** 2) * 25.0
    assert (res_mm.bent_volume_mm3 - res_mm.flat_volume_mm3) == pytest.approx(
        expected_delta, rel=1e-5
    )

    # Inch equivalence
    res_in = build_l_bracket_and_flat_blank(
        base_length=(60.0 / 25.4) * inch,
        flange_height=(35.0 / 25.4) * inch,
        width=(25.0 / 25.4) * inch,
        thickness=(2.5 / 25.4) * inch,
        inner_radius=(3.0 / 25.4) * inch,
        bend_angle_deg=60.0,
        material='aluminum_5052_h32',
    )
    assert res_in.bent_valid is True
    assert res_in.flat_valid is True
    assert res_in.flat_length_mm == pytest.approx(res_mm.flat_length_mm, rel=1e-6)
    assert res_in.bent_volume_mm3 == pytest.approx(res_mm.bent_volume_mm3, rel=1e-5)
    assert res_in.flat_volume_mm3 == pytest.approx(res_mm.flat_volume_mm3, rel=1e-5)
    assert res_in.press_tonnage_kn == pytest.approx(res_mm.press_tonnage_kn, rel=1e-6)
