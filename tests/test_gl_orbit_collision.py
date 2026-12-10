"""
tests/test_gl_orbit_collision.py
================================
Surface-true orbit collision: a world-space CPU-SDF ray and a
temporary, non-destructive standoff on OrbitCamera.orbit().

Pure-Python tier. No Qt, no GL, no KenformaGLViewport. Every camera
and scene is built inside the test. Metric asserts only.
"""

from __future__ import annotations

import ast
import importlib.util
import math
from pathlib import Path
import sys
import numpy as np
import pytest

from kenforma.assembly import PartInstance
from kenforma.gpu.orbit_collision import (
    CollisionScene,
    viewport_scene,
    _SAMPLE_BUDGET,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
from kenforma.ui.gl.camera import (
    DISTANCE_MAX_M,
    OrbitCamera,
    ZOOM_NOTCH_FRACTION,
)
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.safe_camera import CameraPose, read_pose, write_pose


FACE = (0.05, 0.0, 1.6)
FIT_DISTANCE = 3.76
FIT_TARGET = (0.05, 0.05, 0.785)
FIT_AZIMUTH = 315.0
FIT_ELEVATION = math.degrees(math.atan(1.0 / math.sqrt(2.0)))

# First-run pin: 30 zoom-to-FACE notches from the Fit pose.
# Exact equality is host/libm-dependent (QA1 laptop and hardware
# attempt 1: 0.13822027226995381, 1 ULP above this literal).
ANDREW_N30_DISTANCE = 0.13822027226995368
ANDREW_N30_DISTANCE_ABS = 1e-12
# First-run pin: 225-grid with scene=None. UXC measured 7 on the live
# viewport; the pure-Python count matches.
ANDREW_N30_CONTROL_INSIDE = 7

_GRID = tuple(
    (float(daz), float(dele))
    for daz in range(-180, 181, 15)
    for dele in range(-60, 61, 15)
)


def _units():
    return UnitSystem('mm', 'degree')


def _part(name: str) -> Part:
    return Part(
        name=name,
        units=_units(),
        material=Material.aluminum(),
    )


def boxpart(sx, sy, sz, name='box') -> Part:
    part = _part(name)

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (sx, 0 * mm), (sx, sy), (0 * mm, sy)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=sz, name='Boss')
    return part


def cylpart(radius, height, name='cyl') -> Part:
    part = _part(name)

    @part.sketch(part.XY_plane)
    def disc(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=radius, name='outer')
        return sk

    part.extrude(disc, depth=height, name='Boss')
    return part


def tubepart(outer, inner, height, name='tube') -> Part:
    part = _part(name)

    @part.sketch(part.XY_plane)
    def outer_sk(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=outer, name='outer')
        return sk

    pipe = part.extrude(outer_sk, depth=height, name='Pipe')

    @part.sketch(part.XY_plane)
    def inner_sk(sk):
        o = sk.point(0 * mm, 0 * mm, name='Oi')
        sk.circle(o, radius=inner, name='inner')
        return sk

    core = part.extrude(inner_sk, depth=height, name='Core')
    part.difference(pipe, core, name='Bore')
    return part


def l_part() -> Part:
    part = _part('ell')

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (120 * mm, 0 * mm),
                (120 * mm, 30 * mm),
                (30 * mm, 30 * mm),
                (30 * mm, 120 * mm),
                (0 * mm, 120 * mm),
            ],
            name='ell',
        )
        return sk

    part.extrude(outline, depth=30 * mm, name='L')
    return part


def _instance(name, part, tx, ty, tz) -> PartInstance:
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, _units())
    inst.translate(tx, ty, tz)
    return inst


def _scene_from_instances(instances) -> CollisionScene:
    bodies = [
        (i.part, GlslSdfCompiler._effective_world_transform(i), i.name)
        for i in instances
    ]
    return CollisionScene.from_bodies(bodies)


def _fit_pose() -> CameraPose:
    return CameraPose(
        azimuth=FIT_AZIMUTH,
        elevation=FIT_ELEVATION,
        distance=FIT_DISTANCE,
        target=FIT_TARGET,
    )


def _cam_at(pose: CameraPose) -> OrbitCamera:
    cam = OrbitCamera()
    write_pose(cam, pose)
    return cam


