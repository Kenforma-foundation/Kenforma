"""
tests/test_propagation_intersection.py
======================================
Intersection retires faces it can prove lie outside the common solid.

``propagate_intersection`` was a no-op, so after ``part.intersection``
the name table still listed faces the common solid no longer has.
A face of one operand that lies strictly outside the other becomes
``REMOVED``. The wall that bounds the overlap stays ``ACTIVE``. A
tangent face, and any operand this cannot read, stays ``ACTIVE``: a
false ``REMOVED`` drops a name that might still be on the solid.

Union is ``tests/test_propagation_union.py``. Difference is
``tests/test_propagation_difference.py``.

Pure Python. OpenCASCADE, when it is installed, is only a face-count
check on the two-box overlap; without it the geometric classification
is the oracle.

Run with:
    pytest tests/test_propagation_intersection.py -v
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, meter, mm


_BOX_ROLES = ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3')


def _part(name: str = 'inter') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _part_u(unit, name: str = 'inter') -> Part:
    return Part(name=name, units=UnitSystem(length=unit, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _names(part, status) -> set[str]:
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


def _active(part) -> set[str]:
    return _names(part, FaceStatus.ACTIVE)


def _removed(part) -> set[str]:
    return _names(part, FaceStatus.REMOVED)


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


def two_boxes():
    """The overlapping plates from ``tests/test_boolean_builds.py``."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='boolean_probe', material=Material.aluminum())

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
    part.intersection(a, b, name='Op')
    return part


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
_L_SHAPE = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 4.0),
    (4.0, 4.0), (4.0, 10.0), (0.0, 10.0),
)


def _l_names(feature: str) -> set[str]:
    roles = ('top', 'bottom') + tuple(f'side_{i}' for i in range(6))
    return {f'{feature}.{role}' for role in roles}


class TestOverlappingPlatesRetireFarSides:
    """two_boxes: each plate's far sides lie outside the other."""

    def test_intersection_retires_faces_outside_the_other(self):
        part = two_boxes()
        # A's polyline is (0,0) → (2,0) → (2,2) → (0,2).
        # side_0 is y = 0, side_3 is x = 0. Both clear B.
        # B's polyline is (1,1) → (3,1) → (3,3) → (1,3).
        # side_1 is x = 3, side_2 is y = 3. Both clear A.
        # The notch walls and the coplanar caps stay: they bound
        # the overlap, or they only partly overlap it.
        removed = {'A.side_0', 'A.side_3', 'B.side_1', 'B.side_2'}
        active = (_box_names('A') | _box_names('B')) - removed
        assert _removed(part) == removed
        assert _active(part) == active
        n_occ = _occ_face_count(part)
        if n_occ is not None:
            assert len(_active(part)) >= n_occ


class TestCylinderThroughBlock:
    """The slug wall stays. Caps past the block, and the box sides, go."""

    def test_the_slug_wall_stays_and_the_outer_faces_go(self):
        part = _part('slug')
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
        part.intersection(block, pin, name='Op')
        # Pin caps sit 5 mm past the block. Block sides sit 15 mm
        # outside the pin. Caps of the block meet the pin (the
        # through-hole disks) and stay.
        assert _removed(part) == (
            _box_names('Block') - {'Block.top', 'Block.bottom'}
            | {'Pin.top', 'Pin.bottom'}
        )
        assert _active(part) == {
            'Block.top', 'Block.bottom', 'Pin.lateral',
        }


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
        part.intersection(block, pin, name='Op')
        assert _removed(part) == set()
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
        part.intersection(base, tool, name='Op')
        assert _removed(part) == set()
        assert _active(part) == _box_names('Base') | _box_names('Tool')


class TestContainedBox:
    """A box buried in a larger box: the outer faces are gone."""

    def test_every_host_face_outside_the_inner_is_removed(self):
        part = _part('buried')
        host = _extrude_rect(
            part, mm, 'Host',
            ((-5.0, -5.0), (20.0, -5.0), (20.0, 20.0), (-5.0, 20.0)),
            20.0,
        )
        low = part.offset_plane(
            part.XY_plane, offset=5 * mm, name='inner_plane')
        inner = _extrude_rect(part, mm, 'Inner', _SQUARE, 10.0, plane=low)
        part.intersection(host, inner, name='Op')
        assert _removed(part) == _box_names('Host')
        assert _active(part) == _box_names('Inner')


