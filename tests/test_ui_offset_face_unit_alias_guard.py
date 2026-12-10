"""
tests/test_ui_offset_face_unit_alias_guard.py
============================================
Offset Face refuses aliased or unresolved length units before save.

Offscreen Qt. Place/Edit stay on the production dialog; the emitter
guard is exercised without mainwindow.py.
"""

from __future__ import annotations

import inspect
import math
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui._source_rewrite import (  # noqa: E402
    UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX, first_unit_conflict,
)
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.offset_face_dialog import (  # noqa: E402
    DISTANCE_NOT_FINITE, OffsetFaceDialog, ask_offset_face_edit,
    ask_offset_face_place, unit_unresolved_reason, _finite_in_saved_mm,
)
from kenforma.ui.offset_face_emit import (  # noqa: E402
    _exported_length_unit, _mm_magnitude, apply_placement,
)
from kenforma.ui.offset_face_place import OffsetFacePlacement  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_A_NAME, PALETTE_B, PALETTE_B_NAME,
    current_theme, set_current_theme,
)


SHOTS = '/tmp'
UNKNOWN_UNIT = 'not_a_unit'
UNKNOWN_UNIT_REASON = (
    "kenforma.units does not export 'not_a_unit'. "
    'Use a name kenforma.units actually exports '
    '(meter, not m; inch; mm; degree; radian).'
)
MM_PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
INCH_PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * inch, name='Box')
'''
METER_AS_M_PART = '''\
from kenforma.units import meter as m
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=0.01 * m, name='Box')
'''
MM_EMITTED_2 = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')

part.offset_face('Box.top', 2.0 * mm)
'''
INCH_EMITTED_2 = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * inch, name='Box')

