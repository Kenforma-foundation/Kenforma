"""
tests/test_propagation_difference.py
====================================
Difference retires faces it can prove are gone.

``propagate_difference`` was a no-op, so after ``part.difference``
the name table still listed faces the solid no longer has — ghost
``Boss.*`` names on the first-hour path. Tool faces that lie outside
the base become ``REMOVED``. Base faces that lie inside the tool
become ``REMOVED``. The cavity wall cut from the tool stays
``ACTIVE``. A tangent face, and any operand this cannot read, stays
``ACTIVE``: a false ``REMOVED`` drops a name that might still be on
the solid.

Union and intersection marking is backlog 18b
(``tests/test_propagation_union.py``,
``tests/test_propagation_intersection.py``).

Pure Python. OpenCASCADE, when it is installed, is only a face-count
check on the first-hour difference; without it the geometric
classification is the oracle. The 18a OCC bind proof for a through
cut, a blind pocket, and a closed void is
``tests/test_propagation_difference_occ.py``. A tangent kiss keeps
tool names ACTIVE and unbound; that is not that file.

Run with:
    pytest tests/test_propagation_difference.py -v
    pytest tests/test_propagation_difference_occ.py -m occ -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry._propagation import _prism_sign
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.units import (
    UnitSystem, degree, execute_kenforma_source, inch, meter, mm,
)


REPO = Path(__file__).resolve().parent.parent
FIRST_HOUR = REPO / 'examples' / 'first_hour.kenforma'

_BOX_ROLES = ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3')


def _part(name: str = 'diff') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _part_u(unit, name: str = 'diff') -> Part:
    return Part(name=name, units=UnitSystem(length=unit, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _active(part) -> set[str]:
    return _names(part, FaceStatus.ACTIVE)


def _removed(part) -> set[str]:
    return _names(part, FaceStatus.REMOVED)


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


def _names(part, status) -> set[str]:
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


def _box_names(feature: str) -> set[str]:
    return {f'{feature}.{role}' for role in _BOX_ROLES}


def two_boxes():
    """The overlapping plates from ``tests/test_boolean_builds.py``.

    A is the 2 in square at the origin, 1 in tall. B is the 2 in
    square shifted by (1 in, 1 in), same height. Difference keeps
    the part of A that B does not cover.
    """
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
    part.difference(a, b, name='Op')
    return part


def _block_and_pin(*, overhang_mm: float, centre_xy=(0.0, 0.0)):
    """A 40 mm × 40 mm × 20 mm block and a r = 5 mm pin.

    The pin is sketched on a plane ``overhang_mm`` below the block
    and extruded so it sticks out by the same amount above. Zero
    overhang leaves the pin's caps flush with the block.
    """
    part = _part('bored')
    half = 20.0

    @part.sketch(part.XY_plane, name='block_sk')
    def block_sk(sk):
        sk.polyline([
            (-half * mm, -half * mm), (half * mm, -half * mm),
            (half * mm, half * mm), (-half * mm, half * mm),
        ])
        return sk

    block = part.extrude(block_sk, depth=20 * mm, name='Block')
    start = part.offset_plane(
        part.XY_plane, offset=(-overhang_mm) * mm, name='pin_plane')

    @part.sketch(start, name='pin_sk')
    def pin_sk(sk):
        sk.circle(sk.point(centre_xy[0] * mm, centre_xy[1] * mm),
                  5 * mm, name='pin')
        return sk

    pin = part.extrude(
        pin_sk, depth=(20.0 + 2.0 * overhang_mm) * mm, name='Pin')
    part.difference(block, pin, name='Hole')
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


class TestDifferenceRetiresToolFacesOutsideTheBase:
    """two_boxes: B's far sides are outside A. The notch walls are not."""

    def test_difference_retires_tool_faces_outside_base(self):
        part = two_boxes()
        # B's polyline is (1,1) → (3,1) → (3,3) → (1,3).
        # side_1 is x = 3 in, side_2 is y = 3 in. Both clear A's
        # 2 in square. side_0 (y = 1) and side_3 (x = 1) cut the
        # notch and stay. The caps are coplanar with A's caps over
        # only part of their area, which is not "outside".
        active = _box_names('A') | {
            'B.top', 'B.bottom', 'B.side_0', 'B.side_3',
        }
        removed = {'B.side_1', 'B.side_2'}
        assert _names(part, FaceStatus.ACTIVE) == active
        assert _names(part, FaceStatus.REMOVED) == removed


