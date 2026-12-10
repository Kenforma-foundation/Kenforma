"""Tests for the Structural Weldment & AWS D1.1 Weld Joint Sizing Engine."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.weld_sizing import (
    ELECTRODE_PRESETS,
    FilletWeldResult,
    WeldGroupTorsionResult,
    WeldSegment2D,
    analyze_eccentric_weld_group,
    analyze_fillet_weld,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.toolbox.weld_sizing must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.toolbox.weld_sizing; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_fillet_weld_single_double_sided_and_vector_superposition():
    """Verify exact throat area, double-sided halving, bending superposition, and AWS D1.1 SF."""
    r1 = analyze_fillet_weld(6.0 * mm, 100.0 * mm, shear_load_n=20000.0, electrode='E70XX')
    r2 = analyze_fillet_weld(6.0 * mm, 100.0 * mm, shear_load_n=20000.0, electrode='E70XX', double_sided=True)
    assert isinstance(r1, FilletWeldResult)

    expected_te = 6.0 * math.sqrt(2.0) * 0.5
    assert r1.effective_throat_mm == pytest.approx(expected_te, rel=1e-9)
    assert r1.total_throat_area_mm2 == pytest.approx(expected_te * 100.0, rel=1e-9)
    assert r1.resultant_throat_stress_mpa == pytest.approx(20000.0 / (expected_te * 100.0), rel=1e-9)
    assert r1.allowable_stress_mpa == pytest.approx(ELECTRODE_PRESETS['E70XX'].allowable_throat_shear_mpa)
    assert r1.passes is True

    # Double-sided weld doubles throat area -> halves stress and doubles safety factor
    assert r2.resultant_throat_stress_mpa == pytest.approx(0.5 * r1.resultant_throat_stress_mpa, rel=1e-9)
    assert r2.safety_factor == pytest.approx(2.0 * r1.safety_factor, rel=1e-9)

    # Combined shear + bending vector superposition
    rb = analyze_fillet_weld(6.0 * mm, 100.0 * mm, shear_load_n=20000.0, bending_moment_nm=300.0, electrode='E70XX')
    assert rb.bending_stress_mpa > 0.0
    assert rb.resultant_throat_stress_mpa == pytest.approx(
        math.hypot(rb.shear_stress_mpa, rb.bending_stress_mpa), rel=1e-9
    )
    assert rb.resultant_throat_stress_mpa > r1.resultant_throat_stress_mpa


def test_eccentric_c_weld_group_centroid_and_torsion():
    """Eccentric C-bracket weld group computes exact centroid, J_u, and torsion > direct shear."""
    # C-shaped weld group: top (0,100)->(60,100), vertical (0,0)->(0,100), bottom (0,0)->(60,0)
    segs = (
        WeldSegment2D(0.0, 100.0, 60.0, 100.0),
        WeldSegment2D(0.0, 0.0, 0.0, 100.0),
        WeldSegment2D(0.0, 0.0, 60.0, 0.0),
    )
    # Total length = 60 + 100 + 60 = 220 mm; centroid x = (60*30 + 100*0 + 60*30)/220 = 3600/220
    res = analyze_eccentric_weld_group(
        segs,
        leg_size=6.0 * mm,
        load_xy_n=(0.0, -15000.0),
        load_point_xy_mm=(160.0, 50.0),
        electrode='E70XX',
    )
    assert isinstance(res, WeldGroupTorsionResult)
    assert res.total_weld_length_mm == pytest.approx(220.0, rel=1e-9)
    assert res.centroid_xy_mm == pytest.approx((3600.0 / 220.0, 50.0), rel=1e-9)
    assert res.eccentric_moment_nm < 0.0
    assert res.max_torsional_shear_mpa > 0.0
    assert res.max_throat_stress_mpa > res.primary_shear_mpa

    # Concentric load at exact centroid yields zero eccentric moment and max == primary shear
    conc = analyze_eccentric_weld_group(
        segs,
        leg_size=6.0 * mm,
        load_xy_n=(0.0, -15000.0),
        load_point_xy_mm=res.centroid_xy_mm,
        electrode='E70XX',
    )
    assert conc.eccentric_moment_nm == pytest.approx(0.0, abs=1e-9)
    assert conc.max_throat_stress_mpa == pytest.approx(conc.primary_shear_mpa, rel=1e-9)

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['electrode'] == 'E70XX'
    assert decoded['max_throat_stress_mpa'] > decoded['primary_shear_mpa']


def test_inch_mm_parity_and_pint_refusals():
    """Inch and mm leg/length inputs yield identical results; bare numbers raise TypeError."""
    r_in = analyze_fillet_weld(0.25 * inch, 4.0 * inch, shear_load_n=10000.0)
    r_mm = analyze_fillet_weld(6.35 * mm, 101.6 * mm, shear_load_n=10000.0)
    assert r_in.resultant_throat_stress_mpa == pytest.approx(r_mm.resultant_throat_stress_mpa, rel=1e-9)

    with pytest.raises(TypeError):
        analyze_fillet_weld(6.0, 100.0 * mm, 5000.0)
    with pytest.raises(TypeError):
        analyze_fillet_weld(6.0 * mm, 100.0, 5000.0)
    with pytest.raises(TypeError):
        analyze_fillet_weld(6.0 * degree, 100.0 * mm, 5000.0)
    with pytest.raises(ValueError):
        analyze_fillet_weld(6.0 * mm, 100.0 * mm, 5000.0, electrode='UNKNOWN')
    with pytest.raises(ValueError):
        WeldSegment2D(0.0, 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        analyze_eccentric_weld_group((), 6.0 * mm, (0.0, -1000.0), (10.0, 10.0))
