"""
tests/test_ui_l39_font_change_refit.py
======================================
Boolean, Sweep and Sketch Text refit when the chrome font changes while
they are open, as Fillet (#4146) does: the dialog equals a fresh open at
the new font, both ways.

Before, a 13 px -> 26 px change left Boolean at 334 wide (fresh 26 px: 533),
Sweep at 300 (484) and Sketch Text at 482x432 (533x502), so rows were
squeezed under their hint; and going back to 13 px kept the 26 px size.
A live grow then kept the opening x/y, so OK/Cancel left availableGeometry
(Sketch Text 13 px -> 14 pt at DPI 120, btn_bottom 685 vs main 633). After
the grow the dialog moves left / up (never past the available origin) and
clamps on both axes so the frame and OK / Cancel sit inside
availableGeometry. Real window at 1400x900 under the application QSS,
official typography; no pixel literals.

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
F1     no changeEvent (per dialog)                     that dialog's cases
F2     fit runs synchronously in changeEvent           that dialog's cases
H1     no clamp after the grow                         placement pins
=====  ==============================================  ======================
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

# Same worker as Fillet (#4146): these tests set the application QSS.
pytestmark = pytest.mark.xdist_group('app_chrome')

DIALOGS = ('boolean', 'sweep', 'sketch_text')
TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))
PLACEMENTS = ('default', 'bottom_right')
ON_SCREEN_SPECS = ('14pt', '26px')
#: 96 is the in-process host; 120 / 144 need a fresh QApplication.
ON_SCREEN_DPIS = (120, 144)
_REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window
    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        yield win
    finally:
        dispose_window(win)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _make(window, kind):
    if kind == 'boolean':
        from kenforma.ui.boolean_dialog import BooleanDialog
        return BooleanDialog(window)
    if kind == 'sweep':
        from kenforma.ui.sweep_dialog import SweepDialog
        return SweepDialog(window)
    from kenforma.ui.sketch_text_dialog import SketchTextDialog
    return SketchTextDialog(window)


def _open(window, qapp, kind):
    dialog = _make(window, kind)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _fresh_size(window, qapp, kind, font_spec):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, kind)
    try:
        return dialog.size()
    finally:
        _close(dialog, qapp)


def _button_box(dialog):
    return dialog.findChild(QDialogButtonBox)


def _assert_on_screen(dialog):
    """Frame and OK/Cancel lie inside availableGeometry on both axes."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (frame.x(), available.x())
    assert frame.y() >= available.y(), (frame.y(), available.y())
    assert frame.x() + frame.width() <= avail_right, (
        frame.x(), frame.width(), avail_right)
    assert frame.y() + frame.height() <= avail_bottom, (
        frame.y(), frame.height(), avail_bottom)
    buttons = _button_box(dialog)
    assert buttons is not None
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    assert top.x() >= available.x(), (top.x(), available.x())
    assert top.y() >= available.y(), (top.y(), available.y())
    assert top.x() + buttons.width() <= avail_right, (
        top.x(), buttons.width(), avail_right)
    assert top.y() + buttons.height() <= avail_bottom, (
        top.y(), buttons.height(), avail_bottom)
    assert buttons.y() + buttons.height() <= dialog.height(), (
        buttons.y(), buttons.height(), dialog.height())


def _place(dialog, placement):
    if placement != 'bottom_right':
        return
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    target_x = avail_right - frame.width()
    target_y = avail_bottom - frame.height()
    if target_x < available.x():
        target_x = available.x()
    if target_y < available.y():
        target_y = available.y()
    dx = target_x - frame.x()
    dy = target_y - frame.y()
    if dx or dy:
        dialog.move(dialog.x() + dx, dialog.y() + dy)


def _check_live_grow(window, qapp, kind, font_spec, placement):
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind)
    try:
        _place(dialog, placement)
        qapp.processEvents()
        _chrome(qapp, font_spec)
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)


def _probe_placements():
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window
    qapp = QApplication.instance() or QApplication([])
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    failed = []
    try:
        for kind in DIALOGS:
            for font_spec in ON_SCREEN_SPECS:
                for placement in PLACEMENTS:
                    try:
                        _check_live_grow(win, qapp, kind, font_spec, placement)
                    except AssertionError as exc:
                        failed.append(
                            f'{kind} {font_spec} {placement}: {exc}')
    finally:
        dispose_window(win)
    if failed:
        print('\n'.join(failed), flush=True)
        return 1
    print('ok', flush=True)
    return 0


def _subprocess_placement_probe(dpi):
    env = os.environ.copy()
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['QT_FONT_DPI'] = str(dpi)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    extra = str(_REPO)
    env['PYTHONPATH'] = (
        extra if not env.get('PYTHONPATH')
        else extra + os.pathsep + env['PYTHONPATH'])
    return subprocess.run(
        [sys.executable, '-c',
         'from tests.test_ui_l39_font_change_refit import _probe_placements; '
         'import sys; sys.exit(_probe_placements())'],
        cwd=str(_REPO),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize('trip', TRIPS, ids=lambda t: '-'.join(t))
@pytest.mark.parametrize('kind', DIALOGS)
def test_a_live_font_change_equals_a_fresh_open(window, qapp, kind, trip):
    start, end = trip
    fresh = _fresh_size(window, qapp, kind, end)
    _chrome(qapp, start)
    dialog = _open(window, qapp, kind)
    try:
        assert dialog.size() != fresh
        _chrome(qapp, end)
        assert dialog.size() == fresh
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('placement', PLACEMENTS)
@pytest.mark.parametrize('font_spec', ON_SCREEN_SPECS)
@pytest.mark.parametrize('kind', DIALOGS)
def test_a_live_grow_keeps_the_dialog_on_the_screen(
        window, qapp, kind, font_spec, placement):
    _check_live_grow(window, qapp, kind, font_spec, placement)


@pytest.mark.parametrize('dpi', ON_SCREEN_DPIS)
def test_a_live_grow_keeps_the_dialog_on_the_screen_at_dpi(dpi):
    env_dpi = int(os.environ.get('QT_FONT_DPI', '96'))
    if env_dpi == dpi:
        pytest.skip(f'already running at DPI {dpi}')
    proc = _subprocess_placement_probe(dpi)
    assert proc.returncode == 0, proc.stdout + proc.stderr
