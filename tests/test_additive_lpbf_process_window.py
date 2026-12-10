"""Tests for kenforma.additive.lpbf_process_window (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.lpbf_process_window import (
    LPBF_ALLOY_PRESETS,
    evaluate_lpbf_parameters,
    recommend_lpbf_speed,
)
from kenforma.units import degree, inch, mm


class TestLPBFProcessWindow:
    def test_exact_ved_formula_and_regimes(self) -> None:
        # Optimal conduction for ti6al4v (window 40..95, opt=60 J/mm^3):
        # P=280 W, v=1200 mm/s, h=0.12 mm, t=0.03 mm -> VED = 280 / (1200*0.12*0.03) = 64.8148 J/mm^3
        opt = evaluate_lpbf_parameters(280.0, 1200.0, 0.12 * mm, 0.03 * mm, alloy='ti6al4v')
        expected_ved = 280.0 / (1200.0 * 0.12 * 0.03)
        assert opt.ved_j_mm3 == pytest.approx(expected_ved, rel=1e-9)
        assert opt.linear_energy_j_mm == pytest.approx(280.0 / 1200.0, rel=1e-9)
        assert opt.build_rate_cm3_hr == pytest.approx(1200.0 * 0.12 * 0.03 * 3.6, rel=1e-9)
        assert opt.regime == 'optimal_conduction'
        assert opt.estimated_relative_density_pct >= 99.4
        assert opt.warnings == ()

        # Lack of fusion: low power, high speed -> VED = 120 / (2000*0.14*0.04) = 10.71 J/mm^3 < 40
        lof = evaluate_lpbf_parameters(120.0, 2000.0, 0.14 * mm, 0.04 * mm, alloy='ti6al4v')
        assert lof.regime == 'lack_of_fusion'
        assert lof.estimated_relative_density_pct < opt.estimated_relative_density_pct
        assert any('lack-of-fusion' in w for w in lof.warnings)

        # Keyhole porosity: high power, slow speed -> VED = 400 / (500*0.10*0.03) = 266.7 J/mm^3 > 95
        keyhole = evaluate_lpbf_parameters(400.0, 500.0, 0.10 * mm, 0.03 * mm, alloy='ti6al4v')
        assert keyhole.regime == 'keyhole_porosity'
        assert keyhole.estimated_relative_density_pct < opt.estimated_relative_density_pct
        assert any('keyhole' in w for w in keyhole.warnings)

        payload = opt.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_recommend_lpbf_speed_lands_in_optimal_conduction_for_all_alloys(self) -> None:
        for alloy_name, window in LPBF_ALLOY_PRESETS.items():
            v_opt = recommend_lpbf_speed(250.0, 0.10 * mm, 0.03 * mm, alloy=alloy_name)
            res = evaluate_lpbf_parameters(250.0, v_opt, 0.10 * mm, 0.03 * mm, alloy=alloy_name)
            assert res.regime == 'optimal_conduction'
            assert res.ved_j_mm3 == pytest.approx(window.ved_opt_j_mm3, rel=1e-9)
            assert res.estimated_relative_density_pct == pytest.approx(99.9, rel=1e-9)

    def test_inch_mm_pint_parity_and_refusals(self) -> None:
        r_in = evaluate_lpbf_parameters(300.0, 1000.0, 0.004 * inch, 0.0015 * inch, alloy='inconel_718')
        r_mm = evaluate_lpbf_parameters(300.0, 1000.0, 0.1016 * mm, 0.0381 * mm, alloy='inconel_718')
        assert r_in.ved_j_mm3 == pytest.approx(r_mm.ved_j_mm3, rel=1e-9)
        assert r_in.build_rate_cm3_hr == pytest.approx(r_mm.build_rate_cm3_hr, rel=1e-9)

        with pytest.raises(TypeError, match='Pint length Quantity'):
            evaluate_lpbf_parameters(250.0, 1000.0, 0.10, 0.03 * mm)
        with pytest.raises(TypeError, match='length dimensionality'):
            evaluate_lpbf_parameters(250.0, 1000.0, 0.10 * mm, 1.0 * degree)
        with pytest.raises(ValueError, match='positive and finite'):
            evaluate_lpbf_parameters(-50.0, 1000.0, 0.10 * mm, 0.03 * mm)
        with pytest.raises(ValueError, match='Unknown LPBF alloy'):
            evaluate_lpbf_parameters(250.0, 1000.0, 0.10 * mm, 0.03 * mm, alloy='adamantium')


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.additive.lpbf_process_window import "
            "evaluate_lpbf_parameters, recommend_lpbf_speed; "
            "from kenforma.units import mm; "
            "v = recommend_lpbf_speed(250.0, 0.1 * mm, 0.03 * mm); "
            "r = evaluate_lpbf_parameters(250.0, v, 0.1 * mm, 0.03 * mm); "
            "assert r.regime == 'optimal_conduction'; "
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