class TestCylinderThroughBlock:
    """The hole wall stays named. The pin's caps, past the block, do not."""

    def test_the_hole_wall_stays_and_the_outer_caps_go(self):
        part = _block_and_pin(overhang_mm=5.0)
        active = _box_names('Block') | {'Pin.lateral'}
        removed = {'Pin.top', 'Pin.bottom'}
        assert _names(part, FaceStatus.ACTIVE) == active
        assert _names(part, FaceStatus.REMOVED) == removed


class TestUndecidableAndTangentStayActive:
    """A kiss is not a proof, and an unreadable operand is not a guess."""

    def test_a_tangent_pin_stays_active(self):
        """The pin's axis sits one radius outside the block.

        The lateral kisses the block's side. The interiors do not
        meet, and the margin will not call that a gap, so nothing
        is retired.
        """
        # Block spans x = −20…20 mm. Centre at x = 25 mm, r = 5 mm
        # meets the side x = 20 mm and does not cross it.
        part = _block_and_pin(overhang_mm=0.0, centre_xy=(25.0, 0.0))
        assert _names(part, FaceStatus.REMOVED) == set()
        assert _names(part, FaceStatus.ACTIVE) == (
            _box_names('Block') | _cyl_names('Pin')
        )

    def test_a_non_parallel_tool_stays_active(self):
        """XZ against XY is an axis this reader will not compare."""
        part = _part('askew')

        @part.sketch(part.XY_plane, name='base_sk')
        def base_sk(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        base = part.extrude(base_sk, depth=10 * mm, name='Base')

        @part.sketch(part.XZ_plane, name='tool_sk')
        def tool_sk(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        tool = part.extrude(tool_sk, depth=10 * mm, name='Tool')
        part.difference(base, tool, name='Op')
        assert _names(part, FaceStatus.REMOVED) == set()
        assert _names(part, FaceStatus.ACTIVE) == (
            _box_names('Base') | _box_names('Tool')
        )


class TestBaseFacesInsideTheTool:
    """A base buried in the tool, with margin on every side, is gone."""

    def test_every_base_face_inside_the_tool_is_removed(self):
        part = _part('buried')

        @part.sketch(part.XY_plane, name='base_sk')
        def base_sk(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        base = part.extrude(base_sk, depth=10 * mm, name='Base')
        low = part.offset_plane(
            part.XY_plane, offset=-5 * mm, name='tool_plane')

        @part.sketch(low, name='tool_sk')
        def tool_sk(sk):
            sk.polyline([
                (-5 * mm, -5 * mm), (20 * mm, -5 * mm),
                (20 * mm, 20 * mm), (-5 * mm, 20 * mm),
            ])
            return sk

        tool = part.extrude(tool_sk, depth=20 * mm, name='Tool')
        part.difference(base, tool, name='Op')
        assert _names(part, FaceStatus.ACTIVE) == set()
        assert _names(part, FaceStatus.REMOVED) == (
            _box_names('Base') | _box_names('Tool')
        )


class TestFirstHourDifference:
    """The teaching file, with the hour-path swap to difference.

    The shipped file is a union (18b). The path rewrites that call
    to ``difference(Pad, Boss)``. The boss sits on ``Pad.top`` and
    does not enter the pad, so every ``Boss.*`` name is a ghost
    unless this propagator retires it.
    """

    def test_no_listed_name_is_absent_from_the_solid(self):
        from kenforma.ui.hour_path import rewrite_boolean_op

        source = FIRST_HOUR.read_text(encoding='utf-8')
        rewritten = rewrite_boolean_op(source, 'difference')
        part = execute_kenforma_source(
            rewritten, filename='first_hour.kenforma')['part']

        # Geometric classification: interiors do not meet, so the
        # solid is the pad and the boss contributes no face.
        geometric = _box_names('Pad')
        active = _names(part, FaceStatus.ACTIVE)
        removed = _names(part, FaceStatus.REMOVED)
        assert removed == _box_names('Boss')

        n_occ = _occ_face_count(part)
        if n_occ is not None:
            assert len(active) <= n_occ
            assert active <= geometric
        else:
            assert active == geometric
        assert not any(name.startswith('Boss.') for name in active)


class TestUnionOfCoplanarOverlapStaysConservative:
    """18b. Partial overlap is not a proof that a face is gone.

    The two-box plates share a cube. Every face still has a remnant
    on the fused solid, so union marks nothing ``INTERIOR``.
    Intersection of the same plates is
    ``tests/test_propagation_intersection.py``.
    """

    def test_union_marks_nothing_interior(self):
        union = Part(units=UnitSystem(length=inch, angle=degree),
                     name='union_probe', material=Material.aluminum())

        @union.sketch(union.XY_plane, name='a_sk')
        def a_sk(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        a = union.extrude(a_sk, depth=1 * inch, name='A')

        @union.sketch(union.XY_plane, name='b_sk')
        def b_sk(sk):
            sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                         (3 * inch, 3 * inch), (1 * inch, 3 * inch)])
            return sk

        b = union.extrude(b_sk, depth=1 * inch, name='B')
        union.union(a, b, name='Op')
        assert _names(union, FaceStatus.INTERIOR) == set()
        assert _names(union, FaceStatus.REMOVED) == set()
        assert _names(union, FaceStatus.ACTIVE) == (
            _box_names('A') | _box_names('B')
        )


_SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
# Square with a V whose mouth sits on x = 10. Contact with the full
# square is only at those two corners.
_NOTCHED = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 4.0), (5.0, 5.0),
    (10.0, 6.0), (10.0, 10.0), (0.0, 10.0),
)
# Same apex (5, 5), mouth on y = 10, used with the smaller cap.
_NOTCHED_TOP = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (6.0, 10.0),
    (5.0, 5.0), (4.0, 10.0), (0.0, 10.0),
)
_L_SHAPE = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 4.0),
    (4.0, 4.0), (4.0, 10.0), (0.0, 10.0),
)