def sdf_aabb(p, lo, hi) -> float:
    p = np.asarray(p, dtype=np.float64).reshape(3)
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    q = np.abs(p - 0.5 * (lo + hi)) - 0.5 * (hi - lo)
    return float(np.linalg.norm(np.maximum(q, 0.0)) + min(float(np.max(q)), 0.0))


def sdf_finite_cylinder(p, cx, cy, z0, z1, radius) -> float:
    p = np.asarray(p, dtype=np.float64).reshape(3)
    radial = math.hypot(p[0] - cx, p[1] - cy) - radius
    zc = 0.5 * (z0 + z1)
    zh = 0.5 * (z1 - z0)
    zq = abs(p[2] - zc) - zh
    return (math.hypot(max(radial, 0.0), max(zq, 0.0))
            + min(max(radial, zq), 0.0))


def andrew_inside(p) -> bool:
    """Independent analytic SDF of the placed box / pipe / cube. Metres."""
    p = np.asarray(p, dtype=np.float64)
    d = min(
        sdf_aabb(p, (0.0, 0.0, 1.5), (0.1, 0.1, 1.7)),
        sdf_finite_cylinder(p, 0.05, 0.05, 0.0, 1.5, 0.015),
        sdf_aabb(p, (0.09, 0.035, 0.0), (0.12, 0.065, 0.03)),
    )
    return d < 0.0


def _andrew_instances():
    pipe = cylpart(15 * mm, 1500 * mm, 'pipe')
    box = boxpart(100 * mm, 100 * mm, 200 * mm, 'box')
    cube = boxpart(30 * mm, 30 * mm, 30 * mm, 'cube')
    return [
        _instance('pipe', pipe, 50 * mm, 50 * mm, 0 * mm),
        _instance('box', box, 0 * mm, 0 * mm, 1500 * mm),
        _instance('cube', cube, 90 * mm, 35 * mm, 0 * mm),
    ]


@pytest.fixture
def andrew_scene():
    return _scene_from_instances(_andrew_instances())


def _n30_home(cam: OrbitCamera) -> CameraPose:
    write_pose(cam, _fit_pose())
    face = np.array(FACE, dtype=np.float64)
    for _ in range(30):
        cam.zoom(1.0, anchor=face)
    assert 0.12 < cam.distance < 0.16
    assert cam.distance == pytest.approx(
        ANDREW_N30_DISTANCE, abs=ANDREW_N30_DISTANCE_ABS, rel=0.0)
    return read_pose(cam)


def _grid_inside(cam, pose, scene) -> int:
    n = 0
    for daz, dele in _GRID:
        write_pose(cam, pose)
        cam.orbit(daz, dele, scene=scene)
        if andrew_inside(cam.position()):
            n += 1
    return n


def _l_boxes_m():
    return (
        ((0.0, 0.0, 0.0), (0.120, 0.030, 0.030)),
        ((0.0, 0.0, 0.0), (0.030, 0.120, 0.030)),
    )


def _segment_min_l(origin, eye) -> float:
    """Min analytic L SDF along the stored target→eye segment."""
    origin = np.asarray(origin, dtype=np.float64)
    eye = np.asarray(eye, dtype=np.float64)
    ts = np.linspace(0.0, 1.0, 64)
    pts = origin[None, :] + ts[:, None] * (eye - origin)[None, :]
    return min(_l_inside_distance(p) for p in pts)


def _l_inside_distance(p) -> float:
    return min(sdf_aabb(p, lo, hi) for lo, hi in _l_boxes_m())


def _l_inside(p) -> bool:
    p = np.asarray(p, dtype=np.float64)
    return min(sdf_aabb(p, lo, hi) for lo, hi in _l_boxes_m()) < 0.0


def _tube_in_hollow(p, z0=0.0, z1=0.300, inner=0.010) -> bool:
    p = np.asarray(p, dtype=np.float64).reshape(3)
    radial = math.hypot(p[0], p[1])
    return radial < inner and z0 <= p[2] <= z1


def _tube_in_wall(p, z0=0.0, z1=0.300, inner=0.010, outer=0.015) -> bool:
    p = np.asarray(p, dtype=np.float64).reshape(3)
    radial = math.hypot(p[0], p[1])
    return inner <= radial <= outer and z0 <= p[2] <= z1


