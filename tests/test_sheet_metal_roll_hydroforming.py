"""Tests for kenforma.sheet_metal.roll_hydroforming (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.sheet_metal.roll_hydroforming import (
    analyze_tube_hydroforming,
    design_roll_forming_flower,
)
from kenforma.units import degree, inch, mm


class TestRollFormingFlower:
    def test_flower_progression_edge_strain_and_springback(self) -> None:
        res = design_roll_forming_flower(
            leg_height=30.0 * mm,
            thickness=1.5 * mm,
            bend_radius=3.0 * mm,
            final_angle_deg=90.0,
            station_pitch=250.0 * mm,
            material='steel_mild_1018',
        )
        assert res.n_stations >= 5
        assert res.stations[-1].bend_angle_deg == pytest.approx(90.0, abs=1e-9)
        assert res.edge_buckling_safe is True
        assert res.max_edge_membrane_strain <= res.material_yield_strain
        assert res.recommended_die_angle_deg > 90.0
        assert res.springback_overbend_deg > 0.0
        assert res.warnings == ()

        # Forcing too few stations causes excessive longitudinal edge strain -> oil-canning warning
        forced = design_roll_forming_flower(
            leg_height=50.0 * mm,
            thickness=1.5 * mm,
            bend_radius=3.0 * mm,
            final_angle_deg=90.0,
            station_pitch=100.0 * mm,
            material='steel_mild_1018',
            n_stations_override=2,
        )
        assert forced.edge_buckling_safe is False
        assert any('edge-buckling' in w for w in forced.warnings)

        # Inch/mm Pint parity
        r_in = design_roll_forming_flower(1.0 * inch, 0.06 * inch, 0.12 * inch, 90.0, 10.0 * inch)
        r_mm = design_roll_forming_flower(25.4 * mm, 1.524 * mm, 3.048 * mm, 90.0, 254.0 * mm)
        assert r_in.min_forming_length_mm == pytest.approx(r_mm.min_forming_length_mm, rel=1e-9)
        assert r_in.springback_overbend_deg == pytest.approx(r_mm.springback_overbend_deg, rel=1e-9)

        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_roll_forming_refusals(self) -> None:
        with pytest.raises(TypeError, match='Pint length Quantity'):
            design_roll_forming_flower(30.0, 1.5 * mm, 3.0 * mm, 90.0, 250.0 * mm)
        with pytest.raises(TypeError, match='length dimensionality'):
            design_roll_forming_flower(30.0 * degree, 1.5 * mm, 3.0 * mm, 90.0, 250.0 * mm)
        with pytest.raises(ValueError, match='Unknown forming alloy'):
            design_roll_forming_flower(30.0 * mm, 1.5 * mm, 3.0 * mm, 90.0, 250.0 * mm, material='kryptonite')


class TestTubeHydroforming:
    def test_pressure_window_corner_radius_scaling_and_clamping(self) -> None:
        # Generous corner radius fits within burst pressure window
        ok = analyze_tube_hydroforming(
            outer_diameter=60.0 * mm,
            wall_thickness=2.0 * mm,
            tube_length=400.0 * mm,
            target_corner_radius=20.0 * mm,
            material='steel_mild_1018',
        )
        assert 0.0 < ok.yield_pressure_mpa < ok.burst_pressure_mpa
        assert ok.corner_fill_feasible is True
        assert ok.wrinkling_axial_force_kn > 0.0
        assert ok.clamping_force_kn > 0.0
        assert ok.clamping_tonnes == pytest.approx(ok.clamping_force_kn / 9.80665, rel=1e-9)

        # Halving target_corner_radius doubles corner-fill calibration pressure
        half_r = analyze_tube_hydroforming(
            outer_diameter=60.0 * mm,
            wall_thickness=2.0 * mm,
            tube_length=400.0 * mm,
            target_corner_radius=10.0 * mm,
            material='steel_mild_1018',
        )
        assert half_r.corner_fill_pressure_mpa == pytest.approx(2.0 * ok.corner_fill_pressure_mpa, rel=1e-9)

        # Very sharp corner (r_c < 2.5*t) triggers thinning/splitting warning
        sharp = analyze_tube_hydroforming(
            outer_diameter=60.0 * mm,
            wall_thickness=2.0 * mm,
            tube_length=400.0 * mm,
            target_corner_radius=4.0 * mm,
            material='steel_mild_1018',
        )
        assert sharp.corner_fill_feasible is False
        assert any('thinning/splitting' in w for w in sharp.warnings)

        # Inch/mm Pint parity
        h_in = analyze_tube_hydroforming(2.0 * inch, 0.08 * inch, 12.0 * inch, 0.8 * inch)
        h_mm = analyze_tube_hydroforming(50.8 * mm, 2.032 * mm, 304.8 * mm, 20.32 * mm)
        assert h_in.burst_pressure_mpa == pytest.approx(h_mm.burst_pressure_mpa, rel=1e-9)
        assert h_in.clamping_tonnes == pytest.approx(h_mm.clamping_tonnes, rel=1e-9)

        with pytest.raises(ValueError, match='outer_diameter'):
            analyze_tube_hydroforming(10.0 * mm, 6.0 * mm, 100.0 * mm, 8.0 * mm)
        with pytest.raises(ValueError, match='wall_thickness'):
            analyze_tube_hydroforming(60.0 * mm, 2.0 * mm, 100.0 * mm, 1.5 * mm)

        payload = ok.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.sheet_metal.roll_hydroforming import "
            "design_roll_forming_flower, analyze_tube_hydroforming; "
            "from kenforma.units import mm; "
            "assert analyze_tube_hydroforming(60*mm, 2*mm, 300*mm, 20*mm).burst_pressure_mpa > 0; "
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
