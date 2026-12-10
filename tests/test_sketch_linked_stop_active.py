"""#3738: a linked sketch's stop_after is the last ACTIVE body feature.

FeatureEvaluator.evaluate walks active_feature_nodes(part). A stop_after
that names a suppressed node never hits the break, so features after the
linked sketch (a Pocket) leaked into the linked silhouette.
"""
from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.sketch._linked import _stop_before_sketch
from kenforma.units import UnitSystem, degree, mm


def _rect(sk, x0, y0, x1, y1):
    sk.polyline([
        (x0 * mm, y0 * mm), (x1 * mm, y0 * mm),
        (x1 * mm, y1 * mm), (x0 * mm, y1 * mm),
    ])
    return sk


def _build(suppress=(), pocket=True, bosses=1):
    part = Part(name='stop_active',
                units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        return _rect(sk, 0, 0, 40, 20)

    part.extrude(pad, depth=5.0 * mm, name='Pad')

    for k in range(bosses):
        suffix = '' if k == 0 else str(k + 1)
        x0 = 60 + 20 * k

        @part.sketch(part.XY_plane, name='boss' + suffix)
        def boss(sk, x0=x0):
            return _rect(sk, x0, 0, x0 + 10, 10)

        part.extrude(boss, depth=5.0 * mm, name='Boss' + suffix)
    for name in suppress:
        part.suppress(name)

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.silhouette('Pad')
        return sk

    sketch = outline()
    if pocket:
        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            return _rect(sk, 0, 0, 10, 10)

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
    return part, sketch


def test_suppressed_body_before_the_sketch_is_not_the_stop():
    part, sketch = _build(suppress=('Boss',))
    assert _stop_before_sketch(part, sketch) == 'Pad'


def test_unsuppressed_body_before_the_sketch_is_the_stop():
    part, sketch = _build(suppress=('Boss',))
    part.unsuppress('Boss')
    assert _stop_before_sketch(part, sketch) == 'Boss'


def test_dropped_slots_do_not_shift_the_walk_past_the_sketch():
    # Raw _features keeps the slots of suppressed nodes. Walking the
    # active list against the raw sketch index would run past the
    # sketch and pick the later Pocket.
    part, sketch = _build(suppress=('Boss', 'Boss2', 'Boss3'), bosses=3)
    assert _stop_before_sketch(part, sketch) == 'Pad'


def test_the_stop_is_always_an_active_node():
    from kenforma.part.active import active_feature_nodes

    for suppress in ((), ('Boss',)):
        part, sketch = _build(suppress=suppress)
        stop = _stop_before_sketch(part, sketch)
        names = [node.name for node in active_feature_nodes(part)]
        assert stop in names, (suppress, stop, names)


@pytest.mark.occ
def test_later_pocket_does_not_reach_the_linked_silhouette_occ():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator
    from kenforma.sketch import SketchLine
    from kenforma.sketch._linked import linked_entities

    def volume_mm3(stop_after=None):
        _c, solids = FeatureEvaluator(part, posed=False).evaluate(
            stop_after=stop_after)
        props = GProp_GProps()
        brepgprop.VolumeProperties(solids[0], props)
        return props.Mass()

    part, sketch = _build(suppress=('Boss',))
    stop = _stop_before_sketch(part, sketch)
    assert volume_mm3(stop) == pytest.approx(4000.0, abs=1.0)
    assert volume_mm3() == pytest.approx(3500.0, abs=1.0)
    part._rebuild_face_registry()
    found = linked_entities(sketch)
    assert len(found) == 4
    assert all(isinstance(entity, SketchLine) for entity in found)
