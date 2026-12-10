"""
tests/test_measure_distance_witnesses_occ.py
===========================================
Pin Measure distance witness ownership, operand reversal, and millimetres.

``kenforma.geometry.measure.distance`` returns a scalar in millimetres
together with ``point_a`` / ``point_b`` on operands ``a`` / ``b``. Existing
OCC coverage only checks that the norm between those points equals the
scalar, so swapping both witnesses still passes. This file uses two finite
skew edges with an analytically unique interior closest pair, selected by
authored endpoints rather than by minimizing ``distance()``.

OpenCASCADE only. Production ``measure.py`` is not edited.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.measure import distance
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepExtrema  # noqa: F401
        import OCC.Core.BRepGProp  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


# Analytic unique-witness rails in millimetres, origin at (0, 0, 0):
#   X-edge (0, 0, 0) → (20, 0, 0)
#   Y-edge (10, -10, 7) → (10, 10, 7)
# Closest pair: (10, 0, 0) on X and (10, 0, 7) on Y; scalar 7 mm.
_X_START = (0.0, 0.0, 0.0)
_X_END = (20.0, 0.0, 0.0)
_Y_START = (10.0, -10.0, 7.0)
_Y_END = (10.0, 10.0, 7.0)
_WITNESS_X = (10.0, 0.0, 0.0)
_WITNESS_Y = (10.0, 0.0, 7.0)
_GAP_MM = 7.0
_EDGE_SPAN_MM = 20.0
_RAIL_THICK_MM = 2.0
_ABS_TOL = 1e-4
_TRANSLATION_MM = (3.0, 5.0, 11.0)


def _add(point, origin):
    return (point[0] + origin[0], point[1] + origin[1], point[2] + origin[2])


def _qty(value_mm, unit):
    quantity = value_mm * mm
    if unit is mm:
        return quantity
    return quantity.to(unit)


def _approx_point(got, expected):
    assert got == pytest.approx(expected, abs=_ABS_TOL)


def _sorted_ends(start, end):
    left = tuple(float(c) for c in start)
    right = tuple(float(c) for c in end)
    return (left, right) if left <= right else (right, left)


def _ends_match(start, end, expected_start, expected_end, abs_tol=_ABS_TOL):
    got = _sorted_ends(start, end)
    want = _sorted_ends(expected_start, expected_end)
    return (
        math.dist(got[0], want[0]) <= abs_tol
        and math.dist(got[1], want[1]) <= abs_tol
    )


def _on_finite_segment(point, start, end, abs_tol=_ABS_TOL):
    """True when ``point`` lies on the closed segment ``start``–``end``."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dz = end[2] - start[2]
    span2 = dx * dx + dy * dy + dz * dz
    if span2 <= 1e-18:
        return math.dist(point, start) <= abs_tol
    t = (
        (point[0] - start[0]) * dx
        + (point[1] - start[1]) * dy
        + (point[2] - start[2]) * dz
    ) / span2
    if t < -1e-6 or t > 1.0 + 1e-6:
        return False
    closest = (start[0] + t * dx, start[1] + t * dy, start[2] + t * dz)
    return math.dist(point, closest) <= abs_tol


def _param_on_segment(point, start, end):
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dz = end[2] - start[2]
    span2 = dx * dx + dy * dy + dz * dz
    assert span2 > 1e-18
    return (
        (point[0] - start[0]) * dx
        + (point[1] - start[1]) * dy
        + (point[2] - start[2]) * dz
    ) / span2


def _edge_ids_for_segment(part, start, end):
    """Named-edge identifiers whose endpoints match ``start``/``end``.

    Selection is geometric (``NamedEdge.start`` / ``.end``), not by
    minimizing ``distance()``. The same physical edge can appear on two
    faces; every matching identifier is returned, sorted.
    """
    found = []
    seen = set()
    for face in part.named_faces():
        for edge in face.edges:
            if edge.identifier in seen:
                continue
            seen.add(edge.identifier)
            if _ends_match(edge.start, edge.end, start, end):
                found.append(edge.identifier)
    return sorted(found)


def _one_edge_id(part, start, end):
    ids = _edge_ids_for_segment(part, start, end)
    assert ids, (
        f'no named edge has endpoints {start} — {end}; '
        f'saw {len(list(part.named_faces()))} faces'
    )
    identifier = ids[0]
    edge = part.named_edge(identifier)
    assert _ends_match(edge.start, edge.end, start, end)
    assert edge.length == pytest.approx(_EDGE_SPAN_MM, abs=1e-3)
    return identifier


