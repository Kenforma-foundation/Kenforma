"""
tests/test_analysis_occ.py
==========================
Clearance and interference on analytic solids. OpenCASCADE only.

Pins
----
* Two 10 mm cubes with a 2 mm gap: distance 2, volume 0, no contact.
* The same cubes flush: distance 0, volume 0, contact faces present.
* The same cubes overlapping by 5 mm: volume 500 mm³.
* A sphere of radius 10 mm against a box 5 mm past the surface:
  distance 5.
* A face, and a shell with no solid, refuse with ``not_a_solid``.
* A 4 mm cube fully inside a 10 mm cube: overlap volume 64 mm³.
* A failed Common raises ``boolean_failed`` (never contact/clearance).
* A suppressed overlapping instance is dropped.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.analysis import (
    KIND_CLEARANCE,
    KIND_CONTACT,
    KIND_INTERFERENCE,
    AnalysisError,
    analyze,
    clearance,
    interference,
)
from kenforma.assembly import Assembly, PartInstance
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepExtrema  # noqa: F401
        import OCC.Core.BRepAlgoAPI  # noqa: F401
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


def _box(xmin, ymin, zmin, dx=10.0, dy=10.0, dz=10.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    return BRepPrimAPI_MakeBox(gp_Pnt(xmin, ymin, zmin), dx, dy, dz).Solid()


def _sphere(radius=10.0, cx=0.0, cy=0.0, cz=0.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCC.Core.gp import gp_Pnt

    return BRepPrimAPI_MakeSphere(gp_Pnt(cx, cy, cz), radius).Solid()


def _units():
    return UnitSystem('mm', 'degree')


def _box_part(name: str = 'box') -> Part:
    part = Part(name=name, units=_units(), material=Material.aluminum())
    side = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name=f'{name}_outline',
        )
        return sk

    part.extrude(outline, depth=side, name=name.title())
    return part


def _instance(name: str, part, *, tx=0.0) -> PartInstance:
    inst = PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=part,
        units=_units(),
    )
    if tx:
        inst.translate(tx * mm, 0 * mm, 0 * mm)
    return inst


class TestTwoBoxesKnownGap:
    def test_distance_is_the_gap(self):
        left = _box(0, 0, 0)
        right = _box(12, 0, 0)
        got = clearance(left, right)
        assert got.distance == pytest.approx(2.0, abs=1e-6)
        gap = math.dist(got.point_a, got.point_b)
        assert gap == pytest.approx(2.0, abs=1e-6)
        xs = sorted((got.point_a[0], got.point_b[0]))
        assert xs[0] == pytest.approx(10.0, abs=1e-6)
        assert xs[1] == pytest.approx(12.0, abs=1e-6)

    def test_overlap_volume_is_zero(self):
        left = _box(0, 0, 0)
        right = _box(12, 0, 0)
        hit = interference(left, right)
        assert hit.volume == pytest.approx(0.0, abs=1e-6)
        assert hit.contact_faces == ()

    def test_analyze_kind_is_clearance(self):
        report = analyze(_box(0, 0, 0), _box(12, 0, 0), names=('a', 'b'))
        assert len(report.pairs) == 1
        row = report.pairs[0]
        assert row.kind == KIND_CLEARANCE
        assert row.a == 'a' and row.b == 'b'
        assert report.minimum_clearance.distance == pytest.approx(2.0, abs=1e-6)
        assert report.contacting == ()
        assert report.interfering == ()


class TestTouchingBoxes:
    def test_distance_is_zero_and_volume_is_zero(self):
        left = _box(0, 0, 0)
        right = _box(10, 0, 0)
        report = analyze(left, right, names=('a', 'b'))
        row = report.pairs[0]
        assert row.kind == KIND_CONTACT
        assert row.clearance.distance == pytest.approx(0.0, abs=1e-6)
        assert row.interference.volume == pytest.approx(0.0, abs=1e-6)
        assert row.interference.contact_faces
        bodies = {face.body for face in row.interference.contact_faces}
        assert bodies == {'a', 'b'}


class TestContainedBox:
    def test_inner_cube_volume_is_the_overlap(self):
        outer = _box(0, 0, 0, 10.0, 10.0, 10.0)
        inner = _box(3, 3, 3, 4.0, 4.0, 4.0)
        report = analyze(outer, inner, names=('outer', 'inner'))
        row = report.pairs[0]
        assert row.kind == KIND_INTERFERENCE
        assert row.interference.volume == pytest.approx(64.0, abs=1e-3)
        assert report.interfering == (row,)


class TestFailedCommon:
    def test_a_failed_common_is_not_contact_or_clearance(self, monkeypatch):
        import OCC.Core.BRepAlgoAPI as bop

        class _FailingCommon:
            def __init__(self, *args, **kwargs):
                pass

            def SetArguments(self, *args):
                return None

            def SetTools(self, *args):
                return None

            def SetNonDestructive(self, *args):
                return None

            def Build(self):
                return None

            def IsDone(self):
                return False

            def HasErrors(self):
                return True

            def Shape(self):
                raise AssertionError('Shape must not be read after a failed Common')

        monkeypatch.setattr(bop, 'BRepAlgoAPI_Common', _FailingCommon)
        with pytest.raises(AnalysisError) as caught:
            analyze(_box(0, 0, 0), _box(5, 0, 0), names=('a', 'b'))
        assert caught.value.code == 'boolean_failed'
        assert 'overlap is unknown' in str(caught.value)
        assert KIND_CONTACT not in str(caught.value)
        assert KIND_CLEARANCE not in str(caught.value)

    def test_a_common_exception_is_not_zero_volume(self, monkeypatch):
        import OCC.Core.BRepAlgoAPI as bop

        def _boom(*args, **kwargs):
            raise RuntimeError('forced Common constructor failure')

        monkeypatch.setattr(bop, 'BRepAlgoAPI_Common', _boom)
        with pytest.raises(AnalysisError) as caught:
            interference(_box(0, 0, 0), _box(5, 0, 0))
        assert caught.value.code == 'boolean_failed'


class TestOverlappingBoxes:
    def test_overlap_volume_is_five_by_ten_by_ten(self):
        left = _box(0, 0, 0)
        right = _box(5, 0, 0)
        hit = interference(left, right)
        assert hit.volume == pytest.approx(500.0, abs=1e-3)
        assert hit.contact_faces

    def test_analyze_kind_is_interference(self):
        report = analyze(_box(0, 0, 0), _box(5, 0, 0), names=('a', 'b'))
        row = report.pairs[0]
        assert row.kind == KIND_INTERFERENCE
        assert row.clearance.distance == pytest.approx(0.0, abs=1e-6)
        assert report.interfering == (row,)


class TestSphereBoxDistance:
    def test_gap_past_the_sphere_is_five(self):
        ball = _sphere(10.0)
        block = _box(15.0, -5.0, -5.0, 10.0, 10.0, 10.0)
        got = clearance(ball, block, name_a='sphere', name_b='box')
        assert got.distance == pytest.approx(5.0, abs=1e-6)
        assert math.dist(got.point_a, got.point_b) == pytest.approx(5.0, abs=1e-6)
        xs = sorted((got.point_a[0], got.point_b[0]))
        assert xs[0] == pytest.approx(10.0, abs=1e-5)
        assert xs[1] == pytest.approx(15.0, abs=1e-5)


class TestNonSolidOcc:
    def test_a_face_is_not_a_solid(self):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.gp import gp_Pln

        face = BRepBuilderAPI_MakeFace(gp_Pln()).Face()
        with pytest.raises(AnalysisError) as caught:
            analyze(face, _box(0, 0, 0), names=('lid', 'block'))
        assert caught.value.code == 'not_a_solid'
        assert 'lid' in str(caught.value)

    def test_a_shell_without_a_solid_is_refused(self):
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        walk = TopExp_Explorer(_box(0, 0, 0), TopAbs_SHELL)
        assert walk.More(), 'MakeBox produced no shell'
        shell = topods.Shell(walk.Current())
        with pytest.raises(AnalysisError) as caught:
            analyze(shell, _box(20, 0, 0), names=('skin', 'block'))
        assert caught.value.code == 'not_a_solid'


class TestThreeBodies:
    def test_minimum_clearance_is_the_closest_gap(self):
        a = _box(0, 0, 0)
        b = _box(12, 0, 0)
        c = _box(30, 0, 0)
        report = analyze(a, b, c, names=('a', 'b', 'c'))
        assert len(report.pairs) == 3
        distances = {
            (row.a, row.b): row.clearance.distance for row in report.pairs
        }
        assert distances[('a', 'b')] == pytest.approx(2.0, abs=1e-6)
        assert distances[('b', 'c')] == pytest.approx(8.0, abs=1e-6)
        assert distances[('a', 'c')] == pytest.approx(20.0, abs=1e-6)
        assert report.minimum_clearance.distance == pytest.approx(2.0, abs=1e-6)


class TestPartsAndAssembly:
    def test_two_parts_at_a_known_gap(self):
        left = _box_part('left')
        right = _box_part('right')
        right.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm)
        report = analyze(left, right)
        row = report.pairs[0]
        assert row.kind == KIND_CLEARANCE
        assert row.clearance.distance == pytest.approx(2.0, abs=1e-4)

    def test_assembly_instances_at_a_known_gap(self):
        left = _instance('left', _box_part('left'))
        right = _instance('right', _box_part('right'), tx=12.0)
        asm = Assembly(name='pair', units=_units())
        asm._instances.extend((left, right))
        report = analyze(asm)
        assert len(report.pairs) == 1
        row = report.pairs[0]
        assert {row.a, row.b} == {'left', 'right'}
        assert row.clearance.distance == pytest.approx(2.0, abs=1e-4)
        assert row.kind == KIND_CLEARANCE

    def test_a_suppressed_overlapping_instance_yields_no_clash(self):
        left = _instance('left', _box_part('left'))
        overlap = _instance('overlap', _box_part('overlap'), tx=5.0)
        overlap.suppressed = True
        right = _instance('right', _box_part('right'), tx=30.0)
        asm = Assembly(name='triple', units=_units())
        asm._instances.extend((left, overlap, right))
        report = analyze(asm)
        assert len(report.pairs) == 1
        row = report.pairs[0]
        assert {row.a, row.b} == {'left', 'right'}
        assert row.kind == KIND_CLEARANCE
        assert report.interfering == ()
        assert report.contacting == ()
