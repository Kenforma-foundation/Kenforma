"""
tests/test_propagation_union.py
===============================
Union retires faces it can prove are welded inside the solid.

``propagate_union`` was a no-op, so after ``part.union`` the name
table still listed faces the fused solid no longer has on its
boundary. A face of one operand that lies strictly inside another
becomes ``INTERIOR``. A stacked-extrude or stacked-sweep weld is
the same ``INTERIOR`` the fused-cap helpers already prove. A
same-side coplanar contact stays ``ACTIVE``: ``FaceStatus`` has no
``MERGED`` member, and a false ``INTERIOR`` drops a name that might
still be on the solid.

Difference is ``tests/test_propagation_difference.py``. Intersection
is ``tests/test_propagation_intersection.py``.

Pure Python. OpenCASCADE, when it is installed, is only a face-count
check on the first-hour union; without it the geometric
classification is the oracle.

Run with:
    pytest tests/test_propagation_union.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.units import (
    UnitSystem, degree, execute_kenforma_source, inch, meter, mm,
)


REPO = Path(__file__).resolve().parent.parent
FIRST_HOUR = REPO / 'examples' / 'first_hour.kenforma'

_BOX_ROLES = ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3')


def _part(name: str = 'union') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _part_u(unit, name: str = 'union') -> Part:
    return Part(name=name, units=UnitSystem(length=unit, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _names(part, status) -> set[str]:
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


def _active(part) -> set[str]:
    return _names(part, FaceStatus.ACTIVE)


def _interior(part) -> set[str]:
    return _names(part, FaceStatus.INTERIOR)


def _box_names(feature: str) -> set[str]:
    return {f'{feature}.{role}' for role in _BOX_ROLES}


def _cyl_names(feature: str) -> set[str]:
    return {f'{feature}.{role}' for role in ('top', 'bottom', 'lateral')}


def _rect(part, unit, plane, sketch_name, corners):
    @part.sketch(plane, name=sketch_name)
    def draw(s):
        s.polyline([(x * unit, y * unit) for x, y in corners])
        return s
    return draw


def _extrude_rect(part, unit, name, corners, depth, plane=None, **kw):
    plane = part.XY_plane if plane is None else plane
    sk = _rect(part, unit, plane, f'{name}_sk', corners)
    return part.extrude(sk, depth=depth * unit, name=name, **kw)


def _extrude_disc(part, unit, name, centre, radius, depth, plane=None, **kw):
    plane = part.XY_plane if plane is None else plane
    cx, cy = centre

    @part.sketch(plane, name=f'{name}_sk')
    def draw(s):
        s.circle(s.point(cx * unit, cy * unit), radius * unit)
        return s

    return part.extrude(draw, depth=depth * unit, name=name, **kw)


def _occ_face_count(part):
    """OCC face count of the built solid, or ``None`` when OCC is absent."""
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape
        from kenforma.export.step import FeatureEvaluator
    except ImportError:
        return None
    _compound, solids = FeatureEvaluator(part).evaluate()
    if not solids:
        return None
    faces = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(solids[0], TopAbs_FACE)
    while walk.More():
        faces.Add(walk.Current())
        walk.Next()
    return faces.Size()


_SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))


class TestBuriedBoxIsInterior:
    """A box with margin on every side of a larger box is welded away."""

    def _buried(self, unit):
        part = _part_u(unit, 'buried')
        host = _extrude_rect(
            part, unit, 'Host',
            ((-5.0, -5.0), (20.0, -5.0), (20.0, 20.0), (-5.0, 20.0)),
            20.0,
        )
        low = part.offset_plane(
            part.XY_plane, offset=5 * unit, name='inner_plane')
        inner = _extrude_rect(part, unit, 'Inner', _SQUARE, 10.0, plane=low)
        part.union(host, inner, name='Op')
        return part

    def test_every_inner_face_is_interior(self):
        part = self._buried(mm)
        assert _interior(part) == _box_names('Inner')
        assert _active(part) == _box_names('Host')
        assert _names(part, FaceStatus.REMOVED) == set()

    def test_millimetres_and_metres_agree(self):
        mm_part = self._buried(mm)
        m_part = self._buried(meter)
        assert _interior(mm_part) == _interior(m_part) == _box_names('Inner')
        assert _active(mm_part) == _active(m_part) == _box_names('Host')


class TestOverlappingPlatesStayActive:
    """Partial overlap is not a proof. Every face still has a remnant."""

    def test_two_boxes_mark_nothing_interior(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='union_probe', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a_sk')
        def a_sk(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        a = part.extrude(a_sk, depth=1 * inch, name='A')

        @part.sketch(part.XY_plane, name='b_sk')
        def b_sk(sk):
            sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                         (3 * inch, 3 * inch), (1 * inch, 3 * inch)])
            return sk

        b = part.extrude(b_sk, depth=1 * inch, name='B')
        part.union(a, b, name='Op')
        assert _interior(part) == set()
        assert _active(part) == _box_names('A') | _box_names('B')


class TestCylinderInsideBlock:
    """A pin buried in a block, caps included, is welded inside."""

    def test_every_pin_face_is_interior(self):
        part = _part('pin')
        block = _extrude_rect(
            part, mm, 'Block',
            ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
            20.0,
        )
        mid = part.offset_plane(part.XY_plane, offset=5 * mm, name='mid')
        pin = _extrude_disc(
            part, mm, 'Pin', (0.0, 0.0), 5.0, 10.0, plane=mid,
        )
        part.union(block, pin, name='Op')
        assert _interior(part) == _cyl_names('Pin')
        assert _active(part) == _box_names('Block')


class TestThroughPinStaysActive:
    """A pin that exits both caps is not proved inside."""

    def test_overhanging_pin_marks_nothing_interior(self):
        part = _part('through')
        block = _extrude_rect(
            part, mm, 'Block',
            ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
            20.0,
        )
        low = part.offset_plane(
            part.XY_plane, offset=-5 * mm, name='pin_plane')
        pin = _extrude_disc(
            part, mm, 'Pin', (0.0, 0.0), 5.0, 30.0, plane=low,
        )
        part.union(block, pin, name='Op')
        assert _interior(part) == set()
        assert _cyl_names('Pin') <= _active(part)
        assert _box_names('Block') <= _active(part)


class TestCoplanarContact:
    """A boss sitting on a pad welds the contained start cap."""

    def test_first_hour_boss_bottom_is_interior(self):
        part = execute_kenforma_source(
            FIRST_HOUR.read_text(encoding='utf-8'),
            filename='first_hour.kenforma')['part']
        assert 'Boss.bottom' in _interior(part)
        assert 'Boss.top' in _active(part)
        assert 'Pad.top' in _active(part)
        assert not any(
            name.startswith('Boss.') and name != 'Boss.bottom'
            for name in _interior(part)
        )
        n_occ = _occ_face_count(part)
        if n_occ is not None:
            assert len(_active(part)) <= n_occ

    def test_stacked_boxes_retire_the_contained_cap(self):
        part = _part('stack')
        pad = _extrude_rect(part, mm, 'Pad', _SQUARE, 8.0)
        top = part.offset_plane(part.XY_plane, offset=8 * mm, name='top')
        boss = _extrude_rect(
            part, mm, 'Boss',
            ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
            16.0, plane=top,
        )
        part.union(pad, boss, name='Op')
        assert 'Boss.bottom' in _interior(part)
        assert 'Pad.top' in _active(part)
        assert 'Boss.top' in _active(part)
        assert _names(part, FaceStatus.REMOVED) == set()


class TestUndecidableAndTangentStayActive:
    """A kiss is not a proof, and an unreadable operand is not a guess."""

    def test_a_tangent_pin_stays_active(self):
        part = _part('kiss')
        block = _extrude_rect(
            part, mm, 'Block',
            ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
            20.0,
        )
        pin = _extrude_disc(
            part, mm, 'Pin', (25.0, 0.0), 5.0, 20.0,
        )
        part.union(block, pin, name='Op')
        assert _interior(part) == set()
        assert _cyl_names('Pin') <= _active(part)
        assert _box_names('Block') <= _active(part)

    def test_a_non_parallel_tool_stays_active(self):
        part = _part('askew')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)

        @part.sketch(part.XZ_plane, name='tool_sk')
        def tool_sk(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        tool = part.extrude(tool_sk, depth=10 * mm, name='Tool')
        part.union(base, tool, name='Op')
        assert _interior(part) == set()
        assert _active(part) == _box_names('Base') | _box_names('Tool')


class TestUnreadableOperands:
    """A prism this cannot read retires nothing, as either operand."""

    def _feature(self, part, kind, name):
        if kind == 'symmetric':
            return _extrude_rect(
                part, mm, name, _SQUARE, 10.0, symmetric=True)
        if kind == 'draft':
            return _extrude_rect(
                part, mm, name, _SQUARE, 10.0, draft=5 * degree)
        if kind == 'thin':
            return _extrude_rect(
                part, mm, name, _SQUARE, 10.0, thin=True, thickness=1 * mm)
        if kind == 'up_to':
            return _extrude_rect(
                part, mm, name, _SQUARE, 10.0, up_to='next')
        if kind == 'annulus':
            @part.sketch(part.XY_plane, name=f'{name}_sk')
            def ring(s):
                s.circle(s.point(5 * mm, 5 * mm), 4 * mm)
                s.circle(s.point(5 * mm, 5 * mm), 2 * mm)
                return s
            return part.extrude(ring, depth=10 * mm, name=name)
        if kind == 'ellipse':
            @part.sketch(part.XY_plane, name=f'{name}_sk')
            def oval(s):
                s.ellipse(s.point(5 * mm, 5 * mm), 4 * mm, 2 * mm)
                return s
            return part.extrude(oval, depth=10 * mm, name=name)
        if kind == 'revolve':
            @part.sketch(part.XZ_plane, name=f'{name}_sk')
            def profile(s):
                s.polyline([
                    (1 * mm, 0 * mm), (4 * mm, 0 * mm),
                    (4 * mm, 4 * mm), (1 * mm, 4 * mm),
                ])
                return s
            return part.revolve(profile, angle=360 * degree, name=name)
        raise AssertionError(kind)

    @pytest.mark.parametrize('role', ['host', 'child'])
    @pytest.mark.parametrize(
        'kind',
        ['symmetric', 'draft', 'thin', 'up_to', 'annulus', 'ellipse', 'revolve'],
    )
    def test_interior_is_empty(self, role, kind):
        part = _part(f'{role}_{kind}')
        if role == 'host':
            host = self._feature(part, kind, 'Host')
            child = _extrude_rect(
                part, mm, 'Child',
                ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
                5.0,
            )
        else:
            host = _extrude_rect(part, mm, 'Host', _SQUARE, 10.0)
            child = self._feature(part, kind, 'Child')
        part.union(host, child, name='Op')
        assert _interior(part) == set()


class TestFlushAndCoplanarCaps:
    """A flush same-side face is a merge, not a weld. Both stay."""

    def test_flush_same_plane_marks_nothing_interior(self):
        part = _part('flush')
        a = _extrude_rect(part, mm, 'A', _SQUARE, 10.0)
        b = _extrude_rect(
            part, mm, 'B',
            ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
            10.0,
        )
        part.union(a, b, name='Op')
        assert _interior(part) == set()
        assert {'A.top', 'A.bottom', 'B.top', 'B.bottom'} <= _active(part)


class TestCoaxialSameRadiusPin:
    """A same-radius coaxial pin's lateral is still on the boundary."""

    def test_inner_lateral_stays_active(self):
        part = _part('coax')
        outer = _extrude_disc(part, mm, 'Outer', (0.0, 0.0), 5.0, 30.0)
        mid = part.offset_plane(part.XY_plane, offset=10 * mm, name='mid')
        inner = _extrude_disc(
            part, mm, 'Inner', (0.0, 0.0), 5.0, 10.0, plane=mid,
        )
        part.union(outer, inner, name='Op')
        assert 'Inner.lateral' in _active(part)
        assert 'Inner.lateral' not in _interior(part)
        assert 'Outer.lateral' in _active(part)
        assert _names(part, FaceStatus.REMOVED) == set()


