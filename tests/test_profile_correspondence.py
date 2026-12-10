"""Plain-tier proofs for the shared profile-correspondence helper.

No OCC. Reordering sketch-line creation must not move the start point.
"""

import ast
import inspect
import math
import typing

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchLine, SketchPlane
from kenforma.sketch.profile_correspondence import (
    CircleProfile,
    CorrespondenceError,
    EllipseProfile,
    VertexLoop,
    centroid_shift,
    circle_point,
    deterministic_start_point,
    ellipse_point,
    section_winding,
)
from kenforma.units import UnitSystem, degree, meter

_SQUARE = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))


def _sketch(name):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length=meter, angle=degree),
        registry=ColorRegistry(),
        name=name,
    )


def _square_from_corner(corner, clockwise):
    """One unit square, lines created as a cycle from ``corner``."""
    order = _SQUARE[corner:] + _SQUARE[:corner]
    if clockwise:
        order = (order[0],) + tuple(reversed(order[1:]))
    sketch = _sketch(f'square-{corner}-{clockwise}')
    points = [
        sketch.point(x * meter, y * meter, name=f'P{i}')
        for i, (x, y) in enumerate(order)
    ]
    for i, start in enumerate(points):
        sketch.line(start, points[(i + 1) % len(points)], name=f'L{i}')
    lines = [entity for entity in sketch.entities if isinstance(entity, SketchLine)]
    return tuple((line.start.x, line.start.y) for line in lines)


def test_reordering_line_creation_keeps_the_start_point():
    starts = {
        deterministic_start_point(_square_from_corner(corner, clockwise))
        for corner in range(4)
        for clockwise in (False, True)
    }
    assert starts == {(0.0, 0.0)}
    assert deterministic_start_point(VertexLoop(_SQUARE)) == (0.0, 0.0)
    assert deterministic_start_point(list(reversed(_SQUARE))) == (0.0, 0.0)


def test_circle_start_and_parametrisation():
    def profile(distractor_first):
        sketch = _sketch(f'circle-{distractor_first}')
        if distractor_first:
            sketch.point(9.0 * meter, 9.0 * meter, name='distractor')
        centre = sketch.point(1.0 * meter, 2.0 * meter, name='C')
        circle = sketch.circle(centre, 0.5 * meter, name='circ')
        if not distractor_first:
            sketch.point(9.0 * meter, 9.0 * meter, name='distractor')
        return CircleProfile(
            centre=(circle.center.x, circle.center.y),
            normal=(0.0, 0.0, 1.0),
            radius=circle.radius,
        )

    first = profile(True)
    second = profile(False)
    assert deterministic_start_point(first) == deterministic_start_point(second)
    assert deterministic_start_point(first) == (1.5, 2.0)
    assert circle_point(first, 0.0) == (1.5, 2.0)
    assert circle_point(first, math.pi / 2.0) == pytest.approx((1.0, 2.5))

    vertical = CircleProfile(
        centre=(0.0, 0.0, 0.0),
        normal=(1.0, 0.0, 0.0),
        radius=2.0,
    )
    assert deterministic_start_point(vertical) == pytest.approx((0.0, 2.0, 0.0))
    assert circle_point(vertical, math.pi / 2.0) == pytest.approx((0.0, 0.0, 2.0))


def test_ellipse_start_is_the_major_axis_end():
    profile = EllipseProfile(
        centre=(1.0, 2.0),
        normal=(0.0, 0.0, 1.0),
        major=4.0,
        minor=1.0,
        rotation=0.0,
    )
    assert deterministic_start_point(profile) == (5.0, 2.0)
    assert ellipse_point(profile, 0.0) == (5.0, 2.0)
    assert ellipse_point(profile, math.pi / 2.0) == pytest.approx((1.0, 3.0))
    assert ellipse_point(profile, math.pi) == pytest.approx((-3.0, 2.0))

    turned = EllipseProfile(
        centre=(0.0, 0.0),
        normal=(0.0, 0.0, 1.0),
        major=3.0,
        minor=1.0,
        rotation=math.pi / 2.0,
    )
    assert deterministic_start_point(turned) == pytest.approx((0.0, 3.0))
    assert ellipse_point(turned, math.pi / 2.0) == pytest.approx((-1.0, 0.0))


def test_cycled_square_restarts_and_a_ninety_degree_twist_does_not():
    square = list(_SQUARE)
    cycled = [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)]
    assert centroid_shift(cycled, square) == 3

    centre = (1.0, 0.5)
    rect = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0)]
    rotated = [
        (
            centre[0] - (y - centre[1]),
            centre[1] + (x - centre[0]),
        )
        for x, y in rect
    ]
    assert centroid_shift(rotated, rect) is None


