"""
tests/test_ui_l39_wrapped_label_fit.py
======================================
L39 #54: a word-wrapped note that a dialog writes after it is shown
grows to the height its text needs (grow only). On main the Reference
Geometry note ("A feature name cannot be empty.") and the Edit sweep
note ("Sweep needs a length in mm.") keep their one-line height and the
second line is cut off, at the default font and at 12 pt / 14 pt.
Metric pins only: label height against heightForWidth at the label's
width; fonts are set by an app stylesheet (no font names, no grab).
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ref_geometry_dialog import ReferenceGeometryDialog  # noqa: E402
from kenforma.ui.sweep_dialog import SweepDialog  # noqa: E402
from kenforma.ui.wrapped_label_fit import (  # noqa: E402
    fit_wrapped_label, keep_wrapped_label_fitted,
)

FONTS = {'default': '', '12pt': '* { font-size: 12pt; }',
         '14pt': '* { font-size: 14pt; }'}


@pytest.fixture
def app_font(request):
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(FONTS[request.param])
    yield app
    app.setStyleSheet('')
    app.processEvents()


def _settle(app):
    for _ in range(3):
        app.processEvents()


def _ref_geometry_empty_name(app):
    dialog = ReferenceGeometryDialog()
    dialog.show()
    _settle(app)
    dialog._name.setText('')
    _settle(app)
    return dialog, dialog._note, 'A feature name cannot be empty.'


def _sweep_no_length(app):
    dialog = SweepDialog(length=None)
    dialog.show()
    _settle(app)
    dialog.accept()
    _settle(app)
    return dialog, dialog._note, 'Sweep needs a length in mm.'


SITES = {'ref_geometry_empty_name': _ref_geometry_empty_name,
         'sweep_no_length': _sweep_no_length}


def _close(app, dialog):
    dialog.close()
    dialog.deleteLater()
    _settle(app)


def _fits(label):
    return label.height() >= label.heightForWidth(label.width())


@pytest.mark.parametrize('app_font', sorted(FONTS), indirect=True)
@pytest.mark.parametrize('site', sorted(SITES))
def test_note_written_after_show_is_not_cut_off(app_font, site):
    dialog, note, text = SITES[site](app_font)
    try:
        assert note.text() == text
        assert note.isVisible()
        assert _fits(note), (note.width(), note.height(),
                             note.heightForWidth(note.width()))
    finally:
        _close(app_font, dialog)


@pytest.mark.parametrize('app_font', ['14pt'], indirect=True)
@pytest.mark.parametrize('site', sorted(SITES))
def test_a_stretched_window_is_not_shrunk(app_font, site):
    build = SITES[site]
    dialog, note, _text = build(app_font)
    _close(app_font, dialog)
    # Stretch first, then write the note: width and height stay.
    dialog = (ReferenceGeometryDialog() if site.startswith('ref')
              else SweepDialog(length=None))
    try:
        dialog.show()
        _settle(app_font)
        dialog.resize(900, dialog.height() + 200)
        _settle(app_font)
        width, height = dialog.width(), dialog.height()
        if site.startswith('ref'):
            dialog._name.setText('')
        else:
            dialog.accept()
        _settle(app_font)
        assert dialog.width() == width
        assert dialog.height() >= height
        assert _fits(dialog._note)
    finally:
        _close(app_font, dialog)


@pytest.mark.parametrize('app_font', ['14pt'], indirect=True)
@pytest.mark.parametrize('site', sorted(SITES))
def test_note_refits_when_the_window_narrows(app_font, site):
    dialog, note, _text = SITES[site](app_font)
    try:
        dialog.resize(dialog.minimumSizeHint().width(), dialog.height())
        _settle(app_font)
        assert _fits(note)
    finally:
        _close(app_font, dialog)


@pytest.mark.parametrize('app_font', ['default'], indirect=True)
def test_helper_grows_only_and_clears_on_empty(app_font):
    host = QWidget()
    layout = QVBoxLayout(host)
    label = QLabel('')
    label.setWordWrap(True)
    layout.addWidget(label)
    keep_wrapped_label_fitted(label)
    try:
        host.resize(160, 40)
        host.show()
        _settle(app_font)
        label.setText('one two three four five six seven eight nine ten '
                      'eleven twelve thirteen fourteen fifteen sixteen')
        fit_wrapped_label(label)
        _settle(app_font)
        assert _fits(label)
        assert label.minimumHeight() == label.heightForWidth(label.width())
        assert host.width() == 160
        tall = host.height()
        label.setText('')
        fit_wrapped_label(label)
        _settle(app_font)
        assert label.minimumHeight() == 0
        assert host.height() == tall
    finally:
        host.close()
        host.deleteLater()
        _settle(app_font)
