"""User reference axis, point, and coordinate system.

Acceptance for SW 2026 §23.7: cylinder axis, circular pattern about
that axis after a rigid transform, arc-centre point, orthonormal
CSYS, and save/load. Old files without ``reference_geometry`` still
load.
"""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.reference import (
    ReferenceGeometryError,
    axis_from_two_planes,
    frame_is_orthonormal,
    intersect_two_axes,
    orthonormal_frame,
)
from kenforma.part import (
    PART_READER_VERSION,
    CoordinateSystem,
    Material,
    Part,
    ReferenceAxis,
    ReferencePoint,
    require_min_reader,
)
from kenforma.units import UnitSystem, degree, mm


def _part(name='ref'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _close(a, b, tol=1e-9):
    assert len(a) == len(b)
    for left, right in zip(a, b):
        assert left == pytest.approx(right, abs=tol)


def _unit(vec):
    mag = math.sqrt(sum(c * c for c in vec))
    return tuple(c / mag for c in vec)


def _point_on_axis(point, origin, direction, tol=1e-9):
    ox, oy, oz = origin
    dx, dy, dz = _unit(direction)
    px, py, pz = point
    wx, wy, wz = px - ox, py - oy, pz - oz
    along = wx * dx + wy * dy + wz * dz
    perp = math.sqrt(
        (wx - along * dx) ** 2
        + (wy - along * dy) ** 2
        + (wz - along * dz) ** 2
    )
    assert perp == pytest.approx(0.0, abs=tol)


def _cylinder_face(part, stem):
    for face in part.named_faces():
        if not face.identifier.startswith(stem + '.'):
            continue
        frame = named_face_frame(part, face.identifier)
        if frame is not None and frame.is_cylinder:
            return face.identifier
    raise AssertionError(f'no cylinder face on {stem!r}')


def _circular_pad(part, *, cx_mm, cy_mm, r_mm, depth_mm, name):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def profile(sk):
        sk.circle(
            sk.point(cx_mm * mm, cy_mm * mm, name=f'{name}_c'),
            r_mm * mm,
            name=f'{name}_od',
        )
        return sk

    return part.extrude(profile, depth=depth_mm * mm, name=name)


def _rotate_about(point, origin, direction, theta):
    ux, uy, uz = _unit(direction)
    px, py, pz = (point[i] - origin[i] for i in range(3))
    c, s = math.cos(theta), math.sin(theta)
    # Rodrigues.
    dot = px * ux + py * uy + pz * uz
    cx_, cy_, cz_ = (
        uy * pz - uz * py,
        uz * px - ux * pz,
        ux * py - uy * px,
    )
    return (
        origin[0] + px * c + cx_ * s + ux * dot * (1 - c),
        origin[1] + py * c + cy_ * s + uy * dot * (1 - c),
        origin[2] + pz * c + cz_ * s + uz * dot * (1 - c),
    )


def test_principal_axis_repr_and_origin_unchanged():
    part = _part()
    assert repr(part.axis.Z) == "ReferenceAxis('Z')"
    assert part.axis.Z.direction == (0.0, 0.0, 1.0)
    assert part.axis.Z.origin == (0.0, 0.0, 0.0)
    assert part.axis.Z == ReferenceAxis('Z', (0.0, 0.0, 1.0))


def test_axis_from_two_points():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='FromPts',
    )
    assert isinstance(axis, ReferenceAxis)
    _close(axis.direction, (0.0, 0.0, 1.0))
    _close(axis.origin, (0.0, 0.0, 0.0))
    assert axis.construction == 'two_points'
    node = part.get_feature('FromPts')
    assert node is not None
    assert node.kind == 'reference_axis'
    assert node.suppressed is False


def test_axis_from_two_planes():
    part = _part()
    axis = part.reference_axis(
        planes=(part.XY_plane, part.XZ_plane),
        name='FromPlanes',
    )
    assert abs(axis.direction[0]) == pytest.approx(1.0, abs=1e-9)
    assert axis.direction[1] == pytest.approx(0.0, abs=1e-9)
    assert axis.direction[2] == pytest.approx(0.0, abs=1e-9)
    _point_on_axis((0.0, 0.0, 0.0), axis.origin, axis.direction)


def test_axis_from_point_and_face_normal():
    part = _part()
    _circular_pad(part, cx_mm=0.0, cy_mm=0.0, r_mm=10.0, depth_mm=8.0,
                  name='Pad')
    axis = part.reference_axis(
        point=(3 * mm, 4 * mm, 8 * mm),
        face='Pad.top',
        name='NormalAxis',
    )
    _close(axis.direction, (0.0, 0.0, 1.0))
    _close(axis.origin, (0.003, 0.004, 0.008))


def test_axis_from_cylinder_face_equals_cylinder_axis():
    part = _part()
    _circular_pad(part, cx_mm=20.0, cy_mm=10.0, r_mm=6.0, depth_mm=12.0,
                  name='Boss')
    ident = _cylinder_face(part, 'Boss')
    predicted = named_face_frame(part, ident)
    assert predicted is not None and predicted.is_cylinder
    axis = part.reference_axis(face=ident, name='CylAxis')
    # Same sense as FaceFrame, even when OCC is importable and
    # BRepAdaptor returns the opposite cylinder direction.
    _close(axis.direction, predicted.axis, tol=1e-9)
    _point_on_axis(predicted.point, axis.origin, axis.direction, tol=1e-9)
    _point_on_axis((0.020, 0.010, 0.0), axis.origin, axis.direction, tol=1e-9)


