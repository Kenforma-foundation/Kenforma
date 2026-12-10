"""Drawing menu Units… verb. Sets Drawing.units from two pick lists.

Plain tier except one offscreen Qt dispatch test. No display marker,
no widget grabs. Hardware is UNVERIFIED.
"""

from __future__ import annotations

import os
import re
from types import SimpleNamespace

from kenforma.drawing import DimUnits, Drawing, Sheet
from kenforma.drawing.annotation import HoleCallout
from kenforma.drawing.layout.sheet_format import SheetFormat
from kenforma.drawing.commands import (
    Refusal,
    SourceEdit,
    build,
    drawing_verbs,
    _units_primary_choices,
    _units_secondary_choices,
)
from kenforma.drawing.view import HiddenLineData, OrthographicView


BORE_MM = 15.85
INCH_GOLDEN = '.6240 ±.0005'
DUAL_GOLDEN = '.6240 ±.0005 [15.850 ±0.013]'
MM_GOLDEN = '15.850 ±0.013'
INCH_HOLE = '⌀.6240 THRU'
INCH_NOTE = 'DIMENSIONS ARE IN INCH'
MM_NOTE = 'DIMENSIONS ARE IN MM'


def _verb():
    return next(row for row in drawing_verbs() if row.id == 'units')


def _linear_source(*, sheet='Sheet.B()', dim_extra=''):
    extra = f',\n    {dim_extra}' if dim_extra else ''
    return f'''\
from dataclasses import dataclass
from datetime import date

from kenforma.drawing import (
    BilateralTol, Drawing, DrawingMetadata, LinearDimension, Sheet,
)
from kenforma.drawing.layout.sheet_format import SheetFormat
from kenforma.drawing.view import HiddenLineData, OrthographicView


class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


part = _MockPart()
face = _MockFace('edge')
view = OrthographicView(part=part, projection='front', pos=(100.0, 100.0))
data = HiddenLineData()
half = 15.85 / 2.0
run = [(-half, 0.0), (half, 0.0)]
data.face_to_polylines[face] = [run]
data.visible_sharp.append(run)
data.recompute_bbox()
view._hidden_line_data = data

d = Drawing(
    sheet={sheet},
    metadata=DrawingMetadata(title='Units', date=date(2026, 11, 27)),
)
placed = d.view(view)
d.annotate(LinearDimension(
    from_=placed.endpoint(face, at='corner_0'),
    to_=placed.endpoint(face, at='corner_1'),
    pos=(100.0, 80.0),
    tolerance=BilateralTol(0.013){extra},
))
'''


BLANK = """\
from kenforma.drawing import Drawing, Sheet
d = Drawing(sheet=Sheet.B())
"""


class _StubViewCircle:
    def __init__(self, view, centre=(0.0, 0.0), radius=7.925):
        self.view = view
        self.geom_ref = object()
        self._centre = centre
        self._radius = radius

    def resolve(self):
        return (self._centre, self._radius)


def _circle_view(radius_mm, pos=(100.0, 100.0)):
    view = OrthographicView(part=SimpleNamespace(name='mock'),
                            projection='front', pos=pos)
    data = HiddenLineData()
    data.bbox = (-radius_mm, -radius_mm, radius_mm, radius_mm)
    view._hidden_line_data = data
    return view


def _svg_texts(svg: str) -> list[str]:
    return re.findall(r'<text[^>]*>(.*?)</text>', svg, flags=re.DOTALL)


def _export_svg(drawing, tmp_path, name='sheet.svg') -> str:
    path = drawing.export(tmp_path / name, backend='svg')
    return path.read_text(encoding='utf-8')


def _units_line_count(text: str) -> int:
    return len(re.findall(r'\.units\s*=', text))


def _dimunits_import_count(text: str) -> int:
    return len(re.findall(
        r'from kenforma\.drawing import DimUnits as _DimUnits', text))


def test_emit_inch_prints_inch_and_title_block_note(tmp_path):
    edit = _verb().emit(_linear_source(), primary='inch')
    assert isinstance(edit, SourceEdit), edit
    drawing = build(edit.text)
    assert drawing.units == DimUnits(primary='inch')
    svg = _export_svg(drawing, tmp_path, 'inch.svg')
    texts = ''.join(_svg_texts(svg))
    assert INCH_GOLDEN in texts
    assert DUAL_GOLDEN not in texts
    assert INCH_NOTE in svg


