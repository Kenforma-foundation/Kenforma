"""
Typed-length create-dimension writer.

No display. Pins the Smart Dimension call, the emit handle, and the
toggle / skip strings. Line tests use apply_snapped_stroke (the window
path), not apply_stroke.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_emit import (
    apply_center_rectangle, apply_regular_polygon, apply_slot,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_snap import apply_snapped_stroke
from kenforma.ui.sketch_typed_dimension import (
    CREATE_DIMENSION_LABEL,
    CREATE_DIMENSION_NO_TARGET,
    CREATE_DIMENSION_OVERDEFINE,
    CREATE_DIMENSION_PARSE_ERROR,
    CREATE_DIMENSION_STATUS_OFF,
    CREATE_DIMENSION_STATUS_ON,
    CREATE_DIMENSION_TIP,
    apply_typed_length_constraint,
)

BLANK = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
'''

EXISTING = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(20.0 * mm, 10.0 * mm, name='D')
    line = sk.line(C, D)
    sk.constrain(sk.length(L1) == 20 * mm)
    return sk
'''

LINE_STROKE = SketchStroke('line', (0.0, 0.0), (0.025, 0.0))
CENTERLINE_STROKE = SketchStroke('centerline', (0.0, 0.0), (0.025, 0.0))
SQUARE = SketchStroke('center_rectangle', (0.0, 0.0), (0.010, 0.010))
POLY = SketchStroke(
    'regular_polygon', (0.0, 0.05), (0.010, 0.05), 0.010,
    n_sides=6, inscribed=True)
SLOT = SketchStroke('slot', (0.0, 0.08), (0.020, 0.08), 0.003)


def _xy():
    return place_on_standard('xy')


def _snap(source, stroke, construction=False):
    return apply_snapped_stroke(
        source, _xy(), stroke, None, None, link=False,
        construction=construction)


def _dim(geo, stroke, value):
    return apply_typed_length_constraint(
        geo.text, _xy(), stroke, value, created=geo.created)


def _lines(text, needle):
    return [line for line in text.splitlines() if needle in line]


def test_toggle_strings_are_literal():
    assert CREATE_DIMENSION_LABEL == 'Create dimension'
    assert CREATE_DIMENSION_TIP == (
        'When on, a typed length also writes a driving length constraint.')
    assert CREATE_DIMENSION_STATUS_ON == 'Create dimension on'
    assert CREATE_DIMENSION_STATUS_OFF == 'Create dimension off'
    assert CREATE_DIMENSION_NO_TARGET == (
        'Create dimension: not created (no target).')
    assert CREATE_DIMENSION_PARSE_ERROR == (
        'Create dimension: not created (invalid number).')
    assert CREATE_DIMENSION_OVERDEFINE == (
        'Create dimension: not created (over-defines the sketch).')


def test_line_off_path_is_apply_snapped_stroke_only():
    geo = _snap(BLANK, LINE_STROKE)
    assert not isinstance(geo, Refusal)
    assert geo.created == ('line',)
    assert 'sk.constrain(sk.length(' not in geo.text
    assert _lines(geo.text, 'sk.line(') == ['    line = sk.line(A, B)']


def test_line_on_writes_the_smart_dimension_length_call():
    geo = _snap(BLANK, LINE_STROKE)
    dim = _dim(geo, LINE_STROKE, '25')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, 'sk.line(') == ['    line = sk.line(A, B)']
    assert _lines(dim.text, 'sk.constrain(sk.length(') == [
        '    sk.constrain(sk.length(line) == 25 * mm)']


def test_centerline_on_writes_length_on_the_named_line():
    geo = _snap(BLANK, CENTERLINE_STROKE, construction=True)
    dim = _dim(geo, CENTERLINE_STROKE, '25')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, 'sk.line(') == ['    line = sk.line(A, B)']
    assert _lines(dim.text, 'sk.constrain(sk.length(') == [
        '    sk.constrain(sk.length(line) == 25 * mm)']


def test_centre_rectangle_on_writes_length_on_its_handle():
    geo = apply_center_rectangle(BLANK, _xy(), (0.0, 0.0), (0.010, 0.010))
    assert geo.created == ('L1',)
    dim = _dim(geo, SQUARE, '20')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, 'sk.constrain(sk.length(') == [
        '    sk.constrain(sk.length(L1) == 20 * mm)']


def test_second_rectangle_dimensions_its_own_handle_not_old_l1():
    geo = apply_center_rectangle(EXISTING, _xy(), (0.0, 0.04), (0.010, 0.05))
    handle = geo.created[0]
    assert handle != 'L1'
    dim = _dim(geo, SQUARE, '20')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, 'sk.length(L1)') == [
        '    sk.constrain(sk.length(L1) == 20 * mm)']
    assert _lines(dim.text, f'sk.length({handle})') == [
        f'    sk.constrain(sk.length({handle}) == 20 * mm)']
    assert 'sk.constrain(sk.length(line)' not in dim.text


def test_polygon_writes_radius_on_its_circle_not_the_old_line():
    geo = apply_regular_polygon(
        EXISTING, _xy(), (0.0, 0.05), (0.010, 0.05), n=6)
    handle = geo.created[0]
    dim = _dim(geo, POLY, '10')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, f'sk.radius({handle})') == [
        f'    sk.constrain(sk.radius({handle}) == 10 * mm)']
    assert 'sk.constrain(sk.length(line)' not in dim.text
    assert _lines(dim.text, 'sk.length(L1)') == [
        '    sk.constrain(sk.length(L1) == 20 * mm)']


def test_slot_writes_radius_on_its_arc_not_the_old_line():
    geo = apply_slot(EXISTING, _xy(), (0.0, 0.08), (0.020, 0.08), 0.003)
    handle = geo.created[0]
    dim = _dim(geo, SLOT, '3')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, f'sk.radius({handle})') == [
        f'    sk.constrain(sk.radius({handle}) == 3 * mm)']
    assert 'sk.constrain(sk.length(line)' not in dim.text


def test_centre_point_slot_writes_radius_on_its_arc():
    geo = apply_slot(BLANK, _xy(), (-0.010, 0.0), (0.010, 0.0), 0.004)
    handle = geo.created[0]
    stroke = SketchStroke('slot', (-0.010, 0.0), (0.010, 0.0), 0.004)
    dim = _dim(geo, stroke, '4')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, f'sk.radius({handle})') == [
        f'    sk.constrain(sk.radius({handle}) == 4 * mm)']


def test_overdefine_on_the_same_handle_is_refused():
    geo = _snap(BLANK, LINE_STROKE)
    first = _dim(geo, LINE_STROKE, '25')
    again = apply_typed_length_constraint(
        first.text, _xy(), LINE_STROKE, '25', created=geo.created)
    assert isinstance(again, Refusal)
    assert again.message == CREATE_DIMENSION_OVERDEFINE


def test_missing_handle_returns_none():
    geo = _snap(BLANK, LINE_STROKE)
    assert apply_typed_length_constraint(
        geo.text, _xy(), LINE_STROKE, '25', created=()) is None


def test_leading_zero_is_a_parse_error():
    geo = _snap(BLANK, LINE_STROKE)
    got = _dim(geo, LINE_STROKE, '025')
    assert isinstance(got, Refusal)
    assert got.message == CREATE_DIMENSION_PARSE_ERROR
    assert 'sk.constrain(sk.length(' not in geo.text


INCH = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')
'''


def test_line_on_uses_the_file_unit():
    stroke = SketchStroke('line', (0.0, 0.0), (0.0254, 0.0))
    geo = _snap(INCH, stroke)
    dim = _dim(geo, stroke, '1')
    assert not isinstance(dim, Refusal)
    assert _lines(dim.text, 'sk.constrain(sk.length(') == [
        '    sk.constrain(sk.length(line) == 1 * inch)']
