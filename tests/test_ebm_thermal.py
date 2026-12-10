"""Tests for EBM preheat window, beam energy density, smoke-event & melt-pool analysis."""

from __future__ import annotations

import json

import pytest

from kenforma.additive.ebm_thermal import (
    EBM_THERMAL_PRESETS,
    EbmProcessSpec,
    analyze_ebm_thermal,
)
from kenforma.units import mm


def test_ebm_presets_pass_and_json_roundtrip() -> None:
    for name, spec in EBM_THERMAL_PRESETS.items():
        res = analyze_ebm_thermal(spec)
        assert res.preheat_in_window is True, name
        assert res.preheat_status == "optimal", name
        assert res.smoke_event_safe is True, name
        assert res.melt_pool_depth_um > 50.0, name
        assert 0.05 <= res.residual_stress_factor < 0.70, name
        assert res.process_window_ok is True, name
        payload = json.dumps(res.to_dict())
        assert '"process_window_ok": true' in payload


def test_unpreheated_low_sinter_triggers_smoke_and_window_failure() -> None:
    bad = EbmProcessSpec(
        beam_current_ma=32.0,
        beam_spot_diameter=0.14 * mm,
        preheat_temp_c=400.0,
        preheat_sinter_factor=0.05,
    )
    res = analyze_ebm_thermal(bad)
    assert res.preheat_in_window is False
    assert res.preheat_status == "under_preheated"
    assert res.smoke_event_safe is False
    assert res.process_window_ok is False


def test_higher_preheat_reduces_residual_stress_factor() -> None:
    low_t = analyze_ebm_thermal(EbmProcessSpec(preheat_temp_c=660.0))
    high_t = analyze_ebm_thermal(EbmProcessSpec(preheat_temp_c=800.0))
    assert high_t.residual_stress_factor < low_t.residual_stress_factor


def test_validation_rejects_bare_numbers() -> None:
    with pytest.raises(TypeError):
        EbmProcessSpec(layer_thickness=0.05).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        EbmProcessSpec(preheat_temp_c=2000.0).validate()
