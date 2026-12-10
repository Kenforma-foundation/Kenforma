"""
tests/test_ui_l39_sketch_chamfer_narrow.py
==========================================
Sketch Chamfer fits a 533 px screen at 26 px (l39_441; #4454 UXC LOW / FU).

On main, Sketch Chamfer puts every caption beside its field, so at 26 px
the widest caption plus the "Distance and angle" combo is wider than a
533 px screen: DejaVu inch at DPI 144 is 535 wide (frame 537), and on the
box fonts every unit is wider still (mm 576, inch 608). OK / Cancel stay on
screen but the frame does not. Now, when the side-by-side width does not
fit the screen, every caption goes above its field (one policy for the
form, as ClearDialogBase), and a live font change refits Chamfer like a
fresh open (main left Chamfer out of the live refit: its all-rows minimum
stayed at the opening font). The refusal note (oversize chamfer / fillet)
gets the height its lines need, as main never did (Fillet at 13 px showed
22 of 72 px); on a short screen it scrolls so OK / Cancel stay on screen.

Real KenformaMainWindow at 1400x900 (no GL) under the application QSS.
DPI 144 and DejaVu-only cells relaunch this file's own node in a
subprocess. No display marker. No pixel literals except the 533 screen.

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
N1     never wrap (main)                               533 fresh, both fonts
N2     no outer-layout invalidate before measuring     533 fresh, box fonts
N3     Chamfer left out of the live refit (main)       live == fresh
N4     minimum not dropped before the re-pin           live 26 -> 13 == fresh
N5     always wrap                                     wide screen keeps rows
N6     note not refit after a refusal (main)           note reaches hfw
N7     no height cap on the note scroller              533 OK / Cancel inside
N8     scroll bar left on when the note fits           wide-screen note, no bar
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

from PyQt6.QtCore import QEvent, QRect  # noqa: E402
from PyQt6.QtGui import QFont, QPalette, QScreen  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox, QFormLayout,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_corner_dialog import (  # noqa: E402
    _ANGLE, _EQUAL, _TWO, SketchCornerDialog,
)

from ._ui_window import closing, without_gl  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
UNITS = ('mm', 'inch', 'meter', 'um')
MODES = (_EQUAL, _TWO, _ANGLE)
WRAP = QFormLayout.RowWrapPolicy.WrapAllRows
KEEP = QFormLayout.RowWrapPolicy.DontWrapRows
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-441</cachedir>
</fontconfig>
"""
_OVERSIZE_M = 0.099  # past both RECT walls in every mode


def _settle(qapp, n: int = 8):
    for _ in range(n):
        qapp.processEvents()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-441.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    from kenforma.ui.theme import current_theme, set_current_theme
    theme = current_theme()
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    _settle(qapp)
    yield built
    closing(built)
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    _settle(qapp)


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


def _in_cell(dpi: int, dejavu: bool) -> bool:
    return (int(os.environ.get('QT_FONT_DPI') or '96') == dpi
            and bool(os.environ.get('FONTCONFIG_FILE')) == dejavu)


def _relaunch(nodeid, *, dpi, dejavu, timeout: int = 600):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        conf = Path('/tmp/l39-441-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-441').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def _run_in_cell(request, dpi, dejavu) -> bool:
    """True when this process is the cell; else relaunch and return False."""
    if _in_cell(dpi, dejavu):
        return True
    _relaunch(request.node.nodeid, dpi=dpi, dejavu=dejavu)
    return False


def _screen_533(monkeypatch):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))


def _screen_wide(monkeypatch):
    # The offscreen default screen is 533 at DPI 144, which is the
    # narrow case; the wide-screen pins need a screen that fits.
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 1600, 1200))


def _lines():
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from tests.test_ui_sketch_corner import RECT
    found = [item for item in overlay_entities(RECT, place_on_standard('xy'))
             if isinstance(item, OverlayLine)]
    return tuple(item for item in found if item.name in ('L1', 'L2'))


def _open(window, qapp, unit, mode, *, kind='chamfer'):
    kwargs = {}
    if mode == _TWO:
        kwargs['distance2_m'] = 0.004
    elif mode == _ANGLE:
        kwargs['angle_rad'] = 0.7
    dialog = SketchCornerDialog(
        window, kind=kind, distance_m=0.003, unit=unit, walls=_lines(),
        **kwargs)
    dialog.show()
    _settle(qapp)
    if dialog._mode is not None:
        assert dialog._mode.currentText() == mode
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    _settle(qapp, 2)


