"""OCC: extrude a derived sketch on another plane or face."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


def _part(name: str) -> Part:
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _square(part, plane, name: str, side=10.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (side * mm, 0 * mm),
            (side * mm, side * mm),
            (0 * mm, side * mm),
        ], name='outline')
        return sk
    return profile()


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def test_extrude_derived_sketch_on_xz():
    part = _part('derived_xz')
    src = _square(part, part.XY_plane, 'PadProfile', side=10.0)
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.extrude(derived, depth=5 * mm, name='Wall')
    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate()
    assert shapes
    shape = shapes[0]
    vol = FeatureEvaluator._solid_volume(shape)
    assert vol == pytest.approx(10.0 * 10.0 * 5.0, rel=1e-6)
    assert _is_valid(shape)
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
    assert xmin == pytest.approx(0.0, abs=1e-3)
    assert xmax == pytest.approx(10.0, abs=1e-3)
    assert zmin == pytest.approx(0.0, abs=1e-3)
    assert zmax == pytest.approx(10.0, abs=1e-3)
    assert abs(ymax - ymin) == pytest.approx(5.0, abs=1e-3)


def test_extrude_derived_sketch_on_face():
    part = _part('derived_face')
    src = _square(part, part.XY_plane, 'PadProfile', side=20.0)
    part.extrude(src, depth=8 * mm, name='Pad')
    derived = part.derived_sketch(src, on='Pad.top', name='OnTop')
    part.extrude(derived, depth=4 * mm, name='Boss')
    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate()
    assert shapes
    shape = shapes[0]
    vol = FeatureEvaluator._solid_volume(shape)
    # Two stacked 20×20 pads: 20*20*8 + 20*20*4
    assert vol == pytest.approx(20.0 * 20.0 * 12.0, rel=1e-6)
    assert _is_valid(shape)
    assert part.has_named_face('Boss.top')


def test_evaluate_picks_up_source_edit_without_manual_sync():
    """evaluate() itself re-copies; do not call sync_derived_sketches."""
    part = _part('derived_edit')
    src = _square(part, part.XY_plane, 'PadProfile', side=10.0)
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.extrude(derived, depth=5 * mm, name='Wall')
    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate()
    assert FeatureEvaluator._solid_volume(shapes[0]) == pytest.approx(
        10.0 * 10.0 * 5.0, rel=1e-6,
    )
    outline = next(iter(src._polylines.values()))
    outline._points_si = [
        (0.0, 0.0), (0.02, 0.0), (0.02, 0.02), (0.0, 0.02),
    ]
    stale = next(iter(derived._polylines.values()))
    assert stale._points_si[1][0] == pytest.approx(0.01)
    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate()
    shape = shapes[0]
    assert FeatureEvaluator._solid_volume(shape) == pytest.approx(
        20.0 * 20.0 * 5.0, rel=1e-6,
    )
    assert _is_valid(shape)
    fresh = next(iter(derived._polylines.values()))
    assert fresh._points_si[1][0] == pytest.approx(0.02)
