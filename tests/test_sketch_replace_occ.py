"""sk.replace_entity — replaced profile still extrudes (OCC)."""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


pytestmark = pytest.mark.occ


def _volume_mm3(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return props.Mass()


def test_replaced_edge_profile_extrudes():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    part = Part(
        name='pad',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        sk.line(b, c, name='BC')
        sk.line(c, d, name='CD')
        sk.line(d, a, name='DA')
        a2 = sk.point(0.0 * mm, 0.0 * mm, name='A2')
        b2 = sk.point(10.0 * mm, 0.0 * mm, name='B2')
        extra = sk.line(a2, b2, name='AB2')
        sk.constrain(sk.length(ab) == 10.0 * mm)
        sk.replace_entity(ab, extra)
        assert extra.start is a2 and extra.end is b2
        assert ab not in sk.entities
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    assert _volume_mm3(solid) == pytest.approx(10.0 * 10.0 * 5.0, rel=1e-6)
