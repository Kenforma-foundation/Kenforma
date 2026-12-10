"""Tests for ASME Y14.5 3-2-1 Datum Reference Frame 6-DOF validation."""

from __future__ import annotations

import pytest

from kenforma.drawing.datum_scheme_validator import (
    DatumFeatureKind,
    DatumFeatureSpec,
    DatumReferenceFrame,
    MaterialCondition,
    validate_datum_scheme,
)


def test_classic_3_2_1_orthogonal_planes_lock_all_6_dofs() -> None:
    drf = DatumReferenceFrame(
        primary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        secondary=DatumFeatureSpec("B", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        tertiary=DatumFeatureSpec("C", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
    )
    res = validate_datum_scheme(drf)
    assert res.drf_code == "|A|B|C|"
    assert res.total_dof_locked == 6
    assert res.remaining_dof_count == 0
    assert res.dof_locked_by_stage == (3, 2, 1)
    assert res.is_fully_constrained is True
    assert res.is_overconstrained is False
    assert res.issues == ()


def test_plane_plus_cylinder_plus_offset_pin_locks_6_dofs() -> None:
    drf = DatumReferenceFrame(
        primary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        secondary=DatumFeatureSpec(
            "B",
            DatumFeatureKind.CYLINDER_AXIS,
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 1.0),
            MaterialCondition.MMC,
        ),
        tertiary=DatumFeatureSpec("C", DatumFeatureKind.PLANE, (40.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    )
    res = validate_datum_scheme(drf)
    assert res.drf_code == "|A|B(MMC)|C|"
    assert res.total_dof_locked == 6
    assert res.dof_locked_by_stage == (3, 2, 1)
    assert res.has_mobility_bonus is True
    assert res.is_fully_constrained is True


def test_parallel_planes_flagged_as_redundant_and_incomplete() -> None:
    drf = DatumReferenceFrame(
        primary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        secondary=DatumFeatureSpec("B", DatumFeatureKind.PLANE, (0.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
    )
    res = validate_datum_scheme(drf)
    assert res.total_dof_locked == 3
    assert res.is_fully_constrained is False
    assert res.is_overconstrained is True
    codes = {i.code for i in res.issues}
    assert "PARALLEL_DATUM_PLANES" in codes
    assert "REDUNDANT_DATUM" in codes
    assert "INCOMPLETE_DRF" in codes


def test_duplicate_label_and_determinism() -> None:
    drf = DatumReferenceFrame(
        primary=DatumFeatureSpec("A", DatumFeatureKind.SPHERE_POINT, (0.0, 0.0, 0.0)),
        secondary=DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    )
    r1 = validate_datum_scheme(drf)
    r2 = validate_datum_scheme(drf)
    assert r1.sha256 == r2.sha256
    assert any(i.code == "DUPLICATE_DATUM_LABEL" for i in r1.issues)
    with pytest.raises(ValueError):
        DatumFeatureSpec("A", DatumFeatureKind.PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
