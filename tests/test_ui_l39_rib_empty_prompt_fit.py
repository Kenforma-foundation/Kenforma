"""Rib with nothing picked: the prompt and the thickness note show in full.

At 26 px the empty-selection Rib dialog opened 555x399 with the "Pick an
open sketch" prompt cut at the top and the thickness note cut by OK /
Cancel (UXC FU-1 on #4085): both wrapped labels sat below their
height-for-width. At 13 px and 14 pt nothing wraps short, so those
layouts are unchanged.

Real KenformaMainWindow at 1400x900 under application_stylesheet() with
its ``font-size: 13px;`` token replaced, as official typography sets it.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                   # noqa: E402

require_qt('PyQt6.QtWidgets')

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QFont, QPalette                       # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox    # noqa: E402

SIZES = ('13px', '14pt', '26px')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window, without_gl

    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(tmp_path / 'l39_rib_empty.ini'),
                               QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    built.resize(1400, 900)
    built.show()
    qapp.processEvents()
    try:
        yield built
    finally:
        dispose_window(built)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _chrome(qapp, font_spec):
    """The application QSS at ``font_spec``, as official typography sets it."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    probe = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        probe.setPixelSize(int(font_spec[:-2]))
    else:
        probe.setPointSize(int(font_spec[:-2]))
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    qapp.setFont(probe)
    qapp.processEvents()


def _settle(qapp):
    qapp.processEvents()
    qapp.processEvents()


def _dialog(window, qapp):
    from kenforma.ui.rib_dialog import RibDialog
    dialog = RibDialog(window, sketch_name='', thickness=2.0)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _rect_in(dialog, widget):
    from PyQt6.QtCore import QRect
    return QRect(widget.mapTo(dialog, widget.rect().topLeft()), widget.size())


def _assert_in_full(dialog, label):
    """Tall enough for its wrapped text, inside the dialog, clear of OK."""
    needed = label.heightForWidth(label.width())
    assert label.height() >= needed, (
        label.objectName(), label.height(), needed, label.width())
    rect = _rect_in(dialog, label)
    assert rect.top() >= 0 and rect.bottom() < dialog.height(), (
        label.objectName(), rect.getRect(), dialog.size())
    buttons = dialog.findChild(QDialogButtonBox)
    assert not rect.intersects(_rect_in(dialog, buttons)), (
        label.objectName(), rect.getRect(),
        _rect_in(dialog, buttons).getRect())
    visible = label.visibleRegion().boundingRect()
    assert visible.height() >= needed, (label.objectName(), visible, needed)


@pytest.mark.parametrize('font_spec', SIZES)
def test_the_empty_prompt_and_note_show_in_full(qapp, window, font_spec):
    from kenforma.ui.rib_dialog import _SKETCH_PROMPT
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp)
    try:
        assert dialog._sketch.text() == _SKETCH_PROMPT
        assert dialog._note.text()
        _assert_in_full(dialog, dialog._sketch)
        _assert_in_full(dialog, dialog._note)
    finally:
        _close(dialog, qapp)


def _frame(dialog):
    """The dialog size and every child widget's rect: the whole layout."""
    from PyQt6.QtWidgets import QWidget
    rects = [(type(w).__name__, w.objectName(), w.isVisible(),
              w.geometry().getRect())
             for w in dialog.findChildren(QWidget)]
    return dialog.size().width(), dialog.size().height(), rects


@pytest.mark.parametrize('font_spec', ('13px', '14pt'))
def test_13px_and_14pt_are_unchanged(qapp, window, monkeypatch, font_spec):
    import kenforma.ui.rib_dialog as mod
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp)
    try:
        fitted = _frame(dialog)
    finally:
        _close(dialog, qapp)
    # The same dialog without the fit: the same layout.
    monkeypatch.setattr(mod, 'keep_wrapped_label_fitted', lambda label: None)
    dialog = _dialog(window, qapp)
    try:
        assert _frame(dialog) == fitted
    finally:
        _close(dialog, qapp)


def test_a_live_switch_to_26px_shows_the_prompt_and_note_in_full(
        qapp, window):
    _chrome(qapp, '13px')
    dialog = _dialog(window, qapp)
    try:
        _chrome(qapp, '26px')
        _settle(qapp)
        _assert_in_full(dialog, dialog._sketch)
        _assert_in_full(dialog, dialog._note)
    finally:
        _close(dialog, qapp)


def test_every_thickness_side_note_shows_in_full_at_26px(qapp, window):
    _chrome(qapp, '26px')
    dialog = _dialog(window, qapp)
    try:
        for i in range(dialog._side.count()):
            dialog._side.setCurrentIndex(i)
            _settle(qapp)
            _assert_in_full(dialog, dialog._note)
        _assert_in_full(dialog, dialog._sketch)
    finally:
        _close(dialog, qapp)