def test_cylinder_axis_keeps_face_frame_sense_when_occ_flips(monkeypatch):
    """Hardware runners import OCC; a flipped BRepAdaptor must not win."""
    part = _part()
    _circular_pad(part, cx_mm=20.0, cy_mm=10.0, r_mm=6.0, depth_mm=12.0,
                  name='Boss')
    ident = _cylinder_face(part, 'Boss')
    predicted = named_face_frame(part, ident)
    assert predicted is not None and predicted.is_cylinder
    flipped = (
        predicted.point,
        (-predicted.axis[0], -predicted.axis[1], -predicted.axis[2]),
        'cylinder',
    )
    monkeypatch.setattr(
        Part, '_axis_from_occ_face', lambda self, _ident: flipped)
    axis = part.reference_axis(face=ident, name='CylAxis')
    _close(axis.direction, predicted.axis, tol=1e-9)
    _close(axis.direction, (-flipped[1][0], -flipped[1][1], -flipped[1][2]))
    _point_on_axis(predicted.point, axis.origin, axis.direction, tol=1e-9)


def test_pattern_circular_about_user_axis_matches_z_after_transform():
    """User-axis instances equal a Z-axis pattern after a rigid shift."""
    z_part = _part('zpat')
    seed_z = _circular_pad(
        z_part, cx_mm=10.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
    z_part.pattern_circular(seed_z, axis=z_part.axis.Z, count=4, name='AroundZ')
    z_node = z_part.get_feature('AroundZ')
    assert 'axis_point' not in z_node.params  # shipped save form

    user_part = _part('userpat')
    _circular_pad(
        user_part, cx_mm=20.0, cy_mm=0.0, r_mm=6.0, depth_mm=4.0, name='Hub')
    ident = _cylinder_face(user_part, 'Hub')
    axis = user_part.reference_axis(face=ident, name='ShiftedZ')
    seed_u = _circular_pad(
        user_part, cx_mm=30.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
    user_part.pattern_circular(seed_u, axis=axis, count=4, name='AroundUser')
    u_node = user_part.get_feature('AroundUser')
    _point_on_axis(
        (0.020, 0.0, 0.0),
        tuple(u_node.params['axis_point']),
        tuple(u_node.params['axis_dir']),
    )
    assert abs(u_node.params['axis_dir'][2]) == pytest.approx(1.0, abs=1e-9)

    shift = (0.020, 0.0, 0.0)
    z_seed = (0.010, 0.0, 0.0)
    u_seed = (0.030, 0.0, 0.0)
    origin = tuple(u_node.params['axis_point'])
    direction = tuple(u_node.params['axis_dir'])
    for i in range(4):
        theta = i * (2.0 * math.pi / 4.0)
        z_pt = _rotate_about(z_seed, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), theta)
        z_shifted = tuple(z_pt[k] + shift[k] for k in range(3))
        u_pt = _rotate_about(u_seed, origin, direction, theta)
        _close(z_shifted, u_pt, tol=1e-9)


def test_plane_through_axis_accepts_user_axis():
    part = _part()
    axis = part.reference_axis(
        points=((5 * mm, 0 * mm, 0 * mm), (5 * mm, 0 * mm, 10 * mm)),
        name='OffZ',
    )
    plane = part.plane_through_axis(axis, 0 * degree, name='ThroughOff')
    assert plane.placement == 'through_axis'
    _close(plane.frame.ax_y, axis.direction)
    _point_on_axis(plane.frame.origin, axis.origin, axis.direction)


def test_point_at_arc_centre():
    part = _part()
    held = {}

    @part.sketch(part.XY_plane)
    def profile(sk):
        centre = sk.point(12 * mm, 8 * mm, name='C')
        held['arc'] = sk.arc(
            centre, 5 * mm, 0 * degree, 90 * degree, name='A')
        return sk

    profile()
    point = part.reference_point(arc=held['arc'], name='ArcCentre')
    assert isinstance(point, ReferencePoint)
    _close(point.point, (0.012, 0.008, 0.0), tol=1e-9)
    assert point.construction == 'arc_centre'


def test_point_face_centroid_and_projection():
    part = _part()
    _circular_pad(part, cx_mm=0.0, cy_mm=0.0, r_mm=10.0, depth_mm=8.0,
                  name='Pad')
    centroid = part.reference_point(face='Pad.top', name='TopCentre')
    _close(centroid.point[:2], (0.0, 0.0), tol=1e-9)
    projected = part.reference_point(
        projection=((3 * mm, 4 * mm, 20 * mm), part.XY_plane),
        name='OnXY',
    )
    _close(projected.point, (0.003, 0.004, 0.0), tol=1e-9)


def test_coordinate_system_frame_is_orthonormal():
    part = _part()
    csys = part.coordinate_system(
        (2 * mm, 3 * mm, 4 * mm),
        x_axis=part.axis.X,
        y_axis=part.axis.Y,
        name='WCS',
    )
    assert isinstance(csys, CoordinateSystem)
    assert frame_is_orthonormal(csys.x_dir, csys.y_dir, csys.z_dir)
    _close(csys.origin, (0.002, 0.003, 0.004))
    _close(csys.z_dir, (0.0, 0.0, 1.0))
    node = part.get_feature('WCS')
    assert node is not None and node.kind == 'coordinate_system'


def test_coordinate_system_completes_one_axis():
    part = _part()
    csys = part.coordinate_system(
        (0 * mm, 0 * mm, 0 * mm),
        z_axis=part.axis.Z,
        name='FromZ',
    )
    assert frame_is_orthonormal(csys.x_dir, csys.y_dir, csys.z_dir)
    _close(csys.z_dir, (0.0, 0.0, 1.0))


def test_save_and_load_round_trip():
    part = _part()
    _circular_pad(part, cx_mm=15.0, cy_mm=0.0, r_mm=5.0, depth_mm=6.0,
                  name='Boss')
    ident = _cylinder_face(part, 'Boss')
    axis = part.reference_axis(face=ident, name='CylAxis')
    held = {}

    @part.sketch(part.XY_plane)
    def marks(sk):
        c = sk.point(1 * mm, 2 * mm, name='C')
        held['arc'] = sk.arc(c, 3 * mm, 0 * degree, 180 * degree, name='A')
        return sk

    marks()
    point = part.reference_point(arc=held['arc'], name='ArcCentre')
    part.coordinate_system(
        point, x_axis=axis, name='AtArc')

    dumped = part.to_dict()
    geo = dumped['reference_geometry']
    assert [row['name'] for row in geo['axes']] == ['CylAxis']
    assert [row['name'] for row in geo['points']] == ['ArcCentre']
    assert [row['name'] for row in geo['coordinate_systems']] == ['AtArc']

    loaded = pickle.loads(pickle.dumps(part))
    assert loaded.get_feature('CylAxis').kind == 'reference_axis'
    _close(loaded.reference_axes[0].direction, axis.direction)
    _close(loaded.reference_points[0].point, point.point)
    assert frame_is_orthonormal(
        loaded.coordinate_systems[0].x_dir,
        loaded.coordinate_systems[0].y_dir,
        loaded.coordinate_systems[0].z_dir,
    )

    fresh = _part('fresh')
    fresh.load_reference_geometry(geo)
    _close(fresh.reference_axes[0].origin, axis.origin)
    _close(fresh.reference_points[0].point, point.point)
    assert frame_is_orthonormal(
        fresh.coordinate_systems[0].x_dir,
        fresh.coordinate_systems[0].y_dir,
        fresh.coordinate_systems[0].z_dir,
    )
    assert fresh.get_feature('CylAxis').kind == 'reference_axis'


def test_old_files_load_without_reference_geometry():
    """A pre-change pickle / dump has no tables and must not raise."""
    part = _part()
    _circular_pad(part, cx_mm=0.0, cy_mm=0.0, r_mm=4.0, depth_mm=3.0,
                  name='Pad')
    state = dict(part.__dict__)
    state.pop('_datum_axes', None)
    state.pop('_datum_points', None)
    state.pop('_datum_csys', None)
    restored = Part.__new__(Part)
    restored.__setstate__(state)
    assert restored.reference_axes == ()
    assert restored.reference_points == ()
    assert restored.coordinate_systems == ()
    restored.load_reference_geometry(None)
    restored.load_reference_geometry({})
    dumped = restored.to_dict()
    assert 'reference_geometry' not in dumped


def test_reference_features_are_suppressible():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (1 * mm, 0 * mm, 0 * mm)),
        name='HideMe',
    )
    node = part.get_feature('HideMe')
    part.suppress(node)
    assert part.get_feature('HideMe').suppressed is True
    part.unsuppress('HideMe')
    assert part.get_feature('HideMe').suppressed is False
    assert part.reference_axes[0].name == axis.name


