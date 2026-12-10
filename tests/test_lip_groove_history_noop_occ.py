"""#3704 item 1: without a lip_groove the evaluator keeps no solids.

note_creating_solid / track_creating_solids (kenforma/geometry/fastening.py)
remember creating-feature solids only for parts that hold a lip_groove.
A part without one must leave _body_history empty after evaluate, so
ordinary parts do not pin B-rep solids in memory.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.geometry import fastening  # noqa: E402
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, mm  # noqa: E402


def _box(part, name, x0, size=10.0, depth=10.0):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([(x0 * mm, 0 * mm), ((x0 + size) * mm, 0 * mm),
                     ((x0 + size) * mm, size * mm), (x0 * mm, size * mm)],
                    name=f'{name}_outline')
        return sk

    return part.extrude(profile, depth=depth * mm, name=name)


def _two_bodies_and_a_cut():
    part = Part(name='nolip', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())
    _box(part, 'Boss', 0.0)
    _box(part, 'Lid', 30.0)

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole(sk):
        sk.circle(sk.point(5 * mm, 5 * mm), radius=2 * mm)
        return sk

    part.cut_extrude(hole, depth=10 * mm, name='Hole')
    return part


def test_no_lip_groove_keeps_no_body_history():
    part = _two_bodies_and_a_cut()
    noted = []
    real = fastening._history

    def spy(evaluator):
        noted.append(evaluator)
        return real(evaluator)

    fastening._history = spy
    try:
        ev = FeatureEvaluator(part)
        shape, _solids = ev.evaluate()
    finally:
        fastening._history = real
    assert shape is not None
    assert noted == []
    assert not getattr(ev, '_body_history', None)
    assert fastening.part_has_lip_groove(ev) is False
