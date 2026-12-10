"""Sketch Text dialog: the Font picker names its bundled DejaVu faces.

Offscreen Qt. No host-font install, no GPU, no display marker. The note
is this picker's provenance, not a ban on ``sk.text(font=...)`` fonts.
"""

from __future__ import annotations

import inspect

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QDialog, QFormLayout, QLabel,
)

from kenforma.ui.sketch_text_dialog import (  # noqa: E402
    WINDOW_TITLE, SketchTextDialog, _FONT_PICKER_NOTE, ask_text,
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _show(dialog, qapp):
    dialog.show()
    qapp.processEvents()
    return dialog


def _font_row_field(dialog):
    combo = dialog.findChild(QComboBox, 'textFont')
    assert combo is not None
    field = combo.parent()
    assert field is not None
    return field


def _font_form(dialog):
    form = dialog.findChild(QFormLayout, 'sketchTextForm')
    assert isinstance(form, QFormLayout)
    return form


def _assert_bundled_font_note(dialog, *, visible=True):
    note = dialog.findChild(QLabel, 'textFontNote')
    assert note is not None
    assert note is dialog._font_note
    assert note.objectName() == 'textFontNote'
    assert note.wordWrap() is True
    if visible:
        assert note.isVisible() is True
    assert note.text() == _FONT_PICKER_NOTE
    assert note.accessibleName() == _FONT_PICKER_NOTE
    return note


def test_default_dialog_shows_the_note_near_font(qapp):
    dialog = SketchTextDialog()
    try:
        _show(dialog, qapp)
        assert dialog.windowTitle() == 'Sketch Text'
        assert WINDOW_TITLE == 'Sketch Text'
        assert _FONT_PICKER_NOTE == (
            'This picker uses bundled DejaVu Sans fonts for consistent '
            'results across machines.')
        note = _assert_bundled_font_note(dialog)
        field = _font_row_field(dialog)
        form = _font_form(dialog)
        font_label = form.labelForField(field)
        assert font_label is not None
        assert font_label.text() == 'Font'
        assert font_label.buddy() is dialog._font
        assert field.findChild(QComboBox, 'textFont') is dialog._font
        assert field.findChild(QLabel, 'textFontNote') is note
        assert dialog._font.objectName() == 'textFont'
        assert dialog._font.count() == 2
        assert dialog._font.itemText(0) == 'DejaVu Sans'
        assert dialog._font.itemText(1) == 'DejaVu Sans Bold'
        assert dialog._font.currentText() == 'DejaVu Sans'
        params = dialog.params()
        assert tuple(params) == (
            'text', 'at', 'height', 'font', 'angle', 'along',
            'construction', 'unit', 'name',
        )
        assert params['text'] == ''
        assert params['at'] == (0.0, 0.0)
        assert params['height'] == pytest.approx(0.005)
        assert params['font'] == 'DejaVu Sans'
        assert params['angle'] == 0.0
        assert params['along'] is None
        assert params['construction'] is False
        assert params['unit'] == 'mm'
        assert params['name'] is None
        sig = inspect.signature(SketchTextDialog.__init__)
        assert list(sig.parameters) == [
            'self', 'parent', 'text', 'height_m', 'unit', 'font', 'angle',
            'along', 'construction',
        ]
        ask_sig = inspect.signature(ask_text)
        assert list(ask_sig.parameters) == ['parent', 'kwargs']
    finally:
        dialog.close()
        qapp.processEvents()


def test_regular_bold_edit_unknown_and_validation_keep_the_note(qapp):
    dialog = SketchTextDialog()
    try:
        _show(dialog, qapp)
        dialog._font.setCurrentText('DejaVu Sans')
        assert dialog._font.currentText() == 'DejaVu Sans'
        assert dialog.params()['font'] == 'DejaVu Sans'
        _assert_bundled_font_note(dialog)
        dialog._font.setCurrentText('DejaVu Sans Bold')
        assert dialog._font.currentText() == 'DejaVu Sans Bold'
        assert dialog.params()['font'] == 'DejaVu Sans Bold'
        _assert_bundled_font_note(dialog)
    finally:
        dialog.close()
        qapp.processEvents()

    edited = SketchTextDialog(
        text='KF', height_m=0.010, unit='inch', font='DejaVu Sans Bold',
        angle=12.5, along='L1', construction=True)
    try:
        _show(edited, qapp)
        assert edited._content.text() == 'KF'
        assert edited._font.currentText() == 'DejaVu Sans Bold'
        assert edited._along.text() == 'L1'
        assert edited._construction.isChecked() is True
        assert edited._angle.value() == pytest.approx(12.5)
        assert edited._unit == 'inch'
        params = edited.params()
        assert params['text'] == 'KF'
        assert params['font'] == 'DejaVu Sans Bold'
        assert params['along'] == 'L1'
        assert params['construction'] is True
        assert params['angle'] == pytest.approx(12.5)
        assert params['unit'] == 'inch'
        assert params['height'] == pytest.approx(0.010, abs=1e-5)
        _assert_bundled_font_note(edited)
        assert edited._message.text() == ''
        assert edited._message.isVisible() is False
        assert edited._ok.isEnabled() is True
    finally:
        edited.close()
        qapp.processEvents()

    unknown = SketchTextDialog(font='Not A Real Font')
    try:
        _show(unknown, qapp)
        assert unknown._font.findText('Not A Real Font') == -1
        assert unknown._font.currentText() == 'DejaVu Sans'
        assert unknown.params()['font'] == 'DejaVu Sans'
        assert unknown._font.itemText(0) == 'DejaVu Sans'
        assert unknown._font.itemText(1) == 'DejaVu Sans Bold'
        _assert_bundled_font_note(unknown)
    finally:
        unknown.close()
        qapp.processEvents()

    invalid = SketchTextDialog(text='', height_m=0.005, unit='mm')
    try:
        _show(invalid, qapp)
        assert invalid._ok.isEnabled() is False
        assert invalid._message.objectName() == 'textMessage'
        assert invalid._message.text() == 'sk.text() refuses empty text.'
        assert invalid._message.isVisible() is True
        _assert_bundled_font_note(invalid)
        invalid._content.setText('KF')
        invalid._height.setValue(0.0)
        qapp.processEvents()
        assert invalid._ok.isEnabled() is False
        assert invalid._message.text() == (
            'sk.text(height=...) requires height > 0.')
        assert invalid._message.isVisible() is True
        _assert_bundled_font_note(invalid)
        invalid._height.setValue(5.0)
        qapp.processEvents()
        assert invalid._ok.isEnabled() is True
        assert invalid._message.text() == ''
        assert invalid._message.isVisible() is False
        assert invalid.params()['text'] == 'KF'
        assert invalid.params()['height'] == pytest.approx(0.005)
        _assert_bundled_font_note(invalid)
    finally:
        invalid.close()
        qapp.processEvents()


def test_note_is_not_the_validation_label_and_does_not_claim_host_fonts(qapp):
    dialog = SketchTextDialog()
    try:
        _show(dialog, qapp)
        note = _assert_bundled_font_note(dialog)
        message = dialog.findChild(QLabel, 'textMessage')
        assert message is not None
        assert message is dialog._message
        assert message.objectName() == 'textMessage'
        assert note.objectName() == 'textFontNote'
        assert note is not message
        assert note.text() != message.text()
        assert note.accessibleName() != message.objectName()
        assert message.text() == 'sk.text() refuses empty text.'
        assert message.isVisible() is True
        assert note.isVisible() is True
        text = note.text()
        assert text == _FONT_PICKER_NOTE
        lowered = text.lower()
        assert lowered.startswith('this picker')
        assert 'bundled dejavu sans' in lowered
        assert 'system font' not in lowered
        assert 'installed' not in lowered
        assert 'host' not in lowered
        assert 'arbitrary' not in lowered
        assert 'sk.text' not in text
        dialog._content.setText('KF')
        qapp.processEvents()
        assert message.text() == ''
        assert message.isVisible() is False
        assert note.text() == _FONT_PICKER_NOTE
        assert note.isVisible() is True
    finally:
        dialog.close()
        qapp.processEvents()


def test_cancel_accept_construction_angle_along_and_noop_round_trip(
        qapp, monkeypatch):
    seeded = dict(
        text='Hello', height_m=0.008, unit='mm', font='DejaVu Sans Bold',
        angle=15.0, along='L1', construction=True)
    dialog = SketchTextDialog(**seeded)
    dialog._at = (0.010, 0.005)
    dialog._name = 'T1'
    try:
        _show(dialog, qapp)
        before = dialog.params()
        assert before['text'] == 'Hello'
        assert before['at'] == (0.010, 0.005)
        assert before['height'] == pytest.approx(0.008)
        assert before['font'] == 'DejaVu Sans Bold'
        assert before['angle'] == pytest.approx(15.0)
        assert before['along'] == 'L1'
        assert before['construction'] is True
        assert before['unit'] == 'mm'
        assert before['name'] == 'T1'
        _assert_bundled_font_note(dialog)
        dialog.reject()
        assert dialog.result() == QDialog.DialogCode.Rejected
        after_cancel = dialog.params()
        assert after_cancel['text'] == before['text']
        assert after_cancel['font'] == 'DejaVu Sans Bold'
        assert after_cancel['along'] == 'L1'
        assert after_cancel['construction'] is True
        assert after_cancel['angle'] == pytest.approx(15.0)
        assert after_cancel['unit'] == 'mm'
        _assert_bundled_font_note(dialog, visible=False)
    finally:
        dialog.close()
        qapp.processEvents()

    accepted = SketchTextDialog(**seeded)
    accepted._at = (0.010, 0.005)
    accepted._name = 'T1'
    try:
        _show(accepted, qapp)
        accepted.accept()
        assert accepted.result() == QDialog.DialogCode.Accepted
        got = accepted.params()
        assert got['text'] == 'Hello'
        assert got['at'] == (0.010, 0.005)
        assert got['height'] == pytest.approx(0.008)
        assert got['font'] == 'DejaVu Sans Bold'
        assert got['angle'] == pytest.approx(15.0)
        assert got['along'] == 'L1'
        assert got['construction'] is True
        assert got['unit'] == 'mm'
        assert got['name'] == 'T1'
        _assert_bundled_font_note(accepted, visible=False)
    finally:
        accepted.close()
        qapp.processEvents()

    noop = SketchTextDialog(
        text='KF', height_m=0.005, unit='mm', font='DejaVu Sans',
        angle=0.0, along='', construction=False)
    try:
        _show(noop, qapp)
        params = noop.params()
        assert params['text'] == 'KF'
        assert params['height'] == pytest.approx(0.005)
        assert params['font'] == 'DejaVu Sans'
        assert params['angle'] == 0.0
        assert params['along'] is None
        assert params['construction'] is False
        assert params['unit'] == 'mm'
        _assert_bundled_font_note(noop)
        noop.accept()
        assert noop.result() == QDialog.DialogCode.Accepted
        again = noop.params()
        assert again['text'] == params['text']
        assert again['font'] == params['font']
        assert again['along'] is params['along']
        assert again['construction'] is params['construction']
        assert again['angle'] == params['angle']
        assert again['unit'] == params['unit']
        assert again['height'] == pytest.approx(params['height'])
    finally:
        noop.close()
        qapp.processEvents()

    def _reject(self):
        return QDialog.DialogCode.Rejected

    editor = {
        'text': (
            '# Classification: UNCONTROLLED\n'
            'from kenforma.part import Part\n'
            "part = Part(name='pad')\n"
        ),
    }
    before = editor['text']
    monkeypatch.setattr(SketchTextDialog, 'exec', _reject)
    params = ask_text(text='KF', height_m=0.005, at=(0.01, 0.02))
    assert params is None
    if params is not None:
        editor['text'] = 'written'
    assert editor['text'] == before
    assert editor['text'] == (
        '# Classification: UNCONTROLLED\n'
        'from kenforma.part import Part\n'
        "part = Part(name='pad')\n"
    )

    def _accept(self):
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SketchTextDialog, 'exec', _accept)
    accepted_plan = ask_text(
        text='KF', height_m=0.005, font='DejaVu Sans Bold',
        angle=7.5, along='L1', construction=True,
        at=(0.010, 0.005), name='T1')
    assert accepted_plan is not None
    assert accepted_plan['text'] == 'KF'
    assert accepted_plan['font'] == 'DejaVu Sans Bold'
    assert accepted_plan['along'] == 'L1'
    assert accepted_plan['construction'] is True
    assert accepted_plan['angle'] == pytest.approx(7.5)
    assert accepted_plan['at'] == (0.010, 0.005)
    assert accepted_plan['name'] == 'T1'
    assert accepted_plan['height'] == pytest.approx(0.005)
    assert tuple(accepted_plan) == (
        'text', 'at', 'height', 'font', 'angle', 'along',
        'construction', 'unit', 'name',
    )
