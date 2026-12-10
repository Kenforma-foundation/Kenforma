"""
tests/test_gpu_edge_pick_occlusion.py
=====================================
Occlusion-aware edge picking. Pure: a synthetic camera and a box.
No display, no OpenCASCADE, no framebuffer.

A pick at a pixel returns an edge only when the edge is visible
there. For each candidate the ray goes through that edge's own
closest projected point, and the edge is kept when its depth along
that ray is not farther than the front surface by more than the
window (one-sided, not ``abs``). The pixel radius is 1 (the 3×3
neighbourhood; pixel ``i`` spans ``[i, i+1)``). The depth tolerance
is 0.1 mm, widened to two pixel footprints (``2 * t * tan(fov/2) /
height`` metres each). A back edge seen through the front face is
not returned. A front-face boundary edge is. A silhouette edge is.
``include_hidden=True`` returns the back edge. Faces must be convex
or triangles. Clicks at +1 px and −1 px across a crease, across a
silhouette with a background face behind it, and on a grazing face
are covered, together with the distance-0 midpoints. A vertex shared
by different curves is a refusal. An edge that crosses the near plane
still picks.
"""

from __future__ import annotations

import ast
import inspect
import math
import re

import pytest

from kenforma.gpu.edge_occlusion import (
    EDGE_PICK_DEPTH_TOLERANCE_M,
    EDGE_PICK_PIXEL_RADIUS,
    edge_depth_window_m,
    pixel_footprint_m,
    project_to_pixel,
)
from kenforma.gpu.edge_pick import pick_edge_at_pixel
from kenforma.gpu.face_pick import camera_ray


SIZE = 0.1
FOV = 45.0
WIDTH = 240
HEIGHT = 240

#: Looking along −Z at the near face. The back edges project through
#: that face.
FACE_ON = dict(
    cam_pos=(0.05, 0.05, 0.45),
    cam_target=(0.05, 0.05, 0.05),
    fov_deg=FOV,
    width=WIDTH,
    height=HEIGHT,
)

#: Three faces in view, so a crease on the near face and a silhouette
#: on the outline are different edges.
THREE_QUARTER = dict(
    cam_pos=(0.32, -0.24, 0.30),
    cam_target=(0.05, 0.05, 0.05),
    fov_deg=FOV,
    width=WIDTH,
    height=HEIGHT,
)