def test_duplicate_name_refused():
    part = _part()
    part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 1 * mm, 0 * mm)),
        name='Shared',
    )
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_point(
            projection=((1 * mm, 1 * mm, 1 * mm), part.XY_plane),
            name='Shared',
        )
    assert caught.value.code == 'duplicate_name'


def test_reserved_axis_name_refused():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_axis(
            points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 1 * mm)),
            name='Z',
        )
    assert caught.value.code == 'duplicate_name'


@pytest.mark.occ
def test_pattern_circular_user_axis_volume_and_centroid():
    """Offset Z through (20,0,0); four bosses, absolute volume + centroid."""
    pytest.importorskip('OCC.Core.gp')
    from kenforma.export import export_step
    from kenforma.runner import KenformaRunner

    src_u = """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
part = Part(name='u', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())
@part.sketch(part.XY_plane)
def seed(sk):
    sk.circle(sk.point(30 * mm, 0 * mm), 2 * mm, name='od')
    return sk
boss = part.extrude(seed, depth=4 * mm, name='Seed')
axis = part.reference_axis(
    points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
    name='OffZ')
part.pattern_circular(boss, axis=axis, count=4, name='Ring')
"""
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'u.kenforma').write_text(src_u, encoding='utf-8')
        u_res = KenformaRunner().run(str(root / 'u.kenforma'))
        assert u_res.success
        u_step = export_step(u_res.part, str(root / 'u.step'))
        assert u_step.success
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.STEPControl import STEPControl_Reader
        reader = STEPControl_Reader()
        assert reader.ReadFile(str(root / 'u.step')) == 1
        reader.TransferRoots()
        props = GProp_GProps()
        brepgprop.VolumeProperties(reader.OneShape(), props)
        expected_vol = 4.0 * math.pi * (2.0 ** 2) * 4.0
        assert props.Mass() == pytest.approx(expected_vol, rel=1e-4, abs=1e-3)
        com = props.CentreOfMass()
        assert com.X() == pytest.approx(20.0, abs=1e-3)
        assert com.Y() == pytest.approx(0.0, abs=1e-3)
        assert com.Z() == pytest.approx(2.0, abs=1e-3)