class TestFlushAndCoplanarCaps:
    """A flush face is not a proof. Both caps stay."""

    def test_coplanar_through_caps_stay_active(self):
        part = _part('coplanar')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
        tool = _extrude_rect(
            part, mm, 'Tool',
            ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
            10.0,
        )
        part.intersection(base, tool, name='Op')
        assert {'Base.top', 'Base.bottom', 'Tool.top', 'Tool.bottom'} <= (
            _active(part)
        )
        assert _removed(part).isdisjoint({
            'Base.top', 'Base.bottom', 'Tool.top', 'Tool.bottom',
        })


class TestUnreadableOperands:
    """A prism this cannot read removes nothing, as either operand."""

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

    @pytest.mark.parametrize('role', ['a', 'b'])
    @pytest.mark.parametrize(
        'kind',
        ['symmetric', 'draft', 'thin', 'up_to', 'annulus', 'ellipse', 'revolve'],
    )
    def test_removed_is_empty(self, role, kind):
        part = _part(f'{role}_{kind}')
        if role == 'a':
            a = self._feature(part, kind, 'A')
            b = _extrude_rect(
                part, mm, 'B',
                ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
                5.0,
            )
        else:
            a = _extrude_rect(part, mm, 'A', _SQUARE, 10.0)
            b = self._feature(part, kind, 'B')
        part.intersection(a, b, name='Op')
        assert _removed(part) == set()


class TestScaleParity:
    """The same fixture in metres retires the same names as in millimetres."""

    def _straddle(self, unit):
        part = _part_u(unit, 'scale')
        a = _extrude_rect(part, unit, 'A', _SQUARE, 10.0)
        b = _extrude_rect(
            part, unit, 'B',
            ((5.0, 2.0), (15.0, 2.0), (15.0, 8.0), (5.0, 8.0)),
            10.0,
        )
        part.intersection(a, b, name='Op')
        return part

    def test_millimetres_and_metres_agree(self):
        mm_part = self._straddle(mm)
        m_part = self._straddle(meter)
        # A.side_3 (x = 0) and A.side_0 (y = 0) / A.side_2 (y = 10)
        # miss B. B.side_1 (x = 15) misses A.
        assert _removed(mm_part) == _removed(m_part)
        assert 'A.side_3' in _removed(mm_part)
        assert 'B.side_1' in _removed(mm_part)
        assert _active(mm_part) == _active(m_part)
        assert 'B.side_3' in _active(mm_part)
        assert 'A.side_1' in _active(mm_part)


class TestConcaveBase:
    """An L with a cylinder in the notch. Outside holds; a kiss does not."""

    def _l_and_pin(self, centre):
        part = _part('ell')
        base = _extrude_rect(part, mm, 'Base', _L_SHAPE, 10.0)
        tool = _extrude_disc(part, mm, 'Tool', centre, 2.0, 10.0)
        part.intersection(base, tool, name='Op')
        return part

    def test_a_gap_does_not_guess(self):
        # Centre (7, 7), r = 2. Interiors do not meet. Disjoint
        # intersection is empty; this function leaves every name.
        part = self._l_and_pin((7.0, 7.0))
        assert _removed(part) == set()
        assert _active(part) == _l_names('Base') | _cyl_names('Tool')

    def test_touching_removes_nothing(self):
        part = self._l_and_pin((6.0, 6.0))
        assert _removed(part) == set()
        assert _active(part) == _l_names('Base') | _cyl_names('Tool')


class TestDisjointWithAGap:
    """Proved disjoint interiors retire nothing: the common solid is empty."""

    def test_removed_is_empty(self):
        part = _part('gap')
        a = _extrude_rect(part, mm, 'A', _SQUARE, 10.0)
        b = _extrude_rect(
            part, mm, 'B',
            ((11.0, 0.0), (16.0, 0.0), (16.0, 10.0), (11.0, 10.0)),
            10.0,
        )
        part.intersection(a, b, name='Op')
        assert _removed(part) == set()
        assert _active(part) == _box_names('A') | _box_names('B')
