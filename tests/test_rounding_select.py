"""
tests/test_rounding_select.py
=============================
Shared spelling for fillet / chamfer selectors and shell openings.

Pure Python. The helpers store identifiers and map ``edge_N`` →
``side_i`` on a clean polygonal cap without OpenCASCADE.
"""

from __future__ import annotations

import pytest

from kenforma.geometry.rounding_select import (
    draft_face_ids,
    drafted_plane,
    edge_index_to_side,
    parse_edge_identifier,
    parse_pull_direction,
    rounding_edge_ids,
    rounding_face_id,
    selected_side_indices,
    shell_opening_ids,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _box():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='select', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 40 * mm),
            (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(outline, depth=40 * mm, name='Box')
    return part


def test_parse_edge_identifier():
    assert parse_edge_identifier('Box.bottom.edge_0') == ('Box.bottom', 0)
    assert parse_edge_identifier('Box.bottom.edge_12') == ('Box.bottom', 12)
    assert parse_edge_identifier('Box.bottom') is None
    assert parse_edge_identifier('Box.bottom.side_0') is None


def test_a_bare_face_selector_is_whole_face():
    """Older nodes store only selector=; that is still every edge."""
    params = {'selector': 'Box.top', 'radius_si': 0.003}
    assert rounding_face_id(params) == 'Box.top'
    assert selected_side_indices(_box(), params) is None


def test_rounding_face_from_whole_face_and_edges():
    assert rounding_face_id({
        'selector': 'Box.top',
        'selector_kind': 'face',
        'whole_face': True,
    }) == 'Box.top'
    assert rounding_face_id({
        'selector': 'Box.bottom.edge_0',
        'selectors': ['Box.bottom.edge_0', 'Box.bottom.edge_2'],
        'selector_kind': 'edges',
        'whole_face': False,
    }) == 'Box.bottom'


def test_shell_opening_ids_accepts_one_or_many():
    assert shell_opening_ids({}) == ()
    assert shell_opening_ids({'openings': 'Box.top'}) == ('Box.top',)
    assert shell_opening_ids({'openings': ['Box.top', 'Box.bottom']}) == (
        'Box.top', 'Box.bottom',
    )


def test_edge_index_maps_to_a_write_order_side():
    part = _box()
    sides = {edge_index_to_side(part, 'Box.bottom', i) for i in range(4)}
    assert sides == {0, 1, 2, 3}
    selected = selected_side_indices(part, {
        'selectors': ['Box.bottom.edge_0', 'Box.bottom.edge_2'],
        'whole_face': False,
    })
    assert selected is not None
    assert len(selected) == 2
    assert selected_side_indices(part, {
        'selector': 'Box.top',
        'selector_kind': 'face',
        'whole_face': True,
    }) is None


def test_rounding_edge_ids_reads_the_stored_list():
    assert rounding_edge_ids({
        'selectors': ['Box.top.edge_0', 'Box.top.edge_1'],
    }) == ('Box.top.edge_0', 'Box.top.edge_1')
    assert rounding_edge_ids({
        'selector': 'Box.top.edge_3',
    }) == ('Box.top.edge_3',)


def test_draft_face_ids_accepts_one_or_many():
    assert draft_face_ids({}) == ()
    assert draft_face_ids({'faces': 'Box.side_0'}) == ('Box.side_0',)
    assert draft_face_ids({'faces': ['Box.side_0', 'Box.side_1']}) == (
        'Box.side_0', 'Box.side_1',
    )
    assert parse_pull_direction('+Z') == (0.0, 0.0, 1.0)
    assert parse_pull_direction('-X') == (-1.0, 0.0, 0.0)


def test_drafted_plane_shrinks_a_plus_x_face_toward_plus_z():
    import math

    tilted = drafted_plane(
        (0.01, 0.005, 0.005), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0),
        math.radians(5.0), (0.0, 0.0, 0.0),
    )
    assert tilted is not None
    normal, hinge = tilted
    assert hinge[0] == pytest.approx(0.01)
    assert hinge[2] == pytest.approx(0.0)
    x_top = hinge[0] - 0.01 * normal[2] / normal[0]
    assert x_top == pytest.approx(0.01 - 0.01 * math.tan(math.radians(5.0)))


def test_drafted_cylinder_is_the_cone_that_shrinks_along_pull():
    import math

    from kenforma.geometry.rounding_select import drafted_cylinder

    angle = math.radians(5.0)
    predicted = drafted_cylinder(
        (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.010,
        (0.0, 0.0, 1.0), angle, (0.0, 0.0, 0.0),
    )
    assert predicted is not None
    apex, axis, half = predicted
    assert axis == pytest.approx((0.0, 0.0, 1.0))
    assert half == pytest.approx(-angle)
    assert apex[0] == pytest.approx(0.0)
    assert apex[1] == pytest.approx(0.0)
    assert apex[2] == pytest.approx(0.010 / math.tan(angle))


def test_drafted_cylinder_refuses_a_pull_across_the_axis():
    import math

    from kenforma.geometry.rounding_select import drafted_cylinder

    assert drafted_cylinder(
        (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.010,
        (1.0, 0.0, 0.0), math.radians(5.0), (0.0, 0.0, 0.0),
    ) is None