def _l_names(feature: str) -> set[str]:
    roles = ('top', 'bottom') + tuple(f'side_{i}' for i in range(6))
    return {f'{feature}.{role}' for role in roles}


def _unit(name: str):
    return mm if name == 'mm' else meter


class TestPrismSign:
    """The shared helper matches the evaluator's dots, and refuses doubt."""

    def test_positive_and_negative_axes(self):
        assert _prism_sign('+Z', (0.0, 0.0, 1.0)) == 1.0
        assert _prism_sign('-Z', (0.0, 0.0, 1.0)) == -1.0
        assert _prism_sign('+Y', (0.0, 1.0, 0.0)) == 1.0
        # Pad.bottom's normal is −Z. Default '+Z' travels against it.
        assert _prism_sign('+Z', (0.0, 0.0, -1.0)) == -1.0

    def test_off_axis_and_unparsed_stay_unknown(self):
        assert _prism_sign('-X', (0.0, 0.0, 1.0)) is None
        assert _prism_sign('sideways', (0.0, 0.0, 1.0)) is None
        assert _prism_sign(None, (0.0, 0.0, 1.0)) is None
        # Clearly off-axis: unit z is about 0.1, under the 0.5 cutoff.
        assert _prism_sign((1.0, 0.0, 0.1), (0.0, 0.0, 1.0)) is None