def test_orthonormal_frame_refuses_left_handed_and_skewed():
    with pytest.raises(ReferenceGeometryError) as caught:
        orthonormal_frame(
            (0.0, 0.0, 0.0),
            x_dir=(1.0, 0.0, 0.0),
            y_dir=(0.0, 1.0, 0.0),
            z_dir=(0.0, 0.0, -1.0),
        )
    assert caught.value.code == 'left_handed'
    with pytest.raises(ReferenceGeometryError) as caught:
        orthonormal_frame(
            (0.0, 0.0, 0.0),
            x_dir=(1.0, 0.0, 0.0),
            y_dir=(0.7, 0.7, 0.0),
            z_dir=(0.0, 0.0, 1.0),
        )
    assert caught.value.code == 'not_orthonormal'


def test_coordinate_system_refuses_left_handed():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.coordinate_system(
            (0 * mm, 0 * mm, 0 * mm),
            x_axis=part.axis.X,
            y_axis=part.axis.Y,
            z_axis=ReferenceAxis('Flip', (0.0, 0.0, -1.0)),
            name='LH',
        )
    assert caught.value.code == 'left_handed'


def test_skew_axes_refused():
    with pytest.raises(ReferenceGeometryError) as caught:
        intersect_two_axes(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.01), (0.0, 1.0, 0.0),
        )
    assert caught.value.code == 'skew_axes'


def test_near_parallel_planes_refused():
    # sin(angle) ≈ 5e-8 is below the 1e-7 parallel gate.
    with pytest.raises(ReferenceGeometryError) as caught:
        axis_from_two_planes(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (5e-8, 0.0, 1.0),
        )
    assert caught.value.code == 'parallel_planes'


def test_coincident_points_refused():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_axis(
            points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 0 * mm)),
            name='Same',
        )
    assert caught.value.code == 'coincident_points'


def test_parallel_planes_refused():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_axis(
            planes=(part.XY_plane, part.offset_plane(part.XY_plane, 5 * mm)),
            name='Par',
        )
    assert caught.value.code == 'parallel_planes'


def test_zero_direction_and_collinear_csys_refused():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.coordinate_system(
            (0 * mm, 0 * mm, 0 * mm),
            x_axis=(0.0, 0.0, 0.0),
            name='Zero',
        )
    assert caught.value.code == 'zero_direction'
    with pytest.raises(ReferenceGeometryError) as caught:
        part.coordinate_system(
            (0 * mm, 0 * mm, 0 * mm),
            x_axis=part.axis.X,
            y_axis=part.axis.X,
            name='Col',
        )
    assert caught.value.code == 'collinear_axes'


def test_non_cylinder_face_and_non_plane_point_normal_refused():
    part = _part()
    _circular_pad(part, cx_mm=0.0, cy_mm=0.0, r_mm=6.0, depth_mm=4.0,
                  name='Pad')
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_axis(face='Pad.top', name='NotCyl')
    assert caught.value.code == 'not_a_cylinder'
    ident = _cylinder_face(part, 'Pad')
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_axis(
            point=(0 * mm, 0 * mm, 0 * mm), face=ident, name='NotPlane')
    assert caught.value.code == 'not_a_plane'


def test_unknown_point_is_reference_error():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.coordinate_system('MissingPt', z_axis=part.axis.Z, name='CS')
    assert caught.value.code == 'unknown_point'


def test_two_plane_intersection_is_not_a_point():
    part = _part()
    with pytest.raises(ReferenceGeometryError) as caught:
        part.reference_point(
            intersection=(part.XY_plane, part.XZ_plane),
            name='Line',
        )
    assert caught.value.code == 'ambiguous_point'


def test_datums_recompute_on_edit_and_refuse_suppressed_axis():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='Live',
    )
    node = part.get_feature('Live')
    node.params['p1_si'] = [0.005, 0.0, 0.0]
    node.params['p2_si'] = [0.005, 0.0, 0.01]
    part._rebuild_face_registry()
    _close(part.reference_axes[0].origin, (0.005, 0.0, 0.0))
    seed = _circular_pad(
        part, cx_mm=15.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=3, name='Around')
    undo_before = list(part.undo_history)
    axis_before = part.reference_axes[0].origin
    with pytest.raises(ReferenceGeometryError) as caught:
        part.suppress(part.get_feature('Live'))
    assert caught.value.code == 'stale_axis'
    assert part.get_feature('Live').suppressed is False
    assert list(part.undo_history) == undo_before
    assert part.can_undo is (len(undo_before) > 0)
    _close(part.reference_axes[0].origin, axis_before)
    assert part.get_feature('Around') is not None
    assert part.get_feature('Around').params['axis_point'] is not None