def _rotate_square(degrees):
    phi = math.radians(degrees)
    cos_p = math.cos(phi)
    sin_p = math.sin(phi)
    cx = sum(point[0] for point in _SQUARE) / 4.0
    cy = sum(point[1] for point in _SQUARE) / 4.0
    rotated = []
    for x, y in _SQUARE:
        dx, dy = x - cx, y - cy
        rotated.append((cx + cos_p * dx - sin_p * dy, cy + sin_p * dx + cos_p * dy))
    return rotated


def test_half_pitch_stays_and_three_quarter_pitch_restarts():
    square = list(_SQUARE)
    for degrees in (45.0, 46.0, 60.0, 45.000001):
        assert centroid_shift(_rotate_square(degrees), square) is None
    assert centroid_shift(_rotate_square(67.5), square) == 3


def _tie_section():
    """Four vertices whose centroid is the origin, at 80°, 5°, −5°, 180°."""
    angles = (80.0, 5.0, -5.0, 180.0)
    dirs = [
        (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
        for angle in angles
    ]
    sin5 = math.sin(math.radians(5.0))
    sin80 = math.sin(math.radians(80.0))
    cos5 = math.cos(math.radians(5.0))
    cos80 = math.cos(math.radians(80.0))
    radii = (
        sin5,
        sin5,
        sin80 + sin5,
        sin5 * cos80 + (sin80 + 2.0 * sin5) * cos5,
    )
    return [(radii[i] * dirs[i][0], radii[i] * dirs[i][1]) for i in range(4)]


def test_a_tie_inside_the_gate_is_ambiguous_index():
    reference = [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)]
    with pytest.raises(CorrespondenceError) as excinfo:
        centroid_shift(_tie_section(), reference)
    assert str(excinfo.value) == 'ambiguous index'


def test_the_two_caller_signatures():
    start = inspect.signature(deterministic_start_point)
    shift = inspect.signature(centroid_shift)
    assert list(start.parameters) == ['profile']
    assert list(shift.parameters) == ['section', 'reference']
    assert typing.get_type_hints(deterministic_start_point)['return'] == tuple[float, ...]
    assert typing.get_type_hints(centroid_shift)['return'] == int | None
    assert isinstance(deterministic_start_point(_SQUARE), tuple)
    assert centroid_shift(_SQUARE, _SQUARE) is None


def test_the_helper_does_not_import_occ():
    import kenforma.sketch.profile_correspondence as helper

    tree = ast.parse(inspect.getsource(helper))
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            hits.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            hits.append(node.module or '')
            hits.extend(alias.name for alias in node.names)
    banned = [
        name for name in hits
        if 'OCC' in name or 'OCP' in name or name.startswith('kenforma.export')
        or name == 'FeatureBuildError'
    ]
    assert banned == []


def _diamond():
    return ((10.0, 0.0), (0.0, 10.0), (-10.0, 0.0), (0.0, -10.0))


def _hexagon_vertex_on_plus_x(radius=10.0):
    return tuple(
        (radius * math.cos(math.radians(60.0 * i)),
         radius * math.sin(math.radians(60.0 * i)))
        for i in range(6)
    )


def _square_on_45_degree_plane(half=10.0):
    """A square whose Newell normal is proportional to ``(1, −1, 0)``."""
    axis = 1.0 / math.sqrt(2.0)
    e1 = (axis, axis, 0.0)
    e2 = (0.0, 0.0, 1.0)
    corners = ((1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0), (1.0, -1.0))
    return tuple(
        (
            half * (sx * e1[0] + sy * e2[0]),
            half * (sx * e1[1] + sy * e2[1]),
            half * (sx * e1[2] + sy * e2[2]),
        )
        for sx, sy in corners
    )


def _nearest_index(point, originals):
    def distance(index):
        original = originals[index]
        return sum(
            (float(point[i]) - float(original[i])) ** 2
            for i in range(len(original))
        )
    return min(range(len(originals)), key=distance)


def _noise_points(points, amplitude, rng):
    noisy = []
    for point in points:
        noisy.append(tuple(
            float(coord) + float(rng.uniform(-amplitude, amplitude))
            for coord in point
        ))
    return noisy