part.offset_face('Box.top', 2.0 * inch)
'''
REBOUND_MM_INCH = '''\
from kenforma.units import mm
import kenforma.units as u
mm = u.inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
REBOUND_MM_INCH_REASON = (
    "Unit name 'mm' is rebound before the insertion point "
    '(line 3: mm = u.inch). Leave imported units bound to themselves. '
    'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
)
STAR_REBIND = '''\
from kenforma.units import *
mm = inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
STAR_REBIND_REASON = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *). '
    'Import each unit under its own name.'
)
VARS_UPDATE = '''\
import kenforma.units as u
vars(u).update(mm=u.inch)
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * u.mm, name='Box')
'''
VARS_UPDATE_REASON = (
    'This file mutates kenforma.units through an untrusted route '
    '(line 2: vars(u).update(mm=u.inch)). A rebound or second alias '
    'before the insertion point is refused. Nothing was written. '
    'Edit the source by hand.'
)
SETATTR_REBIND = '''\
import kenforma.units as u
setattr(u, "mm", u.inch)
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * u.mm, name='Box')
'''
SETATTR_REBIND_REASON = (
    'This file mutates kenforma.units through an untrusted route '
    '(line 2: setattr(u, "mm", u.inch)). A rebound or second alias '
    'before the insertion point is refused. Nothing was written. '
    'Edit the source by hand.'
)
_UNTRUSTED_REMEDY = (
    'A rebound or second alias before the insertion point is refused. '
    'Nothing was written. Edit the source by hand.'
)
_MAIN_REFUSING_EIGHT = (
    ('f=vars\nf(u).update(mm=u.inch)\n',
     3, 'f(u).update(mm=u.inch)'),
    ('f=vars\ndict.update(f(u),mm=u.inch)\n',
     3, 'dict.update(f(u),mm=u.inch)'),
    ('v=u\nv.__dict__.update(mm=u.inch)\n',
     3, 'v.__dict__.update(mm=u.inch)'),
    (
        'f=vars\n'
        'def change():\n'
        '    f(u).update(mm=u.inch)\n'
        'change()\n',
        4, 'f(u).update(mm=u.inch)',
    ),
    ('f=vars\nif True:\n    f(u).update(mm=u.inch)\n',
     4, 'f(u).update(mm=u.inch)'),
    (
        'from types import SimpleNamespace\n'
        'v=SimpleNamespace(units=u)\n'
        'v.units.__dict__.update(mm=u.inch)\n',
        4, 'v.units.__dict__.update(mm=u.inch)',
    ),
    ('f=vars\nf(u).update(mm=u.inch)\nimport kenforma.units as u\n',
     3, 'f(u).update(mm=u.inch)'),
    ('d=vars(u)\nd.update(mm=u.inch)\n',
     2, 'd=vars(u)'),
)


def _eight_source(body: str) -> str:
    return (
        'import kenforma.units as u\n'
        + body
        + "from kenforma.part import Part\n"
        "part = Part(name='box')\n"
        "Box = part.extrude(profile, depth=10.0 * u.mm, name='Box')\n"
    )


def _untrusted_message(line, snippet):
    return (
        'This file mutates kenforma.units through an untrusted route '
        f'(line {line}: {snippet}). {_UNTRUSTED_REMEDY}'
    )


def _assert_alias_refusal(got, source, expected):
    assert isinstance(got, Refusal), got
    assert not isinstance(got, SourceEdit)
    assert str(got) == expected
    assert got.message + (' ' + got.fix if got.fix else '') == expected
    assert 'Placed' not in str(got)
    assert 'part.offset_face(' not in source
    assert getattr(got, 'text', '') == ''
    assert getattr(got, 'summary', '') != 'Placed offset face 2.0 mm on Box.top'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _click_ok(dialog):
    box = dialog._buttons
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    assert ok.isEnabled()
    ok.click()


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'batch-l-offset-face-{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _paint_palette(dialog, theme):
    pal = QPalette(dialog.palette())
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.panels))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.panel_text))
    dialog.setPalette(pal)
    dialog._distance_reason.setPalette(pal)


def test_meter_as_m_1e306_is_refused_and_does_not_write():
    before = METER_AS_M_PART
    got = apply_placement(
        before, OffsetFacePlacement(face='Box.top', distance=1e306))
    assert isinstance(got, Refusal), got
    assert not isinstance(got, SourceEdit)
    assert got.message == 'Offset face needs a non-zero distance.'
    assert got.fix == 'Type a finite non-zero distance.'
    assert before == METER_AS_M_PART
    assert 'part.offset_face(' not in before
    assert '1e306' not in before
    assert math.isfinite(1e306)
    assert not math.isfinite(1e306 * 1000.0)


def test_meter_as_m_2_5_keeps_the_bound_spelling():
    got = apply_placement(
        METER_AS_M_PART,
        OffsetFacePlacement(face='Box.top', distance=2.5),
    )
    assert isinstance(got, SourceEdit), got
    assert '2.5 * m' in got.text
    assert "part.offset_face('Box.top', 2.5 * m)" in got.text
    assert '2.5 * meter' not in got.text
    assert got.summary == 'Placed offset face 2.5 m on Box.top'


def test_unresolvable_and_non_length_units_are_pinned_on_the_guard():
    """``apply_placement`` cannot reach these spellings.

    ``sketch_emit._ensure_length_unit`` (out of this write set) substitutes
    a canonical length before the emitter guard runs, so an unknown or
    angular name never arrives as ``unit``. Pin the resolver itself.
    """
    assert _exported_length_unit(UNKNOWN_UNIT) is None
    assert _exported_length_unit('degree') is None
    assert _exported_length_unit('') is None
    assert _mm_magnitude(2.5, UNKNOWN_UNIT) is None
    assert _mm_magnitude(2.5, 'degree') is None
    assert _exported_length_unit('m', METER_AS_M_PART) == 'meter'
    assert _exported_length_unit('mm') == 'mm'
    mm = _mm_magnitude(1e306, 'm', METER_AS_M_PART)
    assert mm is not None
    assert not math.isfinite(mm)


def test_canonical_mm_and_inch_emits_match_literals():
    mm_got = apply_placement(
        MM_PART, OffsetFacePlacement(face='Box.top', distance=2.0))
    assert isinstance(mm_got, SourceEdit), mm_got
    assert mm_got.text == MM_EMITTED_2
    assert mm_got.summary == 'Placed offset face 2.0 mm on Box.top'
    assert mm_got.call_line == 7

    inch_got = apply_placement(
        INCH_PART, OffsetFacePlacement(face='Box.top', distance=2.0))
    assert isinstance(inch_got, SourceEdit), inch_got
    assert inch_got.text == INCH_EMITTED_2
    assert inch_got.summary == 'Placed offset face 2.0 inch on Box.top'
    assert inch_got.call_line == 7


def test_unresolved_dialog_unit_refuses_with_visible_remedy(qapp):
    expected = unit_unresolved_reason(UNKNOWN_UNIT)
    assert expected == UNKNOWN_UNIT_REASON
    assert expected == (
        f'{UNEXPORTED_UNIT.format(name=UNKNOWN_UNIT)} {UNEXPORTED_UNIT_FIX}')
    dialog = OffsetFaceDialog(None, unit=UNKNOWN_UNIT, face='Box.top')
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('5')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.isVisible()
        reason = dialog._distance_reason.text()
        assert reason
        assert reason == expected
        assert 'does not export' in reason
        assert dialog.distance_magnitude() is None
    finally:
        dialog.close()


def test_canonical_meter_1e306_dialog_refuses(qapp):
    expected = DISTANCE_NOT_FINITE.format(unit='meter')
    dialog = OffsetFaceDialog(None, unit='meter', face='Box.top')
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('1e306')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.isVisible()
        assert dialog._distance_reason.text() == expected
        assert dialog.distance_magnitude() is None
    finally:
        dialog.close()


def test_canonical_mm_five_dialog_accepts(qapp):
    dialog = OffsetFaceDialog(None, unit='mm', face='Box.top')
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('5')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.distance_magnitude() == pytest.approx(5.0)
        assert not dialog._distance_reason.isVisible()
    finally:
        dialog.close()


def test_unresolved_conversion_is_never_treated_as_safe():
    """Fail-open (`return True` when mm is None) must fail this pin."""
    assert _finite_in_saved_mm(2.0, UNKNOWN_UNIT) is False
    assert _finite_in_saved_mm(2.0, 'mm') is True
    assert _finite_in_saved_mm(5.0, 'mm') is True
    assert _finite_in_saved_mm(1e306, 'meter') is False
    assert _finite_in_saved_mm(1e306, 'm', METER_AS_M_PART) is False
    assert _finite_in_saved_mm(1e308, 'inch') is False


def test_ask_offset_face_place_default_source_still_accepts_mm(
        qapp, monkeypatch):
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText('5')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    got = ask_offset_face_place(None, 'Box.top', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is not None
        assert got.distance == pytest.approx(5.0)
        assert got.face == 'Box.top'
        assert dialog._source == ''
    finally:
        dialog.close()


@pytest.mark.parametrize(
    'palette_name, theme',
    (
        (PALETTE_A_NAME, PALETTE_A),
        (PALETTE_B_NAME, PALETTE_B),
    ),
    ids=('futuristic_blue', 'ubuntu_purple'),
)
def test_unresolved_unit_refusal_screenshots(qapp, palette_name, theme):
    previous = current_theme()
    previous_sheet = qapp.styleSheet()
    dialog = None
    try:
        from kenforma.ui.app import application_stylesheet

        set_current_theme(palette_name, settings=None)
        qapp.setStyleSheet(application_stylesheet(theme))
        dialog = OffsetFaceDialog(None, unit=UNKNOWN_UNIT, face='Box.top')
        _paint_palette(dialog, theme)
        dialog.show()
        qapp.processEvents()
        dialog._distance.setText('5')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.isVisible()
        assert dialog._distance_reason.text() == UNKNOWN_UNIT_REASON
        path = _shot(dialog, palette_name, qapp)
        assert os.path.basename(path) == (
            f'batch-l-offset-face-{palette_name}.png')
    finally:
        if dialog is not None:
            dialog.close()
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(previous_sheet)


def test_apply_placement_calls_first_unit_conflict_identity_only_false():
    from kenforma.ui.offset_face_emit import insertion_unit_conflict

    src = (
        inspect.getsource(apply_placement)
        + inspect.getsource(insertion_unit_conflict)
    )
    assert (
        'first_unit_conflict(original_source, tree=original_tree, '
        'before_line=after_original + 1, identity_only=False)'
    ) in src
    assert 'insertion_unit_conflict(original_source)' in inspect.getsource(
        apply_placement)
    assert 'identity_only=True' not in src
    meter_true = first_unit_conflict(METER_AS_M_PART, identity_only=True)
    assert isinstance(meter_true, Refusal)
    assert first_unit_conflict(METER_AS_M_PART, identity_only=False) is None


def test_meter_as_m_still_accepted_when_conflict_guard_is_identity_only_false():
    got = apply_placement(
        METER_AS_M_PART,
        OffsetFacePlacement(face='Box.top', distance=2.5),
    )
    assert isinstance(got, SourceEdit), got
    assert '2.5 * m' in got.text
    assert got.summary == 'Placed offset face 2.5 m on Box.top'


def test_mm_rebound_to_inch_is_refused_and_does_not_write():
    before = REBOUND_MM_INCH
    got = apply_placement(
        before, OffsetFacePlacement(face='Box.top', distance=2.0))
    _assert_alias_refusal(got, before, REBOUND_MM_INCH_REASON)
    assert before == REBOUND_MM_INCH
    assert '2.0 * mm' not in before
    assert got.message == (
        "Unit name 'mm' is rebound before the insertion point "
        '(line 3: mm = u.inch).')
    assert got.fix == (
        'Leave imported units bound to themselves. A rebound such as '
        '`inch = 3` or `L=2*L` cannot be written.')


def test_star_import_rebind_is_refused_and_does_not_write():
    before = STAR_REBIND
    got = apply_placement(
        before, OffsetFacePlacement(face='Box.top', distance=2.0))
    _assert_alias_refusal(got, before, STAR_REBIND_REASON)
    assert before == STAR_REBIND
    assert got.message == (
        'Star-import of kenforma.units is refused '
        '(line 1: from kenforma.units import *).')
    assert got.fix == 'Import each unit under its own name.'


def test_vars_update_is_refused_and_does_not_write():
    before = VARS_UPDATE
    got = apply_placement(
        before, OffsetFacePlacement(face='Box.top', distance=2.0))
    _assert_alias_refusal(got, before, VARS_UPDATE_REASON)
    assert before == VARS_UPDATE
    assert got.message == (
        'This file mutates kenforma.units through an untrusted route '
        '(line 2: vars(u).update(mm=u.inch)).')
    assert got.fix == _UNTRUSTED_REMEDY


def test_setattr_rebind_is_refused_and_does_not_write():
    before = SETATTR_REBIND
    got = apply_placement(
        before, OffsetFacePlacement(face='Box.top', distance=2.0))
    _assert_alias_refusal(got, before, SETATTR_REBIND_REASON)
    assert before == SETATTR_REBIND
    assert got.message == (
        'This file mutates kenforma.units through an untrusted route '
        '(line 2: setattr(u, "mm", u.inch)).')
    assert got.fix == _UNTRUSTED_REMEDY


@pytest.mark.parametrize('body, line, snippet', _MAIN_REFUSING_EIGHT)
def test_eight_alias_variants_are_refused_and_do_not_write(body, line, snippet):
    source = _eight_source(body)
    original = source
    expected = _untrusted_message(line, snippet)
    got = apply_placement(
        source, OffsetFacePlacement(face='Box.top', distance=2.0))
    _assert_alias_refusal(got, original, expected)
    assert source == original
    assert '2.0 * u.mm' not in original
    assert '50.8' not in original


def test_mm_rebound_dialog_refuses_with_exact_reason(qapp):
    dialog = OffsetFaceDialog(
        None, unit='mm', face='Box.top', source=REBOUND_MM_INCH)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('2')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.isVisible()
        assert dialog._distance_reason.text() == REBOUND_MM_INCH_REASON
        assert dialog.distance_magnitude() is None
        assert 'Placed' not in dialog._distance_reason.text()
    finally:
        dialog.close()


def test_mainwindow_place_path_forwards_source_and_does_not_place(
        qapp, monkeypatch):
    bar = SimpleNamespace(errors=[], messages=[])
    bar.show_error = lambda text: bar.errors.append(text)
    bar.show_message = lambda text: bar.messages.append(text)
    editor = SimpleNamespace(_text=REBOUND_MM_INCH)
    editor.text = lambda: editor._text
    editor.setText = lambda text: setattr(editor, '_text', text)
    stub = SimpleNamespace(
        _editor=editor,
        _statusbar=bar,
        _mate_result=SimpleNamespace(assembly=None),
        _selected_face_identifier='Box.top',
        _file_length_unit=lambda self=None: 'mm',
        _feature_names_in_use=lambda self=None: (),
    )
    stub._ask_offset_face_place = lambda ident: ask_offset_face_place(
        None, ident, unit=stub._file_length_unit(),
        taken_names=stub._feature_names_in_use(),
        source=stub._editor.text())
    stub._blocks_new_feature_name = lambda name: False

    def boom(*_a, **_k):
        raise AssertionError('must not write a rebound offset face')

    stub._write_face_op_edit = boom
    captured = {}

    def fake_exec(self):
        captured['source'] = self._source
        self.show()
        qapp.processEvents()
        self._distance.setText('2')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        captured['reason'] = self._distance_reason.text()
        captured['accepted'] = (
            self.result() == QDialog.DialogCode.Accepted)
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    KenformaMainWindow._place_offset_face_on_face(stub, 'Box.top')
    dialog = captured['dialog']
    try:
        assert captured['source'] == REBOUND_MM_INCH
        assert captured['accepted'] is False
        assert captured['reason'] == REBOUND_MM_INCH_REASON
        assert editor.text() == REBOUND_MM_INCH
        assert 'part.offset_face(' not in editor.text()
        assert bar.messages == []
        assert all('Placed' not in item for item in bar.errors)
        assert all('Placed' not in item for item in bar.messages)
        placed = ask_offset_face_place(
            None, 'Box.top', unit='mm', source=REBOUND_MM_INCH)
        assert placed is None
    finally:
        dialog.close()


def test_mainwindow_forwards_source_at_both_offset_face_asks():
    text = Path('kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    assert (
        'return ask_offset_face_place(\n'
        '            self, identifier, unit=self._file_length_unit(),\n'
        '            taken_names=self._feature_names_in_use(),\n'
        '            source=self._editor.text())'
    ) in text
    assert (
        'return ask_offset_face_edit(\n'
        '            self, edit, unit=unit, source=self._editor.text())'
    ) in text
    place_src = inspect.getsource(KenformaMainWindow._ask_offset_face_place)
    edit_src = inspect.getsource(KenformaMainWindow._ask_offset_face_edit)
    assert 'source=self._editor.text()' in place_src
    assert 'source=self._editor.text()' in edit_src
    assert 'source=self._editor.text()' in inspect.getsource(
        KenformaMainWindow._ask_offset_face_edit)


def test_ask_offset_face_edit_forwards_source_and_refuses_rebind(
        qapp, monkeypatch):
    from kenforma.ui.feature_edit import OffsetFaceEdit

    captured = {}

    def fake_exec(self):
        captured['source'] = self._source
        self.show()
        qapp.processEvents()
        self._distance.setText('2')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    got = ask_offset_face_edit(
        None,
        OffsetFaceEdit(
            name='Raise', distance=2.0, unit='mm', faces=('Box.top',)),
        unit='mm',
        source=REBOUND_MM_INCH,
    )
    dialog = captured['dialog']
    try:
        assert got is None
        assert captured['source'] == REBOUND_MM_INCH
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.text() == REBOUND_MM_INCH_REASON
    finally:
        dialog.close()