def _wrap_distance_setter(monkeypatch):
    calls = {'n': 0}
    orig = OrbitCamera.distance

    def setter(self, value):
        calls['n'] += 1
        orig.fset(self, value)

    monkeypatch.setattr(
        OrbitCamera, 'distance', property(orig.fget, setter, orig.fdel))
    return calls


# ── P1 / P2 Andrew grid ──────────────────────────────────────────────────────

class TestAndrewGrid:
    def test_p1_n30_zero_inside_control_seven(self, andrew_scene):
        cam = OrbitCamera()
        home_30 = _n30_home(cam)
        assert home_30.distance == pytest.approx(
            ANDREW_N30_DISTANCE, abs=ANDREW_N30_DISTANCE_ABS, rel=0.0)
        n = _grid_inside(cam, home_30, andrew_scene)
        assert n == 0
        n_ctrl = _grid_inside(cam, home_30, None)
        assert n_ctrl == ANDREW_N30_CONTROL_INSIDE
        assert n_ctrl > 0

    def test_p2_face_at_43_7_mm(self, andrew_scene):
        cam = OrbitCamera()
        home_30 = _n30_home(cam)
        close = CameraPose(
            azimuth=home_30.azimuth,
            elevation=home_30.elevation,
            distance=0.0437,
            target=home_30.target,
        )
        n = _grid_inside(cam, close, andrew_scene)
        assert n == 0
        n_ctrl = _grid_inside(cam, close, None)
        assert n_ctrl > 0


# ── P3 Fit+90 skip-target ────────────────────────────────────────────────────

class TestFitSkipTarget:
    def test_p3_fit_plus_90_keeps_stored_and_displayed(self, andrew_scene):
        cam = _cam_at(_fit_pose())
        cam.orbit(90.0, 0.0, scene=andrew_scene)
        assert cam.distance == FIT_DISTANCE
        assert cam.displayed_distance() == FIT_DISTANCE
        assert cam._standoff is None
        assert cam.azimuth == pytest.approx((FIT_AZIMUTH + 90.0) % 360.0, abs=1e-9)
        assert not andrew_inside(cam.position())


# ── P4 360° sweep ────────────────────────────────────────────────────────────

class TestClearSweep:
    @pytest.mark.parametrize('elevation', (
        FIT_ELEVATION, 0.0, 20.0, -20.0,
    ))
    def test_p4_clear_360_keeps_radius(self, andrew_scene, elevation):
        pose = CameraPose(
            azimuth=FIT_AZIMUTH,
            elevation=elevation,
            distance=FIT_DISTANCE,
            target=FIT_TARGET,
        )
        cam = _cam_at(pose)
        start_az = cam.azimuth
        for _ in range(360):
            cam.orbit(1.0, 0.0, scene=andrew_scene)
            assert cam.distance == FIT_DISTANCE
            assert cam.displayed_distance() == FIT_DISTANCE
            assert not andrew_inside(cam.position())
        delta = abs((cam.azimuth - start_az) % 360.0)
        assert min(delta, 360.0 - delta) < 1e-9
        assert cam.displayed_distance() == cam.distance


# ── P5 L corner ──────────────────────────────────────────────────────────────

class TestLCorner:
    def test_p5_empty_corner_is_not_an_aabb_hit(self):
        part = l_part()
        scene = CollisionScene.from_bodies([
            (part, np.eye(4), part.name),
        ])
        assert part.name in scene.covered
        target = (0.080, 0.080, 0.015)
        stored = 0.120
        cam = OrbitCamera()
        write_pose(cam, CameraPose(
            azimuth=0.0, elevation=0.0, distance=stored, target=target,
        ))
        assert not _l_inside(target)
        eye0 = np.asarray(cam.position(), dtype=np.float64)
        aabb_lo, aabb_hi = (0.0, 0.0, 0.0), (0.120, 0.120, 0.030)
        assert sdf_aabb(eye0, aabb_lo, aabb_hi) > 0.0
        hits = 0
        prev = stored
        for _ in range(360):
            cam.orbit(1.0, 0.0, scene=scene)
            assert cam.distance == stored
            origin = np.asarray(cam.target, dtype=np.float64)
            stored_eye = origin + stored * cam._eye_dir_f64()
            gap = _segment_min_l(origin, stored_eye)
            shown = cam.displayed_distance()
            if gap < 0.0:
                hits += 1
                assert shown < stored
                assert not _l_inside(cam.position())
            elif gap > 0.001:
                # Clear ray: never pull in (AABB-only would). Ease-out
                # from a previous hit is allowed and is monotone.
                assert shown <= stored
                assert shown >= prev - 1e-15
            prev = shown
        assert hits > 0
        assert cam.distance == stored