class TestBlindPocket:
    """Floor and wall stay. The cap that sits clear of the block goes."""

    def test_floor_and_lateral_stay_and_the_outer_cap_goes(self):
        part = _part('blind')
        block = _extrude_rect(
            part, mm, 'Block',
            ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
            20.0,
        )
        above = part.offset_plane(part.XY_plane, offset=22 * mm, name='above')
        pocket = _extrude_disc(
            part, mm, 'Pocket', (0.0, 0.0), 5.0, 7.0,
            plane=above, direction='-Z',
        )
        part.difference(block, pocket, name='Op')
        # Sketch at z = 22 mm, 7 mm toward −Z: floor at z = 15, opening
        # cap at z = 22. The floor is ``top`` (the far cap).
        assert _removed(part) == {'Pocket.bottom'}
        assert 'Pocket.top' in _active(part)
        assert 'Pocket.lateral' in _active(part)
        assert _box_names('Block') <= _active(part)


class TestCavityFullyInside:
    """A tool buried in the base, caps included, cuts a closed void."""

    def test_nothing_is_removed(self):
        part = _part('cavity')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 12.0)
        mid = part.offset_plane(part.XY_plane, offset=4 * mm, name='mid')
        tool = _extrude_disc(
            part, mm, 'Tool', (5.0, 5.0), 2.0, 4.0, plane=mid,
        )
        part.difference(base, tool, name='Op')
        assert _removed(part) == set()
        assert _active(part) == _box_names('Base') | _cyl_names('Tool')


class TestToolOutsideWithAGap:
    """A lateral gap proves the whole tool is gone. The base is untouched."""

    def test_every_tool_face_goes_and_the_base_set_is_unchanged(self):
        part = _part('gap')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
        # Base ends at x = 10 mm. Tool starts at x = 11 mm. Gap is 1 mm.
        tool = _extrude_rect(
            part, mm, 'Tool',
            ((11.0, 0.0), (16.0, 0.0), (16.0, 10.0), (11.0, 10.0)),
            10.0,
        )
        part.difference(base, tool, name='Op')
        assert _removed(part) == _box_names('Tool')
        assert _active(part) == _box_names('Base')


class TestFlushAndCoplanarCaps:
    """A flush face is not a proof. Both caps stay."""

    def test_flush_pocket_removes_nothing(self):
        """Opening and floor sit on the block's own caps."""
        part = _part('flush')
        block = _extrude_rect(part, mm, 'Block', _SQUARE, 10.0)
        top = part.offset_plane(part.XY_plane, offset=10 * mm, name='top')
        pocket = _extrude_disc(
            part, mm, 'Pocket', (5.0, 5.0), 2.0, 10.0,
            plane=top, direction='-Z',
        )
        part.difference(block, pocket, name='Op')
        assert _removed(part) == set()
        active = _active(part)
        assert {'Pocket.top', 'Pocket.bottom', 'Block.top', 'Block.bottom'} <= active

    def test_coplanar_through_caps_stay_active(self):
        """Same plane, same depth, tool footprint inside the base."""
        part = _part('coplanar')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
        tool = _extrude_rect(
            part, mm, 'Tool',
            ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
            10.0,
        )
        part.difference(base, tool, name='Op')
        assert _removed(part) == set()
        active = _active(part)
        assert {'Base.top', 'Base.bottom', 'Tool.top', 'Tool.bottom'} <= active