def test_suppressed_axis_not_usable_for_new_pattern():
    part = _part()
    axis = part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name='Hide',
    )
    part.suppress(part.get_feature('Hide'))
    assert part.reference_axes == ()
    seed = _circular_pad(
        part, cx_mm=30.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    with pytest.raises(ReferenceGeometryError) as caught:
        part.pattern_circular(seed, axis=axis, count=4, name='Nope')
    assert caught.value.code == 'suppressed_axis'


def test_parent_delete_drops_usable_cylinder_axis():
    part = _part()
    _circular_pad(part, cx_mm=12.0, cy_mm=0.0, r_mm=4.0, depth_mm=5.0,
                  name='Boss')
    ident = _cylinder_face(part, 'Boss')
    axis = part.reference_axis(face=ident, name='Cyl')
    assert part.reference_axes[0].name == 'Cyl'
    part.delete_feature(part.get_feature('Boss'))
    assert part.reference_axes == ()
    seed = _circular_pad(
        part, cx_mm=8.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    with pytest.raises(ReferenceGeometryError) as caught:
        part.pattern_circular(seed, axis=axis, count=2, name='Dead')
    assert caught.value.code in ('suppressed_axis', 'stale_axis')


def test_undo_create_and_delete_datum():
    part = _part()
    part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (1 * mm, 0 * mm, 0 * mm)),
        name='U1',
    )
    assert [a.name for a in part.reference_axes] == ['U1']
    assert part.undo()
    assert part.reference_axes == ()
    assert part.get_feature('U1') is None
    assert part.redo()
    assert part.reference_axes[0].name == 'U1'
    part.delete_feature(part.get_feature('U1'))
    assert part.reference_axes == ()
    assert part.undo()
    assert part.reference_axes[0].name == 'U1'


def test_to_dict_omits_empty_reference_geometry_and_pins_keys():
    part = _part('plain')
    _circular_pad(part, cx_mm=0.0, cy_mm=0.0, r_mm=4.0, depth_mm=3.0,
                  name='Pad')
    dumped = part.to_dict()
    assert 'reference_geometry' not in dumped
    assert 'min_reader' not in dumped
    assert set(dumped) == {
        'name', 'material', 'n_features', 'features',
        'configurations', 'active_configuration', 'configuration_table',
    }
    twin = _part('plain')
    _circular_pad(twin, cx_mm=0.0, cy_mm=0.0, r_mm=4.0, depth_mm=3.0,
                  name='Pad')
    assert part.geometry_hash == twin.geometry_hash


def test_new_file_with_datums_is_documented_for_old_loaders():
    """Already-released readers drop a user-axis pattern with a
    warning (``parse_axis_string`` ValueError). A ``.kenforma`` that
    calls ``reference_axis`` fails outright. This reader honours
    ``min_reader``.
    """
    part = _part()
    part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name='OffZ',
    )
    dumped = part.to_dict()
    assert 'reference_geometry' in dumped
    assert dumped['min_reader'] == 1
    kinds = [row['kind'] for row in dumped['features']]
    assert 'reference_axis' in kinds
    geo = dumped.pop('reference_geometry')
    fresh = _part('old')
    fresh.load_reference_geometry(dumped.get('reference_geometry'))
    assert fresh.reference_axes == ()
    fresh.load_reference_geometry(geo)
    _close(fresh.reference_axes[0].origin, (0.020, 0.0, 0.0))


def test_load_reference_geometry_errors_and_warns():
    import warnings
    part = _part()
    part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (1 * mm, 0 * mm, 0 * mm)),
        name='Taken',
    )
    with pytest.raises(ReferenceGeometryError) as caught:
        part.load_reference_geometry({
            'axes': [{'name': 'Taken', 'origin': [0, 0, 0],
                      'direction': [0, 0, 1]}],
        })
    assert caught.value.code == 'duplicate_name'
    with pytest.raises(ReferenceGeometryError) as caught:
        part.load_reference_geometry({
            'axes': [{'origin': [0, 0, 0], 'direction': [0, 0, 1]}],
        })
    assert caught.value.code == 'malformed'
    empty = _part('cs')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        empty.load_reference_geometry({
            'coordinate_systems': [{
                'name': 'Bad',
                'origin': [0, 0, 0],
                'x_dir': [1, 0, 0],
                'y_dir': [1, 0, 0],
                'z_dir': [0, 0, 1],
            }],
        })
    assert empty.coordinate_systems == ()
    assert any('not orthonormal' in str(item.message) for item in caught)


