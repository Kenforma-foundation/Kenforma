"""#4412 follow-ups: surface operand refusals name the fix and stay short.

UXC MED/NIT: the reference sentence names a coordinate system and the
fix ("Pick a surface body."). UXC LOW: a missing operand name is echoed
bounded, like the #4402 scale echo. OCC LOW-1: a fresh CoordinateSystem
handle is refused as a reference feature, never called stale. OCC
LOW-2: knit and replace_face refuse a sketch, axis or coordinate system
operand at call time, before a feature name is taken. UXC NIT: the
extend distance echo uses the MICRO SIGN U+00B5, not pint's U+03BC.
"""
from __future__ import annotations

import pytest

from kenforma.part import surfaces as s
from kenforma.units import mm, um
from tests.test_surfaces_extend import _disable_occ, _part, _wall


def _names(part):
    return [node.name for node in part.features]


def _refused(part, call, exc_type, prefix):
    knit_next = part._next_auto_name('Knit')
    swap_next = part._next_auto_name('ReplaceFace')
    before = _names(part)
    with pytest.raises(exc_type) as caught:
        call()
    assert _names(part) == before
    assert part._next_auto_name('Knit') == knit_next
    assert part._next_auto_name('ReplaceFace') == swap_next
    return str(caught.value)


def _csys(part):
    return part.coordinate_system(
        (0 * mm, 0 * mm, 0 * mm), z_axis=part.axis.Z, name='CS')


def test_the_reference_sentence_names_csys_and_the_fix():
    assert s.SURFACE_IS_REFERENCE.format(surface='XY_plane') == (
        "'XY_plane' is a reference plane, axis, point or coordinate "
        "system. Pick a surface body.")


@pytest.mark.parametrize('call', ['extend', 'knit', 'replace_face'])
def test_a_long_missing_name_is_echoed_bounded(call, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    long_name = 'x' * 300
    calls = {
        'extend': lambda: part.surface_extend(
            long_name, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'),
        'knit': lambda: part.knit([wall, long_name], name='Knit'),
        'replace_face': lambda: part.replace_face(
            'Wall.side_0', long_name, name='Swap'),
    }
    text = _refused(part, calls[call], ValueError, None)
    echo = "'" + 'x' * (s.SURFACE_NAME_ECHO_MAX - 1) + "\u2026'"
    assert text == f"No feature named {echo} on part 'sheet'."
    assert len(text) <= 17 + s.SURFACE_NAME_ECHO_MAX + 2 + 17


def test_a_short_missing_name_is_echoed_whole(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    name = 'y' * s.SURFACE_NAME_ECHO_MAX
    text = _refused(part, lambda: part.knit([wall, name], name='Knit'),
                    ValueError, None)
    assert text == f"No feature named {name!r} on part 'sheet'."


def test_a_long_reference_echo_is_bounded_and_fits():
    assert s.SURFACE_NAME_ECHO_MAX == 40
    long_name = '\\' * 100
    echo = s._name_echo(long_name)
    assert len(f'{echo!r}') <= s.SURFACE_NAME_ECHO_MAX + 2
    assert f'{echo!r}'.endswith("\u2026'")


def test_a_fresh_csys_handle_is_a_reference_not_stale(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part)
    csys = _csys(part)
    text = _refused(part, lambda: part.surface_extend(
        csys, ['Wall.side_0.edge_0'], 5 * mm, name='Ext'), TypeError, None)
    assert 'stale' not in text
    assert text == s.EXTEND_REFERENCE_TARGET.format(name='Ext', surface='CS')


def test_a_csys_handle_not_in_the_tree_gets_the_reference_sentence(
        monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    csys = _csys(part)
    part._features = [f for f in part._features if f.name != 'CS']
    part._feature_index.pop('CS', None)
    text = _refused(part, lambda: part.knit([wall, csys], name='Knit'),
                    TypeError, None)
    assert text == ("'CS' is a reference plane, axis, point or coordinate "
                    "system. Pick a surface body.")


@pytest.mark.parametrize('operand', ['edge', 'CS'])
@pytest.mark.parametrize('named', [True, False])
def test_knit_refuses_a_bodiless_operand_at_call_time(
        operand, named, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    _csys(part)
    preview = 'Sewn' if named else part._next_auto_name('Knit')
    kwargs = {'name': 'Sewn'} if named else {}
    text = _refused(part, lambda: part.knit([wall, operand], **kwargs),
                    TypeError, None)
    assert text == s.KNIT_NO_SURFACE.format(name=preview, surface=operand)


@pytest.mark.parametrize('operand', ['edge', 'CS'])
@pytest.mark.parametrize('named', [True, False])
def test_replace_face_refuses_a_bodiless_operand_at_call_time(
        operand, named, monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    _wall(part)
    _csys(part)
    preview = 'Swap' if named else part._next_auto_name('ReplaceFace')
    kwargs = {'name': 'Swap'} if named else {}
    text = _refused(part, lambda: part.replace_face(
        'Wall.side_0', operand, **kwargs), TypeError, None)
    assert text == s.REPLACE_NO_SURFACE.format(name=preview, surface=operand)


def test_surface_bodies_still_register(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    other = _wall(part, name='Other', sketch='edge2')
    assert part.knit([wall, other], solid=False, name='Sewn').name == 'Sewn'
    assert part.replace_face('Wall.side_0', 'Other', name='Swap').name == (
        'Swap')


def test_a_solid_operand_is_left_to_the_build(monkeypatch):
    """Call time refuses only bodiless kinds; a solid stays a build check."""
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    node = part.get_feature('Wall')
    node.params.pop('body_kind', None)
    node.kind = 'extrude'
    assert part.knit([wall], solid=False, name='Sewn').name == 'Sewn'


def test_the_extend_distance_echo_uses_the_micro_sign(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    with pytest.raises(ValueError) as caught:
        part.surface_extend(wall, ['Wall.side_0.edge_0'], -1 * um, name='E')
    text = str(caught.value)
    assert text == s.EXTEND_NONPOSITIVE.format(distance='-1 \u00b5m')
    assert '\u03bc' not in text


def test_a_long_reference_name_is_echoed_bounded(monkeypatch):
    _disable_occ(monkeypatch)
    part = _part()
    wall = _wall(part)
    long_name = 'C' * 120
    part.coordinate_system(
        (0 * mm, 0 * mm, 0 * mm), z_axis=part.axis.Z, name=long_name)
    part._features = [f for f in part._features if f.name != long_name]
    part._feature_index.pop(long_name, None)
    text = _refused(part, lambda: part.knit([wall, long_name], name='Knit'),
                    TypeError, None)
    echo = "'" + 'C' * (s.SURFACE_NAME_ECHO_MAX - 1) + "\u2026'"
    assert text == (f"{echo} is a reference plane, axis, point or "
                    "coordinate system. Pick a surface body.")