class TestUnreadableOperands:
    """A prism this cannot read removes nothing, as tool or as base."""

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

    def test_an_imported_operand_is_unreadable(self):
        """15a. An import_step has no prism; Difference guesses nothing."""
        from kenforma.geometry import IMPORT_STEP_KIND, hash_step_bytes
        from kenforma.part import FeatureNode

        part = _part('imported_base')
        imported = part._register_feature(FeatureNode(
            name='Housing',
            kind=IMPORT_STEP_KIND,
            params={
                'path': 'dummy.step',
                'content_hash': hash_step_bytes(b'ISO-10303-21;dummy'),
            },
        ))
        tool = _extrude_disc(part, mm, 'Pin', (5.0, 5.0), 2.0, 10.0)
        part.difference(imported, tool, name='Cut')
        assert _removed(part) == set()
        assert _cyl_names('Pin') <= _active(part)

    @pytest.mark.parametrize('role', ['base', 'tool'])
    @pytest.mark.parametrize(
        'kind',
        ['symmetric', 'draft', 'thin', 'up_to', 'annulus', 'ellipse', 'revolve'],
    )
    def test_removed_is_empty(self, role, kind):
        part = _part(f'{role}_{kind}')
        if role == 'base':
            base = self._feature(part, kind, 'Base')
            tool = _extrude_rect(
                part, mm, 'Tool',
                ((30.0, 0.0), (40.0, 0.0), (40.0, 10.0), (30.0, 10.0)),
                10.0,
            )
        else:
            base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
            tool = self._feature(part, kind, 'Tool')
        part.difference(base, tool, name='Op')
        assert _removed(part) == set()


class TestScaleParity:
    """The same fixture in metres retires the same names as in millimetres."""

    def _straddle(self, unit):
        part = _part_u(unit, 'scale')
        base = _extrude_rect(part, unit, 'Base', _SQUARE, 10.0)
        # side_0 (y = 2) and side_2 (y = 8) cross x = 10.
        # side_1 (x = 15) is clear of the base. side_3 is the cut wall.
        tool = _extrude_rect(
            part, unit, 'Tool',
            ((5.0, 2.0), (15.0, 2.0), (15.0, 8.0), (5.0, 8.0)),
            10.0,
        )
        part.difference(base, tool, name='Op')
        return part

    def test_millimetres_and_metres_agree(self):
        mm_part = self._straddle(mm)
        m_part = self._straddle(meter)
        assert _removed(mm_part) == _removed(m_part) == {'Tool.side_1'}
        assert _active(mm_part) == _active(m_part)
        active = _active(mm_part)
        assert 'Tool.side_0' in active
        assert 'Tool.side_2' in active
        assert 'Tool.side_3' in active


class TestConcaveBase:
    """An L with a cylinder in the notch. Outside holds; a kiss does not."""

    def _l_and_pin(self, centre):
        part = _part('ell')
        base = _extrude_rect(part, mm, 'Base', _L_SHAPE, 10.0)
        tool = _extrude_disc(part, mm, 'Tool', centre, 2.0, 10.0)
        part.difference(base, tool, name='Op')
        return part

    def test_a_gap_retires_every_tool_face_and_keeps_the_base(self):
        # Centre (7, 7), r = 2. Inner edges of the L are x = 4 and
        # y = 4, so the disc clears them by 1 mm.
        part = self._l_and_pin((7.0, 7.0))
        assert _removed(part) == _cyl_names('Tool')
        assert _active(part) == _l_names('Base')

    def test_touching_removes_nothing(self):
        # Centre (6, 6), r = 2. The disc kisses x = 4 and y = 4.
        part = self._l_and_pin((6.0, 6.0))
        assert _removed(part) == set()
        assert _active(part) == _l_names('Base') | _cyl_names('Tool')


class TestStraddlingToolSide:
    """A wall that crosses the base outline is not outside."""

    def test_the_crossing_sides_stay_and_the_clear_side_goes(self):
        part = _part('straddle')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
        tool = _extrude_rect(
            part, mm, 'Tool',
            ((5.0, 2.0), (15.0, 2.0), (15.0, 8.0), (5.0, 8.0)),
            10.0,
        )
        part.difference(base, tool, name='Op')
        assert _removed(part) == {'Tool.side_1'}
        active = _active(part)
        assert 'Tool.side_0' in active
        assert 'Tool.side_2' in active
        assert _box_names('Base') <= active


