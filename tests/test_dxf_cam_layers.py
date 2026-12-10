"""Tests for production laser/waterjet DXF R2013 CAM layer flat-pattern exporter."""

from __future__ import annotations

import math

import pytest

from kenforma.export.dxf_cam_layers import (
    CamBendLine,
    CamCircleCutout,
    CamEtchNote,
    CamPolylineLoop,
    audit_dxf_cam_layers,
    export_dxf_cam_flat_pattern,
)


def test_dxf_r2013_cam_layers_export_and_audit() -> None:
    outer = CamPolylineLoop(((0.0, 0.0), (120.0, 0.0), (120.0, 80.0), (0.0, 80.0)))
    slot = CamPolylineLoop(((20.0, 20.0), (40.0, 20.0), (40.0, 30.0), (20.0, 30.0)))
    holes = [CamCircleCutout((90.0, 40.0), 10.0), CamCircleCutout((105.0, 40.0), 6.0)]
    bends = [
        CamBendLine((0.0, 50.0), (120.0, 50.0), direction="UP"),
        CamBendLine((0.0, 65.0), (120.0, 65.0), direction="DOWN"),
    ]
    notes = [CamEtchNote("PN: KF-BRK-138 REV A", (10.0, 5.0))]

    res = export_dxf_cam_flat_pattern(outer, [slot], holes, bends, notes)
    assert res.pierce_count == 4
    expected_cut = 400.0 + 60.0 + math.pi * (10.0 + 6.0)
    assert abs(res.total_cut_length_mm - expected_cut) < 1e-6

    audit = audit_dxf_cam_layers(res.dxf_text)
    assert audit.acad_version == "AC1027"
    assert audit.insunits == 4
    assert audit.has_required_layers is True
    assert audit.entity_counts_by_layer["CUT_OUTER"] == 1
    assert audit.entity_counts_by_layer["CUT_INNER"] == 3
    assert audit.entity_counts_by_layer["BEND_UP"] == 1
    assert audit.entity_counts_by_layer["BEND_DOWN"] == 1
    assert audit.entity_counts_by_layer["ETCH_TEXT"] == 1


def test_dxf_determinism_and_validation() -> None:
    outer = CamPolylineLoop(((0.0, 0.0), (50.0, 0.0), (50.0, 50.0)))
    r1 = export_dxf_cam_flat_pattern(outer)
    r2 = export_dxf_cam_flat_pattern(outer)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        CamPolylineLoop(((0.0, 0.0), (10.0, 0.0)))
    with pytest.raises(ValueError):
        CamCircleCutout((0.0, 0.0), -4.0)
    with pytest.raises(ValueError):
        CamBendLine((0.0, 0.0), (10.0, 0.0), direction="SIDEWAYS")
