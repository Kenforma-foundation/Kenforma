"""#3282 — re-enter, pick, draw, and Normal To on a datum-plane sketch.

Plain tier: no Qt. Each pin fails on main: Edit Sketch refused a
framed datum, pick listed only XY/XZ/YZ, and the SDF compiler left
the pad undrawn.
"""

from __future__ import annotations

import math

import pytest

import numpy as np

from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.compiler import (
    ANGLED_PLANE_SDF,
    GlslSdfCompiler,
    _extrude_along_normal,
    part_fit_aabb,
)
from kenforma.ui.viewcube import home_angles
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_normal_to import (
    camera_frame_is_right_handed,
    look_pose_for_plane,
    looks_along_plus_normal,
    write_pose_with_up,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.sketch_draw import SketchStroke, can_author
from kenforma.ui.sketch_emit import (
    NOT_A_REF_PLANE,
    NOT_A_REF_PLANE_FIX,
    UNBOUND_DATUM,
    UNBOUND_DATUM_FIX,
    apply_stroke,
    open_sketch,
)
from kenforma.ui.sketch_on_plane import (
    MISSED_DATUM,
    MISSED_DATUM_FIX,
    NEED_A_PART,
    NO_FRAME,
    NO_FRAME_FIX,
    NOT_A_DATUM,
    NOT_A_DATUM_FIX,
    SketchOnPlane,
    place_on_datum,
    place_on_frame,
)
from kenforma.ui.sketch_plane_command import (
    classify_hit,
    pickable_sketch_planes,
)
from kenforma.ui.sketch_reenter import placed_for_sketch_feature
from kenforma.units import UnitSystem, degree, mm

_ATOL = 1e-6


def _part():
    return Part(
        name='tilt',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _close(got, want, atol=_ATOL):
    assert len(got) == len(want)
    for left, right in zip(got, want):
        assert left == pytest.approx(right, abs=atol)


def _frame_matches(placed, plane):
    assert isinstance(placed, SketchOnPlane)
    frame = placed.frame
    datum = plane.frame
    _close(frame.origin, datum.origin)
    _close(frame.ax_x, datum.ax_x)
    _close(frame.ax_y, datum.ax_y)
    _close(frame.normal, datum.normal)
    crossed = _cross(frame.ax_x, frame.ax_y)
    assert _dot(crossed, frame.normal) == pytest.approx(1.0, abs=_ATOL)


def _sketch_feature(part, name):
    for feature in part.features:
        if feature.kind == 'sketch' and feature.name == name:
            return feature
    raise AssertionError(f'no sketch {name!r}')


def _tilted_sketch(part, plane, name):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk
    return profile()


def test_edit_sketch_reenters_a_thirty_degree_datum():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    _tilted_sketch(part, plane, 'tilt_sk')
    placed = placed_for_sketch_feature(part, _sketch_feature(part, 'tilt_sk'))
    assert not isinstance(placed, Refusal)
    _frame_matches(placed, plane)
    assert placed.identifier == 'Tilt'


def test_edit_sketch_reenters_an_offset_datum():
    part = _part()
    tilt = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    lifted = part.offset_plane(tilt, 10 * mm, name='Lifted')
    _tilted_sketch(part, lifted, 'lift_sk')
    placed = placed_for_sketch_feature(part, _sketch_feature(part, 'lift_sk'))
    assert not isinstance(placed, Refusal)
    _frame_matches(placed, lifted)
    assert placed.identifier == 'Lifted'


def test_sketch_pick_mode_lists_the_datum_planes():
    part = _part()
    tilt = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    part.plane_through_axis(part.axis.X, 0 * degree, name='Cross')
    lifted = part.offset_plane(tilt, 10 * mm, name='Lifted')
    keys = pickable_sketch_planes(part)
    assert keys[:3] == ('xy', 'xz', 'yz')
    assert 'Tilt' in keys
    assert 'Cross' in keys
    assert 'Lifted' in keys
    kind, placed = classify_hit('Tilt', part)
    assert kind == 'accept'
    assert isinstance(placed, SketchOnPlane)
    _frame_matches(placed, part.datum_planes[0])
    sitting = place_on_datum(part, 'Tilt')
    _frame_matches(sitting, part.datum_planes[0])
    kind, offset_hit = classify_hit('Lifted', part)
    assert kind == 'accept'
    _frame_matches(offset_hit, lifted)
    _frame_matches(place_on_datum(part, 'Lifted'), lifted)
    assert can_author(sitting) is True
    source = (
        'from kenforma.part import Part\n'
        'from kenforma.units import degree\n'
        "part = Part(name='tilt')\n"
        'Tilt = part.plane_through_axis('
        "part.axis.Z, 30 * degree, name='Tilt')\n"
    )
    got = open_sketch(source, sitting)
    assert not isinstance(got, Refusal)
    block = (
        '@part.sketch(Tilt)\n'
        'def sketch(sk):\n'
        '    return sk\n'
    )
    assert block in got.text
    assert got.text.index('Tilt = part.plane_through_axis') < got.text.index(
        block)


def test_pad_on_a_thirty_degree_datum_is_drawable():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    sketch = _tilted_sketch(part, plane, 'tilt_sk')
    part.extrude(sketch, depth=20 * mm, direction='-Y', name='Boss')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == []
    assert 'float d1 = 1e9;' not in glsl
    assert 'sdf_box(p - vec3' not in glsl
    assert 'dot(p -' in glsl
    assert 'sdf_box(' in glsl


def _assert_normal_to(placed, plane):
    assert isinstance(placed, SketchOnPlane)
    pose = look_pose_for_plane(placed.frame, distance=0.42)
    assert pose is not None
    cam = OrbitCamera()
    assert write_pose_with_up(cam, pose)
    assert looks_along_plus_normal(cam, placed.frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, placed.frame, atol=_ATOL)
    from kenforma.gpu.view_basis import pole_safe_basis

    _forward, right, screen_up = pole_safe_basis(
        cam.position(), cam.target, cam.view_up)
    assert _dot(tuple(right), placed.frame.ax_x) == pytest.approx(1.0, abs=_ATOL)
    assert _dot(tuple(screen_up), placed.frame.ax_y) == pytest.approx(
        1.0, abs=_ATOL)
    assert math.sqrt(sum(c * c for c in plane.frame.normal)) == pytest.approx(
        1.0, abs=_ATOL)


def test_normal_to_on_entry_for_a_thirty_degree_datum():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    _tilted_sketch(part, plane, 'tilt_sk')
    placed = placed_for_sketch_feature(part, _sketch_feature(part, 'tilt_sk'))
    _assert_normal_to(placed, plane)


def test_normal_to_on_entry_for_an_offset_datum():
    part = _part()
    tilt = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    lifted = part.offset_plane(tilt, 10 * mm, name='Lifted')
    _tilted_sketch(part, lifted, 'lift_sk')
    placed = placed_for_sketch_feature(part, _sketch_feature(part, 'lift_sk'))
    _assert_normal_to(placed, lifted)


def test_normal_to_on_entry_from_place_on_datum():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    _assert_normal_to(place_on_datum(part, 'Tilt'), plane)


def _world(frame, u, v, w):
    o, x, y, n = frame.origin, frame.ax_x, frame.ax_y, frame.normal
    return (o[0] + u * x[0] + v * y[0] + w * n[0],
            o[1] + u * x[1] + v * y[1] + w * n[1],
            o[2] + u * x[2] + v * y[2] + w * n[2])


def _sample(field, point):
    return float(field(np.array([point], dtype=np.float64))[0])


def _pad_on_tilt(points, direction='-Y', name='Boss'):
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')

    @part.sketch(plane, name='tilt_sk')
    def profile(sk):
        sk.polyline(points)
        return sk

    part.extrude(profile(), depth=20 * mm, direction=direction, name=name)
    return part, plane


_SQUARE = [
    (0 * mm, 0 * mm), (10 * mm, 0 * mm),
    (10 * mm, 10 * mm), (0 * mm, 10 * mm),
]


# Laptop QA1 at 12953f54: TBoss world lo past compiler by 1.3 mm.
# A pin that only checks corner ⊆ box with the same UV-square math
# cannot see that gap; iso Fit of the Fit AABB can, and the Fit box
# itself must extend past bbox_si by more than that miss.
_TBOSS_SHORT_M = 0.0013


def _prism_corners(frame, u0, u1, v0, v1, far):
    return [
        _world(frame, u, v, w)
        for u in (u0, u1)
        for v in (v0, v1)
        for w in (0.0, far)
    ]


def _assert_corners_in_box(corners, lo, hi, *, atol=0.0):
    for x, y, z in corners:
        assert lo[0] <= x + atol
        assert x <= hi[0] + atol
        assert lo[1] <= y + atol
        assert y <= hi[1] + atol
        assert lo[2] <= z + atol
        assert z <= hi[2] + atol


def _project_to_uv(world, camera):
    eye = camera.position()
    fwd, right, up = pole_safe_basis(eye, camera.target, camera.derived_up())
    rel = np.asarray(world, dtype=np.float64) - np.asarray(eye, dtype=np.float64)
    depth = float(np.dot(rel, fwd))
    half = math.tan(math.radians(float(camera.fov) * 0.5))
    denom = max(depth * half, 1.0e-6)
    return (float(np.dot(rel, right)) / denom,
            float(np.dot(rel, up)) / denom)


def _iso_fit_on_screen(corners, box, width, height):
    camera = OrbitCamera()
    camera.azimuth, camera.elevation = home_angles()
    camera.fit(box[0], box[1], margin=2.2, min_span=0.005)
    aspect = width / height
    return sum(
        1 for corner in corners
        if abs(_project_to_uv(corner, camera)[0]) <= 0.5 * aspect
        and abs(_project_to_uv(corner, camera)[1]) <= 0.5
    )


def _circle_tboss(cx=5.0, cy=5.0, radius=10.0, depth=20.0):
    """TBoss-class: closed circle on the 30° datum, extruded −Y."""
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')

    @part.sketch(plane, name='tilt_sk')
    def profile(sk):
        sk.circle(sk.point(cx * mm, cy * mm), radius * mm)
        return sk

    part.extrude(profile(), depth=depth * mm, direction='-Y', name='TBoss')
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    u0, u1 = (cx - radius) * 0.001, (cx + radius) * 0.001
    v0, v1 = (cy - radius) * 0.001, (cy + radius) * 0.001
    corners = _prism_corners(
        plane.frame, u0, u1, v0, v1, sign * depth * 0.001)
    return part, corners


def test_tilted_pad_extents_contain_prism_corners():
    part, plane = _pad_on_tilt(_SQUARE)
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    xmin, xmax, ymin, ymax, zmin, zmax = (
        GlslSdfCompiler()._part_local_extents(part))
    (blo, bhi) = part.bbox_si()
    corners = _prism_corners(
        plane.frame, 0.0, 0.010, 0.0, 0.010, sign * 0.020)
    _assert_corners_in_box(corners, (xmin, ymin, zmin), (xmax, ymax, zmax))
    _assert_corners_in_box(corners, blo, bhi)
    # Home / Fit frames part_fit_aabb, not the raw tight box.
    flo, fhi = part_fit_aabb(part)
    _assert_corners_in_box(corners, flo, fhi)


def test_tilted_circle_pad_extents_contain_prism_corners():
    """TBoss-class circle: eight UV×depth corners ⊆ compiler and bbox_si.

    A 1.3 mm short z span (laptop −0.0172 vs −0.0159) fails this:
    the far-cap corners sit outside the reported box.
    """
    part, corners = _circle_tboss()
    xmin, xmax, ymin, ymax, zmin, zmax = (
        GlslSdfCompiler()._part_local_extents(part))
    (blo, bhi) = part.bbox_si()
    _assert_corners_in_box(corners, (xmin, ymin, zmin), (xmax, ymax, zmax))
    _assert_corners_in_box(corners, blo, bhi)
    span = (
        max(p[2] for p in corners) - min(p[2] for p in corners),
        max(p[1] for p in corners) - min(p[1] for p in corners),
        max(p[0] for p in corners) - min(p[0] for p in corners),
    )
    box_span = (
        bhi[2] - blo[2],
        bhi[1] - blo[1],
        bhi[0] - blo[0],
    )
    # Short-span pin: bbox_si along the longest prism axis must not
    # undershoot the eight corners by the laptop 1.3 mm miss.
    assert box_span[0] + 1.0e-9 >= span[0]
    assert box_span[1] + 1.0e-9 >= span[1]
    assert box_span[2] + 1.0e-9 >= span[2]
    assert (bhi[2] - blo[2]) + 1.0e-9 >= (
        max(p[2] for p in corners) - min(p[2] for p in corners))


def test_tilted_circle_iso_fit_contains_prism_corners():
    """Iso Home/Fit of part_fit_aabb keeps all eight TBoss corners on screen.

    At 12953f54, load_part framed Part.bbox_si(); projectToFrag at
    1280×800 and 600×800 left the far cap off-screen (QA1 4/8).
    """
    part, corners = _circle_tboss()
    blo, bhi = part.bbox_si()
    flo, fhi = part_fit_aabb(part)
    _assert_corners_in_box(corners, flo, fhi)
    # The laptop miss was 1.3 mm past the tight compiler box. Fit
    # must grow past bbox_si by more than that on at least one axis.
    grown = any(
        (blo[i] - flo[i]) >= _TBOSS_SHORT_M
        or (fhi[i] - bhi[i]) >= _TBOSS_SHORT_M
        for i in range(3)
    )
    assert grown, 'part_fit_aabb must cover the 1.3 mm TBoss shortfall'
    tight = _iso_fit_on_screen(corners, (blo, bhi), 1280, 800)
    assert tight < 8, 'bbox_si iso Fit must stay the failing control'
    for width, height in ((1280, 800), (600, 800)):
        assert _iso_fit_on_screen(corners, (flo, fhi), width, height) == 8
    square, plane = _pad_on_tilt(_SQUARE, name='SqBoss')
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    sq_corners = _prism_corners(
        plane.frame, 0.0, 0.010, 0.0, 0.010, sign * 0.020)
    sq_box = part_fit_aabb(square)
    for width, height in ((1280, 800), (600, 800)):
        assert _iso_fit_on_screen(sq_corners, sq_box, width, height) == 8


def test_load_part_and_scene_bounds_frame_part_fit_aabb():
    import inspect

    from kenforma.ui.gl.viewport import KenformaGLViewport

    load = inspect.getsource(KenformaGLViewport.load_part)
    bounds = inspect.getsource(KenformaGLViewport.scene_bounds)
    assert 'part_fit_aabb(' in load
    assert 'part_fit_aabb(' in bounds
    part, _corners = _circle_tboss()
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._part_ref = part
    view._assembly_materials = []
    view._assembly_instances = []
    assert KenformaGLViewport.scene_bounds(view) == part_fit_aabb(part)


def test_circular_boss_on_a_thirty_degree_datum_is_drawable():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')

    @part.sketch(plane, name='circ_sk')
    def profile(sk):
        sk.circle(sk.point(5 * mm, 5 * mm), 4 * mm)
        return sk

    part.extrude(profile(), depth=20 * mm, direction='-Y', name='Boss')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == []
    assert 'float d1 = 1e9;' not in glsl
    assert 'sdf_cylinder_z(' in glsl
    assert 'dot(p -' in glsl
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    field = compile_part_field(part)
    mid_w = 0.5 * sign * 0.020
    assert _sample(field, _world(plane.frame, 0.005, 0.005, mid_w)) < 0.0
    assert _sample(field, _world(plane.frame, 0.005, 0.005, -sign * 0.001)) > 0.0
    assert _sample(field, _world(plane.frame, 0.005, 0.005, sign * 0.021)) > 0.0
    assert _sample(field, _world(plane.frame, 0.010, 0.005, mid_w)) > 0.0


def test_full_arc_boss_on_a_thirty_degree_datum_is_drawable():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')

    @part.sketch(plane, name='arc_sk')
    def profile(sk):
        sk.arc(sk.point(5 * mm, 5 * mm), 4 * mm, 0 * degree, 360 * degree)
        return sk

    part.extrude(profile(), depth=20 * mm, direction='-Y', name='Boss')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == []
    assert 'sdf_cylinder_z(' in glsl
    field = compile_part_field(part)
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    mid_w = 0.5 * sign * 0.020
    assert _sample(field, _world(plane.frame, 0.005, 0.005, mid_w)) < 0.0


def test_placed_lines_plus_arc_is_noticed_not_axis_aligned():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')

    @part.sketch(plane, name='mix_sk')
    def profile(sk):
        a, b = sk.point(0 * mm, 0 * mm), sk.point(10 * mm, 0 * mm)
        c, d = sk.point(10 * mm, 10 * mm), sk.point(0 * mm, 10 * mm)
        sk.line(a, b); sk.line(b, c); sk.line(c, d); sk.line(d, a)
        sk.arc(sk.point(5 * mm, 5 * mm), 2 * mm)
        return sk

    part.extrude(profile(), depth=20 * mm, direction='-Y', name='Boss')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert compiler.last_undrawn == [('Boss', 'extrude', ANGLED_PLANE_SDF)]
    assert 'float d1 = 1e9;' in glsl
    assert 'sdf_box(' not in glsl
    assert '_sdPolygonEdge' not in glsl


def test_fillet_on_placed_pad_is_named_undrawn():
    part, _plane = _pad_on_tilt(_SQUARE)
    part.fillet('Boss.top', radius=1.0 * mm, name='TopRound')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert any(item[0] == 'TopRound' and item[2] == 'placed_host'
               for item in compiler.last_undrawn)
    assert 'dot(p -' in glsl


def test_tilted_rectangle_field_has_the_right_caps_and_sides():
    part, plane = _pad_on_tilt(_SQUARE)
    sign = _extrude_along_normal('-Y', plane.frame.normal)
    field = compile_part_field(part)
    frame = plane.frame
    eps = 1.0e-3
    mid_w = 0.5 * sign * 0.020
    assert _sample(field, _world(frame, 0.005, 0.005, mid_w)) < 0.0
    for w_in, w_out in ((sign * eps, -sign * eps),
                        (sign * 0.019, sign * 0.021)):
        assert _sample(field, _world(frame, 0.005, 0.005, w_in)) < 0.0
        assert _sample(field, _world(frame, 0.005, 0.005, w_out)) > 0.0
    for u, v, iu, iv in (
            (-eps, 0.005, eps, 0.005), (0.011, 0.005, 0.009, 0.005),
            (0.005, -eps, 0.005, eps), (0.005, 0.011, 0.005, 0.009)):
        assert _sample(field, _world(frame, u, v, mid_w)) > 0.0
        assert _sample(field, _world(frame, iu, iv, mid_w)) < 0.0


def test_tilted_house_polygon_field_is_negative_inside():
    part, plane = _pad_on_tilt([
        (-5 * mm, 0 * mm), (5 * mm, 0 * mm),
        (5 * mm, 15 * mm), (0 * mm, 20 * mm), (-5 * mm, 15 * mm),
    ], direction='+Y', name='House')
    sign = _extrude_along_normal('+Y', plane.frame.normal)
    field = compile_part_field(part)
    mid_w = 0.5 * sign * 0.020
    assert _sample(field, _world(plane.frame, 0.0, 0.010, mid_w)) < 0.0
    assert _sample(field, _world(plane.frame, 0.0, 0.010, -sign * 0.001)) > 0.0
    assert _sample(field, _world(plane.frame, 0.0, 0.010, sign * 0.021)) > 0.0


def test_place_on_frame_and_place_on_datum_refusals_are_pinned():
    missed = place_on_frame('Tilt', object())
    assert missed.message == NO_FRAME.format(name='Tilt')
    assert missed.fix == NO_FRAME_FIX
    none = place_on_datum(None, 'Tilt')
    assert none.message == NEED_A_PART
    empty = place_on_datum(_part(), '')
    assert empty.message == MISSED_DATUM
    assert empty.fix == MISSED_DATUM_FIX
    unknown = place_on_datum(_part(), 'Nope')
    assert unknown.message == NOT_A_DATUM.format(name='Nope')
    assert unknown.fix == NOT_A_DATUM_FIX
    from kenforma.geometry.sketch_frame import SketchPlaneFrame
    blank = SketchOnPlane(
        '',
        SketchPlaneFrame((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)),
        'plane')
    source = "from kenforma.part import Part\npart = Part(name='tilt')\n"
    got = apply_stroke(
        source, blank, SketchStroke('line', (0.0, 0.0), (0.01, 0.0)))
    assert got.message == NOT_A_REF_PLANE
    assert got.fix == NOT_A_REF_PLANE_FIX


_LIFT_SRC = (
    'from kenforma.part import Part\n'
    'from kenforma.units import UnitSystem, degree, mm\n'
    "part = Part(name='tilt', units=UnitSystem(length=mm, angle=degree))\n"
    'tilt = part.plane_through_axis('
    "part.axis.Z, 30 * degree, name='Tilt')\n"
    'lifted = part.offset_plane(tilt, 10 * mm, name=\'Lifted\')\n'
    '\n'
    "@part.sketch(lifted, name='lift_sk')\n"
    'def lift_sk(sk):\n'
    '    return sk\n'
)


def test_stroke_after_reenter_appends_to_the_offset_sketch():
    part = _part()
    tilt = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    lifted = part.offset_plane(tilt, 10 * mm, name='Lifted')
    _tilted_sketch(part, lifted, 'lift_sk')
    placed = placed_for_sketch_feature(part, _sketch_feature(part, 'lift_sk'))
    got = apply_stroke(
        _LIFT_SRC, placed, SketchStroke('line', (0.0, 0.0), (0.01, 0.0)))
    assert not isinstance(got, Refusal)
    assert got.text.count('@part.sketch(lifted') == 1
    start = got.text.index('@part.sketch(lifted')
    end = got.text.index('return sk', start)
    assert 'sk.line(' in got.text[start:end]
    assert 'next(' not in got.text


def test_unregistered_datum_stroke_is_refused():
    from kenforma.geometry.sketch_frame import SketchPlaneFrame

    placed = place_on_frame(
        'Ghost',
        SketchPlaneFrame((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)),
        registered=False)
    source = "from kenforma.part import Part\npart = Part(name='tilt')\n"
    got = apply_stroke(
        source, placed, SketchStroke('line', (0.0, 0.0), (0.01, 0.0)))
    assert isinstance(got, Refusal)
    assert got.message == UNBOUND_DATUM.format(name='Ghost')
    assert got.fix == UNBOUND_DATUM_FIX
