"""#4422 follow-ups: live operand names are echoed bounded, and the
axis and point operands are pinned.

UXC LOW: knit/replace_face (the call-time bodiless refusal), the
surface_extend target sentences and the surface_trim surface/tool
sentences echoed a live feature name raw, so a long axis name gave a
126-292 character sentence. They now use the same 40-character echo as
a missing name (#4412 UXC LOW). UXC LOW: SURFACE_NOT_FOUND echoed the
part name raw; it is bounded too. OCC LOW-1: a reference axis ('AX')
and a reference point ('PT') are refused at call time by knit and
replace_face, by name and by handle, before a feature name is taken.
"""
from __future__ import annotations

import pytest

from kenforma.part import surfaces as s
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from tests.test_surfaces_extend import _disable_occ, _part, _wall

LONG = 'A' * 80
ECHO = "'" + 'A' * (s.SURFACE_NAME_ECHO_MAX - 1) + "\u2026'"


def _names(part):
    return [node.name for node in part.features]


def _refused(part, call, exc_type):
    knit_next = part._next_auto_name('Knit')
    swap_next = part._next_auto_name('ReplaceFace')
    before = _names(part)
    with pytest.raises(exc_type) as caught:
        call()
    assert _names(part) == before
    assert part._next_auto_name('Knit') == knit_next
    assert part._next_auto_name('ReplaceFace') == swap_next
    return str(caught.value)


def _axis(part, name='AX'):
    return part.reference_axis(
        points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
        name=name)


def _point(part, name='PT'):
    held = {}

    @part.sketch(part.XY_plane, name='arcs')
    def arcs(sk):
        centre = sk.point(12 * mm, 8 * mm, name='C')
        held['arc'] = sk.arc(
            centre, 5 * mm, 0 * degree, 90 * degree, name='A')
        return sk

    arcs()
    return part.reference_point(arc=held['arc'], name=name)


_MAKERS = {'AX': _axis, 'PT': _point}


@pytest.mark.parametrize('operand', ['AX', 'PT'])
@pytest.mark.parametrize('by', ['name', 'handle'])
def test_knit_refuses_an_axis_or_point_at_call_time(operand, by, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    handle = _MAKERS[operand](part)
    target = operand if by == 'name' else handle
    text = _refused(part, lambda: part.knit([wall, target], name='Sewn'),
                    TypeError)
    assert text == s.KNIT_NO_SURFACE.format(name='Sewn', surface=operand)


@pytest.mark.parametrize('operand', ['AX', 'PT'])
@pytest.mark.parametrize('by', ['name', 'handle'])
def test_replace_face_refuses_an_axis_or_point_at_call_time(
        operand, by, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part)
    handle = _MAKERS[operand](part)
    target = operand if by == 'name' else handle
    text = _refused(part, lambda: part.replace_face(
        'Wall.side_0', target, name='Swap'), TypeError)
    assert text == s.REPLACE_NO_SURFACE.format(name='Swap', surface=operand)


@pytest.mark.parametrize('call', ['knit', 'replace_face', 'extend'])
def test_a_long_live_axis_name_is_echoed_bounded(call, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _axis(part, name=LONG)
    calls = {
        'knit': (lambda: part.knit([wall, LONG], name='Sewn'),
                 "'Sewn': knit surface {} is not a surface body."),
        'replace_face': (lambda: part.replace_face(
            'Wall.side_0', LONG, name='Swap'),
            "'Swap': replace_face surface {} is not a surface body."),
        'extend': (lambda: part.surface_extend(
            LONG, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
            "'Ext': surface_extend needs a surface body; {} is a "
            "sketch or reference feature, not a body."),
    }
    fn, want = calls[call]
    text = _refused(part, fn, TypeError)
    assert text == want.format(ECHO)
    assert LONG not in text


def test_a_long_solid_target_name_is_echoed_bounded(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part, name=LONG)
    node = part.get_feature(LONG)
    node.params.pop('body_kind', None)
    node.kind = 'extrude'
    text = _refused(part, lambda: part.surface_extend(
        LONG, [LONG + '.side_0.edge_0'], 5 * mm, name='Ext'), TypeError)
    assert text == ("'Ext': surface_extend needs a surface body; "
                    f"{ECHO} is a solid feature.")


@pytest.mark.parametrize('slot', ['surface', 'tool'])
def test_a_long_trim_operand_name_is_echoed_bounded(slot, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _axis(part, name=LONG)
    target, tool = (LONG, wall) if slot == 'surface' else (wall, LONG)
    text = _refused(part, lambda: part.surface_trim(
        target, tool, keep=(5 * mm, 0 * mm, 5 * mm), name='Trim'),
        ValueError)
    want = (f"'Trim': surface_trim surface {ECHO} is not a surface body."
            if slot == 'surface' else
            f"'Trim': surface_trim tool {ECHO} is not a surface body.")
    assert text == want


def test_a_long_part_name_is_echoed_bounded(monkeypatch):
    _disable_occ(monkeypatch)
    part = Part(name='P' * 200, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())
    wall = _wall(part)
    text = _refused(part, lambda: part.knit([wall, 'nope'], name='Sewn'),
                    ValueError)
    part_echo = "'" + 'P' * (s.SURFACE_NAME_ECHO_MAX - 1) + "\u2026'"
    assert text == f"No feature named 'nope' on part {part_echo}."
    assert len(text) <= 17 + 6 + 10 + s.SURFACE_NAME_ECHO_MAX + 2 + 1


@pytest.mark.parametrize('name', ['AX', 'A' * s.SURFACE_NAME_ECHO_MAX])
def test_a_short_live_name_is_echoed_whole(name, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _axis(part, name=name)
    text = _refused(part, lambda: part.knit([wall, name], name='Sewn'),
                    TypeError)
    assert text == f"'Sewn': knit surface {name!r} is not a surface body."


def test_a_short_part_name_is_echoed_whole(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    text = _refused(part, lambda: part.knit([wall, 'nope'], name='Sewn'),
                    ValueError)
    assert text == "No feature named 'nope' on part 'sheet'."