def _park_bottom_right(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(dialog.x() + available.right() - frame.right(),
                dialog.y() + available.bottom() - frame.bottom())
    _settle(qapp, 4)


def _mapped(widget, dialog):
    top = widget.mapTo(dialog, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_fits(dialog, qapp):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    _park_bottom_right(dialog, qapp)
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    box = dialog._buttons
    for which in (QDialogButtonBox.StandardButton.Ok,
                  QDialogButtonBox.StandardButton.Cancel):
        button = box.button(which)
        corner = button.mapToGlobal(button.rect().topLeft())
        assert available.contains(QRect(corner, button.size()))
    box_r = _mapped(box, dialog)
    for widget in (dialog._first_caption, dialog._distance, dialog._mode,
                   dialog._second_caption, dialog._second, dialog._flip,
                   dialog._limit_scroll):
        # The note is clipped to its scroller, so the scroller is its box.
        if widget is None or not widget.isVisible():
            continue
        r = _mapped(widget, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())
        assert r.right() <= dialog.rect().right(), (r.getRect(), dialog.width())
    for caption in (dialog._first_caption, dialog._second_caption):
        if caption is not None and caption.isVisible():
            assert caption.width() >= caption.sizeHint().width()
    for spin in (dialog._distance, dialog._second):
        if spin is not None and spin.isVisible():
            assert spin.width() >= spin.minimumSizeHint().width()


def _oversize(dialog, metres=_OVERSIZE_M):
    # Both legs past the walls, so every mode refuses (Two distances
    # checks each leg on its own wall).
    dialog._distance.setValue(metres / dialog._scale)
    if dialog._mode is not None and dialog._mode.currentText() == _TWO:
        dialog._second.setValue(metres / dialog._scale)


def _assert_note_reaches_hfw(dialog, *, scroll_ok=True):
    note = dialog._limit
    assert note.text()
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    scroll = dialog._limit_scroll
    assert int(note.height()) >= hfw, (note.height(), hfw, note.text())
    bar = scroll.verticalScrollBar()
    if int(scroll.viewport().height()) < hfw:
        # Capped: the rest scrolls, never clipped without a bar.
        assert scroll_ok, (scroll.viewport().height(), hfw)
        assert bar.isVisible() and bar.maximum() > 0
    else:
        assert not bar.isVisible()
    available = dialog.screen().availableGeometry()
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert available.contains(QRect(top, scroll.size()))


def _size(dialog):
    return (int(dialog.width()), int(dialog.height()),
            dialog._form.rowWrapPolicy())


# Every typography cell (#4456 QA2 NIT): the 26 px / 533 pins ran only at
# DPI 144, where the offscreen screen is 533 anyway; a 96 / 120 cell has the
# same 26 px font with other style metrics, so it is pinned too.
CELLS = tuple(pytest.param(dpi, dejavu, id=('dv' if dejavu else 'box')
                           + str(dpi))
              for dejavu in (False, True) for dpi in (96, 120, 144))


# ── 533 px screen, fresh open ────────────────────────────────────────────

@pytest.mark.parametrize('dpi,dejavu', CELLS)
def test_chamfer_fits_533_at_26px(request, dpi, dejavu):
    if not _run_in_cell(request, dpi, dejavu):
        return
    qapp = request.getfixturevalue('qapp')
    window = request.getfixturevalue('window')
    _screen_533(request.getfixturevalue('monkeypatch'))
    _chrome(qapp, '26px')
    wrapped = 0
    for unit in UNITS:
        for mode in MODES:
            dialog = _open(window, qapp, unit, mode)
            try:
                _assert_fits(dialog, qapp)
                wrapped += dialog._form.rowWrapPolicy() == WRAP
                # A live refusal grows the note to its heightForWidth
                # and still leaves OK / Cancel on screen.
                _oversize(dialog)
                _settle(qapp)
                ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
                assert ok.isEnabled() is False, (unit, mode, dialog._limit.text())
                assert "cannot take a" in dialog._limit.text()
                _assert_note_reaches_hfw(dialog)
                _assert_fits(dialog, qapp)
            finally:
                _close(dialog, qapp)
    # DejaVu inch (and every box-font unit) needs captions above fields.
    assert wrapped >= len(MODES)


@pytest.mark.parametrize('dpi,dejavu', CELLS)
def test_mode_switch_keeps_the_size_when_wrapped(request, dpi, dejavu):
    if not _run_in_cell(request, dpi, dejavu):
        return
    qapp = request.getfixturevalue('qapp')
    window = request.getfixturevalue('window')
    _screen_533(request.getfixturevalue('monkeypatch'))
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, 'inch', _EQUAL)
    try:
        assert dialog._form.rowWrapPolicy() == WRAP
        home = (dialog.width(), dialog.height())
        for mode in (_TWO, _ANGLE, _EQUAL):
            dialog._mode.setCurrentText(mode)
            _settle(qapp)
            assert (dialog.width(), dialog.height()) == home
            _assert_fits(dialog, qapp)
    finally:
        _close(dialog, qapp)


# ── live font change == fresh open ───────────────────────────────────────

@pytest.mark.parametrize('dpi,dejavu', CELLS)
def test_live_13_26_13_matches_fresh_on_533(request, dpi, dejavu):
    if not _run_in_cell(request, dpi, dejavu):
        return
    qapp = request.getfixturevalue('qapp')
    window = request.getfixturevalue('window')
    _screen_533(request.getfixturevalue('monkeypatch'))
    fresh = {}
    for spec in ('13px', '26px'):
        _chrome(qapp, spec)
        for unit in UNITS:
            for mode in MODES:
                dialog = _open(window, qapp, unit, mode)
                fresh[spec, unit, mode] = _size(dialog)
                _close(dialog, qapp)
    for unit in UNITS:
        for mode in MODES:
            _chrome(qapp, '13px')
            dialog = _open(window, qapp, unit, mode)
            try:
                assert _size(dialog) == fresh['13px', unit, mode]
                _chrome(qapp, '26px')
                _settle(qapp)
                assert _size(dialog) == fresh['26px', unit, mode], (unit, mode)
                _assert_fits(dialog, qapp)
                _chrome(qapp, '13px')
                _settle(qapp)
                assert _size(dialog) == fresh['13px', unit, mode], (unit, mode)
            finally:
                _close(dialog, qapp)


# ── a screen that fits keeps captions beside fields ──────────────────────

@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_wide_screen_keeps_captions_beside_fields(qapp, window, monkeypatch, spec):
    _screen_wide(monkeypatch)
    _chrome(qapp, spec)
    for kind, mode in (('fillet', _EQUAL), ('chamfer', _EQUAL),
                       ('chamfer', _TWO), ('chamfer', _ANGLE)):
        dialog = _open(window, qapp, 'inch', mode, kind=kind)
        try:
            assert dialog._form.rowWrapPolicy() == KEEP
            caption = _mapped(dialog._first_caption, dialog)
            field = _mapped(dialog._distance, dialog)
            assert caption.right() < field.left()
            assert caption.intersects(QRect(caption.left(), field.top(),
                                            caption.width(), field.height()))
        finally:
            _close(dialog, qapp)


@pytest.mark.parametrize('spec', ('13px', '14pt'))
def test_533_keeps_captions_beside_fields_below_26px(qapp, window,
                                                     monkeypatch, spec):
    _screen_533(monkeypatch)
    _chrome(qapp, spec)
    for mode in MODES:
        dialog = _open(window, qapp, 'inch', mode)
        try:
            assert dialog._form.rowWrapPolicy() == KEEP
            _assert_fits(dialog, qapp)
        finally:
            _close(dialog, qapp)


# ── the refusal note shows every line on a screen that fits ─────────────

@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_refusal_note_shows_in_full(qapp, window, monkeypatch, spec):
    _screen_wide(monkeypatch)
    _chrome(qapp, spec)
    for kind, mode in (('fillet', _EQUAL), ('chamfer', _EQUAL),
                       ('chamfer', _TWO), ('chamfer', _ANGLE)):
        dialog = _open(window, qapp, 'mm', mode, kind=kind)
        try:
            empty = dialog.height()
            _oversize(dialog)
            _settle(qapp)
            assert "cannot take a" in dialog._limit.text()
            _assert_note_reaches_hfw(dialog, scroll_ok=False)
            _assert_fits(dialog, qapp)
            # Back to a size that builds: the note row goes away again.
            _oversize(dialog, 0.003)
            _settle(qapp)
            assert dialog._limit.text() == ''
            assert dialog._limit_scroll.height() == (
                dialog._limit.fontMetrics().height())
            assert dialog.height() == empty
        finally:
            _close(dialog, qapp)
