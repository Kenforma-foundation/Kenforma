"""A7 sketch blocks — instance profiles extrude (OCC)."""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.sketch import SketchLine, SketchPoint
from kenforma.units import UnitSystem, mm


pytestmark = pytest.mark.occ


def _volume_mm3(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return props.Mass()


def test_inserted_block_profile_extrudes():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    part = Part(
        name='tabs',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ents = [
            a, b, c, d,
            sk.line(a, b, name='AB'),
            sk.line(b, c, name='BC'),
            sk.line(c, d, name='CD'),
            sk.line(d, a, name='DA'),
        ]
        blk = sk.block(ents, name='B', insertion=(0.0 * mm, 0.0 * mm))
        inst = sk.insert_block(blk, at=(20.0 * mm, 0.0 * mm), angle=0, scale=1)
        assert any(isinstance(e, SketchLine) for e in inst.entities)
        assert any(isinstance(e, SketchPoint) for e in inst.entities)
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    # Definition square + inserted square, both 10×10×5 mm.
    assert _volume_mm3(solid) == pytest.approx(2.0 * 10.0 * 10.0 * 5.0, rel=1e-6)
