"""
tests/test_rotate_face_occ.py
=============================
B-rep for ``Part.rotate_face`` on a 20×20×10 mm box: closed valid
solids and analytic volumes for a face tilt.

Requires pythonocc-core.

Run with:
    pytest tests/test_rotate_face_occ.py -v
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for rotate-face B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.part.face_ops import (
    ANGLE_TOO_LARGE, AXIS_NOT_IN_PLANE, AXIS_SPLITS_FACE, MIN_THICKNESS_MM,
    NO_BODY_ROTATE, NOT_PLANAR, ROTATE_FACE_COLLAPSE, ROTATE_FACE_SLIVER,
    ROTATE_FACE_UNCHANGED, ROTATE_FACE_WALLS_NOT_SQUARE,
)
from kenforma.units import UnitSystem, degree, mm, radian

from tests.test_face_ops_occ import (
    _bbox, _evaluate, _inject, _is_closed, _is_valid, _volume,
)


_BOX_XY_MM = 20.0
_BOX_Z_MM = 10.0
_BOX_MM3 = _BOX_XY_MM * _BOX_XY_MM * _BOX_Z_MM
_TILT_TAN = 0.25
_TILT_RISE_MM = _BOX_XY_MM * _TILT_TAN
_WEDGE_MM3 = 0.5 * _BOX_XY_MM * _BOX_XY_MM * _TILT_RISE_MM
_VOL_OUT_MM3 = _BOX_MM3 + _WEDGE_MM3
_VOL_IN_MM3 = _BOX_MM3 - _WEDGE_MM3
_VOL_TOL_MM3 = 1e-2
_BBOX_TOL_MM = 1e-3
_FAR_EDGE_TOL_MM = 1e-6
_TILT = math.atan(_TILT_TAN)


def _axis(*, y_mm=0.0, z_mm=10.0):
    return ((0 * mm, y_mm * mm, z_mm * mm), (1.0, 0.0, 0.0))


def _max_z_at_y(shape, y_mm, *, atol=1e-3):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    zs = []
    walk = TopExp_Explorer(shape, TopAbs_VERTEX)
    while walk.More():
        point = BRep_Tool.Pnt(walk.Current())
        if abs(point.Y() - y_mm) <= atol:
            zs.append(point.Z())
        walk.Next()
    assert zs, f'no vertices at y={y_mm}'
    return max(zs)


def _hinge_edge_id(part, face='Boss.top', *, y_mm=0.0, z_mm=10.0):
    named = part.named_face(face)
    for edge in named.edges:
        frame = edge.frame()
        if frame is None or frame.direction is None or frame.point is None:
            continue
        ux, uy, uz = (float(c) for c in frame.direction)
        if abs(abs(ux) - 1.0) > 1e-6 or abs(uy) > 1e-6 or abs(uz) > 1e-6:
            continue
        # EdgeFrame.point is SI; start/end of this hinge sit at y,z.
        if (abs(float(frame.point[1]) * 1000.0 - y_mm) <= 1e-3
                and abs(float(frame.point[2]) * 1000.0 - z_mm) <= 1e-3):
            return edge.identifier, ux
    raise AssertionError(
        f'no +X hinge on {face} at y={y_mm} z={z_mm}; '
        f'edges={[edge.identifier for edge in named.edges]}')


def _box20(*, angle=None, face='Boss.top', axis=None, name='Tilt'):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if angle is not None:
        part.rotate_face(
            face, axis if axis is not None else _axis(), angle, name=name)
    return part


class TestRotateFaceBrep:

    def test_box_without_rotate_has_the_analytic_volume(self):
        shape = _evaluate(_box20())
        assert _volume(shape) == pytest.approx(_BOX_MM3, abs=_VOL_TOL_MM3)

    def test_outward_tilt_gives_5000(self):
        shape = _evaluate(_box20(angle=_TILT * radian, name='Raise'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_OUT_MM3, abs=_VOL_TOL_MM3)
        assert _volume(shape) == pytest.approx(5000.0, abs=_VOL_TOL_MM3)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(0.0, abs=_BBOX_TOL_MM)
        assert zmax == pytest.approx(10.0 + _TILT_RISE_MM, abs=_BBOX_TOL_MM)
        assert _max_z_at_y(shape, _BOX_XY_MM) == pytest.approx(
            10.0 + _TILT_RISE_MM, abs=_FAR_EDGE_TOL_MM)

    def test_inward_tilt_gives_3000(self):
        shape = _evaluate(_box20(angle=-_TILT * radian, name='Lower'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_IN_MM3, abs=_VOL_TOL_MM3)
        assert _volume(shape) == pytest.approx(3000.0, abs=_VOL_TOL_MM3)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(0.0, abs=_BBOX_TOL_MM)
        assert zmax == pytest.approx(_BOX_Z_MM, abs=_BBOX_TOL_MM)
        assert _max_z_at_y(shape, _BOX_XY_MM) == pytest.approx(
            _BOX_Z_MM - _TILT_RISE_MM, abs=_FAR_EDGE_TOL_MM)

    def test_an_axis_off_the_face_is_a_clear_error(self):
        part = _box20(
            angle=_TILT * radian,
            axis=((0 * mm, 0 * mm, 0 * mm), (1.0, 0.0, 0.0)),
            name='OffPlane')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == AXIS_NOT_IN_PLANE.format(
            name='OffPlane', face='Boss.top')
        assert AXIS_NOT_IN_PLANE == (
            "'{name}': rotate_face of {face!r} needs an axis that lies in "
            "the face plane. An out-of-plane axis is a follow-up.")

    def test_a_nonplanar_face_is_a_clear_error(self):
        part = Part(
            name='disc',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='outer')
            return sk

        part.extrude(disc, depth=10 * mm, name='Boss')
        part.rotate_face(
            'Boss.lateral',
            ((0 * mm, 0 * mm, 5 * mm), (0.0, 0.0, 1.0)),
            15 * degree, name='Twist')
        with pytest.raises(FeatureBuildError, match='planar'):
            FeatureEvaluator(part).evaluate()
        assert 'planar' in NOT_PLANAR

    def test_a_collapse_at_the_far_edge_is_a_clear_error(self):
        part = _box20(
            angle=-math.atan(0.5) * radian, name='Collapse')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ROTATE_FACE_COLLAPSE.format(
            name='Collapse', face='Boss.top',
            inward=10.0, thickness=10.0)
        assert ROTATE_FACE_COLLAPSE == (
            "'{name}': rotate_face of {face!r} would collapse the solid "
            "(inward {inward:.3f} mm, local thickness {thickness:.3f} mm). "
            "Shorten the angle or pick a different axis.")

    def test_a_steeper_collapse_is_a_clear_error(self):
        part = _box20(
            angle=-math.atan(0.6) * radian, name='Collapse')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ROTATE_FACE_COLLAPSE.format(
            name='Collapse', face='Boss.top',
            inward=12.0, thickness=10.0)

    def test_a_sliver_inward_is_a_clear_error(self):
        inward = _BOX_Z_MM - 1e-4
        angle = -math.atan(inward / _BOX_XY_MM)
        part = _box20(angle=angle * radian, name='Sliver')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        remaining = _BOX_Z_MM - inward
        assert remaining < MIN_THICKNESS_MM
        assert str(exc.value) == ROTATE_FACE_SLIVER.format(
            name='Sliver', face='Boss.top',
            remaining=remaining, minimum=MIN_THICKNESS_MM)
        assert ROTATE_FACE_SLIVER == (
            "'{name}': rotate_face of {face!r} would leave a sliver "
            "({remaining:.4f} mm, minimum {minimum:g} mm). "
            "Shorten the angle or pick a different axis.")

    def test_tilted_top_keeps_the_host_name_after_a_later_cut(self):
        from kenforma.geometry import FaceStatus

        part = _box20(angle=_TILT * radian, name='Tilt')
        plane = part.plane_from_face('Boss.top')
        assert plane.source_face == 'Boss.top'

        @part.sketch(plane, name='pocket')
        def pocket(sk):
            sk.polyline([
                (-4 * mm, -4 * mm), (4 * mm, -4 * mm),
                (4 * mm, 4 * mm), (-4 * mm, 4 * mm),
            ])
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        host = part._face_registry.get('Boss.top')
        assert host is not None
        assert host.status is FaceStatus.ACTIVE
        assert 'Boss.top' in {face.identifier for face in part.named_faces()}
        pocket_mm3 = 8.0 * 8.0 * 4.0
        assert _volume(shape) == pytest.approx(
            _VOL_OUT_MM3 - pocket_mm3, abs=_VOL_TOL_MM3)

    def test_an_injected_right_angle_is_a_clear_error(self):
        part = _box20()
        _inject(part, name='Tilt', kind='rotate_face', params={
            'faces': ['Boss.top'],
            'axis_origin_si': [0.0, 0.0, 0.010],
            'axis_dir': [1.0, 0.0, 0.0],
            'angle_si': math.pi / 2.0,
        })
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ANGLE_TOO_LARGE.format(name='Tilt')
        assert ANGLE_TOO_LARGE == (
            "'{name}': rotate_face angle must be inside ±90 degrees.")

    def test_an_axis_that_splits_the_face_is_a_clear_error(self):
        part = _box20(
            angle=_TILT * radian,
            axis=((0 * mm, 10 * mm, 10 * mm), (1.0, 0.0, 0.0)),
            name='Split')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == AXIS_SPLITS_FACE.format(
            name='Split', face='Boss.top')
        assert AXIS_SPLITS_FACE == (
            "'{name}': rotate_face of {face!r} needs an axis on the face "
            "boundary. An axis that crosses the face is a follow-up.")

    def test_a_no_lever_rotate_is_unchanged(self):
        part = _box20(angle=1e-10 * radian, name='Noop')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ROTATE_FACE_UNCHANGED.format(
            name='Noop', volume=_BOX_MM3)

    def test_an_out_of_plane_axis_direction_is_a_clear_error(self):
        part = _box20(
            angle=_TILT * radian,
            axis=((0 * mm, 0 * mm, 10 * mm), (0.0, 0.0, 1.0)),
            name='OutOfPlane')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == AXIS_NOT_IN_PLANE.format(
            name='OutOfPlane', face='Boss.top')

    def test_an_in_plane_axis_offset_off_the_face_is_accepted(self):
        part = _box20(
            angle=_TILT * radian,
            axis=((0 * mm, -5 * mm, 10 * mm), (1.0, 0.0, 0.0)),
            name='OffsetInPlane')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(5500.0, abs=_VOL_TOL_MM3)

    def test_opposite_hinge_plus_drops_the_y0_edge(self):
        shape = _evaluate(_box20(
            angle=_TILT * radian, axis=_axis(y_mm=20.0), name='OppPlus'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_IN_MM3, abs=_VOL_TOL_MM3)
        assert _max_z_at_y(shape, 0.0) == pytest.approx(
            _BOX_Z_MM - _TILT_RISE_MM, abs=_FAR_EDGE_TOL_MM)

    def test_opposite_hinge_minus_raises_the_y0_edge(self):
        shape = _evaluate(_box20(
            angle=-_TILT * radian, axis=_axis(y_mm=20.0), name='OppMinus'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_OUT_MM3, abs=_VOL_TOL_MM3)
        assert _max_z_at_y(shape, 0.0) == pytest.approx(
            _BOX_Z_MM + _TILT_RISE_MM, abs=_FAR_EDGE_TOL_MM)

    def test_two_coplanar_tops_both_tilt(self):
        part = Part(
            name='pair',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (60 * mm, 0 * mm),
                (60 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(plate, depth=5 * mm, name='Plate')

        @part.sketch(part.XY_plane, name='left')
        def left(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(left, depth=15 * mm, name='PadA')

        @part.sketch(part.XY_plane, name='right')
        def right(sk):
            sk.polyline([
                (40 * mm, 0 * mm), (60 * mm, 0 * mm),
                (60 * mm, 20 * mm), (40 * mm, 20 * mm),
            ])
            return sk

        part.extrude(right, depth=15 * mm, name='PadB')
        part.rotate_face(
            ['PadA.top', 'PadB.top'],
            _axis(z_mm=15.0),
            _TILT * radian,
            name='BothTilt')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        plate_mm3 = 60.0 * 20.0 * 5.0
        pad_extra_mm3 = 2.0 * 20.0 * 20.0 * 10.0
        two_wedges_mm3 = 2.0 * _WEDGE_MM3
        assert _volume(shape) == pytest.approx(
            plate_mm3 + pad_extra_mm3 + two_wedges_mm3, abs=_VOL_TOL_MM3)

    def test_a_named_edge_axis_matches_the_tuple_form(self):
        part = _box20()
        edge_id, ux = _hinge_edge_id(part)
        angle = _TILT * radian if ux > 0.0 else -_TILT * radian
        part.rotate_face('Boss.top', edge_id, angle, name='FromEdge')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_OUT_MM3, abs=_VOL_TOL_MM3)

    def test_part_axis_x_on_the_bottom_raises_the_far_edge(self):
        part = _box20()
        part.rotate_face(
            'Boss.bottom', part.axis.X, -_TILT * radian, name='FromAxis')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_OUT_MM3, abs=_VOL_TOL_MM3)

    def test_a_collapse_under_the_far_edge_is_a_clear_error(self):
        part = _box20()

        @part.sketch(part.XY_plane, name='undercut')
        def undercut(sk):
            sk.polyline([
                (0 * mm, 12 * mm), (20 * mm, 12 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.cut_extrude(
            undercut, depth=7 * mm, direction='+Z', name='Undercut')
        part.rotate_face(
            'Boss.top', _axis(), -_TILT * radian, name='StepCollapse')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ROTATE_FACE_COLLAPSE.format(
            name='StepCollapse', face='Boss.top',
            inward=_TILT_RISE_MM, thickness=3.0)

    def test_a_chamfered_neighbour_is_a_clear_error(self):
        part = _box20()
        part.chamfer('Boss.top.edge_0', distance=1 * mm, name='TopChamfer')
        part.rotate_face(
            'Boss.top', _axis(), _TILT * radian, name='AfterChamfer')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ROTATE_FACE_WALLS_NOT_SQUARE.format(
            name='AfterChamfer', face='Boss.top')
        assert ROTATE_FACE_WALLS_NOT_SQUARE == (
            "'{name}': rotate_face of {face!r} needs adjacent faces "
            "perpendicular to the host. A draft or chamfer wall is a follow-up.")

    def test_no_body_is_a_clear_error(self):
        part = Part(
            name='empty',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )
        _inject(part, name='Tilt', kind='rotate_face', params={
            'faces': ['Ghost.top'],
            'axis_origin_si': [0.0, 0.0, 0.010],
            'axis_dir': [1.0, 0.0, 0.0],
            'angle_si': 0.2,
        })
        with pytest.raises(FeatureBuildError, match='existing solid') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == NO_BODY_ROTATE.format(name='Tilt')
        assert NO_BODY_ROTATE == (
            "'{name}': rotate_face needs an existing solid. Add a pad "
            "or imported body first.")
