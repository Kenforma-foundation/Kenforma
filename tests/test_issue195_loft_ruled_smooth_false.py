"""Regression tests for Issue #195: part.loft(..., smooth=False) uses ruled segments."""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_4station_hull_loft(*, smooth: bool | None) -> Part:
    """Four-station hull loft with sharp width transition (max |Y| = 1020 mm)."""
    part = Part(
        name="hull_loft",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    stations = [
        (0.0, 260.0, 120.0),
        (500.0, 1020.0, 220.0),
        (1600.0, 1020.0, 240.0),
        (2400.0, 380.0, 160.0),
    ]
    sketches = []
    for idx, (z_mm, half_y, half_x) in enumerate(stations):
        plane = part.XY_plane if z_mm == 0.0 else part.offset_plane(part.XY_plane, z_mm * mm)

        def _station(sk, hx=half_x, hy=half_y):
            sk.polyline(
                [(-hx * mm, -hy * mm), (hx * mm, -hy * mm), (hx * mm, hy * mm), (-hx * mm, hy * mm)],
                name="profile",
            )
            return sk

        _station.__name__ = f"StationSk_{idx}"
        sketches.append(part.sketch(plane)(_station))

    kwargs = {"name": "Hull"}
    if smooth is not None:
        kwargs["smooth"] = smooth
    part.loft(*sketches, **kwargs)
    return part


def test_loft_records_smooth_false_in_feature_params() -> None:
    part_ruled = _make_4station_hull_loft(smooth=False)
    feat_ruled = part_ruled.get_feature("Hull")
    assert feat_ruled.params.get("smooth") is False

    part_smooth = _make_4station_hull_loft(smooth=True)
    feat_smooth = part_smooth.get_feature("Hull")
    assert feat_smooth.params.get("smooth") is True

    part_default = _make_4station_hull_loft(smooth=None)
    feat_default = part_default.get_feature("Hull")
    assert "smooth" not in feat_default.params


@pytest.mark.occ
def test_loft_smooth_false_has_no_runge_overshoot_across_4_stations() -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from kenforma.export._step.evaluator import FeatureEvaluator

    # smooth=False -> ruled ThruSections -> strictly within station convex hull (|Y| <= 1020.05 mm)
    part_ruled = _make_4station_hull_loft(smooth=False)
    comp_r, _shapes_r = FeatureEvaluator(part_ruled).evaluate()
    bb_r = Bnd_Box()
    brepbndlib.AddOptimal(comp_r, bb_r, True, False)
    _x0, y0_r, _z0, _x1, y1_r, _z1 = bb_r.Get()
    assert abs(y0_r) <= 1020.05, f"Ruled loft overshot -Y: {y0_r:.2f} mm"
    assert abs(y1_r) <= 1020.05, f"Ruled loft overshot +Y: {y1_r:.2f} mm"
    assert y1_r >= 1019.9 and y0_r <= -1019.9

    # Default (smooth=None) uses cubic B-spline ThruSections and overshoots |Y| > 1020 mm
    part_default = _make_4station_hull_loft(smooth=None)
    comp_d, _shapes_d = FeatureEvaluator(part_default).evaluate()
    bb_d = Bnd_Box()
    brepbndlib.AddOptimal(comp_d, bb_d, True, False)
    _dx0, dy0, _dz0, _dx1, dy1, _dz1 = bb_d.Get()
    assert dy1 > 1020.05 and dy0 < -1020.05

    # smooth=True on circular stations still builds cleanly
    circ_part = Part(
        name="smooth_cone",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    c_sketches = []
    for idx, (z_mm, rad_mm) in enumerate(((0.0, 20.0), (50.0, 35.0), (100.0, 22.0))):
        plane = circ_part.XY_plane if z_mm == 0.0 else circ_part.offset_plane(circ_part.XY_plane, z_mm * mm)

        def _c(sk, r=rad_mm):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm), r * mm)
            return sk

        _c.__name__ = f"CircSk_{idx}"
        c_sketches.append(circ_part.sketch(plane)(_c))
    circ_part.loft(*c_sketches, smooth=True, name="SmoothTube")
    comp_s, _shapes_s = FeatureEvaluator(circ_part).evaluate()
    assert comp_s is not None and not comp_s.IsNull()
