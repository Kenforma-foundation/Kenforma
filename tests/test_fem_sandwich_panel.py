"""Tests for kenforma.fem.sandwich_panel (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.sandwich_panel import (
    CORE_PRESETS,
    SandwichPanelSpec,
    analyze_sandwich_panel,
)
from kenforma.units import inch, mm


@pytest.mark.parametrize(
    ('core_name', 'has_dimpling'),
    [
        ('nomex_honeycomb', True),
        ('al_5052_honeycomb', True),
        ('pvc_foam_h100', False),
        ('rohacell_110', False),
    ],
)
def test_all_core_presets_and_dimpling_applicability(core_name: str, has_dimpling: bool) -> None:
    spec = SandwichPanelSpec(
        span_length=500.0 * mm,
        panel_width=100.0 * mm,
        face_thickness=1.0 * mm,
        core_thickness=20.0 * mm,
        total_load_n=1200.0,
        core=core_name,
    )
    res = analyze_sandwich_panel(spec)
    assert res.total_deflection_mm == pytest.approx(res.bending_deflection_mm + res.shear_deflection_mm, rel=1e-12)
    assert res.wrinkling_critical_mpa > 0.0
    assert res.crimping_critical_load_n_per_mm > 0.0
    if has_dimpling:
        assert res.dimpling_critical_mpa is not None and res.dimpling_sf is not None
    else:
        assert res.dimpling_critical_mpa is None and res.dimpling_sf is None
    assert json.loads(json.dumps(res.to_dict()))['core_name'] == core_name


def test_allen_load_case_ratios_and_exact_instability_formulas() -> None:
    p_3pt = analyze_sandwich_panel(
        SandwichPanelSpec(400.0 * mm, 80.0 * mm, 1.0 * mm, 18.0 * mm, 1000.0, 'nomex_honeycomb', load_case='3pt_bending')
    )
    p_cant = analyze_sandwich_panel(
        SandwichPanelSpec(400.0 * mm, 80.0 * mm, 1.0 * mm, 18.0 * mm, 1000.0, 'nomex_honeycomb', load_case='cantilever_tip')
    )
    p_udl = analyze_sandwich_panel(
        SandwichPanelSpec(400.0 * mm, 80.0 * mm, 1.0 * mm, 18.0 * mm, 1000.0, 'nomex_honeycomb', load_case='udl_ss')
    )
    # Exact Allen ratios at equal total load P
    assert p_cant.bending_deflection_mm == pytest.approx(16.0 * p_3pt.bending_deflection_mm, rel=1e-12)
    assert p_cant.shear_deflection_mm == pytest.approx(4.0 * p_3pt.shear_deflection_mm, rel=1e-12)
    assert p_udl.bending_deflection_mm == pytest.approx((5.0 / 8.0) * p_3pt.bending_deflection_mm, rel=1e-12)
    assert p_udl.shear_deflection_mm == pytest.approx(0.5 * p_3pt.shear_deflection_mm, rel=1e-12)

    # Exact Hoff wrinkling & MIL-HDBK-23A dimpling
    core = CORE_PRESETS['nomex_honeycomb']
    expected_wr = 0.5 * ((65e3 * core.e_core_mpa * core.g_core_mpa) ** (1.0 / 3.0))
    expected_dimp = (2.0 * 65e3 / (1.0 - 0.30 ** 2)) * ((1.0 / core.cell_size_mm) ** 2)
    assert p_3pt.wrinkling_critical_mpa == pytest.approx(expected_wr, rel=1e-12)
    assert p_3pt.dimpling_critical_mpa == pytest.approx(expected_dimp, rel=1e-12)

    # High load triggers failure
    over = analyze_sandwich_panel(
        SandwichPanelSpec(400.0 * mm, 80.0 * mm, 1.0 * mm, 18.0 * mm, 25000.0, 'nomex_honeycomb')
    )
    assert over.passes_design is False
    assert over.min_safety_factor < 1.0


def test_inch_mm_parity_refusals_and_zero_occ_import_hygiene() -> None:
    r_mm = analyze_sandwich_panel(
        SandwichPanelSpec(508.0 * mm, 101.6 * mm, 1.27 * mm, 25.4 * mm, 1500.0, 'rohacell_110')
    )
    r_in = analyze_sandwich_panel(
        SandwichPanelSpec(20.0 * inch, 4.0 * inch, 0.05 * inch, 1.0 * inch, 1500.0, 'rohacell_110')
    )
    assert r_in.total_deflection_mm == pytest.approx(r_mm.total_deflection_mm, rel=1e-12)
    assert r_in.min_safety_factor == pytest.approx(r_mm.min_safety_factor, rel=1e-12)

    with pytest.raises(TypeError):
        analyze_sandwich_panel(SandwichPanelSpec(500.0, 100.0 * mm, 1.0 * mm, 20.0 * mm, 1000.0))
    with pytest.raises(ValueError, match='Unknown core'):
        analyze_sandwich_panel(SandwichPanelSpec(500.0 * mm, 100.0 * mm, 1.0 * mm, 20.0 * mm, 1000.0, core='balsa_bad'))
    with pytest.raises(ValueError, match='load_case'):
        analyze_sandwich_panel(SandwichPanelSpec(500.0 * mm, 100.0 * mm, 1.0 * mm, 20.0 * mm, 1000.0, load_case='twist'))

    code = (
        'import sys; '
        'import kenforma.fem.sandwich_panel as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_sandwich_panel")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