def _skew_rails(origin=(0.0, 0.0, 0.0), *, unit=mm, unit_system=None):
    """Two thin rails whose selected long edges are the analytic skew pair.

    RailX sits on a plane offset by ``origin[2]`` and exposes the X-edge.
    RailY sits 7 mm further along +Z and exposes the Y-edge. Cross-section
    is 2 mm square so those edges exist as named finite boundary edges.
    """
    ox, oy, oz = origin
    if unit_system is None:
        unit_system = UnitSystem('mm' if unit is mm else 'inch', 'degree')
    part = Part(
        name='skew_rails',
        units=unit_system,
        material=Material.steel(),
        registry=ColorRegistry(),
    )
    thick = _qty(_RAIL_THICK_MM, unit)

    @part.sketch(part.offset_plane(part.XY_plane, offset=_qty(oz, unit)))
    def rail_x(sk):
        sk.polyline(
            [
                (_qty(ox, unit), _qty(oy, unit)),
                (_qty(ox + _EDGE_SPAN_MM, unit), _qty(oy, unit)),
                (_qty(ox + _EDGE_SPAN_MM, unit), _qty(oy + _RAIL_THICK_MM, unit)),
                (_qty(ox, unit), _qty(oy + _RAIL_THICK_MM, unit)),
            ],
            name='rail_x_outline',
        )
        return sk

    part.extrude(rail_x, depth=thick, name='RailX')

    @part.sketch(part.offset_plane(part.XY_plane, offset=_qty(oz + _GAP_MM, unit)))
    def rail_y(sk):
        sk.polyline(
            [
                (_qty(ox + 10.0, unit), _qty(oy - 10.0, unit)),
                (_qty(ox + 10.0 + _RAIL_THICK_MM, unit), _qty(oy - 10.0, unit)),
                (_qty(ox + 10.0 + _RAIL_THICK_MM, unit), _qty(oy + 10.0, unit)),
                (_qty(ox + 10.0, unit), _qty(oy + 10.0, unit)),
            ],
            name='rail_y_outline',
        )
        return sk

    part.extrude(rail_y, depth=thick, name='RailY')
    return part


def _touching_block():
    """A 40×20×10 mm block. Adjacent top edges share a vertex (zero gap)."""
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (40 * mm, 0 * mm),
                (40 * mm, 20 * mm),
                (0 * mm, 20 * mm),
            ],
            name='outline',
        )
        return sk

    part.extrude(base, depth=10 * mm, name='Block')
    return part


def _adjacent_top_edges(part):
    """Two top-face edges that share exactly one vertex.

    Chosen from ``NamedEdge`` endpoints, not from ``distance()``.
    """
    edges = list(part.named_face('Block.top').edges)
    assert len(edges) >= 2
    for index, first in enumerate(edges):
        first_ends = {tuple(round(c, 6) for c in first.start),
                      tuple(round(c, 6) for c in first.end)}
        for second in edges[index + 1:]:
            second_ends = {tuple(round(c, 6) for c in second.start),
                           tuple(round(c, 6) for c in second.end)}
            shared = first_ends & second_ends
            if len(shared) == 1:
                return first, second, next(iter(shared))
    raise AssertionError('Block.top has no pair of edges sharing one vertex')


def _assert_unique_pair(got, expected_a, expected_b, edge_a, edge_b):
    """point_a on first edge, point_b on second; scalar matches the pair."""
    assert got.value == pytest.approx(_GAP_MM, abs=_ABS_TOL)
    _approx_point(got.point_a, expected_a)
    _approx_point(got.point_b, expected_b)
    assert _on_finite_segment(got.point_a, edge_a[0], edge_a[1])
    assert _on_finite_segment(got.point_b, edge_b[0], edge_b[1])
    assert not _on_finite_segment(got.point_a, edge_b[0], edge_b[1])
    assert not _on_finite_segment(got.point_b, edge_a[0], edge_a[1])
    t_a = _param_on_segment(got.point_a, edge_a[0], edge_a[1])
    t_b = _param_on_segment(got.point_b, edge_b[0], edge_b[1])
    assert 0.1 < t_a < 0.9
    assert 0.1 < t_b < 0.9
    assert math.dist(got.point_a, got.point_b) == pytest.approx(got.value, abs=_ABS_TOL)
    # A swapped assignment still has the same norm; ownership must not.
    swapped_norm = math.dist(got.point_b, got.point_a)
    assert swapped_norm == pytest.approx(got.value, abs=_ABS_TOL)
    assert got.point_a != pytest.approx(expected_b, abs=_ABS_TOL)
    assert got.point_b != pytest.approx(expected_a, abs=_ABS_TOL)


