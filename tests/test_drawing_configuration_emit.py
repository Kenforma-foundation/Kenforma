"""Rewrite load_part configuration= in a .kendraw. No Qt."""

from __future__ import annotations

from kenforma.ui.drawing_configuration import apply_configuration
from kenforma.ui.drawing_preview_controller import (
    ACTIVE_CONFIGURATION,
    configuration_combo_current,
    configuration_combo_enabled,
    configuration_combo_entries,
    drawing_configuration_part,
    drawing_configuration_path,
    drawing_configuration_pin,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


NAMES = ('Default', 'Thin')

_SINGLE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
part = d.load_part(__file__, 'block.kenforma')
"""

_MULTILINE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
part = d.load_part(
    __file__,
    'block.kenforma',
)
"""

_PINNED = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
part = d.load_part(__file__, 'block.kenforma', configuration='Thin')
"""

_HASHED = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
part = d.load_part(
    __file__,
    'block.kenforma',
    file_hash='abc',
)
"""

_TWO = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
thin = d.load_part(__file__, 'thin.kenforma')
wide = d.load_part(__file__, 'wide.kenforma')
"""


class _Buffer:
    """The caller's source. A Refusal must leave ``text`` untouched."""

    def __init__(self, text: str):
        self.text = text

    def apply(self, name, **kwargs):
        got = apply_configuration(self.text, name, **kwargs)
        if isinstance(got, SourceEdit):
            self.text = got.text
        return got


def test_round_trip_single_line_is_byte_identical():
    edit = apply_configuration(_SINGLE, 'Thin', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "configuration='Thin'" in edit.text
    assert edit.summary == 'Drawing configuration: Thin.'
    back = apply_configuration(edit.text, None, names=NAMES)
    assert isinstance(back, SourceEdit)
    assert back.text == _SINGLE
    assert back.summary == 'Drawing configuration: (active).'


def test_round_trip_multiline_trailing_comma_is_byte_identical():
    edit = apply_configuration(_MULTILINE, 'Thin', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "configuration='Thin'" in edit.text
    back = apply_configuration(edit.text, None, names=NAMES)
    assert back.text == _MULTILINE


def test_active_on_unpinned_source_is_unchanged():
    edit = apply_configuration(_SINGLE, None, names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert edit.text == _SINGLE
    assert edit.edits == ()


def test_same_name_is_unchanged():
    edit = apply_configuration(_PINNED, 'Thin', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert edit.text == _PINNED
    assert edit.edits == ()


def test_one_choice_is_one_replace_spans():
    edit = apply_configuration(_SINGLE, 'Thin', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert len(edit.edits) == 1
    span = replacement_span(_SINGLE, edit.text)
    assert span is not None
    start, end, _old, new = span
    assert _SINGLE[:start] + new + _SINGLE[end:] == edit.text
    assert edit.edits == (span,)


def test_change_existing_pin():
    edit = apply_configuration(_PINNED, 'Default', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "configuration='Default'" in edit.text
    assert "configuration='Thin'" not in edit.text


def test_insert_keeps_existing_keywords():
    edit = apply_configuration(_HASHED, 'Thin', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "file_hash='abc'" in edit.text
    assert "configuration='Thin'" in edit.text
    back = apply_configuration(edit.text, None, names=NAMES)
    assert back.text == _HASHED


def test_unknown_configuration_refuses_with_stable_string():
    buf = _Buffer(_SINGLE)
    before = buf.text
    got = buf.apply('Nope', names=NAMES)
    assert isinstance(got, Refusal)
    assert got.message == "No configuration is named 'Nope'."
    assert buf.text == before
    assert buf.text == _SINGLE


def test_empty_name_refuses():
    buf = _Buffer(_SINGLE)
    before = buf.text
    got = buf.apply('   ', names=NAMES)
    assert isinstance(got, Refusal)
    assert got.message == 'Configuration name must be non-empty.'
    assert buf.text == before
    assert buf.text == _SINGLE


def test_no_load_part_refuses():
    source = 'd = Drawing(sheet=Sheet.A(scale="1:1"))\n'
    buf = _Buffer(source)
    before = buf.text
    got = buf.apply('Thin', names=NAMES)
    assert isinstance(got, Refusal)
    assert got.message == 'This drawing has no load_part call.'
    assert buf.text == before
    assert buf.text == source


def test_unparseable_source_is_a_refusal():
    source = 'd.load_part(__file__, \n'
    got = apply_configuration(source, 'Thin', names=NAMES)
    assert isinstance(got, Refusal)


def test_computed_configuration_refuses():
    source = (
        _SINGLE.replace(
            "d.load_part(__file__, 'block.kenforma')",
            "d.load_part(__file__, 'block.kenforma', configuration=NAME)",
        )
    )
    buf = _Buffer(source)
    before = buf.text
    got = buf.apply('Thin', names=NAMES)
    assert isinstance(got, Refusal)
    assert got.message == 'Line 7: configuration= is not a string literal.'
    assert buf.text == before
    assert buf.text == source


def test_path_selects_among_two_load_parts():
    edit = apply_configuration(
        _TWO, 'Thin', path='thin.kenforma', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "thin.kenforma', configuration='Thin'" in edit.text
    assert "wide.kenforma')" in edit.text
    assert "wide.kenforma', configuration=" not in edit.text
    back = apply_configuration(
        edit.text, None, path='thin.kenforma', names=NAMES)
    assert back.text == _TWO


def test_absolute_path_matches_basename():
    edit = apply_configuration(
        _TWO, 'Thin', path='/tmp/parts/thin.kenforma', names=NAMES)
    assert isinstance(edit, SourceEdit)
    assert "thin.kenforma', configuration='Thin'" in edit.text
    assert "wide.kenforma', configuration=" not in edit.text


def test_two_load_parts_without_path_refuse():
    buf = _Buffer(_TWO)
    before = buf.text
    got = buf.apply('Thin', names=NAMES)
    assert isinstance(got, Refusal)
    assert got.message == 'This drawing has more than one matching load_part.'
    assert buf.text == before
    assert buf.text == _TWO


def test_combo_entries_are_active_plus_table_names():
    assert configuration_combo_entries(NAMES) == (
        ACTIVE_CONFIGURATION, 'Default', 'Thin')
    assert configuration_combo_entries(()) == (ACTIVE_CONFIGURATION,)
    assert configuration_combo_enabled(NAMES) is True
    assert configuration_combo_enabled(()) is False
    assert configuration_combo_enabled(None) is False


def test_pin_helpers_read_the_first_part_ref():
    class _Ref:
        path = 'block.kenforma'
        part = object()
        configuration = 'Thin'

    class _Drawing:
        part_refs = (_Ref(),)

    drawing = _Drawing()
    assert drawing_configuration_part(drawing) is _Ref.part
    assert drawing_configuration_path(drawing) == 'block.kenforma'
    assert drawing_configuration_pin(drawing) == 'Thin'
    assert configuration_combo_current(drawing) == 'Thin'

    _Ref.configuration = None
    assert drawing_configuration_pin(drawing) is None
    assert configuration_combo_current(drawing) == ACTIVE_CONFIGURATION
    assert drawing_configuration_part(None) is None
    assert drawing_configuration_path(None) is None
    assert drawing_configuration_pin(None) is None