def test_emit_inch_mm_prints_dual_golden(tmp_path):
    edit = _verb().emit(_linear_source(), primary='inch', secondary='mm')
    assert isinstance(edit, SourceEdit), edit
    drawing = build(edit.text)
    assert drawing.units == DimUnits(primary='inch', secondary='mm')
    svg = _export_svg(drawing, tmp_path, 'dual.svg')
    texts = ''.join(_svg_texts(svg))
    assert DUAL_GOLDEN in texts
    assert INCH_NOTE in svg


def test_explicit_units_mm_prints_mm_alone(tmp_path):
    source = _linear_source(dim_extra="units='mm'")
    edit = _verb().emit(source, primary='inch', secondary='mm')
    drawing = build(edit.text)
    svg = _export_svg(drawing, tmp_path, 'explicit-mm.svg')
    texts = ''.join(_svg_texts(svg))
    assert MM_GOLDEN in texts
    assert INCH_GOLDEN not in texts
    assert DUAL_GOLDEN not in texts


def test_autodim_hole_callout_follows_the_drawing(tmp_path):
    from kenforma.drawing.autodim._hole_callout import hole_callout_plan

    edit = _verb().emit(BLANK, primary='inch')
    drawing = build(edit.text)
    assert drawing.units.primary == 'inch'
    text = HoleCallout(
        circle=_StubViewCircle(_circle_view(BORE_MM / 2.0)),
        feature={
            'hole_kind': 'simple',
            'hole_diameter_si': BORE_MM / 1000.0,
            'hole_through': True,
        },
    ).callout_text(drawing=drawing)
    assert text == INCH_HOLE
    drawing.views = [SimpleNamespace(projection='top')]
    drawing.annotations = []
    feature = SimpleNamespace(
        name='a',
        params={
            'hole_kind': 'simple',
            'hole_role': 'bore',
            'hole_through': True,
            'hole_diameter_si': BORE_MM / 1000.0,
        },
    )
    part = SimpleNamespace(_features=[feature], units=None)
    plan = hole_callout_plan(part, drawing, drawing_var='d')
    assert plan.intents
    assert 'units=' not in plan.intents[0].suggested_code


def test_emit_twice_leaves_one_units_line():
    verb = _verb()
    first = verb.emit(BLANK, primary='inch')
    assert isinstance(first, SourceEdit), first
    second = verb.emit(first.text, primary='mm')
    assert isinstance(second, SourceEdit), second
    assert _units_line_count(second.text) == 1
    drawing = build(second.text)
    assert drawing.units == DimUnits(primary='mm')


def test_follow_the_sheet_format_writes_none(tmp_path):
    verb = _verb()
    inch_sheet = "Sheet.B(sheet_format=SheetFormat(linear_unit='INCH'))"
    inch_edit = verb.emit(_linear_source(sheet=inch_sheet), primary='sheet')
    assert isinstance(inch_edit, SourceEdit), inch_edit
    assert re.search(r'^d\.units = None\s*$', inch_edit.text, re.M)
    assert '_DimUnits' not in inch_edit.text
    inch_drawing = build(inch_edit.text)
    assert inch_drawing.units is None
    inch_svg = _export_svg(inch_drawing, tmp_path, 'follow-inch.svg')
    assert INCH_GOLDEN in ''.join(_svg_texts(inch_svg))
    assert INCH_NOTE in inch_svg

    mm_edit = verb.emit(_linear_source(), primary='Follow the sheet format')
    assert isinstance(mm_edit, SourceEdit), mm_edit
    assert re.search(r'^d\.units = None\s*$', mm_edit.text, re.M)
    mm_drawing = build(mm_edit.text)
    assert mm_drawing.units is None
    mm_svg = _export_svg(mm_drawing, tmp_path, 'follow-mm.svg')
    assert MM_GOLDEN in ''.join(_svg_texts(mm_svg))
    assert MM_NOTE in mm_svg


