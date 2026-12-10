"""
tests/test_ui_l39_dialog_row_fit.py
===================================
Fillet and Chamfer fit their rows through one helper
(kenforma/ui/dialog_row_fit.py, fit_dialog_to_rows; l39_145).

- Fillet's schematic note shows every line after a fresh open or a Type
  switch at 14 pt / 26 px (#4146 UXC M1 / F2: 26 px Edge kept 71 of
  175 px), and the frame stays on the available screen.
- Under the screen cap the schematic is hidden or at least the legible
  floor taken from its painter's own 11 px text metrics, and its top label
  and caption never overlap (#4147 UXC M1': 26 px Vertex squashed to 41 px).
- A round trip returns to the top the dialog had before a fit moved it
  (#4147 NIT y-drift: 26 px Edge -> Vertex -> Edge; live 13 -> 26 -> 13).
- At DPI 144 on a 533 px-wide screen the frame's left and top stay inside
  the available rect (Lead 10:58: keep the minimum width, clamp position).
- At DPI 144 / 26 px the in-row note scroller, when present, stops 8 px
  above OK / Cancel so the last line of a taller inner note is not
  painted on the buttons. If there is no scroller, the note itself stays
  at least 8 px above the buttons (#4160 F1: Fillet Edge slot bottom sat
  on the button top).
- A live return to 13 px at DPI 96 / 120 / 144 matches a fresh 13 px open
  (FU-7: Fillet must not regress vs main).

Real window at 1400x900 under the application QSS, official typography.
The window fixture saves the incoming app font / stylesheet / palette /
theme and restores exactly those.

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
R1     Fillet keeps adjustSize only                    fillet note in full
R2     schematic floor back to 1 px                    legible-or-hidden
R3     no hide below the floor (shrink, then scroll)   scroll only when hidden
R4     no return to the pre-fit top                    round-trip top
R5     no x clamp to the available left                DPI 144 left / top
R6     grow wrapping-note min-height under the cap     note stays in its row
R7     no 8 px gap above OK / Cancel in the scroller   DPI 144 / 26 px gap
=====  ==============================================  ======================
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFormLayout  # noqa: E402

FILLET_TYPES = (0, 1, 2)
CHAMFER_TYPES = (0, 1)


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


def _settle(qapp):
    for _ in range(6):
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


def _open(window, qapp, which, index=0):
    if which == 'fillet':
        from kenforma.ui.fillet_dialog import FilletDialog as Dialog
    else:
        from kenforma.ui.chamfer_dialog import ChamferDialog as Dialog
    dialog = Dialog(window, for_place=True)
    dialog._type.setCurrentIndex(index)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _note_needed(note):
    from kenforma.ui.fillet_dialog import _wrapping_note_needed_height
    return _wrapping_note_needed_height(note)


def _note_in_full(dialog):
    """Every line of the note is shown, or reachable in its scroller."""
    note = dialog._preview
    if not note.isVisible():
        return True
    scroll = getattr(dialog, '_preview_scroll', None)
    if scroll is not None and scroll.isVisible():
        return note.height() >= _note_needed(note)
    return note.height() >= _note_needed(note)


def _label_metrics(schematic):
    font = QFont(schematic.font())
    font.setPixelSize(11)
    return QFontMetrics(font)


def _legible_floor(schematic):
    # Painter's own text: top label baseline 40, two lines of drawing,
    # caption baseline 8 above the bottom edge.
    metrics = _label_metrics(schematic)
    return 40 + metrics.descent() + 2 * metrics.height() + metrics.ascent() + 8


def _labels_apart(schematic):
    metrics = _label_metrics(schematic)
    top = QRect(0, 40 - metrics.ascent(), schematic.width(), metrics.height())
    caption = QRect(0, schematic.height() - 8 - metrics.ascent(),
                    schematic.width(), metrics.height())
    return not top.intersects(caption)


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert frame.x() >= available.x()
    assert frame.y() >= available.y()
    if frame.width() <= available.width():
        assert frame.x() + frame.width() <= available.x() + available.width()
    assert frame.y() + frame.height() <= available.y() + available.height()
    buttons = dialog._buttons
    bottom = buttons.mapTo(dialog, buttons.rect().bottomLeft()).y()
    assert bottom < dialog.height()
    scroll = getattr(dialog, '_preview_scroll', None)
    if scroll is not None and scroll.isVisible():
        # Overflow lives in the scroller; the frame still fits.
        return
    # Every row has the height it needs at this width (no crop or overlap).
    needed = dialog.layout().totalHeightForWidth(dialog.width())
    assert needed <= dialog.height(), (
        f'rows need {needed} px, dialog is {dialog.height()}')


def _note_slot_rect(dialog):
    slot = getattr(dialog, '_preview_scroll', None) or dialog._preview
    return QRect(slot.mapTo(dialog, slot.rect().topLeft()), slot.size())


def _assert_note_stays_in_row(dialog):
    """The wrapping note never covers Type / Faces / Radius labels or OK."""
    slot_r = _note_slot_rect(dialog)
    buttons = dialog._buttons
    btn_r = QRect(buttons.mapTo(dialog, buttons.rect().topLeft()),
                  buttons.size())
    assert not slot_r.intersects(btn_r), (
        f'note slot {slot_r} overlaps button box {btn_r}')
    skip = {dialog._preview, getattr(dialog, '_preview_scroll', None),
            getattr(dialog, '_schematic', None)}
    hits = []
    form = dialog._form
    for i in range(form.rowCount()):
        for role in (QFormLayout.ItemRole.LabelRole,
                     QFormLayout.ItemRole.FieldRole):
            item = form.itemAt(i, role)
            widget = item.widget() if item is not None else None
            if widget is None or widget in skip:
                continue
            if not widget.isVisible():
                continue
            note = getattr(dialog, '_note', None)
            if widget is note and not widget.text():
                continue
            other = QRect(widget.mapTo(dialog, widget.rect().topLeft()),
                          widget.size())
            if slot_r.intersects(other):
                label = widget.objectName() or (
                    widget.text()[:24] if hasattr(widget, 'text')
                    and widget.text() else type(widget).__name__)
                hits.append(label)
    assert not hits, f'note slot {slot_r} overlaps {hits}'
    _assert_on_screen(dialog)
    assert _note_in_full(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ('14pt', '26px'))
@pytest.mark.parametrize('index', FILLET_TYPES)
def test_fillet_note_shows_in_full_on_open_and_switch(qapp, window, font_spec,
                                                     index):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, 'fillet', index)
    try:
        assert _note_in_full(dialog), (
            f'{dialog._type.currentText()} at {font_spec}: note '
            f'{dialog._preview.height()} of {_note_needed(dialog._preview)} px')
        _assert_on_screen(dialog)
        for other in FILLET_TYPES:
            dialog._type.setCurrentIndex(other)
            _settle(qapp)
            assert _note_in_full(dialog), (
                f'switch to {dialog._type.currentText()} at {font_spec}: '
                f'note {dialog._preview.height()} of '
                f'{_note_needed(dialog._preview)} px')
            _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('which,types', (('fillet', FILLET_TYPES),
                                         ('chamfer', CHAMFER_TYPES)))
def test_schematic_is_legible_or_hidden_at_26px(qapp, window, which, types):
    _chrome(qapp, '26px')
    for index in types:
        dialog = _open(window, qapp, which, index)
        try:
            schematic = dialog._schematic
            if schematic.isVisible():
                assert schematic.height() >= _legible_floor(schematic), (
                    f'{which} {dialog._type.currentText()}: schematic '
                    f'{schematic.height()} px < floor '
                    f'{_legible_floor(schematic)}')
                assert _labels_apart(schematic)
            scroll = getattr(dialog, '_preview_scroll', None)
            if scroll is not None and scroll.isVisible():
                # Scrolling the note is the last resort: the schematic
                # goes first.
                assert not schematic.isVisible(), (
                    f'{which} {dialog._type.currentText()}: note scrolls '
                    f'while the schematic still shows')
            assert _note_in_full(dialog)
            _assert_on_screen(dialog)
        finally:
            _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
def test_type_round_trip_returns_to_the_pre_fit_top(qapp, window):
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, 'chamfer', 0)
    try:
        top = dialog.frameGeometry().y()
        dialog._type.setCurrentIndex(1)
        _settle(qapp)
        _assert_on_screen(dialog)
        dialog._type.setCurrentIndex(0)
        _settle(qapp)
        assert dialog.frameGeometry().y() == top
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('which,index', (('chamfer', 1), ('fillet', 1)))
def test_font_round_trip_returns_to_the_pre_fit_top(qapp, window, which,
                                                    index):
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, which, index)
    try:
        top = dialog.frameGeometry().y()
        _chrome(qapp, '26px')
        _assert_on_screen(dialog)
        _chrome(qapp, '13px')
        assert dialog.frameGeometry().y() == top
    finally:
        _close(dialog, qapp)


_DPI_PROBE = textwrap.dedent('''
    import os, sys
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = '1.5'
    sys.path.insert(0, os.getcwd())
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication
    app = QApplication([])
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.chamfer_dialog import ChamferDialog
    from kenforma.ui.fillet_dialog import FilletDialog
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    font = QFont(app.font().family())
    font.setPixelSize(26)
    app.setFont(font)
    app.setStyleSheet(sheet.replace('font-size: 13px;', 'font-size: 26px;'))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    for _ in range(6):
        app.processEvents()
    for cls, types in ((ChamferDialog, (0, 1)), (FilletDialog, (0, 1, 2))):
        for index in types:
            dialog = cls(win, for_place=True)
            dialog._type.setCurrentIndex(index)
            dialog.show()
            for _ in range(6):
                app.processEvents()
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            print(cls.__name__, index, frame.x(), frame.y(),
                  available.x(), available.y(), frame.width(),
                  available.width(), flush=True)
            dialog.close()
            dialog.deleteLater()
            app.processEvents()
''')


def test_dpi_144_frame_left_and_top_stay_on_screen():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, '-c', _DPI_PROBE], cwd=root, capture_output=True,
        text=True, timeout=240)
    rows = [line.split() for line in result.stdout.splitlines()
            if line.startswith(('ChamferDialog', 'FilletDialog'))]
    assert len(rows) == 5, result.stderr[-2000:]
    for name, index, fx, fy, ax, ay, fw, aw in rows:
        assert int(fx) >= int(ax), (name, index, fx, ax, fw, aw)
        assert int(fy) >= int(ay), (name, index, fy, ay)


_DPI_BUTTON_GAP_PROBE = textwrap.dedent("""
    import os, sys
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = '1.5'
    sys.path.insert(0, os.getcwd())
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication, QDialogButtonBox
    app = QApplication([])
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.chamfer_dialog import ChamferDialog
    from kenforma.ui.fillet_dialog import FilletDialog
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    font = QFont(app.font().family())
    font.setPixelSize(26)
    app.setFont(font)
    app.setStyleSheet(sheet.replace('font-size: 13px;', 'font-size: 26px;'))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    for _ in range(6):
        app.processEvents()
    rows = ((FilletDialog, (0, 1, 2)), (ChamferDialog, (0, 1)))
    for cls, types in rows:
        for index in types:
            dialog = cls(win, for_place=True)
            dialog._type.setCurrentIndex(index)
            dialog.show()
            gap = top = by = None
            buttons = scroll = None
            for _ in range(24):
                app.processEvents()
                buttons = dialog.findChild(QDialogButtonBox)
                scroll = getattr(dialog, '_preview_scroll', None)
                if buttons is None or scroll is None:
                    continue
                top = scroll.mapTo(dialog, scroll.rect().topLeft()).y()
                by = buttons.mapTo(dialog, buttons.rect().topLeft()).y()
                gap = by - (top + scroll.height())
                if top > 0 and gap >= 8:
                    break
            if buttons is None:
                print(cls.__name__, index, 'no-buttons', flush=True)
            elif scroll is not None:
                print(cls.__name__, index, 'scroll', gap, top,
                      scroll.height(), by, flush=True)
            else:
                preview = getattr(dialog, '_preview', None)
                if preview is None:
                    print(cls.__name__, index, 'no-note', flush=True)
                else:
                    ny = preview.mapTo(
                        dialog, preview.rect().topLeft()).y()
                    by = buttons.mapTo(
                        dialog, buttons.rect().topLeft()).y()
                    note_gap = by - (ny + preview.height())
                    print(cls.__name__, index, 'note', note_gap, ny,
                          preview.height(), by, flush=True)
            dialog.close()
            dialog.deleteLater()
            app.processEvents()
