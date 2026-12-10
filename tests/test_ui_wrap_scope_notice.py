"""
tests/test_ui_wrap_scope_notice.py
=================================
The Wrap dialog always shows that emboss / deboss are cylinder-only.
Offscreen Qt; not a shared inventory pin.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel,
)

from kenforma.ui.wrap_dialog import (  # noqa: E402
    WrapDialog, _DEPTH_NOTE, _FACE_PROMPT, _SCOPE_NOTICE, _SKETCH_PROMPT,
    ask_wrap_place, default_wrap_depth,
)


SCOPE_SENTENCE = (
    'Emboss and deboss support cylindrical faces only.'
)
SKETCH_PROMPT = (
    'Pick a closed sketch and a named cylindrical face, then Wrap.'
)
FACE_PROMPT = 'Select a cylindrical face'
DEPTH_NOTE = 'Wrap needs a depth in {unit}.'
NARROW_WIDTH = 320

REPO = Path(__file__).resolve().parents[1]
WRAP_DIALOG_SRC = (
    REPO / 'kenforma' / 'ui' / 'wrap_dialog.py'
).read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _scope(dialog):
    label = dialog.findChild(QLabel, 'wrapScopeNote')
    assert label is not None
    return label


def _shown(dialog):
    dialog.show()
    QApplication.processEvents()
    return dialog


def _buttons(dialog):
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
    assert ok is not None
    assert cancel is not None
    return ok, cancel


def _inside_dialog(dialog, widget):
    top_left = widget.mapTo(dialog, widget.rect().topLeft())
    bottom_right = widget.mapTo(dialog, widget.rect().bottomRight())
    area = dialog.rect()
    return area.contains(top_left) and area.contains(bottom_right)


class TestThePinnedStrings:

    def test_the_scope_sentence_is_exact(self):
        assert _SCOPE_NOTICE == SCOPE_SENTENCE
        assert _SCOPE_NOTICE == (
            'Emboss and deboss support cylindrical faces only.')

    def test_existing_prompt_and_refusal_literals_are_unchanged(self):
        assert _SKETCH_PROMPT == SKETCH_PROMPT
        assert _SKETCH_PROMPT == (
            'Pick a closed sketch and a named cylindrical face, then Wrap.')
        assert _FACE_PROMPT == FACE_PROMPT
        assert _FACE_PROMPT == 'Select a cylindrical face'
        assert _DEPTH_NOTE == DEPTH_NOTE
        assert _DEPTH_NOTE == 'Wrap needs a depth in {unit}.'
        assert _DEPTH_NOTE.format(unit='mm') == 'Wrap needs a depth in mm.'
        assert _DEPTH_NOTE.format(unit='inch') == (
            'Wrap needs a depth in inch.')


class TestTheNoticeStaysVisible:

    def test_preselected_sketch_and_face_still_show_the_sentence(self, qapp):
        dialog = _shown(WrapDialog(
            None, unit='mm', depth=default_wrap_depth('mm'),
            sketch_name='stamp', face='Boss.lateral'))
        try:
            notice = _scope(dialog)
            assert notice.text() == SCOPE_SENTENCE
            assert notice.text() == _SCOPE_NOTICE
            assert notice.isVisible() is True
            assert dialog._sketch.text() == 'stamp'
            assert dialog._face.text() == 'Boss.lateral'
            assert dialog._sketch.toolTip() == SKETCH_PROMPT
        finally:
            dialog.close()

    def test_empty_selection_shows_the_sentence_and_the_prompts(self, qapp):
        dialog = _shown(WrapDialog(None))
        try:
            notice = _scope(dialog)
            assert notice.text() == SCOPE_SENTENCE
            assert notice.isVisible() is True
            assert dialog._sketch.text() == SKETCH_PROMPT
            assert dialog._face.text() == FACE_PROMPT
            assert dialog._note.text() == ''
            assert dialog.findChild(QLabel, 'wrapDepthNote') is dialog._note
            assert dialog.findChild(QLabel, 'wrapScopeNote') is not dialog._note
        finally:
            dialog.close()

    def test_mode_depth_name_and_cleared_validation_leave_the_notice(
            self, qapp):
        dialog = _shown(WrapDialog(
            None, unit='mm', depth=1.0,
            sketch_name='stamp', face='Boss.lateral'))
        try:
            notice = _scope(dialog)
            assert dialog.mode() == 'emboss'
            dialog._mode.setCurrentIndex(dialog._mode.findData('deboss'))
            assert dialog.mode() == 'deboss'
            assert dialog._mode.currentText() == 'Deboss'
            assert notice.text() == SCOPE_SENTENCE
            assert notice.isVisible() is True

            dialog._mode.setCurrentIndex(dialog._mode.findData('emboss'))
            assert dialog.mode() == 'emboss'
            assert dialog._mode.currentText() == 'Emboss'
            assert notice.text() == SCOPE_SENTENCE

            dialog._depth.setText('2.5')
            assert dialog.depth_magnitude() == pytest.approx(2.5)
            assert notice.text() == SCOPE_SENTENCE

            dialog._depth.setText('nope')
            dialog.accept()
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._note.text() == 'Wrap needs a depth in mm.'
            assert notice.text() == SCOPE_SENTENCE
            assert notice.isVisible() is True

            dialog._name.setText('Stamp')
            assert dialog.feature_name() == 'Stamp'
            assert notice.text() == SCOPE_SENTENCE

            dialog._note.setText('')
            assert dialog._note.text() == ''
            assert notice.text() == SCOPE_SENTENCE
            assert notice.isVisible() is True

            dialog._depth.clear()
            dialog.accept()
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._note.text() == 'Wrap needs a depth in mm.'
            assert notice.text() == SCOPE_SENTENCE
        finally:
            dialog.close()


class TestAcceptanceAndCancel:

    def test_valid_depth_still_accepts(self, qapp):
        dialog = WrapDialog(
            None, unit='mm', depth=1.0,
            sketch_name='stamp', face='Boss.lateral')
        try:
            dialog.accept()
            assert dialog.result() == QDialog.DialogCode.Accepted
            assert dialog.depth_magnitude() == pytest.approx(1.0)
            assert _scope(dialog).text() == SCOPE_SENTENCE
        finally:
            dialog.close()

    def test_empty_depth_stays_open_with_the_existing_refusal(self, qapp):
        dialog = WrapDialog(None, unit='mm', sketch_name='stamp',
                            face='Boss.lateral')
        try:
            dialog.accept()
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog._note.text() == 'Wrap needs a depth in mm.'
            assert _scope(dialog).text() == SCOPE_SENTENCE
            assert dialog._sketch.text() == 'stamp'
            assert dialog._face.text() == 'Boss.lateral'
        finally:
            dialog.close()

    def test_cancel_writes_nothing(self, qapp, monkeypatch, tmp_path):
        marker = tmp_path / 'part.kenforma'
        marker.write_text('keep', encoding='utf-8')
        before = sorted(p.name for p in tmp_path.iterdir())

        def fake_exec(self):
            self.reject()
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
        got = ask_wrap_place(
            None, sketch_name='stamp', face='Boss.lateral')
        assert got is None
        assert marker.read_text(encoding='utf-8') == 'keep'
        assert sorted(p.name for p in tmp_path.iterdir()) == before

    def test_ask_wrap_place_still_returns_the_fields(self, qapp, monkeypatch):
        def fake_exec(self):
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
        got = ask_wrap_place(
            None, sketch_name='stamp', face='Boss.lateral')
        assert got is not None
        mode, depth, name = got
        assert mode == 'emboss'
        assert depth == pytest.approx(1.0)
        assert name == ''

    def test_the_dialog_does_not_emit_source(self):
        assert 'wrap_emit' not in WRAP_DIALOG_SRC
        assert 'apply_placement' not in WRAP_DIALOG_SRC
        assert 'part.wrap' not in WRAP_DIALOG_SRC


class TestAccessibleWrappingAndButtons:

    def test_accessible_text_is_the_scope_sentence(self, qapp):
        dialog = _shown(WrapDialog(
            None, unit='mm', depth=1.0,
            sketch_name='stamp', face='Boss.lateral'))
        try:
            notice = _scope(dialog)
            assert notice.objectName() == 'wrapScopeNote'
            assert notice.accessibleName() == SCOPE_SENTENCE
            assert notice.accessibleName() == _SCOPE_NOTICE
            assert notice.text() == notice.accessibleName()
            assert notice.foregroundRole() == QPalette.ColorRole.PlaceholderText
        finally:
            dialog.close()

    def test_the_notice_wraps_at_a_narrow_width_without_clipping_buttons(
            self, qapp):
        dialog = WrapDialog(
            None, unit='mm', depth=1.0,
            sketch_name='stamp', face='Boss.lateral')
        try:
            dialog.show()
            QApplication.processEvents()
            notice = _scope(dialog)
            assert notice.wordWrap() is True
            wrapped = notice.heightForWidth(240)
            wide = notice.heightForWidth(900)
            assert wrapped > wide
            assert wrapped > notice.fontMetrics().lineSpacing()

            extra = max(wrapped, notice.sizeHint().height()) + 160
            dialog.resize(NARROW_WIDTH, extra)
            QApplication.processEvents()

            assert dialog.width() == NARROW_WIDTH
            assert notice.isVisible() is True
            assert _inside_dialog(dialog, notice)
            ok, cancel = _buttons(dialog)
            assert ok.isVisible() is True
            assert cancel.isVisible() is True
            assert _inside_dialog(dialog, ok)
            assert _inside_dialog(dialog, cancel)
            assert ok.width() >= ok.minimumSizeHint().width()
            assert cancel.width() >= cancel.minimumSizeHint().width()
        finally:
            dialog.close()