def test_pickle_to_dict_round_trip_and_old_pickle_migrate():
    part = _part()
    part.reference_axis(
        points=((2 * mm, 0 * mm, 0 * mm), (2 * mm, 0 * mm, 5 * mm)),
        name='A',
    )
    part.reference_point(
        projection=((1 * mm, 1 * mm, 1 * mm), part.XY_plane),
        name='P',
    )
    part.coordinate_system(
        (0 * mm, 0 * mm, 0 * mm), z_axis=part.axis.Z, name='C')
    loaded = pickle.loads(pickle.dumps(part))
    assert loaded.to_dict()['reference_geometry'] == (
        part.to_dict()['reference_geometry'])
    state = dict(part.__dict__)
    state.pop('_datum_axes', None)
    state.pop('_datum_points', None)
    state.pop('_datum_csys', None)
    restored = Part.__new__(Part)
    restored.__setstate__(state)
    assert [a.name for a in restored.reference_axes] == ['A']
    _close(restored.reference_axes[0].origin, (0.002, 0.0, 0.0))
    pad = _part('onlypad')
    _circular_pad(pad, cx_mm=0.0, cy_mm=0.0, r_mm=3.0, depth_mm=2.0,
                  name='Pad')
    state = dict(pad.__dict__)
    state.pop('_datum_axes', None)
    restored_pad = Part.__new__(Part)
    restored_pad.__setstate__(state)
    assert restored_pad.reference_axes == ()
    assert all(n.kind != 'reference_axis' for n in restored_pad.features)


def test_source_rerun_to_dict_is_deterministic():
    def build():
        part = _part('det')
        part.reference_axis(
            points=((5 * mm, 0 * mm, 0 * mm), (5 * mm, 0 * mm, 8 * mm)),
            name='OffZ',
        )
        seed = _circular_pad(
            part, cx_mm=15.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
        part.pattern_circular(seed, axis=part.reference_axes[0],
                              count=4, name='Ring')
        return part
    a, b = build(), build()
    assert a.to_dict()['reference_geometry'] == b.to_dict()['reference_geometry']
    assert a.get_feature('Ring').params['axis_point'] == (
        b.get_feature('Ring').params['axis_point'])


@pytest.mark.parametrize('axis_name', [
    'z', '+z', '-y', '+Z', '-Y', 'Ax(Z)', 'OffZ',
])
def test_user_axis_token_never_parses_as_principal(axis_name):
    from kenforma.geometry._propagation import (
        circular_pattern_axis, parse_axis_string,
    )

    part = _part(f'n{axis_name}')
    axis = part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name=axis_name,
    )
    seed = _circular_pad(
        part, cx_mm=30.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=4, name='Ring')
    token = part.get_feature('Ring').params['axis']
    assert token == f'user:{axis_name}'
    with pytest.raises(ValueError):
        parse_axis_string(token)
    # Bare names that an old reader would accept as a principal axis.
    bare_would_parse = axis_name.lstrip('+-').upper() in ('X', 'Y', 'Z')
    if axis_name == 'Ax(Z)':
        bare_would_parse = True
    if bare_would_parse:
        parse_axis_string(axis_name)
    origin, direction = circular_pattern_axis(
        part.get_feature('Ring').params)
    _point_on_axis((0.020, 0.0, 0.0), origin, direction)
    assert origin != (0.0, 0.0, 0.0)


def test_viewport_and_binder_honour_axis_point():
    from kenforma.drawing.binding.expected import (
        _apply_pattern_transform, _rotate_attrs_around_axis,
    )
    from kenforma.gpu.glsl_eval import compile_part_field
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _part()
    axis = part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name='+Z',
    )
    seed = _circular_pad(
        part, cx_mm=30.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=4, name='Ring')
    # Binder space is millimetres. A metre-valued origin would rotate
    # (30, 0, 2) mm about (0.020, 0, 0) mm — nearly world origin —
    # and land near (0, 30, 2) instead of (20, 10, 2).
    honoured = _apply_pattern_transform(
        {'kind': 'cylinder', 'center': (30.0, 0.0, 2.0)},
        part.get_feature('Ring'), 1)
    ignored = _rotate_attrs_around_axis(
        {'center': (30.0, 0.0, 2.0)}, (0.0, 0.0, 1.0), math.pi / 2.0)
    _close(honoured['center'], (20.0, 10.0, 2.0), tol=1e-6)
    _close(ignored['center'], (0.0, 30.0, 2.0), tol=1e-9)
    field = compile_part_field(part)
    assert float(field((0.020, 0.010, 0.002))) < 0.0
    assert float(field((0.0, 0.030, 0.002))) > 0.0
    tilted = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (1 * mm, 1 * mm, 1 * mm)),
        name='Tilt',
    )
    part.pattern_circular(seed, axis=tilted, count=3, name='TiltRing')
    assert GlslSdfCompiler._pattern_axis_name(
        part.get_feature('TiltRing').params.get('axis'),
        part.get_feature('TiltRing').params,
    ) == 'CUSTOM'