""")


def test_dpi_144_note_scroller_leaves_a_gap_above_the_buttons():
    """#4160 F1: at DPI 144 / 26 px the scroller (or note) must not sit on OK."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, '-c', _DPI_BUTTON_GAP_PROBE], cwd=root,
        capture_output=True, text=True, timeout=240)
    rows = [line.split() for line in result.stdout.splitlines()
            if line.startswith(('ChamferDialog', 'FilletDialog'))]
    assert len(rows) == 5, result.stderr[-2000:]
    for name, index, *rest in rows:
        assert rest, (name, index, rest)
        kind = rest[0]
        if kind == 'scroll':
            gap = int(rest[1])
            assert gap >= 8, (name, index, gap, rest)
        elif kind == 'note':
            note_gap = int(rest[1])
            assert note_gap >= 8, (name, index, note_gap, rest)
        else:
            raise AssertionError((name, index, rest))



_DPI_ROUNDTRIP_PROBE = textwrap.dedent('''
    import os, sys
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = sys.argv[1]
    sys.path.insert(0, os.getcwd())
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication
    app = QApplication([])
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.chamfer_dialog import ChamferDialog
    from kenforma.ui.fillet_dialog import FilletDialog
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)

    def chrome(spec):
        font = QFont(app.font().family())
        if spec.endswith('px'):
            font.setPixelSize(int(spec[:-2]))
        else:
            font.setPointSize(int(spec[:-2]))
        app.setFont(font)
        app.setStyleSheet(sheet.replace('font-size: 13px;',
                                        f'font-size: {spec};'))
        for _ in range(6):
            app.processEvents()

    def settle():
        for _ in range(6):
            app.processEvents()

    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    settle()
    which = sys.argv[2]
    Dialog = FilletDialog if which == 'fillet' else ChamferDialog
    types = (0, 1, 2) if which == 'fillet' else (0, 1)
    chrome('13px')
    fresh = {}
    for index in types:
        dialog = Dialog(win, for_place=True)
        dialog._type.setCurrentIndex(index)
        dialog.show()
        settle()
        fresh[index] = (dialog.width(), dialog.height())
        print('fresh', which, index, dialog.width(), dialog.height(), flush=True)
        dialog.close()
        dialog.deleteLater()
        app.processEvents()
    for start_spec in ('26px', '14pt'):
        for index in types:
            chrome('13px')
            dialog = Dialog(win, for_place=True)
            dialog._type.setCurrentIndex(index)
            dialog.show()
            settle()
            chrome(start_spec)
            chrome('13px')
            live = (dialog.width(), dialog.height())
            print('live', which, start_spec, index, live[0], live[1],
                  fresh[index][0], fresh[index][1], flush=True)
            dialog.close()
            dialog.deleteLater()
            app.processEvents()
''')