def test_choices_list_the_current_setting_first():
    none = Drawing(sheet=Sheet.B())
    inch = Drawing(sheet=Sheet.B(), units=DimUnits(primary='inch'))
    dual = Drawing(
        sheet=Sheet.B(),
        units=DimUnits(primary='inch', secondary='mm'),
    )
    assert _units_primary_choices(None, {}) == ()
    assert _units_secondary_choices(None, {}) == ()
    assert _units_primary_choices(none, {}) == (
        'Follow the sheet format (millimetres)', 'Millimetres', 'Inches',
    )
    inch_sheet = Drawing(
        sheet=Sheet.B(sheet_format=SheetFormat(linear_unit='INCH')),
    )
    assert _units_primary_choices(inch_sheet, {}) == (
        'Follow the sheet format (inches)', 'Millimetres', 'Inches',
    )
    assert _units_primary_choices(inch, {})[0] == 'Inches'
    assert _units_primary_choices(dual, {})[0] == 'Inches'
    assert _units_primary_choices(dual, {})[2] == (
        'Follow the sheet format (millimetres)')
    inch_secondary = _units_secondary_choices(inch, {'primary': 'Inches'})
    assert 'Inches' not in inch_secondary
    dual_secondary = _units_secondary_choices(dual, {'primary': 'Inches'})
    assert dual_secondary[0] == 'Millimetres'
    assert 'Inches' not in dual_secondary
    follow = _units_secondary_choices(
        none, {'primary': 'Follow the sheet format'})
    assert follow == ('None',)
    follow_mm = _units_secondary_choices(
        none, {'primary': 'Follow the sheet format (millimetres)'})
    assert follow_mm == ('None',)
    mm_primary = Drawing(sheet=Sheet.B(), units=DimUnits(primary='mm'))
    mm_secondary = _units_secondary_choices(
        mm_primary, {'primary': 'Millimetres'})
    assert 'Millimetres' not in mm_secondary


def test_refusals_leave_source_unchanged():
    verb = _verb()
    unknown = verb.emit(BLANK, primary='cm')
    assert isinstance(unknown, Refusal), unknown
    assert 'Unknown' in unknown.message
    assert BLANK == """\
from kenforma.drawing import Drawing, Sheet
d = Drawing(sheet=Sheet.B())
"""

    same = verb.emit(BLANK, primary='inch', secondary='inch')
    assert isinstance(same, Refusal), same
    assert 'same' in same.message.casefold()

    follow = verb.emit(BLANK, primary='sheet', secondary='mm')
    assert isinstance(follow, Refusal), follow
    assert 'Follow the sheet format' in follow.message

    nested = BLANK + 'if True:\n    d.units = None\n'
    original = nested
    refused = verb.emit(nested, primary='inch')
    assert isinstance(refused, Refusal), refused
    assert refused.message == (
        'The units are set in more than one place; edit them in the source.')
    assert nested == original


def test_multiple_top_level_units_refuses():
    source = BLANK + 'd.units = None\nd.units = None\n'
    original = source
    refused = _verb().emit(source, primary='inch')
    assert isinstance(refused, Refusal), refused
    assert refused.message == (
        'The units are set in more than one place; edit them in the source.')
    assert source == original


def test_annassign_units_refuses():
    source = BLANK + 'd.units: object = None\n'
    original = source
    refused = _verb().emit(source, primary='inch')
    assert isinstance(refused, Refusal), refused
    assert refused.message == (
        "The units are set in a form this command can't edit; "
        'edit them in the source.')
    assert 'more than one place' not in refused.message
    assert source == original


def test_semicolon_sibling_on_units_line_refuses():
    source = BLANK + 'd.units = None; x = 1\n'
    original = source
    refused = _verb().emit(source, primary='inch')
    assert isinstance(refused, Refusal), refused
    assert refused.message == (
        'The units assignment shares a line with another statement; '
        'edit them in the source.')
    assert source == original
    assert 'x = 1' in source


def test_four_toggles_leave_one_dimunits_import():
    verb = _verb()
    text = BLANK
    sequence = (
        {'primary': 'inch'},
        {'primary': 'inch', 'secondary': 'mm'},
        {'primary': 'mm'},
        {'primary': 'sheet'},
        {'primary': 'inch', 'secondary': 'mm'},
    )
    for options in sequence:
        edit = verb.emit(text, **options)
        assert isinstance(edit, SourceEdit), (options, edit)
        text = edit.text
    assert _dimunits_import_count(text) == 1
    assert _units_line_count(text) == 1
    drawing = build(text)
    assert drawing.units == DimUnits(primary='inch', secondary='mm')