# ── P6 pipe bore ─────────────────────────────────────────────────────────────

class TestPipeBore:
    def test_p6_axis_is_free_then_eases_back(self):
        part = tubepart(15 * mm, 10 * mm, 300 * mm)
        scene = CollisionScene.from_bodies([
            (part, np.eye(4), part.name),
        ])
        stored = 0.100
        target = (0.0, 0.0, 0.150)
        cam = OrbitCamera()
        write_pose(cam, CameraPose(
            azimuth=0.0, elevation=89.0, distance=stored, target=target,
        ))
        cam.orbit(0.0, 0.0, scene=scene)
        assert cam.distance == stored
        assert cam.displayed_distance() == stored

        # 6° off the axis: t_entry is just below stored, so the bounded
        # shrink still leaves the eye in the bore instead of past the wall.
        cam.orbit(0.0, -6.0, scene=scene)
        assert cam.distance == stored
        assert cam.displayed_distance() < stored
        eye = np.asarray(cam.position(), dtype=np.float64)
        assert _tube_in_hollow(eye)
        assert not _tube_in_wall(eye)

        cam.orbit(0.0, 6.0, scene=scene)
        displayed = []
        for _ in range(40):
            prev = cam.displayed_distance()
            cam.orbit(0.0, 0.0, scene=scene)
            now = cam.displayed_distance()
            displayed.append(now)
            assert now >= prev - 1e-15
            assert cam.distance == stored
            if now == stored:
                break
        assert cam.displayed_distance() == stored
        assert cam._standoff is None


# ── P7 bounded shortening ────────────────────────────────────────────────────

class TestBoundedShortening:
    def test_p7_one_step_shortens_by_at_most_half(self):
        # Thin plate just off the az=0 ray. A 2° yaw hits it near t=0.09 m;
        # 0.5×prev still sits in empty space past the plate, so the
        # safety override does not fire and the half-cap is the pin.
        part = boxpart(47 * mm, 100 * mm, 400 * mm, 'plate')
        inst = _instance(
            'plate', part, -50 * mm, -200 * mm, -200 * mm)
        scene = _scene_from_instances([inst])
        stored = 1.0
        cam = OrbitCamera()
        write_pose(cam, CameraPose(
            azimuth=0.0, elevation=0.0, distance=stored, target=(0.0, 0.0, 0.0),
        ))
        cam.orbit(0.0, 0.0, scene=scene)
        assert cam.displayed_distance() == stored
        prev = cam.displayed_distance()
        overrides_before = cam._standoff_overrides
        cam.orbit(2.0, 0.0, scene=scene)
        new = cam.displayed_distance()
        grew = cam._standoff_overrides > overrides_before
        if not grew:
            assert new >= 0.5 * prev
        plate_lo, plate_hi = (-0.050, -0.200, -0.200), (-0.003, -0.100, 0.200)
        assert sdf_aabb(cam.position(), plate_lo, plate_hi) > 0.0
        assert cam.distance == stored
        # First-run pin: 0.5×prev is past the plate, so no safety jump.
        assert cam._standoff_overrides == 0
        assert not grew
        assert new == pytest.approx(0.5 * prev, rel=1e-9)


# ── P8 orbit never writes stored distance ────────────────────────────────────