@pytest.mark.parametrize('which', ('fillet', 'chamfer'))
@pytest.mark.parametrize('scale', ('1', '1.25', '1.5'))
def test_live_13px_matches_fresh_open_at_dpi(which, scale):
    """FU-7: live 26px/14pt -> 13px equals a fresh 13 px open (no leftover)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        [sys.executable, '-c', _DPI_ROUNDTRIP_PROBE, scale, which],
        cwd=root, capture_output=True, text=True, timeout=240)
    rows = [line.split() for line in result.stdout.splitlines()
            if line.startswith('live')]
    expected = 6 if which == 'fillet' else 4
    assert len(rows) == expected, result.stderr[-2000:] or result.stdout[-2000:]
    for _tag, name, spec, index, lw, lh, fw, fh in rows:
        assert (int(lw), int(lh)) == (int(fw), int(fh)), (
            f'{name} DPI scale {scale} {spec} type {index}: live {lw}x{lh} '
            f'vs fresh {fw}x{fh}')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ('14pt', '26px'))
@pytest.mark.parametrize('which,types', (('fillet', FILLET_TYPES),
                                         ('chamfer', CHAMFER_TYPES)))
def test_note_stays_in_row_at_large_chrome(qapp, window, which, types,
                                           font_spec):
    """Round-1: wrapping note never covers labels or OK (fresh + live 13)."""
    _chrome(qapp, font_spec)
    for index in types:
        dialog = _open(window, qapp, which, index)
        try:
            _assert_note_stays_in_row(dialog)
        finally:
            _close(dialog, qapp)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp, which, index)
        try:
            _chrome(qapp, font_spec)
            _assert_note_stays_in_row(dialog)
        finally:
            _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
def test_clamp_moves_y_without_return_to_home(qapp, window):
    """UI MEDIUM: clamp moves the frame up; not only a height shrink."""
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, 'chamfer', 1)
    try:
        available = dialog.screen().availableGeometry()
        dialog.move(dialog.x(), available.y() + 80)
        dialog.resize(dialog.width(), available.height() - 40)
        dialog._return_to_home_top = lambda home=None: None
        dialog._clamp_frame_to_available()
        frame = dialog.frameGeometry()
        assert frame.y() >= available.y()
        assert (frame.y() + frame.height()
                <= available.y() + available.height())
        assert frame.y() < available.y() + 80
    finally:
        _close(dialog, qapp)


_DPI_NOTE_ROW_PROBE = textwrap.dedent('''
    import os, sys
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_SCALE_FACTOR'] = sys.argv[1]
    spec = sys.argv[2]
    font_path = sys.argv[3] if len(sys.argv) > 3 else ''
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QFont, QFontDatabase
    from PyQt6.QtWidgets import QApplication, QFormLayout
    app = QApplication([])
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.chamfer_dialog import ChamferDialog
    from kenforma.ui.fillet_dialog import (
        FilletDialog, _wrapping_note_needed_height)
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    family = app.font().family()
    if font_path:
        fid = QFontDatabase.addApplicationFont(font_path)
        families = QFontDatabase.applicationFontFamilies(fid)
        if families:
            family = families[0]

    def chrome(s):
        font = QFont(family)
        if s.endswith('px'):
            font.setPixelSize(int(s[:-2]))
        else:
            font.setPointSize(int(s[:-2]))
        app.setFont(font)
        app.setStyleSheet(sheet.replace('font-size: 13px;',
                                        f'font-size: {s};'))
        for _ in range(6):
            app.processEvents()

    def check(dialog):
        slot = getattr(dialog, '_preview_scroll', None) or dialog._preview
        slot_r = QRect(slot.mapTo(dialog, slot.rect().topLeft()), slot.size())
        buttons = dialog._buttons
        btn_r = QRect(buttons.mapTo(dialog, buttons.rect().topLeft()),
                      buttons.size())
        if slot_r.intersects(btn_r):
            return 'buttons'
        skip = {dialog._preview, getattr(dialog, '_preview_scroll', None),
                getattr(dialog, '_schematic', None)}
        form = dialog._form
        for i in range(form.rowCount()):
            for role in (QFormLayout.ItemRole.LabelRole,
                         QFormLayout.ItemRole.FieldRole):
                item = form.itemAt(i, role)
                widget = item.widget() if item is not None else None
                if widget is None or widget in skip:
                    continue
                if not widget.isVisible():
                    continue
                if widget is dialog._note and not widget.text():
                    continue
                other = QRect(
                    widget.mapTo(dialog, widget.rect().topLeft()),
                    widget.size())
                if slot_r.intersects(other):
                    return widget.objectName() or type(widget).__name__
        available = dialog.screen().availableGeometry()
        frame = dialog.frameGeometry()
        if frame.y() < available.y() or (
                frame.y() + frame.height()
                > available.y() + available.height()):
            return 'frame'
        if (frame.width() <= available.width()
                and (frame.x() < available.x()
                     or frame.x() + frame.width()
                     > available.x() + available.width())):
            return 'frame'
        note = dialog._preview
        if note.isVisible() and note.height() < _wrapping_note_needed_height(
                note):
            return 'crop'
        return 'ok'

    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    for _ in range(6):
        app.processEvents()
    for which, cls, types in (('fillet', FilletDialog, (0, 1, 2)),
                              ('chamfer', ChamferDialog, (0, 1))):
        for index in types:
            chrome(spec)
            dialog = cls(win, for_place=True)
            dialog._type.setCurrentIndex(index)
            dialog.show()
            for _ in range(6):
                app.processEvents()
            print('fresh', which, index, check(dialog),
                  int(dialog._preview_scroll is not None), flush=True)
            dialog.close()
            dialog.deleteLater()
            app.processEvents()
            chrome('13px')
            dialog = cls(win, for_place=True)
            dialog._type.setCurrentIndex(index)
            dialog.show()
            for _ in range(6):
                app.processEvents()
            chrome(spec)
            print('live', which, index, check(dialog),
                  int(dialog._preview_scroll is not None), flush=True)
            dialog.close()
            dialog.deleteLater()
            app.processEvents()
''')


_DEJAVU_FONT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'kenforma', 'sketch', 'fonts', 'DejaVuSans.ttf')


@pytest.mark.parametrize('font_kind', ('box', 'dejavu'))
@pytest.mark.parametrize('spec', ('26px', '14pt'))
@pytest.mark.parametrize('scale', ('1', '1.25', '1.5'))
def test_note_stays_in_row_at_dpi(scale, spec, font_kind):
    """Round-1 pin: Fillet and Chamfer, every Type, box and DejaVu, DPI."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    extra = []
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    if font_kind == 'dejavu':
        if not os.path.isfile(_DEJAVU_FONT):
            pytest.skip('bundled DejaVu not on this host')
        extra = [_DEJAVU_FONT]
        font_dir = os.path.dirname(_DEJAVU_FONT)
        conf = os.path.join(os.environ.get('TMPDIR', '/tmp'),
                            f'kenforma-fc-dejavu-{os.getpid()}.conf')
        with open(conf, 'w', encoding='utf-8') as handle:
            handle.write(
                '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM '
                '"fonts.dtd"><fontconfig>'
                f'<dir>{font_dir}</dir></fontconfig>')
        env['FONTCONFIG_FILE'] = conf
    result = subprocess.run(
        [sys.executable, '-c', _DPI_NOTE_ROW_PROBE, scale, spec, *extra],
        cwd=root, capture_output=True, text=True, timeout=240, env=env)
    rows = [line.split() for line in result.stdout.splitlines()
            if line.startswith(('fresh', 'live'))]
    assert len(rows) == 10, result.stderr[-2000:] or result.stdout[-2000:]
    for kind, which, index, status, *_rest in rows:
        assert status == 'ok', (
            f'{kind} {which} type {index} at {spec} scale {scale} '
            f'{font_kind}: {status} {result.stdout[-1500:]}')
    if scale in ('1.25', '1.5') and spec == '26px':
        # R6: under the cap the Full Round / Vertex path must scroll
        # (schematic hidden, note in its row) — growing min-height past
        # the client is the round-1 HIGH.
        scrolled = [int(row[-1]) for row in rows
                    if row[1] in ('fillet', 'chamfer')
                    and int(row[2]) == (1 if row[1] == 'fillet' else 1)]
        assert any(scrolled), (
            f'scale {scale} {spec} {font_kind}: expected a scroller on '
            f'Full Round / Vertex under the cap')
