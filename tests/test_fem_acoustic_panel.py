"""Tests for kenforma.fem.acoustic_panel (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.acoustic_panel import (
    ASTM_E413_BANDS_HZ,
    PanelMaterialSpec,
    analyze_double_wall_tl,
    analyze_single_panel_tl,
    compute_stc_rating,
)
from kenforma.units import inch, mm


def test_single_panel_coincidence_mass_law_and_damping() -> None:
    g6 = analyze_single_panel_tl(6.0 * mm, 'glass_soda_lime', freqs_hz=[250.0, 500.0, 2000.0, 4000.0])
    g12 = analyze_single_panel_tl(12.0 * mm, 'glass_soda_lime', freqs_hz=[250.0, 500.0, 2000.0, 4000.0])

    # 6 mm soda-lime glass coincidence ~2000 Hz; doubling thickness halves f_c
    assert g6.coincidence_freq_hz == pytest.approx(2000.0, rel=0.05)
    assert g12.coincidence_freq_hz == pytest.approx(0.5 * g6.coincidence_freq_hz, rel=1e-9)

    # Below coincidence, doubling frequency adds ~6 dB under mass law
    assert (g6.field_mass_law_db[1] - g6.field_mass_law_db[0]) == pytest.approx(6.0, abs=0.4)

    # Coincidence dip: Cremer TL at f_c is strictly below field mass law, and higher damping lifts it
    low_eta = PanelMaterialSpec('low', 70.0, 0.22, 2500.0, loss_factor_eta=0.005)
    hi_eta = PanelMaterialSpec('hi', 70.0, 0.22, 2500.0, loss_factor_eta=0.05)
    r_lo = analyze_single_panel_tl(6.0 * mm, low_eta, freqs_hz=[g6.coincidence_freq_hz])
    r_hi = analyze_single_panel_tl(6.0 * mm, hi_eta, freqs_hz=[g6.coincidence_freq_hz])
    assert r_lo.cremer_tl_db[0] < r_lo.field_mass_law_db[0]
    assert r_hi.cremer_tl_db[0] > r_lo.cremer_tl_db[0]

    # Orthotropic plate shifts coincidence frequency
    ortho = analyze_single_panel_tl(6.0 * mm, 'cfrp_quasi', e2_gpa=15.0)
    iso = analyze_single_panel_tl(6.0 * mm, 'cfrp_quasi')
    assert ortho.coincidence_freq_hz > iso.coincidence_freq_hz


def test_double_wall_cavity_resonance_and_stc_advantage() -> None:
    dw_50 = analyze_double_wall_tl(12.5 * mm, 12.5 * mm, 50.0 * mm, 'gypsum_board', 'gypsum_board')
    dw_200 = analyze_double_wall_tl(12.5 * mm, 12.5 * mm, 200.0 * mm, 'gypsum_board', 'gypsum_board')
    single_25 = analyze_single_panel_tl(25.0 * mm, 'gypsum_board')

    # Quadrupling air gap halves mass-air-mass cavity resonance f_0
    assert dw_200.cavity_resonance_f0_hz == pytest.approx(0.5 * dw_50.cavity_resonance_f0_hz, rel=1e-9)
    # Double wall with air gap significantly outperforms equal-mass single wall
    assert dw_200.stc_rating > single_25.stc_rating
    assert dw_200.mean_tl_db > single_25.mean_tl_db


def test_astm_e413_stc_exact_contour_and_inch_mm_parity() -> None:
    offsets = (-16, -13, -10, -7, -4, -1, 0, 1, 2, 3, 4, 4, 4, 4, 4, 4)
    # Exact contour shifted by 50 -> STC must be >= 50 (50 has 0 deficiency; 52 has sum=32, max=2 -> STC=52)
    assert compute_stc_rating([50 + o for o in offsets]) == 52
    assert len(ASTM_E413_BANDS_HZ) == 16

    s_mm = analyze_single_panel_tl(6.35 * mm, 'aluminum_6061')
    s_in = analyze_single_panel_tl(0.25 * inch, 'aluminum_6061')
    assert s_in.coincidence_freq_hz == pytest.approx(s_mm.coincidence_freq_hz, rel=1e-12)
    assert s_in.stc_rating == s_mm.stc_rating

    dw_mm = analyze_double_wall_tl(12.7 * mm, 12.7 * mm, 101.6 * mm, 'gypsum_board', 'gypsum_board')
    dw_in = analyze_double_wall_tl(0.5 * inch, 0.5 * inch, 4.0 * inch, 'gypsum_board', 'gypsum_board')
    assert dw_in.cavity_resonance_f0_hz == pytest.approx(dw_mm.cavity_resonance_f0_hz, rel=1e-12)

    for obj in (s_mm, dw_mm):
        assert json.loads(json.dumps(obj.to_dict())) is not None


def test_refusals_and_zero_occ_qt_opengl_import_hygiene() -> None:
    with pytest.raises(TypeError):
        analyze_single_panel_tl(6.0, 'aluminum_6061')
    with pytest.raises(TypeError):
        analyze_double_wall_tl(12.0 * mm, 12.0 * mm, 50.0)
    with pytest.raises(ValueError, match='Unknown material'):
        analyze_single_panel_tl(6.0 * mm, 'vibranium')
    with pytest.raises(ValueError, match='Expected 16'):
        compute_stc_rating([30.0, 35.0])

    code = (
        'import sys; '
        'import kenforma.fem.acoustic_panel as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_double_wall_tl")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
