"""
tests/test_ui_sketch_overlay_screen_pins.py
==========================================
#3037: sketch-overlay screen projection matches the solid.

The coffee_mug ``finger_hole`` circle is on XZ at the handle bore.
The solid is at world ``(0.05715, 0.0, 0.0508)`` m. The overlay
lift already produces that point (#2962). The remaining bug was
world-to-screen: ``_build_projection`` used a classic
``tan(fov/2) → NDC ±1`` frustum, while the SDF shader uses
``uv.y ∈ ±0.5``. In Front view that painted the overlay at half
the hole's screen radius — on the body wall, not over the handle.

These pins project the sketch-lifted centre through the overlay
MVP and the hard-coded hole/profile centre through
``project_world_qt`` (the shader / triad projector). They must
coincide. No Qt, no display, no skip, no xfail. Front view, one
check per principal plane.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from kenforma.color import ColorRegistry
from kenforma.geometry.sketch_frame import sketch_frame_for_node
from kenforma.gpu.projection import project_world_qt
from kenforma.part import Material, Part
from kenforma.ui.gl.camera import OrbitCamera, screen_up
from kenforma.ui.sketch_draw import world_from_uv
from kenforma.ui.sketch_overlay import _build_projection, _project
from kenforma.ui.viewcube import apply_named_view
from kenforma.units import UnitSystem, execute_kenforma_source, mm

W, H = 800, 600
PIXEL_TOL = 2
REPO = Path(__file__).resolve().parents[1]
MUG = REPO / 'examples' / 'coffee_mug.kenforma'

# Hard-coded world oracles (SI metres). Not from sketch_frame_for_node.
# coffee_mug: F_X = 2.25 in, F_Z = 2.00 in, XZ at y = 0.
FINGER_HOLE_WORLD = (0.05715, 0.0, 0.0508)
# Constructed XY circle at (20 mm, 10 mm) on z = 0.
XY_HOLE_WORLD = (0.020, 0.010, 0.0)
# Constructed YZ circle at (20 mm, 10 mm) on x = 0.
YZ_HOLE_WORLD = (0.0, 0.020, 0.010)

# Front look sits on −Y. Target the mug axis at the hole's Z so the
# bore is a horizontal offset from the screen centre. A target on the
# hole itself would map both projectors to the centre and hide the
# frustum bug.
FRONT_TARGET = (0.0, 0.0, 0.0508)
FRONT_DISTANCE = 0.25


def _front_camera(target=FRONT_TARGET, distance=FRONT_DISTANCE, fov=45.0):
    cam = OrbitCamera()
    assert apply_named_view(cam, 'front') is True
    cam.target = np.asarray(target, dtype=np.float64)
    cam.distance = float(distance)
    cam.fov = float(fov)
    return cam


def _feat(part, name):
    for feat in part.features:
        if feat.name == name:
            return feat
    raise AssertionError(f'no feature {name!r}')


def _circle_uv(feat):
    sketch = feat.params.get('sketch')
    circles = getattr(sketch, '_circles', None) or {}
    if not circles:
        raise AssertionError(f'{feat.name!r} has no circle')
    circ = next(iter(circles.values()))
    return float(circ.center.x), float(circ.center.y)


def _overlay_screen(world, camera):
    return _project(
        np.asarray(world, dtype=np.float64),
        _build_projection(camera, W, H),
        W, H,
    )


def _solid_screen(world, camera):
    return project_world_qt(
        world, W, H,
        camera.position(), camera.target, camera.fov,
        screen_up(camera),
    )


def _lifted_centre(feat):
    """Overlay lift: the same ``world_from_uv`` ``_draw_sketch_entities`` uses."""
    frame = sketch_frame_for_node(feat)
    assert frame is not None, feat.name
    u, v = _circle_uv(feat)
    return world_from_uv(frame, u, v)


def _assert_centres_coincide(sketch_world, solid_world, camera, label):
    overlay_px = _overlay_screen(sketch_world, camera)
    solid_px = _solid_screen(solid_world, camera)
    assert overlay_px is not None, f'{label}: overlay dropped the sketch centre'
    assert solid_px is not None, f'{label}: shader dropped the solid centre'
    dx = overlay_px[0] - solid_px[0]
    dy = overlay_px[1] - solid_px[1]
    assert abs(dx) <= PIXEL_TOL and abs(dy) <= PIXEL_TOL, (
        f'{label}: overlay {overlay_px} vs solid {solid_px} '
        f'(Δ={dx:.1f},{dy:.1f} px; tol {PIXEL_TOL})'
    )


def _mug_part():
    return execute_kenforma_source(MUG.read_text(encoding='utf-8'))['part']


def _circle_part(plane_name, sketch_name, u_mm, v_mm):
    part = Part(
        name=f'{plane_name}_pin',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    plane = {'XY': part.XY_plane, 'XZ': part.XZ_plane, 'YZ': part.YZ_plane}[
        plane_name]
    u = float(u_mm) * mm
    v = float(v_mm) * mm
    r = 3.0 * mm

    @part.sketch(plane, name=sketch_name)
    def hole(sk):
        c = sk.point(u, v, name='hole_center')
        sk.circle(c, r, name='hole')
        return sk

    hole()
    return part


def test_mug_finger_hole_overlay_matches_hole_centre_in_front_view():
    """XZ: coffee_mug finger_hole centre vs the handle bore, Front view."""
    part = _mug_part()
    feat = _feat(part, 'finger_hole')
    lifted = _lifted_centre(feat)
    assert lifted == FINGER_HOLE_WORLD
    camera = _front_camera()
    _assert_centres_coincide(lifted, FINGER_HOLE_WORLD, camera, 'finger_hole')


def test_xy_plane_sketch_centre_matches_solid_in_front_view():
    """XY: constructed circle centre vs its world point, Front view."""
    part = _circle_part('XY', 'xy_hole', 20.0, 10.0)
    feat = _feat(part, 'xy_hole')
    lifted = _lifted_centre(feat)
    assert lifted == XY_HOLE_WORLD
    camera = _front_camera(target=(0.0, 0.0, 0.0), distance=0.20)
    _assert_centres_coincide(lifted, XY_HOLE_WORLD, camera, 'xy_hole')


def test_yz_plane_sketch_centre_matches_solid_in_front_view():
    """YZ: constructed circle centre vs its world point, Front view."""
    part = _circle_part('YZ', 'yz_hole', 20.0, 10.0)
    feat = _feat(part, 'yz_hole')
    lifted = _lifted_centre(feat)
    assert lifted == YZ_HOLE_WORLD
    camera = _front_camera(target=(0.0, 0.0, 0.0), distance=0.20)
    _assert_centres_coincide(lifted, YZ_HOLE_WORLD, camera, 'yz_hole')