class TestBottomSketchAndOffAxisDirection:
    """B1. The old leading-minus rule retired a live pocket."""

    def test_pocket_on_pad_bottom_keeps_wall_and_floor(self):
        part = _part('bottom')
        pad = _extrude_rect(part, mm, 'Pad', _SQUARE, 10.0)
        bottom = part.plane_from_face('Pad.bottom')

        @part.sketch(bottom, name='pocket_sk')
        def pocket_sk(sk):
            # The frame origin is the face centre, not the sketch's
            # old world origin.
            sk.circle(sk.point(0 * mm, 0 * mm), 3 * mm)
            return sk

        # Default direction is '+Z'. On this frame the normal is −Z,
        # and the pocket has to travel into the pad.
        pocket = part.extrude(pocket_sk, depth=5 * mm, name='Pocket')
        part.difference(pad, pocket, name='Op')
        assert _removed(part) == set()
        active = _active(part)
        assert 'Pocket.lateral' in active
        assert 'Pocket.top' in active
        assert 'Pocket.bottom' in active

    def test_a_deeper_bottom_pocket_retires_only_the_exiting_cap(self):
        """Proves the prism went up through the pad, not that it refused."""
        part = _part('bottom_through')
        pad = _extrude_rect(part, mm, 'Pad', _SQUARE, 10.0)
        bottom = part.plane_from_face('Pad.bottom')

        @part.sketch(bottom, name='pocket_sk')
        def pocket_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 3 * mm)
            return sk

        pocket = part.extrude(pocket_sk, depth=15 * mm, name='Pocket')
        part.difference(pad, pocket, name='Op')
        assert _removed(part) == {'Pocket.top'}
        active = _active(part)
        assert 'Pocket.lateral' in active
        assert 'Pocket.bottom' in active

    def test_minus_x_on_xy_removes_nothing(self):
        """Off-axis is unknown. The +Z fallback would retire the far cap.

        The difference proof removes nothing. ``Tool.top`` is the cap
        that sticks out under that fallback, and it stays ACTIVE.
        ``Tool.bottom`` may be INTERIOR: the pre-existing fusion rule
        still reads a leading minus as −normal. Moving that copy onto
        ``_prism_sign`` is the follow-up, not this proof.
        """
        part = _part('offaxis')
        base = _extrude_rect(part, mm, 'Base', _SQUARE, 10.0)
        tool = _extrude_disc(
            part, mm, 'Tool', (5.0, 5.0), 3.0, 15.0, direction='-X',
        )
        part.difference(base, tool, name='Op')
        assert _removed(part) == set()
        active = _active(part)
        assert 'Tool.top' in active
        assert 'Tool.lateral' in active
        assert 'Tool.bottom' not in _removed(part)


class TestConcaveToolNotch:
    """B2. A corner-touching notch must not retire the base caps."""

    def _through_notch(self, unit, base_corners, tool_corners):
        part = _part_u(unit, 'notch')
        low = part.offset_plane(
            part.XY_plane, offset=-2 * unit, name='low')
        base = _extrude_rect(part, unit, 'Base', base_corners, 10.0)
        tool = _extrude_rect(
            part, unit, 'Tool', tool_corners, 14.0, plane=low,
        )
        part.difference(base, tool, name='Op')
        return part

    @pytest.mark.parametrize('unit_name', ['mm', 'm'])
    def test_rib_notch_keeps_both_caps(self, unit_name):
        part = self._through_notch(_unit(unit_name), _SQUARE, _NOTCHED)
        active = _active(part)
        assert 'Base.top' in active
        assert 'Base.bottom' in active
        assert 'Base.top' not in _removed(part)
        assert 'Base.bottom' not in _removed(part)

    @pytest.mark.parametrize('unit_name', ['mm', 'm'])
    def test_small_notch_keeps_both_caps(self, unit_name):
        # Base cap [1, 9] × [1, 9.5], notch apex at (5, 5). At mm the
        # old crossing test retired these caps; at m it did not.
        small = ((1.0, 1.0), (9.0, 1.0), (9.0, 9.5), (1.0, 9.5))
        part = self._through_notch(_unit(unit_name), small, _NOTCHED_TOP)
        active = _active(part)
        assert 'Base.top' in active
        assert 'Base.bottom' in active
        assert _removed(part).isdisjoint({'Base.top', 'Base.bottom'})