def test_datums_excluded_from_bbox():
    bare = _part('bare')
    _circular_pad(bare, cx_mm=0.0, cy_mm=0.0, r_mm=5.0, depth_mm=4.0,
                  name='Pad')
    with_datums = _part('geo')
    _circular_pad(with_datums, cx_mm=0.0, cy_mm=0.0, r_mm=5.0, depth_mm=4.0,
                  name='Pad')
    with_datums.reference_axis(
        points=((100 * mm, 0 * mm, 0 * mm), (100 * mm, 0 * mm, 10 * mm)),
        name='Far',
    )
    with_datums.reference_point(
        projection=((80 * mm, 0 * mm, 0 * mm), with_datums.XY_plane),
        name='FarPt',
    )
    with_datums.coordinate_system(
        (90 * mm, 0 * mm, 0 * mm), z_axis=with_datums.axis.Z, name='FarCS')
    assert with_datums.bbox_si() == bare.bbox_si()
    assert with_datums.feature_bbox_si(with_datums.get_feature('Far')) is None


@pytest.mark.occ
def test_datums_excluded_from_volume_and_step():
    pytest.importorskip('OCC.Core.gp')
    from kenforma.export import export_step
    from kenforma.export._step.evaluator import FeatureEvaluator

    bare = _part('bare')
    _circular_pad(bare, cx_mm=0.0, cy_mm=0.0, r_mm=5.0, depth_mm=4.0,
                  name='Pad')
    with_datums = _part('geo')
    _circular_pad(with_datums, cx_mm=0.0, cy_mm=0.0, r_mm=5.0, depth_mm=4.0,
                  name='Pad')
    with_datums.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='ZUser',
    )
    import tempfile
    from pathlib import Path
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_SOLID

    def _vol_and_solids(part):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'p.step'
            written = export_step(part, str(path))
            assert written.success
            from OCC.Core.STEPControl import STEPControl_Reader
            reader = STEPControl_Reader()
            assert reader.ReadFile(str(path)) == 1
            reader.TransferRoots()
            shape = reader.OneShape()
            props = GProp_GProps()
            brepgprop.VolumeProperties(shape, props)
            n_solids = 0
            walk = TopExp_Explorer(shape, TopAbs_SOLID)
            while walk.More():
                n_solids += 1
                walk.Next()
            return props.Mass(), n_solids

    v0, n0 = _vol_and_solids(bare)
    v1, n1 = _vol_and_solids(with_datums)
    assert v1 == pytest.approx(v0, rel=1e-6, abs=1e-6)
    assert n0 == n1
    compound, shapes = FeatureEvaluator(with_datums).evaluate()
    assert len(shapes) == 1


@pytest.mark.occ
def test_face_axis_matches_brepadaptor():
    pytest.importorskip('OCC.Core.BRepAdaptor')
    from kenforma.export import export_step
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder

    part = _part()
    _circular_pad(part, cx_mm=18.0, cy_mm=7.0, r_mm=5.0, depth_mm=9.0,
                  name='Boss')
    ident = _cylinder_face(part, 'Boss')
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        written = export_step(part, str(Path(tmp) / 'b.step'))
        assert written.success
    axis = part.reference_axis(face=ident, name='FromOCC')
    occ = part._axis_from_occ_face(ident)
    assert occ is not None and occ[2] == 'cylinder'
    # The line matches BRepAdaptor; the sense follows FaceFrame when
    # that prediction exists (OCC cylinder direction is not stable).
    predicted = named_face_frame(part, ident)
    assert predicted is not None and predicted.axis is not None
    _close(axis.direction, predicted.axis, tol=1e-9)
    occ_dot = (
        axis.direction[0] * occ[1][0]
        + axis.direction[1] * occ[1][1]
        + axis.direction[2] * occ[1][2]
    )
    assert abs(occ_dot) == pytest.approx(1.0, abs=1e-9)
    _point_on_axis(occ[0], axis.origin, axis.direction, tol=1e-9)
    face = part.named_face(ident)._matched_occ_face()
    assert face is not None
    assert BRepAdaptor_Surface(face, True).GetType() == GeomAbs_Cylinder


_OLD_FILE = (
    'tests/fixtures/reference_geometry/pre_user_datums.kenforma')
_OLD_FILE_SHA256 = (
    'fba573eca0d044b39dd23ac2bfc51e3b07a0d1cb60d6b9927b433ae3250cfa64')
_OLD_FILE_GEOMETRY_HASH = (
    'sha256:1310d88ede6c161614fa670ababf5b2bad1194b0197347a30f009679b8d67461')
_OLD_FILE_TO_DICT_SHA256 = (
    'c3d6e33f17316cfb3e2ab0aea2d84992d540f895f90b0fe0c7691e282b74c7d3')


def test_old_file_fixture_is_byte_identical():
    import hashlib
    import json
    from pathlib import Path

    from kenforma.runner import KenformaRunner

    path = Path(__file__).resolve().parent.parent / _OLD_FILE
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == _OLD_FILE_SHA256
    result = KenformaRunner().run(str(path))
    assert result.success and result.part is not None
    dumped = result.part.to_dict()
    assert 'reference_geometry' not in dumped
    assert 'min_reader' not in dumped
    assert path.read_bytes() == raw
    assert result.part.geometry_hash == _OLD_FILE_GEOMETRY_HASH
    canon = json.dumps(dumped, sort_keys=True, default=str)
    assert hashlib.sha256(canon.encode()).hexdigest() == _OLD_FILE_TO_DICT_SHA256