class TestOrbitDoesNotWriteDistance:
    def test_p8_setter_silent_on_grids_and_bore(self, andrew_scene, monkeypatch):
        calls = _wrap_distance_setter(monkeypatch)
        cam = OrbitCamera()
        home_30 = _n30_home(cam)
        for daz, dele in _GRID:
            write_pose(cam, home_30)
            before = calls['n']
            cam.orbit(daz, dele, scene=andrew_scene)
            assert calls['n'] == before
            assert cam.distance == home_30.distance

        pose = _fit_pose()
        write_pose(cam, pose)
        before = calls['n']
        for _ in range(360):
            cam.orbit(1.0, 0.0, scene=andrew_scene)
            assert cam.distance == FIT_DISTANCE
        assert calls['n'] == before

        part = tubepart(15 * mm, 10 * mm, 300 * mm)
        bore = CollisionScene.from_bodies([(part, np.eye(4), part.name)])
        write_pose(cam, CameraPose(
            azimuth=0.0, elevation=89.0, distance=0.100,
            target=(0.0, 0.0, 0.150),
        ))
        before = calls['n']
        cam.orbit(0.0, -89.0, scene=bore)
        cam.orbit(0.0, 89.0, scene=bore)
        for _ in range(40):
            cam.orbit(0.0, 0.0, scene=bore)
        assert calls['n'] == before
        assert cam.distance == 0.100

        write_pose(cam, pose)
        before = calls['n']
        cam.orbit(15.0, 5.0, scene=None)
        assert calls['n'] == before
        assert cam.distance == FIT_DISTANCE


# ── P9 zoom commits displayed ────────────────────────────────────────────────

class TestZoomCommitsStandoff:
    def test_p9_zoom_commits_then_fit_and_write_pose_clear(self):
        cam = OrbitCamera()
        cam.distance = 4.0
        cam._standoff = 2.0
        s = cam.displayed_distance()
        assert s == 2.0
        cam.zoom(1.0)
        assert cam.distance == pytest.approx(s * (1.0 - ZOOM_NOTCH_FRACTION),
                                            abs=1e-12)
        assert cam._standoff is None

        cam.distance = 4.0
        cam._standoff = 2.0
        cam.fit((0.0, 0.0, 0.0), (0.1, 0.1, 0.1))
        assert cam._standoff is None

        cam.distance = 4.0
        cam._standoff = 2.0
        write_pose(cam, _fit_pose())
        assert cam._standoff is None
        assert cam.distance == FIT_DISTANCE


# ── P10 uncovered bodies ─────────────────────────────────────────────────────

class TestUncovered:
    def test_p10_compile_error_and_non_rigid_do_not_shrink(self, monkeypatch):
        good = boxpart(40 * mm, 40 * mm, 40 * mm, 'good')
        bad = boxpart(40 * mm, 40 * mm, 40 * mm, 'bad')
        scaled = boxpart(40 * mm, 40 * mm, 40 * mm, 'scaled')
        real = pytest.importorskip('kenforma.gpu.glsl_eval')
        orig = real.compile_part_field

        def wrapped(part):
            if part is bad:
                from kenforma.gpu.glsl_eval import GlslFieldError
                raise GlslFieldError('probe')
            return orig(part)

        monkeypatch.setattr(real, 'compile_part_field', wrapped)
        T_ok = np.eye(4)
        T_ok[:3, 3] = (0.2, 0.0, 0.0)
        T_scale = np.eye(4)
        T_scale[0, 0] = 2.0
        scene = CollisionScene.from_bodies([
            (good, T_ok, 'good'),
            (bad, np.eye(4), 'bad'),
            (scaled, T_scale, 'scaled'),
        ])
        reasons = dict(scene.uncovered)
        assert 'bad' in reasons
        assert reasons['bad'] == 'GlslFieldError'
        assert 'scaled' in reasons
        assert reasons['scaled'] == 'non-rigid'
        assert scene.covered == ('good',)

        cam = OrbitCamera()
        write_pose(cam, CameraPose(
            azimuth=0.0, elevation=0.0, distance=1.0,
            target=(0.0, 0.0, 0.02),
        ))
        cam.orbit(0.0, 0.0, scene=scene)
        # Target sits in empty space; the scaled / failed bodies must
        # not invent a hit. The good box is off the -Y ray.
        assert cam.distance == 1.0
        assert cam.displayed_distance() == 1.0

        write_pose(cam, CameraPose(
            azimuth=270.0, elevation=0.0, distance=1.0,
            # y=0.02 puts the +X ray through the good box interior,
            # not along its y=0 face (a graze is not a solid hit).
            target=(0.0, 0.02, 0.02),
        ))
        cam.orbit(0.0, 0.0, scene=scene)
        assert cam.distance == 1.0
        assert cam.displayed_distance() < 1.0


