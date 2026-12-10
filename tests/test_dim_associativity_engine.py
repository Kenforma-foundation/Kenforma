"""Tests for kenforma.drawing.binding.dim_associativity_engine."""

from __future__ import annotations

import pytest

from kenforma.drawing.binding.dim_associativity_engine import (
    AssociativeDimension,
    DrawingEntitySnapshot,
    reattach_dimensions,
)


def test_linear_radial_angular_dims_survive_rev_a_to_rev_b() -> None:
    rev_a = [
        DrawingEntitySnapshot("Pad.bottom", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        DrawingEntitySnapshot("Pad.top", "plane", (0.0, 0.0, 12.0), (0.0, 0.0, 1.0)),
        DrawingEntitySnapshot("Hole1.bore", "circle", (20.0, 20.0, 12.0), (0.0, 0.0, 1.0), radius_mm=5.0),
        DrawingEntitySnapshot("Rib.face", "plane", (40.0, 0.0, 6.0), (0.70710678, 0.70710678, 0.0)),
        DrawingEntitySnapshot("Pad.front", "plane", (0.0, 0.0, 6.0), (0.0, 1.0, 0.0)),
    ]
    # Rev B: thickness changed 12 -> 15 mm, Pad.top split -> Pad.top#a, Hole1 renamed slightly,
    # Rib.face deleted (dangling test)
    rev_b = [
        DrawingEntitySnapshot("Pad.bottom", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        DrawingEntitySnapshot("Pad.top#a", "plane", (0.0, 0.0, 15.0), (0.0, 0.0, 1.0)),
        DrawingEntitySnapshot("Hole1_rebuilt", "circle", (20.5, 20.0, 15.0), (0.0, 0.0, 1.0), radius_mm=6.0),
        DrawingEntitySnapshot("Pad.front", "plane", (0.0, 0.0, 7.5), (0.0, 1.0, 0.0)),
    ]
    dims = [
        AssociativeDimension("D_thick", "linear", ("Pad.bottom", "Pad.top"), 12.0),
        AssociativeDimension("D_rad", "radial", ("Hole1.bore",), 5.0),
        AssociativeDimension("D_ang", "angular", ("Pad.front", "Rib.face"), 45.0),
    ]

    rep = reattach_dimensions(
        dims,
        rev_a,
        rev_b,
        lineage_map={"Pad.top": ("Pad.top#a",)},
        pos_tol_mm=5.0,
    )
    by_id = {o.dim_id: o for o in rep.outcomes}
    assert by_id["D_thick"].status == "REATTACHED_LINEAGE"
    assert by_id["D_thick"].new_value == pytest.approx(15.0)
    assert by_id["D_thick"].value_delta == pytest.approx(3.0)

    assert by_id["D_rad"].status == "REATTACHED_GEOMETRIC"
    assert by_id["D_rad"].new_value == pytest.approx(6.0)

    assert by_id["D_ang"].status == "DANGLING"
    assert rep.attached_count == 2
    assert rep.dangling_count == 1
    assert rep.all_survived is False