def test_delete_axis_refused_when_pattern_depends():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='Keep',
    )
    seed = _circular_pad(
        part, cx_mm=12.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=3, name='Around')
    undo_before = list(part.undo_history)
    names_before = [n.name for n in part.features]
    with pytest.raises(ReferenceGeometryError) as caught:
        part.delete_feature(part.get_feature('Keep'))
    assert caught.value.code == 'stale_axis'
    assert part.get_feature('Keep') is not None
    assert part.get_feature('Keep').suppressed is False
    assert [n.name for n in part.features] == names_before
    assert list(part.undo_history) == undo_before
    assert [a.name for a in part.reference_axes] == ['Keep']


def test_rollback_skips_inactive_pattern():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='Live',
    )
    seed = _circular_pad(
        part, cx_mm=12.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=3, name='Around')
    part.rollback_to(part.get_feature('Live'))
    assert part.get_feature('Around') is not None
    assert part.get_feature('Around') not in part.active_features
    assert [a.name for a in part.reference_axes] == ['Live']


def test_pickle_loaded_datums_recompute():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='Live',
    )
    loaded = pickle.loads(pickle.dumps(part))
    node = loaded.get_feature('Live')
    node.params = dict(node.params)
    node.params['p1_si'] = [0.008, 0.0, 0.0]
    node.params['p2_si'] = [0.008, 0.0, 0.01]
    loaded._rebuild_face_registry()
    _close(loaded.reference_axes[0].origin, (0.008, 0.0, 0.0))
    assert axis.origin[0] == pytest.approx(0.0, abs=1e-12)


def test_feature_edit_returns_axis_name():
    from kenforma.ui.feature_edit import (
        _pattern_axis_from_params, pattern_circular_edit_from_feature,
    )

    part = _part()
    axis = part.reference_axis(
        points=((5 * mm, 0 * mm, 0 * mm), (5 * mm, 0 * mm, 8 * mm)),
        name='OffZ',
    )
    seed = _circular_pad(
        part, cx_mm=15.0, cy_mm=0.0, r_mm=2.0, depth_mm=3.0, name='Seed')
    part.pattern_circular(seed, axis=axis, count=4, name='Ring')
    params = part.get_feature('Ring').params
    assert _pattern_axis_from_params(params) == 'OffZ'
    assert "ReferenceAxis(" not in _pattern_axis_from_params(params)
    edit = pattern_circular_edit_from_feature(part.get_feature('Ring'))
    assert edit.axis == 'OffZ'


def test_assembly_places_part_axis():
    from pathlib import Path

    import numpy as np

    from kenforma.assembly import Assembly, PartInstance
    from kenforma.units import UnitSystem

    part = _part()
    axis = part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name='OffZ',
    )
    _circular_pad(
        part, cx_mm=30.0, cy_mm=0.0, r_mm=2.0, depth_mm=4.0, name='Seed')
    units = UnitSystem('mm', 'degree')
    inst = PartInstance('boss', Path('boss.kenforma'), part, units)
    inst.transform[:3, 3] = (0.100, 0.0, 0.0)
    asm = Assembly('asm', units, base_path=Path('/tmp'))
    asm._instances.append(inst)
    pattern = asm.pattern_circular(inst, axis=axis, count=4, name='Ring')
    params = pattern.params
    _close(tuple(params['axis_point']), (0.120, 0.0, 0.0), tol=1e-9)
    assert params['axis'] == 'user:OffZ'
    placed = np.asarray(pattern.instance(1).transform[:3, 3], dtype=float)
    # 90° about placed +Z through (0.120, 0, 0), not assembly origin.
    # Stringifying the axis would land the instance at (0, 0.100, 0).
    _close(tuple(placed), (0.120, -0.020, 0.0), tol=1e-9)


def test_min_reader_newer_than_this_reader_is_refused():
    part = _part()
    part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='A',
    )
    dumped = part.to_dict()
    assert dumped['min_reader'] == 1
    require_min_reader(dumped)
    dumped['min_reader'] = PART_READER_VERSION + 1
    fresh = _part('fresh')
    with pytest.raises(ReferenceGeometryError) as caught:
        fresh.load_reference_geometry(dumped)
    assert caught.value.code == 'min_reader'
    assert fresh.reference_axes == ()
    with pytest.raises(ReferenceGeometryError) as caught:
        require_min_reader({'min_reader': PART_READER_VERSION + 5})
    assert caught.value.code == 'min_reader'
    require_min_reader({})
    require_min_reader({'min_reader': PART_READER_VERSION})


def test_csys_and_point_recompute_in_same_rebuild():
    part = _part()
    axis = part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name='Live',
    )
    point = part.reference_point(
        projection=((3 * mm, 4 * mm, 5 * mm), axis),
        name='OnAxis',
    )
    part.coordinate_system(point, z_axis=axis, name='AtPt')
    node = part.get_feature('Live')
    node.params = dict(node.params)
    node.params['p1_si'] = [0.010, 0.0, 0.0]
    node.params['p2_si'] = [0.010, 0.0, 0.01]
    part._rebuild_face_registry()
    _close(part.reference_axes[0].origin, (0.010, 0.0, 0.0))
    _close(part.reference_points[0].point, (0.010, 0.0, 0.005))
    _close(part.coordinate_systems[0].origin, (0.010, 0.0, 0.005))
