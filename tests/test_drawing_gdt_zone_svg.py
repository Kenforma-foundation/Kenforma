"""Tests for Drawing Automation v3: ASME Y14.5 VC/RC, Datum Shift & SVG Overlay."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.gdt_zone_svg import (
    FeatureOfSizeSpec,
    HolePatternPoint,
    evaluate_fos_compliance,
    render_gdt_tolerance_zones_svg,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing gdt_zone_svg in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.drawing.gdt_zone_svg\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_asme_y14_5_vc_rc_for_hole_and_pin_modifiers() -> None:
    """Verify exact Virtual Condition & Resultant Condition for hole/pin MMC/LMC/RFS."""
    # Hole 10.0 +/- 0.1 mm, position 0.25 MMC -> MMC=9.9, LMC=10.1, VC=9.65, RC=10.55
    hole_mmc = FeatureOfSizeSpec('H1', 'hole', 10.0 * mm, 0.1 * mm, 0.25 * mm, material_modifier='MMC')
    assert hole_mmc.mmc_mm == pytest.approx(9.9, rel=1e-9)
    assert hole_mmc.lmc_mm == pytest.approx(10.1, rel=1e-9)
    assert hole_mmc.virtual_condition_mm == pytest.approx(9.65, rel=1e-9)
    assert hole_mmc.resultant_condition_mm == pytest.approx(10.55, rel=1e-9)

    # Hole at LMC -> VC = LMC + t = 10.35, RC = MMC - (t + max_bonus) = 9.45
    hole_lmc = FeatureOfSizeSpec('H2', 'hole', 10.0 * mm, 0.1 * mm, 0.25 * mm, material_modifier='LMC')
    assert hole_lmc.virtual_condition_mm == pytest.approx(10.35, rel=1e-9)
    assert hole_lmc.resultant_condition_mm == pytest.approx(9.45, rel=1e-9)

    # External pin 10.0 +/- 0.1 mm, position 0.20 MMC -> MMC=10.1, LMC=9.9, VC=10.30, RC=9.50
    pin_mmc = FeatureOfSizeSpec('P1', 'pin', 10.0 * mm, 0.1 * mm, 0.20 * mm, material_modifier='MMC')
    assert pin_mmc.virtual_condition_mm == pytest.approx(10.30, rel=1e-9)
    assert pin_mmc.resultant_condition_mm == pytest.approx(9.50, rel=1e-9)

    # RFS gives zero bonus
    hole_rfs = FeatureOfSizeSpec('H3', 'hole', 10.0 * mm, 0.1 * mm, 0.25 * mm, material_modifier='RFS')
    assert hole_rfs.max_bonus_tol_mm == 0.0
    res_rfs = evaluate_fos_compliance(hole_rfs, 10.08 * mm, 0.28 * mm)
    assert res_rfs.actual_bonus_mm == 0.0
    assert res_rfs.passed is False


def test_mmc_bonus_and_mmb_datum_shift_with_inch_parity() -> None:
    """Bonus tolerance + MMB datum shift expand allowable zone; inch & mm match."""
    spec_mm = FeatureOfSizeSpec(
        'MountHole', 'hole', 12.7 * mm, 0.254 * mm, 0.254 * mm,
        material_modifier='MMC', datum_size=25.4 * mm, datum_plus_tol=0.254 * mm,
        datum_feature_type='hole', datum_modifier='MMB',
    )
    spec_in = FeatureOfSizeSpec(
        'MountHole', 'hole', 0.5 * inch, 0.01 * inch, 0.01 * inch,
        material_modifier='MMC', datum_size=1.0 * inch, datum_plus_tol=0.01 * inch,
        datum_feature_type='hole', datum_modifier='MMB',
    )
    # Actual hole = 0.505 in (+0.015 bonus from 0.490 MMC), datum = 1.005 in (+0.015 shift from 0.990 MMB)
    r_mm = evaluate_fos_compliance(spec_mm, (0.505 * 25.4) * mm, (0.032 * 25.4) * mm, datum_actual_size=(1.005 * 25.4) * mm)
    r_in = evaluate_fos_compliance(spec_in, 0.505 * inch, 0.032 * inch, datum_actual_size=1.005 * inch)

    assert r_in.allowable_zone_mm == pytest.approx(r_mm.allowable_zone_mm, rel=1e-9)
    assert r_in.actual_bonus_mm == pytest.approx(0.015 * 25.4, rel=1e-9)
    assert r_in.datum_shift_mm == pytest.approx(0.015 * 25.4, rel=1e-9)
    assert r_in.passed is True  # 0.032 <= 0.010 + 0.015 + 0.015 = 0.040

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert payload['passed'] is True


def test_pattern_audit_and_xml_valid_svg_overlay() -> None:
    """Verify XML-valid <g id="gdt-tolerance-zones"> SVG with VC/RC/bonus circles."""
    spec = FeatureOfSizeSpec('FlangeBolt', 'hole', 10.0 * mm, 0.10 * mm, 0.20 * mm, material_modifier='MMC')
    pts = [
        HolePatternPoint('H1', 20.0 * mm, 20.0 * mm, 10.05 * mm, 0.08 * mm, 0.06 * mm),  # err=0.20 <= 0.35 PASS
        HolePatternPoint('H2', 80.0 * mm, 20.0 * mm, 10.00 * mm, 0.10 * mm, 0.00 * mm),  # err=0.20 <= 0.30 PASS
        HolePatternPoint('H3', 50.0 * mm, 70.0 * mm, 9.92 * mm, 0.15 * mm, 0.10 * mm),   # err=0.36 > 0.22 FAIL
    ]
    audit = render_gdt_tolerance_zones_svg(spec, pts, zone_exaggeration=10.0)
    assert audit.point_count == 3
    assert audit.passed_count == 2
    assert audit.all_passed is False
    assert audit.min_margin_mm < 0.0

    root = ET.fromstring(audit.svg_group)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'gdt-tolerance-zones'
    classes = {el.attrib.get('class') for el in root.iter('circle')}
    assert {'nominal-feature', 'vc-boundary', 'rc-boundary', 'base-tol-zone', 'bonus-tol-zone', 'measured-center'} <= classes

    payload = json.loads(json.dumps(audit.to_dict()))
    assert payload['passed_count'] == 2


def test_refusals_pint_types_and_invalid_modifiers() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        FeatureOfSizeSpec('H', 'hole', 10.0, 0.1 * mm, 0.2 * mm)
    with pytest.raises(TypeError):
        FeatureOfSizeSpec('H', 'hole', 10.0 * degree, 0.1 * mm, 0.2 * mm)
    with pytest.raises(ValueError, match='feature_type'):
        FeatureOfSizeSpec('H', 'slot', 10.0 * mm, 0.1 * mm, 0.2 * mm)
    with pytest.raises(ValueError, match='material_modifier'):
        FeatureOfSizeSpec('H', 'hole', 10.0 * mm, 0.1 * mm, 0.2 * mm, material_modifier='XYZ')
    with pytest.raises(ValueError, match='datum_modifier'):
        FeatureOfSizeSpec('H', 'hole', 10.0 * mm, 0.1 * mm, 0.2 * mm, datum_modifier='MMC')
