"""Tests for Composite Free-Edge Delamination, B-K Mixed-Mode Fracture & CAI."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.composite_delamination import (
    COMPOSITE_FRACTURE_PRESETS,
    CompositeDelamSpec,
    analyze_composite_delamination,
    benzeggagh_kenane_gc,
    get_composite_fracture_preset,
)


def test_bk_mixed_mode_cai_and_bearing_bypass():
    assert len(COMPOSITE_FRACTURE_PRESETS) == 4
    assert benzeggagh_kenane_gc(240.0, 790.0, 1.45, 0.0) == pytest.approx(240.0, rel=1e-9)
    assert benzeggagh_kenane_gc(240.0, 790.0, 1.45, 1.0) == pytest.approx(790.0, rel=1e-9)

    ok = analyze_composite_delamination(
        CompositeDelamSpec(
            material='t800_3900_toughened', laminate_thickness_mm=4.0,
            applied_g_i_j_m2=120.0, applied_g_ii_j_m2=240.0,
            free_edge_shear_mpa=30.0, free_edge_peel_mpa=15.0,
            impact_energy_j=20.0, applied_comp_stress_mpa=250.0,
            bearing_stress_mpa=220.0, bypass_stress_mpa=140.0,
        )
    )
    assert ok.mode_mixity_ratio == pytest.approx(240.0 / 360.0, rel=1e-9)
    assert ok.delam_growth_sf > 1.0
    assert ok.free_edge_ok is True
    assert ok.cai_margin_sf > 1.0
    assert ok.bearing_bypass_ok is True
    assert ok.passes_damage_tolerance is True
    assert json.dumps(ok.to_dict())

    # Toughened thermoplastic has higher G_c than untoughened epoxy
    epoxy = analyze_composite_delamination(CompositeDelamSpec('im7_8552_epoxy', 4.0, 200.0, 300.0))
    peek = analyze_composite_delamination(CompositeDelamSpec('as4_peek_thermoplastic', 4.0, 200.0, 300.0))
    assert peek.bk_critical_gc_j_m2 > epoxy.bk_critical_gc_j_m2


def test_validation_and_import_hygiene():
    with pytest.raises(KeyError, match='Unknown composite'):
        get_composite_fracture_preset('wood_glue')
    with pytest.raises(ValueError, match='mode_mixity'):
        benzeggagh_kenane_gc(200.0, 600.0, 1.5, 1.2)
    code = (
        'import sys, kenforma.fem.composite_delamination; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
