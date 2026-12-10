"""Relations panel buttons dim when disabled (#4112 FU1 / UXC M2).

#4112 added the app QPushButton:disabled rule (muted ink), but the
Relations panel and the Add Relations preview set their own
``QPushButton { color: ... }`` sheet, which beats the app rule, so a
disabled Delete / Delete all kept the live label ink. Their sheets now
repeat the muted token for :disabled. Enabled buttons are unchanged.

Real KenformaMainWindow at 1400x900 under application_stylesheet(), both
palettes; the polished palette ink is read, as #4112's pins do.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                   # noqa: E402

require_qt('PyQt6.QtWidgets')

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QColor, QFont, QPalette               # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.theme import (                               # noqa: E402
    PALETTE_A, PALETTE_B, chrome_tokens,
)

INK = QPalette.ColorRole.ButtonText
DISABLED = QPalette.ColorGroup.Disabled
ACTIVE = QPalette.ColorGroup.Active
THEMES = {'A': PALETTE_A, 'B': PALETTE_B}
PANEL_BUTTONS = ('_delete', '_delete_all', '_suppress', '_replace')
PREVIEW_BUTTONS = ('_cancel', '_apply')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def window(qapp, tmp_path_factory):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window, without_gl

    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    ini = str(tmp_path_factory.mktemp('l39_relations_ink') / 'settings.ini')
    original = KenformaMainWindow._settings
    KenformaMainWindow._settings = lambda self: QSettings(
        ini, QSettings.Format.IniFormat)
    try:
        with without_gl():
            built = KenformaMainWindow()
        built._auto_run_cb.setChecked(False)
        built.resize(1400, 900)
        built.show()
        qapp.processEvents()
        yield built
    finally:
        KenformaMainWindow._settings = original
        if 'built' in locals():
            dispose_window(built)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


@pytest.fixture(params=sorted(THEMES))
def theme(request, qapp, window):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import set_current_theme

    t = THEMES[request.param]
    set_current_theme(t, settings=None)
    qapp.setStyleSheet(application_stylesheet(t))
    qapp.processEvents()
    yield t


def _name(color: QColor) -> str:
    return color.name().lower()


def _panel(window, qapp, which):
    from kenforma.ui.sketch_relation_panel import (
        AddRelationsPreview, SketchRelationsPanel,
    )
    cls = SketchRelationsPanel if which == 'panel' else AddRelationsPreview
    panel = cls(window)
    panel.show()
    qapp.processEvents()
    return panel


def _close(qapp, panel):
    panel.close()
    panel.deleteLater()
    qapp.processEvents()


def _ink(button, group):
    button.ensurePolished()
    return _name(button.palette().color(group, INK))


@pytest.mark.parametrize('which, names', [
    ('panel', PANEL_BUTTONS), ('preview', PREVIEW_BUTTONS)])
def test_a_disabled_relations_button_has_the_muted_ink(
        qapp, window, theme, which, names):
    panel = _panel(window, qapp, which)
    try:
        muted = _name(QColor(chrome_tokens(theme)['muted']))
        live = _name(QColor(theme.hex('panel_text')))
        assert muted != live
        for name in names:
            button = getattr(panel, name)
            button.setEnabled(True)
            qapp.processEvents()
            enabled_ink = _ink(button, ACTIVE)
            button.setEnabled(False)
            qapp.processEvents()
            assert _ink(button, DISABLED) == muted, (name, enabled_ink)
            button.setEnabled(True)
            qapp.processEvents()
            assert _ink(button, ACTIVE) == enabled_ink, name
    finally:
        _close(qapp, panel)


def test_enabled_relations_buttons_keep_the_live_ink(qapp, window, theme):
    panel = _panel(window, qapp, 'panel')
    try:
        live = _name(QColor(theme.hex('panel_text')))
        for name in ('_delete', '_delete_all', '_suppress', '_replace'):
            button = getattr(panel, name)
            button.setEnabled(True)
            qapp.processEvents()
            assert _ink(button, ACTIVE) == live, name
    finally:
        _close(qapp, panel)
