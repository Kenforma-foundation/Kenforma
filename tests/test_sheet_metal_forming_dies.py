"""Tests for kenforma.sheet_metal.forming_dies (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.sheet_metal.forming_dies import (
    analyze_cylindrical_deep_draw,
    analyze_punching_operation,
)
from kenforma.units import degree, inch, mm


class TestPunchingOperation:
    def test_force_linear_scaling_with_perimeter_and_thickness(self) -> None:
        base = analyze_punching_operation(100.0 * mm, 2.0 * mm, material='steel_mild_1018')
        double_l = analyze_punching_operation(200.0 * mm, 2.0 * mm, material='steel_mild_1018')
        double_t = analyze_punching_operation(100.0 * mm, 4.0 * mm, material='steel_mild_1018')

        # F = 100 * 2 * (440 * 0.75) / 1000 = 66.0 kN
        assert base.cutting_force_kn == pytest.approx(66.0, rel=1e-9)
        assert base.stripper_force_kn == pytest.approx(6.6, rel=1e-9)
        assert base.total_press_force_kn == pytest.approx(72.6, rel=1e-9)
        assert base.total_press_tonnes == pytest.approx(72.6 / 9.80665, rel=1e-9)
        assert double_l.cutting_force_kn == pytest.approx(2.0 * base.cutting_force_kn, rel=1e-9)
        assert double_t.cutting_force_kn == pytest.approx(2.0 * base.cutting_force_kn, rel=1e-9)

    def test_piercing_vs_blanking_die_clearance_assignment(self) -> None:
        pierce = analyze_punching_operation(
            math.pi * 20.0 * mm,
            2.0 * mm,
            material='steel_mild_1018',
            operation='piercing',
            feature_diameter=20.0 * mm,
        )
        blank = analyze_punching_operation(
            math.pi * 20.0 * mm,
            2.0 * mm,
            material='steel_mild_1018',
            operation='blanking',
            feature_diameter=20.0 * mm,
        )
        # 6% of 2.0 mm = 0.12 mm per side -> 0.24 mm total clearance
        assert pierce.per_side_clearance_mm == pytest.approx(0.12, rel=1e-9)
        assert pierce.punch_size_mm == pytest.approx(20.0, rel=1e-9)
        assert pierce.die_size_mm == pytest.approx(20.24, rel=1e-9)

        assert blank.die_size_mm == pytest.approx(20.0, rel=1e-9)
        assert blank.punch_size_mm == pytest.approx(19.76, rel=1e-9)

        # JSON roundtrip
        payload = pierce.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_inch_mm_pint_parity_and_refusals(self) -> None:
        r_in = analyze_punching_operation(4.0 * inch, 0.1 * inch, material='aluminum_6061_t6')
        r_mm = analyze_punching_operation(101.6 * mm, 2.54 * mm, material='aluminum_6061_t6')
        assert r_in.cutting_force_kn == pytest.approx(r_mm.cutting_force_kn, rel=1e-9)
        assert r_in.per_side_clearance_mm == pytest.approx(r_mm.per_side_clearance_mm, rel=1e-9)

        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_punching_operation(100.0, 2.0 * mm)
        with pytest.raises(TypeError, match='length dimensionality'):
            analyze_punching_operation(10.0 * degree, 2.0 * mm)
        with pytest.raises(ValueError, match='> 0'):
            analyze_punching_operation(-5.0 * mm, 2.0 * mm)
        with pytest.raises(ValueError, match='Unknown sheet-metal material'):
            analyze_punching_operation(100.0 * mm, 2.0 * mm, material='unobtainium')
        with pytest.raises(ValueError, match='operation'):
            analyze_punching_operation(100.0 * mm, 2.0 * mm, operation='coining')


class TestCylindricalDeepDraw:
    def test_blank_diameter_conserves_surface_area_and_ldr_warning(self) -> None:
        # Shallow cup: d=50, h=20 -> D_blank = sqrt(2500 + 4000) = sqrt(6500) = 80.622577 mm
        # LDR = 1.61245 <= 2.0 -> no redraw warning
        shallow = analyze_cylindrical_deep_draw(50.0 * mm, 20.0 * mm, 1.5 * mm)
        expected_d = math.sqrt(50.0**2 + 4.0 * 50.0 * 20.0)
        assert shallow.blank_diameter_mm == pytest.approx(expected_d, rel=1e-9)
        # Surface area conservation: pi/4 * D_blank^2 == pi/4 * d^2 + pi * d * h
        blank_area = 0.25 * math.pi * shallow.blank_diameter_mm**2
        cup_area = 0.25 * math.pi * 50.0**2 + math.pi * 50.0 * 20.0
        assert blank_area == pytest.approx(cup_area, rel=1e-9)
        assert shallow.needs_redraw is False
        assert shallow.redraw_warning is None
        assert shallow.drawing_force_kn > 0.0
        assert shallow.blankholder_force_kn > 0.0

        # Deep cup: d=50, h=45 -> D_blank = sqrt(2500 + 9000) = 107.238 mm -> LDR = 2.145 > 2.0
        deep = analyze_cylindrical_deep_draw(50.0 * mm, 45.0 * mm, 1.5 * mm)
        assert deep.limiting_drawing_ratio > 2.0
        assert deep.needs_redraw is True
        assert deep.redraw_warning is not None and 'redraw' in deep.redraw_warning

        # Corner radius reduces blank diameter slightly vs sharp corner
        filleted = analyze_cylindrical_deep_draw(
            50.0 * mm, 20.0 * mm, 1.5 * mm, corner_radius=5.0 * mm,
        )
        assert filleted.blank_diameter_mm < shallow.blank_diameter_mm

        payload = deep.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_deep_draw_inch_parity_and_refusals(self) -> None:
        r_in = analyze_cylindrical_deep_draw(2.0 * inch, 1.0 * inch, 0.05 * inch)
        r_mm = analyze_cylindrical_deep_draw(50.8 * mm, 25.4 * mm, 1.27 * mm)
        assert r_in.blank_diameter_mm == pytest.approx(r_mm.blank_diameter_mm, rel=1e-9)
        assert r_in.drawing_force_kn == pytest.approx(r_mm.drawing_force_kn, rel=1e-9)

        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_cylindrical_deep_draw(50.0, 20.0 * mm, 1.5 * mm)
        with pytest.raises(ValueError, match='cup_diameter / 2'):
            analyze_cylindrical_deep_draw(
                20.0 * mm, 30.0 * mm, 1.0 * mm, corner_radius=12.0 * mm,
            )


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.sheet_metal.forming_dies import "
            "analyze_punching_operation, analyze_cylindrical_deep_draw; "
            "from kenforma.units import mm; "
            "r = analyze_punching_operation(100.0 * mm, 2.0 * mm); "
            "assert r.cutting_force_kn > 0; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
