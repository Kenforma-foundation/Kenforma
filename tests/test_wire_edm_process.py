"""Tests for Wire-EDM rough/skim offsets, taper UV, wire-break risk & Ra planner."""

from __future__ import annotations

import json

import pytest

from kenforma.cam.wire_edm_process import (
    WIRE_EDM_PRESETS,
    WireEdmSpec,
    plan_wire_edm_process,
)
from kenforma.units import mm


def test_wire_edm_presets_and_json_roundtrip() -> None:
    for name, spec in WIRE_EDM_PRESETS.items():
        res = plan_wire_edm_process(spec)
        assert res.total_passes == 1 + spec.n_skim_passes, name
        assert res.rough_area_rate_mm2_min > 50.0, name
        assert res.final_ra_um < res.passes[0].predicted_ra_um, name
        assert res.wire_break_safe is True, name
        # Offsets strictly decrease from rough to final skim
        offsets = [p.total_offset_mm for p in res.passes]
        assert offsets == sorted(offsets, reverse=True), name
        payload = json.dumps(res.to_dict())
        assert '"wire_break_safe": true' in payload


def test_more_skim_passes_improves_surface_finish() -> None:
    r1 = plan_wire_edm_process(WireEdmSpec(n_skim_passes=1))
    r4 = plan_wire_edm_process(WireEdmSpec(n_skim_passes=4))
    assert r4.final_ra_um < r1.final_ra_um
    assert r4.total_cycle_time_min > r1.total_cycle_time_min


def test_excessive_tension_and_tall_part_triggers_wire_break_risk() -> None:
    risky = WireEdmSpec(
        workpiece_material="WC_carbide",
        workpiece_height=120.0 * mm,
        wire_diameter=0.15 * mm,
        wire_tension_n=14.0,
        upper_guide_height=140.0 * mm,
        flushing_pressure_bar=3.0,
    )
    res = plan_wire_edm_process(risky)
    assert res.wire_break_safe is False
    assert res.wire_break_risk_index >= 1.0


def test_validation_rejects_bare_numbers() -> None:
    with pytest.raises(TypeError):
        WireEdmSpec(wire_diameter=0.25).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        WireEdmSpec(workpiece_height=60.0 * mm, upper_guide_height=50.0 * mm).validate()
