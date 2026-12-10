"""A surface operand that is not a feature is refused by what it is.

#4386 OCC LOW-2: resolve_surface_name turned a missing name into ''
(after #4387, face_stem(None)). surface_extend then said "'' is a
solid feature", surface_trim said "'' is not a surface body", and
replace_face registered a feature whose surface was ''.
It is a ValueError, like the other surface refusals, so str() is
the sentence (a KeyError would quote it again).
"""
from __future__ import annotations

import pytest

from kenforma.part import surfaces as s
from kenforma.units import inch, mm
from tests.test_surfaces_extend import (
    _assert_refused_before_naming, _disable_occ, _part, _wall,
)

MESSAGE = "No feature named 'Nope' on part {part!r}."


def _calls(part, wall):
    return {
        'extend': lambda: part.surface_extend(
            'Nope', ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        'trim_target': lambda: part.surface_trim(
            'Nope', wall, keep=(0 * mm, 0 * mm, 0 * mm), name='Trim'),
        'trim_tool': lambda: part.surface_trim(
            wall, 'Nope', keep=(0 * mm, 0 * mm, 0 * mm), name='Trim'),
        'knit': lambda: part.knit([wall, 'Nope'], name='Knit'),
        'replace_face': lambda: part.replace_face(
            'Wall.side_0', 'Nope', name='Swap'),
    }


@pytest.mark.parametrize('call', [
    'extend', 'trim_target', 'trim_tool', 'knit', 'replace_face'])
def test_a_missing_surface_name_is_refused_by_name(call, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    before = [f.name for f in part._features]
    with pytest.raises(ValueError) as info:
        _calls(part, wall)[call]()
    assert str(info.value) == MESSAGE.format(part=part.name)
    assert [f.name for f in part._features] == before


def test_the_sentence_is_published():
    assert s.SURFACE_NOT_FOUND == (
        "No feature named {surface!r} on part {part!r}.")


def test_a_live_name_still_resolves(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part)
    assert s.resolve_surface_name(part, 'Wall') == 'Wall'


@pytest.mark.parametrize('name', ['XY_plane', 'Z'])
def test_a_reserved_plane_or_axis_name_is_called_a_reference(name):
    # #4399 OCC MED-1: these read "'' is a solid feature" before.
    part = _part()
    _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            name, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        TypeError,
        f"{name!r} is a reference plane, axis, point or coordinate "
        f"system. Pick a surface body.")


def test_an_offset_plane_handle_is_not_called_stale():
    # #4399 OCC LOW-2: a fresh plane handle said "feature handle is
    # stale". An offset of XY_plane is in no store, so the handle
    # itself says it is a plane.
    part = _part()
    wall = _wall(part)
    plane = part.offset_plane(part.XY_plane, 5 * mm, name='Pl')
    _assert_refused_before_naming(
        part,
        lambda: part.surface_trim(
            plane, wall, keep=(0 * mm, 0 * mm, 0 * mm), name='Trim'),
        TypeError,
        "'Pl' is a reference plane, axis, point or coordinate system. "
        "Pick a surface body.")


def test_a_reference_axis_handle_gets_the_feature_sentence():
    part = _part()
    _wall(part)
    axis = part.reference_axis(
        points=[(0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)],
        name='Ax')
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            axis, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        TypeError,
        "'Ext': surface_extend needs a surface body; 'Ax' is a sketch or "
        "reference feature, not a body.")


@pytest.mark.parametrize('distance, typed', [
    (0 * mm, '0 mm'), (-1 * mm, '-1 mm'), (0 * inch, '0 in')])
def test_a_nonpositive_distance_is_echoed(distance, typed):
    # #4386 UXC LOW: the refusal now names the refused value as typed.
    part = _part()
    wall = _wall(part)
    _assert_refused_before_naming(
        part,
        lambda: part.surface_extend(
            wall, ['Wall.side_0.edge_0'], distance, name='Ext'),
        ValueError,
        "Part.surface_extend(distance=...) must be a positive length, "
        f"got {typed}.")


def test_the_reference_sentence_is_published():
    assert s.SURFACE_IS_REFERENCE == (
        "{surface!r} is a reference plane, axis, point or coordinate "
        "system. Pick a surface body.")


def test_a_named_datum_plane_is_called_a_reference():
    # A datum plane is in the part's plane store, not its feature list.
    part = _part()
    wall = _wall(part)
    part.plane_through_points(
        (0 * mm, 0 * mm, 0 * mm), (10 * mm, 0 * mm, 0 * mm),
        (0 * mm, 10 * mm, 0 * mm), name='Tp')
    _assert_refused_before_naming(
        part,
        lambda: part.knit([wall, 'Tp'], name='Knit'),
        TypeError,
        "'Tp' is a reference plane, axis, point or coordinate system. "
        "Pick a surface body.")
