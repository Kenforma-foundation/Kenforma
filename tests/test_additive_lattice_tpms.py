"""Tests for Sprint 24 Track 3 — Additive Manufacturing v2 TPMS & Gibson-Ashby Engine.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL probe
- All 3 TPMS surfaces (``gyroid``, ``schwarz_p``, ``diamond``) periodic symmetry
  and exact 50% solid-network relative density at ``wall_threshold=0.0``
- Monotonic relative density increase with sheet ``wall_threshold``
- Gibson-Ashby stretch-dominated strictly stiffer/stronger than bending-dominated
  at identical relative density + exact weight savings %
- Inch/mm conversion & strict Pint ``TypeError`` refusals
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.additive.lattice_tpms import (
    GibsonAshbyResult,
    TPMSFieldResult,
    compute_gibson_ashby_properties,
    evaluate_tpms_field,
)
from kenforma.units import inch, mm


def test_lattice_tpms_zero_occ_qt_opengl_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.additive.lattice_tpms import (\n'
        '    evaluate_tpms_field, compute_gibson_ashby_properties,\n'
        ')\n'
        'assert callable(evaluate_tpms_field) and callable(compute_gibson_ashby_properties)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize('surface', ['gyroid', 'schwarz_p', 'diamond'])
def test_tpms_surfaces_solid_network_half_density_and_sheet_monotonicity(surface):
    box = (20.0 * mm, 20.0 * mm, 20.0 * mm)
    # Exact 50% solid-network volume at iso=0 over integer unit cells
    sn = evaluate_tpms_field(surface, 10.0 * mm, box, grid_n=16, wall_threshold=0.0, mode='solid_network')
    assert isinstance(sn, TPMSFieldResult)
    assert sn.relative_density == pytest.approx(0.5, abs=1e-6)
    assert sn.porosity_pct == pytest.approx(50.0, abs=1e-4)
    assert sn.solid_volume_mm3 == pytest.approx(4000.0, abs=1e-3)
    assert sn.to_dict()['surface_type'] == surface

    # Sheet-based relative density strictly increases with wall_threshold
    s_thin = evaluate_tpms_field(surface, 10.0 * mm, box, grid_n=24, wall_threshold=0.15, mode='sheet')
    s_med = evaluate_tpms_field(surface, 10.0 * mm, box, grid_n=24, wall_threshold=0.40, mode='sheet')
    s_thick = evaluate_tpms_field(surface, 10.0 * mm, box, grid_n=24, wall_threshold=0.70, mode='sheet')
    assert 0.0 < s_thin.relative_density < s_med.relative_density < s_thick.relative_density < 1.0


def test_gibson_ashby_scaling_and_inch_conversion():
    bend = compute_gibson_ashby_properties(0.25, 110.0, 880.0, 4.43, behavior='bending_dominated')
    stretch = compute_gibson_ashby_properties(0.25, 110.0, 880.0, 4.43, behavior='stretch_dominated')
    assert isinstance(bend, GibsonAshbyResult)
    assert bend.weight_savings_pct == pytest.approx(75.0)
    assert stretch.weight_savings_pct == pytest.approx(75.0)
    assert bend.effective_density_g_cm3 == pytest.approx(4.43 * 0.25)
    assert stretch.effective_modulus_gpa > bend.effective_modulus_gpa
    assert stretch.effective_yield_mpa > bend.effective_yield_mpa
    assert stretch.to_dict()['behavior'] == 'stretch_dominated'

    # Inch/mm equivalence
    r_mm = evaluate_tpms_field('gyroid', 12.7 * mm, (25.4 * mm, 25.4 * mm, 25.4 * mm), grid_n=10, wall_threshold=0.3)
    r_in = evaluate_tpms_field('gyroid', 0.5 * inch, (1.0 * inch, 1.0 * inch, 1.0 * inch), grid_n=10, wall_threshold=0.3)
    assert r_in.relative_density == pytest.approx(r_mm.relative_density, rel=1e-9)


def test_tpms_and_gibson_ashby_refusals():
    with pytest.raises(TypeError):
        evaluate_tpms_field('gyroid', 10.0, (20.0 * mm, 20.0 * mm, 20.0 * mm))
    with pytest.raises(TypeError):
        evaluate_tpms_field('gyroid', 10.0 * mm, (20.0, 20.0 * mm, 20.0 * mm))
    with pytest.raises(ValueError):
        evaluate_tpms_field('lidinoid', 10.0 * mm, (20.0 * mm, 20.0 * mm, 20.0 * mm))
    with pytest.raises(ValueError):
        compute_gibson_ashby_properties(1.2, 110.0, 880.0, 4.43)
