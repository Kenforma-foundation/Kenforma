"""Tests for kenforma.tolerance.gage_rr_gum (AIAG ANOVA Gage R&R & ISO GUM)."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.tolerance.gage_rr_gum import (
    GUMComponentSpec,
    analyze_gage_rr_anova,
    analyze_gum_uncertainty,
)


def test_gage_rr_anova_acceptable_vs_noisy_gage() -> None:
    rng = np.random.default_rng(42)
    parts = np.linspace(10.0, 10.5, 10)
    op_bias = np.array([-0.002, 0.0, 0.002])
    good_data = parts[None, :, None] + op_bias[:, None, None] + rng.normal(0.0, 0.003, size=(3, 10, 3))

    res = analyze_gage_rr_anova(good_data, tolerance_width=0.60)
    assert res.aiag_grade == 'ACCEPTABLE'
    assert res.passes_aiag is True
    assert res.pct_grr_study_var < 10.0
    assert res.pct_grr_tolerance is not None and res.pct_grr_tolerance < 10.0
    assert res.ndc >= 5
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['aiag_grade'] == 'ACCEPTABLE'

    noisy_data = parts[None, :, None] + rng.normal(0.0, 0.12, size=(3, 10, 3))
    bad = analyze_gage_rr_anova(noisy_data, tolerance_width=0.60)
    assert bad.aiag_grade == 'UNACCEPTABLE'
    assert bad.passes_aiag is False
    assert bad.pct_grr_study_var > 30.0


def test_iso_gum_budget_welch_satterthwaite_and_pareto() -> None:
    comps = [
        GUMComponentSpec(
            name='repeatability', kind='type_a', distribution='normal',
            samples=(10.001, 10.003, 9.999, 10.002, 10.000, 10.001),
        ),
        GUMComponentSpec(name='cmm_resolution', kind='type_b', distribution='rectangular', value=0.0005),
        GUMComponentSpec(name='thermal_expansion', kind='type_b', distribution='rectangular', value=0.004, sensitivity_c=1.0),
    ]
    res = analyze_gum_uncertainty(comps)
    assert res.combined_standard_uncertainty_uc > 0.002
    assert res.dominant_source == 'thermal_expansion'
    assert res.coverage_factor_k >= 1.96
    assert res.expanded_uncertainty_u == pytest.approx(res.coverage_factor_k * res.combined_standard_uncertainty_uc, rel=1e-9)
    assert sum(c.variance_pct for c in res.components) == pytest.approx(100.0, rel=1e-6)
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['dominant_source'] == 'thermal_expansion'


def test_validation_refuses_bad_shapes_and_empty_gum() -> None:
    with pytest.raises(ValueError, match='3D'):
        analyze_gage_rr_anova([[1.0, 2.0], [3.0, 4.0]])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='>= 2'):
        analyze_gage_rr_anova(np.zeros((1, 5, 3)))
    with pytest.raises(ValueError, match='at least one'):
        analyze_gum_uncertainty([])


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.tolerance.gage_rr_gum as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_gage_rr_anova")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
