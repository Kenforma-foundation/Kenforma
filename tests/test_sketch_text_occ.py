"""A1 Sketch Text — OCC extrude of 'A' (hole), cut, save/load.

Requires pythonocc-core 8.0.1.2.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')

from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


def _part(name):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    assert BRepCheck_Analyzer(shape).IsValid()


def _wires(face):
    from OCC.Core.TopAbs import TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    wires = []
    explorer = TopExp_Explorer(face, TopAbs_WIRE)
    while explorer.More():
        wires.append(topods.Wire(explorer.Current()))
        explorer.Next()
    return wires


def _evaluate(part):
    return FeatureEvaluator(part).evaluate()


def _profile(part, sketch='sk'):
    evaluator = FeatureEvaluator(part)
    evaluator.evaluate()
    sk, plane = evaluator._sketches_by_name[sketch]
    node = next(feature for feature in part.features
                if feature.kind != 'sketch')
    return evaluator._sketch_to_face(sk, plane, node)


class TestExtrudeLetterA:
    def test_a_is_a_valid_solid_with_a_hole(self):
        part = _part('letter_a')

        @part.sketch(part.XY_plane, name='sk')
        def profile(sk):
            sk.text('A', at=(0 * mm, 0 * mm), height=10 * mm, name='Letter')
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        compound, solids = _evaluate(part)
        assert len(solids) == 1
        _valid(compound)
        vol = _volume(compound)
        # 10 mm cap-height A, 5 mm thick: solid, less than the bbox
        # (advance · height · depth) because of the triangular hole.
        assert vol > 50.0
        assert vol < 10.0 * 10.0 * 5.0
        face = _profile(part)
        _valid(face)
        assert len(_wires(face)) == 2


class TestCutLetter:
    def test_cut_a_removes_volume_and_stays_valid(self):
        part = _part('cut_a')
        thick = 4.0 * mm

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 20 * mm), (0 * mm, 20 * mm)],
                name='outline',
            )
            return sk

        part.extrude(plate, depth=thick, name='Slab')
        # Default cut fires along the plane's negative normal. Sketch
        # on the top face so the tool enters the slab (cut_plate).
        top = part.offset_plane(part.XY_plane, offset=thick)

        @part.sketch(top, name='cut')
        def cut(sk):
            sk.text('A', at=(8 * mm, 4 * mm), height=10 * mm)
            return sk

        part.cut_extrude(cut, depth=thick + 1.0 * mm, name='CutA')
        compound, _solids = _evaluate(part)
        _valid(compound)
        slab = 40.0 * 20.0 * 4.0
        vol = _volume(compound)
        assert vol < slab - 50.0
        assert vol > 0.0


class TestSaveLoadOcc:
    def test_run_source_twice_same_solid(self):
        source = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree
part = Part(name='letter', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())
@part.sketch(part.XY_plane)
def profile(sk):
    sk.text('A', at=(0 * mm, 0 * mm), height=8 * mm)
    return sk
part.extrude(profile, depth=3 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(source, file_path='a.kenforma')
        second = KenformaRunner().run_source(source, file_path='a.kenforma')
        assert first.success and second.success
        c1, _ = _evaluate(first.part)
        c2, _ = _evaluate(second.part)
        _valid(c1)
        _valid(c2)
        assert _volume(c1) == pytest.approx(_volume(c2), rel=1e-9)
        assert first.part.geometry_hash == second.part.geometry_hash