class TestSkewWitnessOwnership:
    def test_point_a_is_on_the_first_named_edge_and_point_b_on_the_second(self):
        part = _skew_rails()
        x_id = _one_edge_id(part, _X_START, _X_END)
        y_id = _one_edge_id(part, _Y_START, _Y_END)
        got = distance(part, x_id, y_id)
        _assert_unique_pair(
            got, _WITNESS_X, _WITNESS_Y,
            (_X_START, _X_END), (_Y_START, _Y_END),
        )

    def test_reversed_operands_keep_the_scalar_and_exchange_witnesses(self):
        part = _skew_rails()
        x_id = _one_edge_id(part, _X_START, _X_END)
        y_id = _one_edge_id(part, _Y_START, _Y_END)
        forward = distance(part, x_id, y_id)
        reverse = distance(part, y_id, x_id)
        assert reverse.value == pytest.approx(forward.value, abs=_ABS_TOL)
        assert reverse.value == pytest.approx(_GAP_MM, abs=_ABS_TOL)
        _approx_point(forward.point_a, _WITNESS_X)
        _approx_point(forward.point_b, _WITNESS_Y)
        _approx_point(reverse.point_a, _WITNESS_Y)
        _approx_point(reverse.point_b, _WITNESS_X)
        assert _on_finite_segment(reverse.point_a, _Y_START, _Y_END)
        assert _on_finite_segment(reverse.point_b, _X_START, _X_END)
        assert math.dist(reverse.point_a, reverse.point_b) == pytest.approx(
            reverse.value, abs=_ABS_TOL,
        )


class TestTouchingControl:
    def test_meeting_edges_are_zero_gap_without_pinning_a_face_pair(self):
        part = _touching_block()
        first, second, shared = _adjacent_top_edges(part)
        got = distance(part, first.identifier, second.identifier)
        assert got.value == pytest.approx(0.0, abs=_ABS_TOL)
        assert math.dist(got.point_a, got.point_b) == pytest.approx(
            got.value, abs=_ABS_TOL,
        )
        assert _on_finite_segment(got.point_a, first.start, first.end)
        assert _on_finite_segment(got.point_b, second.start, second.end)
        # Shared vertex is the unique closest pair; both witnesses land there.
        # Other equally-valid pairs are not pinned (none exist for this join).
        _approx_point(got.point_a, shared)
        _approx_point(got.point_b, shared)
        reverse = distance(part, second.identifier, first.identifier)
        assert reverse.value == pytest.approx(0.0, abs=_ABS_TOL)
        assert _on_finite_segment(reverse.point_a, second.start, second.end)
        assert _on_finite_segment(reverse.point_b, first.start, first.end)


class TestTranslatedFixture:
    def test_witnesses_translate_and_the_gap_is_unchanged(self):
        origin = _TRANSLATION_MM
        part = _skew_rails(origin)
        x_start, x_end = _add(_X_START, origin), _add(_X_END, origin)
        y_start, y_end = _add(_Y_START, origin), _add(_Y_END, origin)
        expected_a = _add(_WITNESS_X, origin)
        expected_b = _add(_WITNESS_Y, origin)
        x_id = _one_edge_id(part, x_start, x_end)
        y_id = _one_edge_id(part, y_start, y_end)
        got = distance(part, x_id, y_id)
        _assert_unique_pair(
            got, expected_a, expected_b,
            (x_start, x_end), (y_start, y_end),
        )
        reverse = distance(part, y_id, x_id)
        assert reverse.value == pytest.approx(_GAP_MM, abs=_ABS_TOL)
        _approx_point(reverse.point_a, expected_b)
        _approx_point(reverse.point_b, expected_a)


class TestMillimetreResultAcrossUnitSystems:
    def test_mm_and_inch_declarations_both_return_millimetres(self):
        cases = (
            (mm, UnitSystem('mm', 'degree')),
            (inch, UnitSystem('inch', 'degree')),
        )
        for unit, system in cases:
            part = _skew_rails(unit=unit, unit_system=system)
            x_id = _one_edge_id(part, _X_START, _X_END)
            y_id = _one_edge_id(part, _Y_START, _Y_END)
            got = distance(part, x_id, y_id)
            _assert_unique_pair(
                got, _WITNESS_X, _WITNESS_Y,
                (_X_START, _X_END), (_Y_START, _Y_END),
            )
            # A 1000× witness scale (metres vs millimetres) would miss these.
            for coord in (*got.point_a, *got.point_b):
                assert abs(coord) < 50.0
            assert got.value == pytest.approx(_GAP_MM, abs=_ABS_TOL)
            assert got.value != pytest.approx(_GAP_MM * 1000.0, abs=1.0)
            assert got.value != pytest.approx(_GAP_MM / 1000.0, abs=1e-6)