class _Editor:
    def __init__(self, text):
        self._text = text
        self.lines = []

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def go_to_line(self, line):
        self.lines.append(line)


class _Status:
    def __init__(self):
        self.messages = []
        self.errors = []

    def show_message(self, message):
        self.messages.append(message)

    def show_error(self, message):
        self.errors.append(message)


class _Host:
    def __init__(self, source):
        self._editor = _Editor(source)
        self._statusbar = _Status()
        self._dirty = False
        self._runs = []
        self._drawing_hit = None
        self._view_drag_panel = type('Panel', (), {})()
        self._view_drag_panel.result = type('Result', (), {'drawing': None})()

    def _run_now(self):
        self._runs.append(1)

    def _update_title(self):
        self._titled = True


def test_dispatch_verb_writes_units_and_cancel_is_a_noop():
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(BLANK)
    asked = []

    def ask(window, verb, fields):
        asked.append(tuple(getattr(field, 'name', field) for field in fields))
        return {'primary': 'inch', 'secondary': 'None'}

    dispatch_verb(host, 'units', ask_values=ask)
    assert asked == [('primary', 'secondary')]
    written = host._editor.text()
    assert "d.units = _DimUnits(primary='inch')" in written
    assert host._dirty is True

    cancel = _Host(BLANK)
    before = cancel._editor.text()
    dirty = cancel._dirty
    before_bytes = before.encode()
    dispatch_verb(
        cancel, 'units',
        ask_values=lambda window, verb, fields: None,
    )
    assert cancel._editor.text().encode() == before_bytes
    assert cancel._dirty is dirty
    assert cancel._editor.text() == BLANK


def test_field_choices_for_units_are_nonempty_pick_lists():
    """Decision 5: Units… primary/secondary reach getItem, not getText."""
    from kenforma.ui.drawing_context import (
        _field_choices, _field_name, caller_fields,
    )

    verb = _verb()
    refused = verb.emit(BLANK)
    names = tuple(_field_name(field) for field in caller_fields(verb, refused))
    assert names == ('primary', 'secondary')
    primary, secondary = verb.caller_fields
    drawing = Drawing(
        sheet=Sheet.B(),
        units=DimUnits(primary='inch', secondary='mm'),
    )
    assert _field_choices(primary, drawing, {}) == (
        'Inches', 'Millimetres', 'Follow the sheet format (millimetres)',
    )
    assert _field_choices(secondary, drawing, {'primary': 'Inches'}) == (
        'Millimetres', 'None',
    )


def test_default_ask_values_uses_getitem_for_units(monkeypatch):
    """Decision 5: the live Units… prompts are getItem pick lists."""
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QInputDialog
    from kenforma.ui.drawing_context import (
        _default_ask_values, caller_fields,
    )

    seen = []

    def get_item(parent, title, label, items, current=0, editable=True, *args):
        seen.append(('getItem', label, tuple(items)))
        return items[0], True

    def get_text(parent, title, label, *args):
        seen.append(('getText', label))
        return 'typed', True

    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(get_item))
    monkeypatch.setattr(QInputDialog, 'getText', staticmethod(get_text))

    drawing = Drawing(
        sheet=Sheet.B(),
        units=DimUnits(primary='inch', secondary='mm'),
    )
    host = _Host(BLANK)
    host._view_drag_panel.result.drawing = drawing
    verb = _verb()
    fields = caller_fields(verb, verb.emit(BLANK))
    values = _default_ask_values(host, verb, fields)
    assert seen == [
        (
            'getItem',
            'Dimensions in',
            ('Inches', 'Millimetres', 'Follow the sheet format (millimetres)'),
        ),
        (
            'getItem',
            'Second unit in brackets',
            ('Millimetres', 'None'),
        ),
    ]
    assert values == {
        'primary': 'Inches',
        'secondary': 'Millimetres',
    }


def test_units_tooltip_names_dual_and_per_dimension():
    assert _verb().tooltip == (
        'Set millimetres or inches, a second unit in brackets, '
        'or follow the sheet format. Applies to dimensions that '
        'do not set their own units.'
    )
    primary, secondary = _verb().caller_fields
    assert primary.required is True
    assert secondary.required is True