def test_start_point_is_stable_under_coordinate_noise():
    """1e-15 and 1e-12 noise, 200 trials, one fixed seed per case.

    The diamond's clean start is ``(0, −10)``, not the vertex on ``−û``.
    The hexagon has a vertex on +X; its clean start is the vertex at
    240°. The 45° square and the ellipse (major 3, rotation 30°, normal
    proportional to ``(1, −1, 0)``) stay on the frame whose dominant
    axis is the lowest tied index, so the ellipse start has ``z > 0``.
    """
    import numpy as np

    diamond = _diamond()
    hexagon = _hexagon_vertex_on_plus_x()
    tilted = _square_on_45_degree_plane()
    assert deterministic_start_point(diamond) == (0.0, -10.0)
    assert _nearest_index(deterministic_start_point(hexagon), hexagon) == 4
    clean_tilted = deterministic_start_point(tilted)
    assert _nearest_index(clean_tilted, tilted) == 2

    normal = (1.0, -1.0, 0.0)
    ellipse = EllipseProfile(
        centre=(0.0, 0.0, 0.0),
        normal=normal,
        major=3.0,
        minor=1.0,
        rotation=math.radians(30.0),
    )
    clean_ellipse = deterministic_start_point(ellipse)
    assert clean_ellipse[2] == pytest.approx(1.5)
    opposite = tuple(-coord for coord in clean_ellipse)

    cases = (
        ('diamond', diamond),
        ('hexagon', hexagon),
        ('plane45', tilted),
    )
    for amplitude in (1e-15, 1e-12):
        for name, originals in cases:
            rng = np.random.default_rng(20260926)
            expected = _nearest_index(
                deterministic_start_point(originals), originals,
            )
            for _trial in range(200):
                noisy = _noise_points(originals, amplitude, rng)
                got = deterministic_start_point(noisy)
                assert _nearest_index(got, originals) == expected, name
        rng = np.random.default_rng(20260926)
        for _trial in range(200):
            bumped = tuple(
                normal[i] + float(rng.uniform(-amplitude, amplitude))
                for i in range(3)
            )
            profile = EllipseProfile(
                centre=(0.0, 0.0, 0.0),
                normal=bumped,
                major=3.0,
                minor=1.0,
                rotation=math.radians(30.0),
            )
            got = deterministic_start_point(profile)
            assert got[2] > 0.0
            assert got == pytest.approx(clean_ellipse, abs=1e-6)
            assert math.dist(got, opposite) > 1.0


def test_candidates_exactly_tol_apart_tie_on_authored_index():
    """Two vertices whose folded angles differ by exactly ``tol`` tie.

    ``tol = 1e-9 ×`` the loop's bounding-box diagonal. The arc length
    is that angle gap times the radius from the centroid. The lower
    authored index wins, including when it is not the smaller angle.
    A gap one ulp past ``tol`` keeps the smaller angle.
    """
    radius = 1.0
    # Opposite pairs keep the centroid at the origin. The y extent is
    # ``2 R sin(delta)`` and the x extent is ``2 R``, so the diagonal
    # (and therefore ``tol``) depends on ``delta``. Solve
    # ``R · delta = 1e-9 · diagonal(delta)``.
    delta = 2e-9
    for _ in range(8):
        diagonal = 2.0 * radius * math.sqrt(1.0 + math.sin(delta) ** 2)
        delta = 1e-9 * diagonal / radius
    # Vertex 0 is at angle 0. Vertex 1 is exactly ``tol`` ahead of it
    # (the smaller angle). Vertex 2 and 3 are the opposite pair.
    points = (
        (radius, 0.0),
        (radius * math.cos(-delta), radius * math.sin(-delta)),
        (-radius, 0.0),
        (-radius * math.cos(-delta), -radius * math.sin(-delta)),
    )
    assert deterministic_start_point(points) == pytest.approx(points[0])

    past = math.nextafter(delta, 1.0)
    wider = (
        (radius, 0.0),
        (radius * math.cos(-past), radius * math.sin(-past)),
        (-radius, 0.0),
        (-radius * math.cos(-past), -radius * math.sin(-past)),
    )
    assert deterministic_start_point(wider) == pytest.approx(wider[1])


def test_section_winding_owns_the_reverse():
    """One function decides the sign and applies ``[s0] + reversed(rest)``.

    A full ``s[::-1]`` of a matched square comes back reversed, and
    ``centroid_shift`` then restarts at index 1. A unit Newell dot
    below ``0.1``, and a vertex more than ``1e-9`` m off the plane,
    both raise ``winding is not defined``.
    """
    root = ((5.0, -5.0, 0.0), (5.0, 5.0, 0.0),
            (-5.0, 5.0, 0.0), (-5.0, -5.0, 0.0))
    tip = ((4.0, -4.0, 12.0), (4.0, 4.0, 12.0),
           (-4.0, 4.0, 12.0), (-4.0, -4.0, 12.0))
    same, flipped = section_winding(tip, root)
    assert flipped is False
    assert same == tip
    assert centroid_shift(same, root) is None

    reversed_tip = tuple(reversed(tip))
    aligned, did_reverse = section_winding(reversed_tip, root)
    assert did_reverse is True
    assert aligned == (reversed_tip[0],) + tuple(reversed(reversed_tip[1:]))
    assert centroid_shift(aligned, root) == 1

    perpendicular = (
        (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 1.0), (0.0, 0.0, 1.0),
    )
    with pytest.raises(CorrespondenceError) as excinfo:
        section_winding(perpendicular, root)
    assert str(excinfo.value) == 'winding is not defined'

    off_plane = (
        (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 1e-6),
    )
    with pytest.raises(CorrespondenceError) as excinfo:
        section_winding(off_plane, root)
    assert str(excinfo.value) == 'winding is not defined'