# ── P11 budget ───────────────────────────────────────────────────────────────

class TestBudget:
    def test_p11_field_calls_and_samples_per_orbit(self, andrew_scene):
        cam = OrbitCamera()
        home_30 = _n30_home(cam)
        max_calls = 0
        max_samples = 0
        for daz, dele in _GRID:
            write_pose(cam, home_30)
            c0 = andrew_scene.field_calls
            s0 = andrew_scene.samples
            cam.orbit(daz, dele, scene=andrew_scene)
            max_calls = max(max_calls, andrew_scene.field_calls - c0)
            max_samples = max(max_samples, andrew_scene.samples - s0)
        assert max_calls <= 1 + 1 + 8 + 2 * 24 + 2
        assert max_samples <= 4096


# ── P12 viewport_scene cache ─────────────────────────────────────────────────

class _Host:
    """Weakref-able stand-in for the viewport (SimpleNamespace is not)."""


class TestViewportScene:
    def test_p12_assembly_and_part_hosts(self):
        instances = _andrew_instances()
        host = _Host()
        host._assembly_instances = instances
        host._sdf_glsl = 'shader-v1'
        scene_a = viewport_scene(host)
        scene_b = viewport_scene(host)
        assert scene_a is scene_b
        assert scene_a.covered == ('pipe', 'box', 'cube')
        instances[1].translate(10 * mm, 0 * mm, 0 * mm)
        scene_c = viewport_scene(host)
        assert scene_c is not scene_a
        assert scene_c.covered == ('pipe', 'box', 'cube')

        box = boxpart(40 * mm, 40 * mm, 40 * mm, 'solo')
        part_host = _Host()
        part_host._part_ref = box
        scene_p = viewport_scene(part_host)
        assert scene_p is not None
        assert box.name in scene_p.covered
        scene_p2 = viewport_scene(part_host)
        assert scene_p2 is scene_p

        empty = _Host()
        assert viewport_scene(empty) is None


# ── import / no-scene ────────────────────────────────────────────────────────