class TestSameSideCoplanarShareOneFace:
    """Several names may sit on one shared same-side face. No MERGED."""

    def _stacked_same_height(self):
        part = _part('share')
        a = _extrude_rect(part, mm, 'A', _SQUARE, 10.0)
        b = _extrude_rect(
            part, mm, 'B',
            ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
            10.0,
        )
        part.union(a, b, name='Op')
        return part

    def test_b_top_inside_a_top_both_names_stay_active(self):
        part = self._stacked_same_height()
        assert 'A.top' in _active(part)
        assert 'B.top' in _active(part)
        assert 'A.top' not in _interior(part)
        assert 'B.top' not in _interior(part)
        a_top = part.named_face('A.top')
        b_top = part.named_face('B.top')
        assert a_top.identifier == 'A.top'
        assert b_top.identifier == 'B.top'
        assert a_top is not b_top

    def test_b_top_and_a_top_resolve_to_the_same_face(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        part = self._stacked_same_height()
        a_faces = part.named_face('A.top').occ_faces()
        b_faces = part.named_face('B.top').occ_faces()
        assert a_faces, 'A.top did not bind'
        assert b_faces, 'B.top did not bind'
        assert a_faces[0].IsSame(b_faces[0])


class TestGappedBodies:
    """A lateral gap proves the interiors never meet. Nothing welds."""

    def test_a_gap_marks_nothing_interior(self):
        part = _part('gap')
        a = _extrude_rect(part, mm, 'A', _SQUARE, 10.0)
        b = _extrude_rect(
            part, mm, 'B',
            ((11.0, 0.0), (16.0, 0.0), (16.0, 10.0), (11.0, 10.0)),
            10.0,
        )
        part.union(a, b, name='Op')
        assert _interior(part) == set()
        assert _active(part) == _box_names('A') | _box_names('B')
