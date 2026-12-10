"""Sketch Text tool: emit, flyout, refusals, edit-in-place, undo.

Pure Python plus offscreen Qt. No new kernel API — the window writes
the existing ``sk.text(...)`` call.
"""

from __future__ import annotations

from kenforma.sketch import SketchText
from kenforma.sketch._entities_text import MSG_ALONG, MSG_EMPTY, MSG_HEIGHT
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import command_by_id
from kenforma.ui.sketch_constraint import OverlayText, overlay_entities
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_TEXT, SketchDrawSession, SketchStroke,
)
from kenforma.ui.sketch_emit import (
    DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, HINT_EMPTY_TEXT, HINT_TEXT_HEIGHT,
    TEXT_FONTS, apply_text, apply_text_edit, refuse_text_params,
    text_call_source,
)
from kenforma.ui.sketch_flyouts import (
    FAMILIES, FAMILY_LABELS, HINTS, STATUS_TEXT, TIP_TEXT,
    flyout_has_menu_arrow, tool_status_hint,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.units import execute_kenforma_source


BLANK = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

TWO_TEXT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    sk.text('AA', at=(0.0 * mm, 0.0 * mm), height=5.0 * mm)
    sk.text('BB', at=(20.0 * mm, 0.0 * mm), height=5.0 * mm)
    return sk
'''

KF_PARAMS = {
    'text': 'KF',
    'at': (0.010, 0.005),
    'height': 0.005,
    'unit': 'mm',
}


def _xy():
    return place_on_standard('xy')


def _body(source: str) -> str:
    start = source.index('def profile(sk):')
    end = source.index('return sk', start)
    return source[start:end]


def _texts(source):
    found = overlay_entities(source, _xy())
    assert not isinstance(found, Refusal), found
    return [item for item in found if isinstance(item, OverlayText)]


def _kf_line() -> str:
    return text_call_source(KF_PARAMS)


def test_text_is_a_sketch_tool_and_flyout_family():
    assert TOOL_TEXT == 'text'
    assert TOOL_TEXT in SKETCH_TOOLS
    assert FAMILIES['text'][0][0] == 'text'
    assert FAMILIES['text'][0][3] == TIP_TEXT
    assert FAMILY_LABELS['text'] == 'Text'
    assert flyout_has_menu_arrow('text') is False
    assert TIP_TEXT == (
        'Text: click the insertion point, or pick a curve to follow')
    assert STATUS_TEXT == (
        'Text: click the insertion point, or pick a sketch curve to follow. '
        'Esc cancels.')
    assert HINTS['text'] == (
        'Text: click the insertion point, or pick a sketch curve.',)
    assert tool_status_hint('text') == HINTS['text'][0]
    spec = command_by_id('sketch_text')
    assert spec is not None
    assert spec.title == 'Text'
    assert spec.handler == '_set_sketch_flyout_variant'
    assert 'DejaVu Sans' in TEXT_FONTS
    assert DEFAULT_FONT == 'DejaVu Sans'
    assert DEFAULT_TEXT_HEIGHT_M == 0.005


def test_click_commits_a_text_stroke():
    session = SketchDrawSession(tool=TOOL_TEXT)
    assert session.tool == TOOL_TEXT
    session.press((0.010, 0.005), (10.0, 5.0))
    stroke = session.release((0.010, 0.005), (10.0, 5.0))
    assert stroke is not None
    assert stroke.kind == TOOL_TEXT
    assert stroke.start == (0.010, 0.005)


def test_text_call_source_kf_at_10_5_height_5_mm():
    assert _kf_line() == (
        "sk.text('KF', at=(10.0 * mm, 5.0 * mm), height=5.0 * mm)")


def test_kf_round_trips_and_rebuilds_closed_profiles():
    got = apply_text(BLANK, _xy(), KF_PARAMS)
    assert not isinstance(got, Refusal), got
    assert _kf_line() in got.text
    ns = execute_kenforma_source(got.text)
    sketch = ns['profile']()
    texts = list(sketch._texts.values())
    assert len(texts) == 1
    entity = texts[0]
    assert isinstance(entity, SketchText)
    assert entity.text == 'KF'
    loops = entity.profile_loops
    assert loops
    for loop in loops:
        assert len(loop) >= 3
    overlay = _texts(got.text)
    assert len(overlay) == 1
    assert overlay[0].content == 'KF'


def test_along_curve_emits_along_name():
    params = dict(KF_PARAMS)
    params['along'] = 'L1'
    params['at'] = (0.0, 0.0)
    got = apply_text(LINE, _xy(), params)
    assert not isinstance(got, Refusal), got
    assert 'along=L1' in got.text
    ns = execute_kenforma_source(got.text)
    entity = next(iter(ns['profile']()._texts.values()))
    assert entity.along_name == 'L1'


def test_construction_emits_construction_true():
    params = dict(KF_PARAMS)
    params['construction'] = True
    got = apply_text(BLANK, _xy(), params)
    assert not isinstance(got, Refusal), got
    assert 'construction=True' in got.text
    entity = next(iter(execute_kenforma_source(got.text)['profile']()._texts.values()))
    assert entity.construction is True
    assert entity.profile_loops == []


def test_edit_in_place_changes_only_that_line():
    found = _texts(TWO_TEXT)
    assert len(found) == 2
    first = found[0]
    assert first.content == 'AA'
    got = apply_text_edit(TWO_TEXT, _xy(), first, {
        'text': 'CC',
        'at': first.at_uv,
        'height': first.height,
        'unit': 'mm',
    })
    assert not isinstance(got, Refusal), got
    body = _body(got.text)
    assert "sk.text('CC'" in body
    assert "sk.text('AA'" not in body
    assert "sk.text('BB'" in body
    assert body.count('sk.text(') == 2


def test_one_undo_restores_byte_identical_source():
    before = BLANK
    got = apply_text(before, _xy(), KF_PARAMS)
    assert not isinstance(got, Refusal), got
    span = text_change_span(before, got.text)
    assert span is not None
    applied = before[:span[0]] + span[3] + before[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == before


def test_empty_text_and_zero_height_are_refused():
    empty = refuse_text_params({
        'text': '', 'at': (0.0, 0.0), 'height': 0.005,
    })
    assert isinstance(empty, Refusal)
    assert empty.message == MSG_EMPTY
    assert empty.fix == HINT_EMPTY_TEXT
    assert MSG_EMPTY == 'sk.text() refuses empty text.'
    zero = refuse_text_params({
        'text': 'KF', 'at': (0.0, 0.0), 'height': 0.0,
    })
    assert isinstance(zero, Refusal)
    assert zero.message == MSG_HEIGHT
    assert zero.fix == HINT_TEXT_HEIGHT
    assert MSG_HEIGHT == 'sk.text(height=...) requires height > 0.'
    assert isinstance(apply_text(BLANK, _xy(), {
        'text': '', 'at': (0.010, 0.005), 'height': 0.005,
    }), Refusal)
    assert isinstance(apply_text(BLANK, _xy(), {
        'text': 'KF', 'at': (0.010, 0.005), 'height': 0.0,
    }), Refusal)


def test_non_curve_along_reuses_kernel_message():
    got = apply_text(LINE, _xy(), {
        'text': 'KF', 'at': (0.0, 0.0), 'height': 0.005, 'along': 'A',
    })
    assert isinstance(got, Refusal)
    assert got.message == MSG_ALONG
    assert MSG_ALONG == 'sk.text(along=...) requires a sketch curve.'


def test_dialog_disables_ok_for_empty_and_zero_height():
    from tests._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.sketch_text_dialog import WINDOW_TITLE, SketchTextDialog

    app = QApplication.instance() or QApplication([])
    dlg = SketchTextDialog(text='', height_m=DEFAULT_TEXT_HEIGHT_M, unit='mm')
    assert dlg.windowTitle() == WINDOW_TITLE
    assert dlg._font.findText(DEFAULT_FONT) >= 0
    assert dlg._ok.isEnabled() is False
    assert dlg._message.text() == MSG_EMPTY
    dlg._content.setText('KF')
    dlg._height.setValue(0.0)
    assert dlg._ok.isEnabled() is False
    assert dlg._message.text() == MSG_HEIGHT
    dlg._height.setValue(5.0)
    assert dlg._ok.isEnabled() is True
    params = dlg.params()
    assert params['text'] == 'KF'
    assert abs(params['height'] - 0.005) < 1e-12
    dlg.close()
    app.processEvents()


def test_editor_round_trip_one_undo():
    from tests._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.editor import KenformaEditor
    from kenforma.ui.sketch_power_trim import commit_source

    app = QApplication.instance() or QApplication([])
    editor = KenformaEditor()
    editor.setText(BLANK)
    got = apply_text(editor.text(), _xy(), KF_PARAMS)
    assert not isinstance(got, Refusal), got
    assert commit_source(editor, BLANK, got.text, label='Drew text') is None
    assert editor.text() == got.text
    ns = execute_kenforma_source(editor.text())
    entity = next(iter(ns['profile']()._texts.values()))
    assert isinstance(entity, SketchText)
    assert entity.text == 'KF'
    assert entity.profile_loops
    editor.undo()
    assert editor.text() == BLANK
    editor.close()
    app.processEvents()