class TestModuleContract:
    def test_orbit_collision_has_no_qt_or_gl_import(self):
        from kenforma.gpu import orbit_collision as mod
        tree = ast.parse(Path(mod.__file__).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert 'Qt' not in name
                assert not name.startswith('OpenGL')
                assert name != 'kenforma.ui.gl.viewport'
                assert 'KenformaGLViewport' not in name

    def test_no_scene_displayed_equals_stored(self):
        cam = _cam_at(_fit_pose())
        cam.orbit(12.0, -4.0)
        assert cam.distance == FIT_DISTANCE
        assert cam.displayed_distance() == FIT_DISTANCE
        assert cam._standoff is None


# ── P13 / P14 through-bore open end ──────────────────────────────────────────

THROUGH_BORE_STORED = 0.400
THROUGH_BORE_HEIGHT = 300 * mm
THROUGH_BORE_MID = (0.0, 0.0, 0.150)
THROUGH_BORE_OUTSIDE = (0.0, 0.0, -0.050)


def _through_bore_scene(scene_cls=CollisionScene):
    part = tubepart(15 * mm, 10 * mm, THROUGH_BORE_HEIGHT)
    return scene_cls.from_bodies([(part, np.eye(4), part.name)])


def _pin_through_bore_clear(target, scene_cls=CollisionScene):
    """Stored eye past the far open end: displayed stays stored."""
    scene = _through_bore_scene(scene_cls)
    stored = THROUGH_BORE_STORED
    cam = OrbitCamera()
    write_pose(cam, CameraPose(
        azimuth=0.0, elevation=89.0, distance=stored, target=target,
    ))
    origin = np.asarray(cam.target, dtype=np.float64)
    eye = origin + stored * cam._eye_dir_f64()
    assert float(scene.field(eye.reshape(1, 3)).reshape(-1)[0]) > 0.0
    cam.orbit(0.0, 0.0, scene=scene)
    assert cam.distance == stored
    assert cam.displayed_distance() == stored
    assert cam._standoff is None


class TestThroughBoreOpenEnd:
    def test_p13_inside_bore_past_far_end_keeps_radius(self):
        _pin_through_bore_clear(THROUGH_BORE_MID)

    def test_p14_outside_tube_past_far_end_keeps_radius(self):
        _pin_through_bore_clear(THROUGH_BORE_OUTSIDE)


# ── zero / graze counted as a hit (killed by P13 / P14) ──────────────────────

class TestZeroGrazeMutant:
    """A mutant that treats a zero or graze field as a hit must fail P13/P14."""

    _OLD = (
        'def _unproven_hits(unproven):\n'
        '    """Zero/graze leftovers are not hits (CSG open-end disks)."""\n'
        '    return []\n'
    )
    _NEW = (
        'def _unproven_hits(unproven):\n'
        '    """Zero/graze leftovers are not hits (CSG open-end disks)."""\n'
        '    return [(0.5 * (a + b), da > 0.0)\n'
        '            for a, b, da, db in unproven\n'
        '            if min(abs(da), abs(db)) < _GRAZE_M]\n'
    )

    def _load(self):
        import kenforma.gpu.orbit_collision as mod

        text = Path(mod.__file__).read_text(encoding='utf-8')
        assert self._OLD in text, 'zero/graze mutant anchor gone'
        mutated = text.replace(self._OLD, self._NEW, 1)
        assert mutated != text, 'zero/graze mutant made no change'
        name = 'orbit_collision_zero_graze_mutant'
        spec = importlib.util.spec_from_loader(name, loader=None)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        exec(compile(mutated, name, 'exec'), module.__dict__)  # noqa: S102
        return module

    def test_m7_zero_graze_hit_fails_through_bore_pins(self):
        module = self._load()
        killed = []
        for name, target in (
            ('P13', THROUGH_BORE_MID),
            ('P14', THROUGH_BORE_OUTSIDE),
        ):
            try:
                _pin_through_bore_clear(
                    target, scene_cls=module.CollisionScene)
            except AssertionError:
                killed.append(name)
        assert killed == ['P13', 'P14'], (
            'mutant (zero/graze counted as a hit) must fail both '
            f'P13 and P14; killed={killed}')
        TestZeroGrazeMutant.kill_log = killed


def _load_orbit_source_mutant(old, new, label):
    import kenforma.gpu.orbit_collision as mod

    text = Path(mod.__file__).read_text(encoding='utf-8')
    assert old in text, f'{label} mutant anchor gone'
    mutated = text.replace(old, new, 1)
    assert mutated != text, f'{label} mutant made no change'
    name = f'orbit_collision_{label}_mutant'
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(mutated, name, 'exec'), module.__dict__)  # noqa: S102
    return module


def _head_on_plate_standoff(thickness_m):
    """Ray through a plate of the given thickness; displayed stands off."""
    thick_mm = thickness_m * 1000.0
    part = boxpart(80 * mm, thick_mm * mm, 80 * mm, 'plate')
    scene = CollisionScene.from_bodies([(part, np.eye(4), part.name)])
    stored = 1.0
    target = (0.040, 0.50, 0.040)
    cam = OrbitCamera()
    write_pose(cam, CameraPose(
        azimuth=0.0, elevation=0.0, distance=stored, target=target,
    ))
    cam.orbit(0.0, 0.0, scene=scene)
    lo, hi = (0.0, 0.0, 0.0), (0.080, thickness_m, 0.080)
    assert cam.distance == stored
    assert cam.displayed_distance() < stored
    assert sdf_aabb(cam.position(), lo, hi) > 0.0


class TestThinWallStandoff:
    def test_p15_1mm_plate_stands_off(self):
        _head_on_plate_standoff(0.001)

    def test_p16_0_1mm_chord_stands_off(self):
        _head_on_plate_standoff(0.0001)


def _pin_glancing_budget(scene_cls=CollisionScene):
    """A 20 m graze along a flat face stays inside the P11 sample cap."""
    part = boxpart(20000 * mm, 1 * mm, 1000 * mm, 'slab')
    scene = scene_cls.from_bodies([(part, np.eye(4), part.name)])
    stored = DISTANCE_MAX_M
    cam = OrbitCamera()
    write_pose(cam, CameraPose(
        azimuth=270.0, elevation=0.0, distance=stored,
        target=(0.0, 0.0, 0.50),
    ))
    c0 = scene.field_calls
    s0 = scene.samples
    caps0 = scene.budget_caps
    cam.orbit(0.0, 0.0, scene=scene)
    calls = scene.field_calls - c0
    samples = scene.samples - s0
    caps = scene.budget_caps - caps0
    assert cam.distance == stored
    assert samples <= _SAMPLE_BUDGET
    assert calls <= 1 + 1 + 8 + 2 * 24 + 2
    assert caps >= 0
    return samples, caps