def _cube():
    """Closed box, outward faces, one edge per geometric boundary."""
    corner = {
        (i, j, k): (i * SIZE, j * SIZE, k * SIZE)
        for i in (0, 1) for j in (0, 1) for k in (0, 1)
    }
    specs = (
        ('+x', ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
        ('-x', ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
        ('+y', ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
        ('-y', ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
        ('+z', ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
        ('-z', ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
    )
    faces = []
    by_name = {}
    owners = {}
    points = {}
    for name, keys in specs:
        polygon = [corner[key] for key in keys]
        faces.append(polygon)
        by_name[name] = polygon
        for index in range(4):
            a = keys[index]
            b = keys[(index + 1) % 4]
            key = frozenset((a, b))
            owners.setdefault(key, []).append(name)
            points[key] = (corner[a], corner[b])
    edges = []
    for key, names in owners.items():
        start, end = points[key]
        ident = 'e:' + '+'.join(sorted(names))
        edges.append((ident, start, end, tuple(names)))
    return faces, edges, by_name


def _mid(start, end):
    return (
        (start[0] + end[0]) * 0.5,
        (start[1] + end[1]) * 0.5,
        (start[2] + end[2]) * 0.5,
    )


def _faces_camera(polygon, cam):
    a, b, c = polygon[0], polygon[1], polygon[2]
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    normal = (
        ab[1] * ac[2] - ab[2] * ac[1],
        ab[2] * ac[0] - ab[0] * ac[2],
        ab[0] * ac[1] - ab[1] * ac[0],
    )
    center = (
        sum(point[0] for point in polygon) / len(polygon),
        sum(point[1] for point in polygon) / len(polygon),
        sum(point[2] for point in polygon) / len(polygon),
    )
    toward = (
        cam[0] - center[0],
        cam[1] - center[1],
        cam[2] - center[2],
    )
    return (
        normal[0] * toward[0]
        + normal[1] * toward[1]
        + normal[2] * toward[2]
    ) > 0.0


def _eye_distance(point, cam):
    return math.dist(point, cam)


def _classify(edges, by_name, cam):
    facing = {
        name: _faces_camera(polygon, cam)
        for name, polygon in by_name.items()
    }
    front_names = [name for name, seen in facing.items() if seen]
    nearest = min(
        front_names,
        key=lambda name: _eye_distance(
            _mid(by_name[name][0], by_name[name][2]), cam),
    )
    crease = []
    silhouette = []
    hidden = []
    for ident, start, end, names in edges:
        seen = sum(1 for name in names if facing[name])
        row = (ident, start, end, names)
        if seen == 2:
            crease.append(row)
        elif seen == 1:
            silhouette.append(row)
        else:
            hidden.append(row)
    front_boundary = [
        row for row in crease + silhouette if nearest in row[3]
    ]
    front_crease = [row for row in crease if nearest in row[3]]
    return {
        'nearest': nearest,
        'front_boundary': front_boundary,
        'front_crease': front_crease,
        'silhouette': silhouette,
        'hidden': hidden,
    }


def _depths(reason):
    """Edge depth, front depth, and window parsed from a hidden reason."""
    match = re.search(
        r'edge depth (?P<edge>[-0-9.]+) m, '
        r'front (?P<front>[-0-9.]+) m, '
        r'window (?P<window>[-0-9.]+) m',
        reason,
    )
    assert match, reason
    return (float(match.group('edge')), float(match.group('front')),
            float(match.group('window')))


def _pick_rows(edges):
    return [(ident, start, end) for ident, start, end, _names in edges]


def _at_midpoint(row, faces, edges, camera, **kwargs):
    ident, start, end, _names = row
    pixel = project_to_pixel(_mid(start, end), **camera)
    assert pixel is not None, ident
    found, reason = pick_edge_at_pixel(
        _pick_rows(edges), pixel[0], pixel[1], faces=faces, **camera,
        **kwargs)
    return found, reason


def _across(row, faces, edges, camera, pixels):
    """Click ``pixels`` to one side of the edge, perpendicular to it."""
    ident, start, end, _names = row
    centre = project_to_pixel(_mid(start, end), **camera)
    a = project_to_pixel(start, **camera)
    b = project_to_pixel(end, **camera)
    assert centre is not None and a is not None and b is not None, ident
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    length = math.hypot(dx, dy)
    assert length > 1.0, ident
    nx, ny = -dy / length, dx / length
    found, reason = pick_edge_at_pixel(
        _pick_rows(edges),
        centre[0] + pixels * nx,
        centre[1] + pixels * ny,
        faces=faces, **camera)
    return found, reason


class TestTheStatedWindow:
    """The numbers the docstring and the comparison both use."""

    def test_pixel_radius_is_one(self):
        assert EDGE_PICK_PIXEL_RADIUS == 1

    def test_depth_tolerance_is_a_tenth_of_a_millimetre(self):
        assert EDGE_PICK_DEPTH_TOLERANCE_M == 1.0e-4

    def test_the_window_is_two_footprints_or_the_tolerance(self):
        distance = 0.5
        height = 200
        foot = 2.0 * distance * math.tan(math.radians(FOV * 0.5)) / height
        assert pixel_footprint_m(distance, FOV, height) == pytest.approx(foot)
        assert edge_depth_window_m(distance, FOV, height) == pytest.approx(
            max(EDGE_PICK_DEPTH_TOLERANCE_M, 2.0 * foot))

    def test_the_docstring_states_the_radius_and_the_tolerance(self):
        import kenforma.gpu.edge_occlusion as occlusion
        import kenforma.gpu.edge_pick as edge_pick

        for text in (
            occlusion.__doc__,
            occlusion.pick_edge_at_pixel.__doc__,
            edge_pick.__doc__,
            edge_pick.pick_edge_at_pixel.__doc__,
        ):
            assert '0.1 mm' in text
            assert 'EDGE_PICK_PIXEL_RADIUS' in text
            assert '1' in text
            assert 'tan(fov/2)' in text

    def test_faces_must_be_convex_or_triangles(self):
        import kenforma.gpu.edge_occlusion as occlusion
        import kenforma.gpu.edge_pick as edge_pick

        for text in (
            occlusion.__doc__,
            occlusion.pick_edge_at_pixel.__doc__,
            edge_pick.__doc__,
        ):
            assert 'convex or triangles' in text


class TestThePathStaysPure:
    """No display and no OpenCASCADE. The plain tier runs this file."""

    def test_the_helper_does_not_import_occ_or_gl(self):
        import kenforma.gpu.edge_occlusion as mod

        tree = ast.parse(inspect.getsource(mod))
        banned = ('OCC', 'OpenGL', 'PyQt6', 'expected_edges')
        hits = []
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.append(node.module or '')
                names.extend(alias.name for alias in node.names)
            for name in names:
                if any(token in name for token in banned):
                    hits.append(name)
        assert hits == []


class TestFaceOnBox:
    """A back edge projects through the front face. It does not pick."""

    def test_the_hidden_midpoint_returns_no_edge(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, FACE_ON['cam_pos'])
        hidden = groups['hidden']
        assert hidden, 'face-on view should hide the back edges'
        # The bottom back edge is e:-y+-z. Its midpoint falls on the
        # front face, not on a front edge.
        row = next(item for item in hidden if item[0] == 'e:-y+-z')
        found, reason = _at_midpoint(row, faces, edges, FACE_ON)
        assert found is None
        assert row[0] in reason
        assert 'hidden behind the front surface' in reason
        edge_t, front_t, window = _depths(reason)
        assert edge_t > front_t + window

    def test_include_hidden_returns_that_back_edge(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, FACE_ON['cam_pos'])
        row = next(item for item in groups['hidden'] if item[0] == 'e:-y+-z')
        found, reason = _at_midpoint(
            row, faces, edges, FACE_ON, include_hidden=True)
        assert found == row[0]
        assert reason is None

    def test_a_front_boundary_edge_is_returned(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, FACE_ON['cam_pos'])
        assert groups['nearest'] == '+z'
        row = next(
            item for item in groups['front_boundary'] if item[0] == 'e:+z+-y')
        found, reason = _at_midpoint(row, faces, edges, FACE_ON)
        assert found == row[0]
        assert reason is None

    def test_the_face_interior_names_no_edge(self):
        faces, edges, _by_name = _cube()
        pixel = project_to_pixel((0.05, 0.05, 0.1), **FACE_ON)
        found, reason = pick_edge_at_pixel(
            _pick_rows(edges), pixel[0], pixel[1], faces=faces, **FACE_ON)
        assert found is None
        assert 'no edge projects' in reason


class TestThreeQuarterBox:
    """Crease, silhouette, and hidden edge are three different picks."""

    def _scene(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, THREE_QUARTER['cam_pos'])
        assert groups['front_crease'], groups['nearest']
        assert groups['silhouette']
        assert groups['hidden']
        return faces, edges, groups

    def test_a_front_crease_is_returned(self):
        faces, edges, groups = self._scene()
        row = groups['front_crease'][0]
        found, reason = _at_midpoint(row, faces, edges, THREE_QUARTER)
        assert found == row[0], reason

    def test_a_silhouette_is_returned(self):
        faces, edges, groups = self._scene()
        # An outline edge that is not also a crease of the nearest face.
        row = next(
            item for item in groups['silhouette']
            if groups['nearest'] not in item[3]
        )
        found, reason = _at_midpoint(row, faces, edges, THREE_QUARTER)
        assert found == row[0], reason
        assert found not in {item[0] for item in groups['hidden']}

    def test_a_hidden_edge_seen_through_a_face_is_not_returned(self):
        faces, edges, groups = self._scene()
        rejected = None
        for row in groups['hidden']:
            found, reason = _at_midpoint(row, faces, edges, THREE_QUARTER)
            if found == row[0]:
                pytest.fail(f'hidden edge {row[0]} was returned: {reason}')
            if found is None and row[0] in (reason or ''):
                rejected = row
                break
        assert rejected is not None, 'no hidden edge projected through a face'

    def test_include_hidden_returns_the_back_edge(self):
        faces, edges, groups = self._scene()
        row = None
        for candidate in groups['hidden']:
            found, _reason = _at_midpoint(
                candidate, faces, edges, THREE_QUARTER)
            if found is None:
                row = candidate
                break
        assert row is not None
        found, reason = _at_midpoint(
            row, faces, edges, THREE_QUARTER, include_hidden=True)
        assert found == row[0]
        assert reason is None


class TestTheRayAgreesWithTheProjector:
    """The pixel the test clicks is the ray the depth test uses."""

    def test_a_projected_point_lies_on_camera_ray(self):
        point = (0.05, 0.0, 0.0)
        pixel = project_to_pixel(point, **FACE_ON)
        origin, direction = camera_ray(
            pixel[0], pixel[1], WIDTH, HEIGHT,
            FACE_ON['cam_pos'], FACE_ON['cam_target'], FOV)
        offset = (
            point[0] - float(origin[0]),
            point[1] - float(origin[1]),
            point[2] - float(origin[2]),
        )
        depth = (
            offset[0] * float(direction[0])
            + offset[1] * float(direction[1])
            + offset[2] * float(direction[2])
        )
        nearest = (
            float(origin[0]) + depth * float(direction[0]),
            float(origin[1]) + depth * float(direction[1]),
            float(origin[2]) + depth * float(direction[2]),
        )
        assert math.dist(nearest, point) < 1.0e-9


class TestClicksOnePixelOffTheEdge:
    """The neighbourhood, not only a click on the projected midpoint.

    Each scene is clicked at screen distance 0 and at +1 px and −1 px
    across the edge. The depth test uses the ray through the edge.
    """

    def test_a_front_crease_one_pixel_either_side(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, THREE_QUARTER['cam_pos'])
        row = groups['front_crease'][0]
        for pixels in (0.0, 1.0, -1.0):
            found, reason = _across(row, faces, edges, THREE_QUARTER, pixels)
            assert found == row[0], (pixels, reason)

    def test_a_silhouette_over_a_background_one_pixel_either_side(self):
        faces, edges, by_name = _cube()
        # A far face behind the box, so a click just outside the
        # outline used to read that face as the front surface.
        background = (
            (-1.0, -1.0, -0.5),
            (1.0, -1.0, -0.5),
            (1.0, 1.0, -0.5),
            (-1.0, 1.0, -0.5),
        )
        faces = faces + [background]
        groups = _classify(edges, by_name, FACE_ON['cam_pos'])
        row = next(
            item for item in groups['silhouette'] if item[0] == 'e:+x++z')
        for pixels in (0.0, 1.0, -1.0):
            found, reason = _across(row, faces, edges, FACE_ON, pixels)
            assert found == row[0], (pixels, reason)

    def test_a_grazing_crease_one_pixel_either_side(self):
        faces, edges, by_name = _cube()
        # +x is 5 degrees off edge-on. A one-pixel step onto that face
        # changes depth by more than any fixed footprint count.
        gamma = math.radians(5.0)
        distance = 0.40
        look = (0.1, 0.05, 0.1)
        view = (-math.sin(gamma), 0.0, -math.cos(gamma))
        cam = tuple(look[i] - view[i] * distance for i in range(3))
        length = math.sqrt(sum(
            (look[i] - cam[i]) ** 2 for i in range(3)))
        along = tuple((look[i] - cam[i]) / length for i in range(3))
        angle = math.degrees(math.asin(min(1.0, abs(along[0]))))
        assert angle == pytest.approx(5.0, abs=0.05)
        camera = dict(
            cam_pos=cam, cam_target=look, fov_deg=FOV,
            width=WIDTH, height=HEIGHT)
        groups = _classify(edges, by_name, cam)
        row = next(
            item for item in groups['front_crease'] if item[0] == 'e:+x++z')
        for pixels in (0.0, 1.0, -1.0):
            found, reason = _across(row, faces, edges, camera, pixels)
            assert found == row[0], (pixels, reason)


class TestACornerIsARefusal:
    """Two different curves within a quarter pixel are not a coin toss."""

    def test_three_edges_at_a_vertex_are_ambiguous(self):
        faces, edges, _by_name = _cube()
        corner = (SIZE, SIZE, SIZE)
        pixel = project_to_pixel(corner, **FACE_ON)
        found, reason = pick_edge_at_pixel(
            _pick_rows(edges), pixel[0], pixel[1], faces=faces, **FACE_ON)
        assert found is None
        assert reason.startswith('ambiguous:')
        for name in ('e:+x++y', 'e:+x++z', 'e:+y++z'):
            assert name in reason

    def test_two_names_for_one_curve_take_the_first(self):
        faces, edges, by_name = _cube()
        groups = _classify(edges, by_name, FACE_ON['cam_pos'])
        row = next(
            item for item in groups['front_boundary'] if item[0] == 'e:+z+-y')
        _ident, start, end, _names = row
        named = [
            ('face_b.edge_0', start, end),
            ('face_a.edge_0', start, end),
        ]
        pixel = project_to_pixel(_mid(start, end), **FACE_ON)
        found, reason = pick_edge_at_pixel(
            named, pixel[0], pixel[1], faces=faces, **FACE_ON)
        assert found == 'face_a.edge_0'
        assert reason is None


class TestNearPlaneClip:
    """An endpoint behind the eye does not drop the visible span."""

    def test_an_edge_crossing_the_near_plane_is_pickable(self):
        camera = dict(
            cam_pos=(0.0, 0.0, 1.0),
            cam_target=(0.0, 0.0, 0.0),
            fov_deg=FOV,
            width=200,
            height=200,
        )
        # One end behind the eye (z > 1), one end on a front triangle.
        start = (0.0, -0.2, 1.5)
        end = (0.0, 0.1, 0.4)
        assert project_to_pixel(start, **camera) is None
        assert project_to_pixel(end, **camera) is not None
        face = (
            (0.0, 0.1, 0.4),
            (0.25, -0.05, 0.4),
            (-0.25, -0.05, 0.4),
        )
        pixel = project_to_pixel(end, **camera)
        found, reason = pick_edge_at_pixel(
            [('cross', start, end)], pixel[0], pixel[1],
            faces=[face], **camera)
        assert found == 'cross', reason

        behind = [('gone', (0.0, 0.0, 1.2), (0.0, 0.1, 1.4))]
        missed, why = pick_edge_at_pixel(
            behind, pixel[0], pixel[1], faces=[face], **camera)
        assert missed is None
        assert 'no edge projects' in why
