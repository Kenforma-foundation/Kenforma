"""Tests for Sheet-Metal v7 FLD, springback compensation & hemming."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.sheet_metal.springback_fld import (
    STAMPING_MATERIALS,
    analyze_forming_limit_diagram,
    analyze_hem_feasibility,
    analyze_springback_compensation,
)
from kenforma.units import inch, mm


def test_keeler_brazier_fld_classifications_and_scaling() -> None:
    pts = [
        (0.0, 0.10),     # SAFE plane strain
        (0.0, 0.30),     # MARGINAL (near FLD0 ~ 0.33)
        (0.05, 0.55),    # SPLIT above FLC
        (-0.20, 0.02),   # WRINKLE in compression zone
    ]
    res = analyze_forming_limit_diagram(1.0 * mm, pts, material='dqsk_steel', marginal_band=0.05)
    assert res.fld0_true > 0.25
    assert [p.status for p in res.points] == ['SAFE', 'MARGINAL', 'SPLIT', 'WRINKLE']
    assert res.counts_by_status == {'SAFE': 1, 'MARGINAL': 1, 'SPLIT': 1, 'WRINKLE': 1}
    assert not res.is_formable
    assert len(res.warnings) == 3

    # Thicker sheet raises FLD0
    res_thick = analyze_forming_limit_diagram(2.0 * mm, [(0.0, 0.10)], material='dqsk_steel')
    assert res_thick.fld0_true > res.fld0_true
    assert res_thick.is_formable


def test_springback_compensation_material_and_radius_scaling() -> None:
    sb_mild = analyze_springback_compensation(1.5 * mm, 6.0 * mm, 90.0, material='dqsk_steel')
    sb_al = analyze_springback_compensation(1.5 * mm, 6.0 * mm, 90.0, material='al_6061_t6')
    sb_tight = analyze_springback_compensation(1.5 * mm, 1.5 * mm, 90.0, material='al_6061_t6')

    assert 0.0 < sb_mild.springback_factor_ks < 1.0
    assert sb_mild.required_die_overbend_angle_deg > 90.0
    assert sb_mild.compensated_die_radius_mm < 6.0
    # Higher Sy/E (Al 6061-T6 vs mild steel) -> significantly more springback
    assert sb_al.springback_angle_deg > sb_mild.springback_angle_deg
    # Larger R/t produces larger springback than tight R/t
    assert sb_al.springback_angle_deg > sb_tight.springback_angle_deg
    # Tight bend R/t = 1.0 < Al 6061-T6 min R/t = 2.0 -> cracking warning
    assert not sb_tight.is_within_bend_limit
    assert any('cracking risk' in w for w in sb_tight.warnings)


def test_hem_feasibility_closed_vs_teardrop() -> None:
    hem_steel = analyze_hem_feasibility(1.0 * mm, 8.0 * mm, hem_type='closed', material='dqsk_steel')
    assert hem_steel.is_feasible
    assert hem_steel.total_hem_thickness_mm == pytest.approx(2.0)

    # Al 6061-T6 cracks on a closed hem, passes teardrop with gap >= 4*t
    hem_al_closed = analyze_hem_feasibility(1.0 * mm, 8.0 * mm, hem_type='closed', material='al_6061_t6')
    assert not hem_al_closed.is_feasible
    assert any('will crack' in w for w in hem_al_closed.warnings)

    hem_al_tear = analyze_hem_feasibility(
        1.0 * mm, 8.0 * mm, hem_type='teardrop', opening_gap=4.5 * mm, material='al_6061_t6'
    )
    assert hem_al_tear.is_feasible

    # Short flange (< 4*t) fails grip check
    hem_short = analyze_hem_feasibility(2.0 * mm, 5.0 * mm, hem_type='closed', material='dqsk_steel')
    assert not hem_short.is_feasible
    assert any('insufficient die grip' in w for w in hem_short.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    sb_mm = analyze_springback_compensation(2.54 * mm, 7.62 * mm, 90.0, material='dp600')
    sb_in = analyze_springback_compensation(0.1 * inch, 0.3 * inch, 90.0, material='dp600')
    assert sb_mm.springback_angle_deg == pytest.approx(sb_in.springback_angle_deg, rel=1e-9)

    fld = analyze_forming_limit_diagram(1.2 * mm, [(0.0, 0.10)], material='dqsk_steel')
    hem = analyze_hem_feasibility(1.2 * mm, 8.0 * mm, hem_type='closed', material='dqsk_steel')
    for obj in (sb_mm, fld, hem):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(STAMPING_MATERIALS) >= 6

    with pytest.raises(TypeError):
        analyze_springback_compensation(1.5, 6.0 * mm, 90.0)
    with pytest.raises(ValueError):
        analyze_forming_limit_diagram(1.0 * mm, [])
    with pytest.raises(ValueError):
        analyze_hem_feasibility(1.0 * mm, 8.0 * mm, hem_type='teardrop', opening_gap=0.0 * mm)
    with pytest.raises(ValueError):
        analyze_springback_compensation(1.0 * mm, 3.0 * mm, 200.0)


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.sheet_metal.springback_fld\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