class TestGlancingBudget:
    def test_p17_glancing_face_stays_in_budget(self):
        samples, caps = _pin_glancing_budget()
        assert caps in (0, 1)
        assert samples <= _SAMPLE_BUDGET


def _graze_rib_scene(rib_m, scene_cls=CollisionScene):
    """P17 slab plus a perpendicular rib at x = 15 m that the +X ray hits."""
    slab = boxpart(20000 * mm, 1 * mm, 1000 * mm, 'slab')
    rib = boxpart(rib_m * 1000.0 * mm, 100 * mm, 1000 * mm, 'rib')
    T_rib = np.eye(4)
    T_rib[0, 3] = 15.0
    T_rib[1, 3] = -0.050
    return scene_cls.from_bodies([
        (slab, np.eye(4), 'slab'),
        (rib, T_rib, 'rib'),
    ])


def _pin_graze_then_rib(rib_m, scene_cls=CollisionScene):
    """20 m graze along the P17 slab, then a thin rib at 15 m.

    r1 (no cap) stands off in front of the rib (~14.70 m). A fail-open
    cap would spend the budget on the graze and leave displayed at 20 m.
    """
    scene = _graze_rib_scene(rib_m, scene_cls=scene_cls)
    stored = DISTANCE_MAX_M
    cam = OrbitCamera()
    write_pose(cam, CameraPose(
        azimuth=270.0, elevation=0.0, distance=stored,
        target=(0.0, 0.0, 0.50),
    ))
    s0 = scene.samples
    cam.orbit(0.0, 0.0, scene=scene)
    assert cam.distance == stored
    assert scene.samples - s0 <= _SAMPLE_BUDGET
    shown = cam.displayed_distance()
    assert shown < stored
    assert 14.0 < shown < 15.0
    assert sdf_aabb(
        cam.position(),
        (15.0, -0.050, 0.0),
        (15.0 + rib_m, 0.050, 1.0),
    ) > 0.0
    return scene, cam


class TestGrazeThenRib:
    def test_p18_1mm_rib_past_graze_stands_off(self):
        _pin_graze_then_rib(0.001)

    def test_p19_0_1mm_rib_past_graze_stands_off(self):
        _pin_graze_then_rib(0.0001)


class TestBudgetCapMutant:
    """Removing the per-cast cap must fail the glancing-ray budget pin."""

    _OLD = (
        'def _cast_over_budget(used, needed=0) -> bool:\n'
        '    """True when this probe would put the orbit over the P11 sample cap."""\n'
        '    return used + needed + 1 > _SAMPLE_BUDGET\n'
    )
    _NEW = (
        'def _cast_over_budget(used, needed=0) -> bool:\n'
        '    """True when this probe would put the orbit over the P11 sample cap."""\n'
        '    return False\n'
    )

    def test_m8_uncapped_glancing_fails_p17(self):
        module = _load_orbit_source_mutant(
            self._OLD, self._NEW, 'budget_cap')
        try:
            _pin_glancing_budget(scene_cls=module.CollisionScene)
        except AssertionError:
            return
        raise AssertionError(
            'mutant (no sample cap) survived P17')


class TestFailOpenHuntMutant:
    """Dropping leftover interiors on a cap must miss the rib past a graze."""

    _OLD = (
        '    if not unproven or not scene._bodies:\n'
        '        return\n'
    )
    _NEW = (
        '    if not unproven or not scene._bodies:\n'
        '        return\n'
        '    return\n'
    )

    def test_m9_no_hunt_fails_graze_rib(self):
        module = _load_orbit_source_mutant(
            self._OLD, self._NEW, 'fail_open_hunt')
        try:
            _pin_graze_then_rib(0.0001, scene_cls=module.CollisionScene)
        except AssertionError:
            return
        raise AssertionError(
            'mutant (no leftover hunt) survived P19')
