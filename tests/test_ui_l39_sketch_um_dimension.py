"""l39_407: a smart dimension in a micrometre sketch reads and writes µm.

Before this, ``_file_units`` did not know ``um``. A µm file was read as
millimetres: the box prefilled 0.05 for a 50 µm line, a typed 75 wrote
``75 * mm`` (1000 times too long) and a dragged label wrote ``* mm``.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.sketch import Sketch, SketchPlane
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_dimension_infer import HoverChoice
from kenforma.ui.sketch_dimension_resolve import label_offset_from_midpoint
from kenforma.ui.sketch_dimension_value import parse_dimension_value
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import (
    SmartDimensionSession, _file_units,
)
from kenforma.units import UnitSystem, execute_kenforma_source, um

UM_SOURCE = '''\
from kenforma.units import um, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * um, 0.0 * um, name='A')
    B = sk.point(50.0 * um, 0.0 * um, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

MIXED_HEADER = 'from kenforma.units import mm, um, degree\n'


def _um_sketch():
    sk = Sketch(SketchPlane.XY, UnitSystem('um', 'degree'), name='plate')
    a = sk.point(0.0 * um, 0.0 * um, name='A')
    b = sk.point(50.0 * um, 0.0 * um, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk


def _open_session():
    session = SmartDimensionSession(UM_SOURCE, place_on_standard('xy'),
                                    _um_sketch())
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (50e-6, 0.0))
    session.start([line])
    session.press(HoverChoice(), (25e-6, 10e-6))
    assert session.state == 'value', session.notice
    return session


def _length_lines(text):
    return [line.strip() for line in text.splitlines()
            if 'sk.length(L1' in line]


def _live_length(text):
    namespace = execute_kenforma_source(text)
    built = namespace['sketch']()
    found = [c for c in built.constraints
             if getattr(c, 'kind', '') == 'length']
    assert len(found) == 1
    return found[0]


def test_file_units_reads_a_micrometre_file():
    assert _file_units(UM_SOURCE) == ('um', 'degree')


def test_a_file_importing_mm_and_um_still_reads_mm():
    assert _file_units(MIXED_HEADER) == ('mm', 'degree')


def test_the_value_box_prefills_the_line_in_micrometres():
    session = _open_session()
    assert session.value_text == '50.00'


def test_a_typed_bare_number_writes_micrometres_end_to_end():
    session = _open_session()
    session.set_value('75')
    assert session.parsed.written == '75 * um'
    edit = session.commit()
    assert not isinstance(edit, Refusal), edit
    assert _length_lines(edit.text) == ['sk.constrain(sk.length(L1) == 75 * um)']
    live = _live_length(edit.text)
    assert live.value.to('meter').magnitude == pytest.approx(75e-6)


def test_a_typed_um_suffix_is_a_known_unit():
    parsed = parse_dimension_value('75 um', kind='length', file_unit='um',
                                   angle_unit='degree', imported=('um',))
    assert parsed.reason == ''
    assert parsed.written == '75 * um'
    assert parsed.quantity.to('meter').magnitude == pytest.approx(75e-6)


def test_a_dragged_label_writes_micrometres_end_to_end():
    session = _open_session()
    session.set_value('75')
    session.move_label((10.0, 20.0))
    edit = session.commit()
    assert not isinstance(edit, Refusal), edit
    assert _length_lines(edit.text) == [
        'sk.constrain(sk.length(L1, at=(10.0 * um, 20.0 * um)) == 75 * um)']
    live = _live_length(edit.text)
    at_x, at_y = live.label_at
    assert at_x.to('meter').magnitude == pytest.approx(10e-6)
    assert at_y.to('meter').magnitude == pytest.approx(20e-6)


def test_a_canvas_drop_offset_is_in_micrometres():
    # box.a / box.b are sketch millimetres; the drop is in metres.
    box = SimpleNamespace(a=(0.0, 0.0), b=(0.05, 0.0))
    dx, dy = label_offset_from_midpoint((25e-6, 10e-6), box, 'um')
    assert dx.units == (1.0 * um).units
    assert dy.units == (1.0 * um).units
    assert dx.magnitude == pytest.approx(0.0, abs=1e-9)
    assert dy.magnitude == pytest.approx(10.0)
