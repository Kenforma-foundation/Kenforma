"""
tests/test_ui_extrude_conditions_thin_note.py
============================================
Visible Thin-unavailable reason on Cut + up-to, and no schematic
taper for a zero or invalid draft. Display tier.

Host / dialog helpers are copied from
``tests/test_ui_product_extrude_conditions.py``. This file does not
pin schematic caption text.

UXC: review the note's placement and copy on the PNGs under
``/tmp/batch-l5-thin-note-*.png`` (futuristic_blue and ubuntu_purple).
This file does not claim a UXC verdict. Listed in QUICK_XVFB_EXTRA so
hardware quick's xvfb step collects it.

Behaviour mutant table (each turns the named pin red; not a source grep):

================  ========================================================  ==============================================
id                mutant                                                    pin
================  ========================================================  ==============================================
M2                ``set_current_theme`` walks leftover top-levels           ``test_thin_unavailable_note_colors_and_screenshots``
================  ========================================================  ==============================================
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.product_extrude_conditions import (  # noqa: E402
    END_BLIND,
    END_MIDPLANE,
    END_TWO_DIRECTION,
    END_UP_TO_BODY,
    END_UP_TO_FACE,
    END_UP_TO_VERTEX,
    KIND_BOSS,
    KIND_CUT,
    document_length_unit,
)
from kenforma.ui.product_extrude_conditions_dialog import (  # noqa: E402
    ExtrudeConditionsDialog,
)
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from kenforma.ui import theme as _theme_mod  # noqa: E402

from ._ui_window import _flush_deferred_delete  # noqa: E402

pytestmark = pytest.mark.display

HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm
height = 10.0 * mm

@part.sketch(part.XY_plane, name='plate_profile')
def plate_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(plate_profile, depth=height, name='Plate')
part.reference_point(face='Plate.top', name='V1')

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(10.0 * mm, 10.0 * mm), (20.0 * mm, 10.0 * mm),
         (20.0 * mm, 20.0 * mm), (10.0 * mm, 20.0 * mm)],
        name='boss',
    )
    return sk

@part.sketch(part.plane_from_face('Plate.top'), name='cut_profile')
def cut_profile(sk):
    sk.polyline(
        [(10.0 * mm, 10.0 * mm), (30.0 * mm, 10.0 * mm),
         (30.0 * mm, 30.0 * mm), (10.0 * mm, 30.0 * mm)],
        name='slot',
    )
    return sk
"""

_NOTE_TEXT = (
    'A thin cut cannot combine with an up-to target. '
    'Choose Blind or Mid-plane to cut a thin wall.'
)
_PINNED_NOTE_COLOR = {
    'futuristic_blue': '#C3D0E2',
    'ubuntu_purple': '#E0CDDA',
}
_SHOT_PREFIX = '/tmp/batch-l5-thin-note'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _host(source=HOST):
    held = {'text': source, 'undo': [], 'part': _run(source)}
    editor = SimpleNamespace(text=lambda: held['text'])

    def replace(after, *, label):
        held['undo'].append(held['text'])
        held['text'] = after
        held['writes'] = held.get('writes', 0) + 1
        held['part'] = _run(after)
        return True

    window = SimpleNamespace(
        _editor=editor,
        _last_part=held['part'],
        _mate_result=None,
        _statusbar=SimpleNamespace(show_error=lambda *_a, **_k: None),
        _replace_feature_source=replace,
        _feature_source_undo=lambda: None,
    )
    held['window'] = window

    def source_get():
        return held['text']

    def apply_edit(edit):
        return replace(edit.text, label=edit.summary)

    held['source_get'] = source_get
    held['apply_edit'] = apply_edit
    return held


def _dialog(held, *, kind=KIND_BOSS, source=None):
    text = held['text'] if source is None else source
    dlg = ExtrudeConditionsDialog(
        None,
        kind=kind,
        source=text,
        part=held['part'],
        apply_edit=held['apply_edit'],
        source_get=held['source_get'],
        unit=document_length_unit(text, held['part']),
    )
    return dlg


def _select_data(combo, value) -> None:
    index = combo.findData(value)
    assert index >= 0, value
    combo.setCurrentIndex(index)


def _cleanup(dialogs) -> None:
    for dialog in dialogs:
        if dialog is None:
            continue
        try:
            dialog.close()
            dialog.deleteLater()
        except RuntimeError:
            pass
    _flush_deferred_delete()


def _noop_app_repaint(_theme) -> None:
    return None


def _set_current_theme_no_app_repaint(theme) -> None:
    """Switch ``current_theme()`` without walking leftover top-levels.

    ``set_current_theme`` calls ``_repaint_application``, which
    ``setStyleSheet``s the QApplication and walks ``allWidgets()``.
    Earlier tests in the same worker leave sip wrappers whose C++
    objects are gone; that walk is a segfault (hardware full, gw0,
    43647008429). Dialogs under test read ``current_theme()`` at
    construction, so the app-wide polish is not needed here.
    """
    previous = _theme_mod._repaint_application
    _theme_mod._repaint_application = _noop_app_repaint
    try:
        set_current_theme(theme, settings=None)
    finally:
        _theme_mod._repaint_application = previous


def _close_dead_top_levels(app) -> None:
    """Finish queued ``deleteLater`` so leftover sip wrappers are gone.

    Does not close live top-levels: those may be module-scoped windows
    from another file on this worker.
    """
    _flush_deferred_delete()
    for widget in list(app.topLevelWidgets()):
        try:
            widget.objectName()
        except RuntimeError:
            pass


@contextmanager
def _no_leak(app, dialogs):
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    try:
        yield
    finally:
        _cleanup(dialogs)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        _set_current_theme_no_app_repaint(previous_theme)


def _restore_chrome(app, sheet, palette, theme) -> None:
    _close_dead_top_levels(app)
    _set_current_theme_no_app_repaint(theme)
    # sheet / palette are snapshots for the caller. Do not rewrite the
    # application stylesheet or palette: those polish every top-level,
    # including wrappers left by earlier tests.
    QApplication.processEvents()


def _far_half(preview) -> float:
    return 22.0 if (preview._draft and preview._draft_outward) else (
        8.0 if preview._draft else 14.0)


def _rule_color(sheet: str, selector: str) -> str:
    match = re.search(
        rf'{re.escape(selector)}\s*\{{[^}}]*color:\s*(#[0-9A-Fa-f]{{6}})',
        sheet,
    )
    assert match is not None, sheet
    return match.group(1)


def _assert_note_visible(dlg) -> None:
    dlg.show()
    QApplication.processEvents()
    note = dlg.findChild(QLabel, 'conditionsThinUnavailable')
    assert note is dlg._thin_unavailable
    assert note.objectName() == 'conditionsThinUnavailable'
    assert note.wordWrap() is True
    assert note.isVisible() is True
    assert note.text() == _NOTE_TEXT
    assert dlg._thin.isEnabled() is False
    assert dlg._thin.isChecked() is False
    assert dlg._thin.accessibleDescription() == _NOTE_TEXT


def _assert_note_hidden(dlg, *, thin_enabled: bool, thin_checked: bool) -> None:
    dlg.show()
    QApplication.processEvents()
    note = dlg.findChild(QLabel, 'conditionsThinUnavailable')
    assert note is dlg._thin_unavailable
    assert note.isVisible() is False
    assert dlg._thin.accessibleDescription() == ''
    assert dlg._thin.isEnabled() is thin_enabled
    assert dlg._thin.isChecked() is thin_checked


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{_SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def test_cut_up_to_face_shows_thin_unavailable_note(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_CUT)
        dialogs.append(dlg)
        _select_data(dlg._kind, KIND_CUT)
        _select_data(dlg._end, END_UP_TO_FACE)
        _assert_note_visible(dlg)
        assert dlg._thin.toolTip() == (
            'A thin cut cannot combine with an up-to target.')


def test_cut_up_to_vertex_and_body_show_thin_unavailable_note(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_CUT)
        dialogs.append(dlg)
        _select_data(dlg._kind, KIND_CUT)
        _select_data(dlg._end, END_UP_TO_VERTEX)
        _assert_note_visible(dlg)
        _select_data(dlg._end, END_UP_TO_BODY)
        _assert_note_visible(dlg)


def test_returning_to_blind_hides_note_and_does_not_recheck_thin(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_CUT)
        dialogs.append(dlg)
        _select_data(dlg._kind, KIND_CUT)
        _select_data(dlg._end, END_BLIND)
        dlg._thin.setChecked(True)
        assert dlg._thin.isChecked() is True
        _select_data(dlg._end, END_UP_TO_FACE)
        _assert_note_visible(dlg)
        _select_data(dlg._end, END_BLIND)
        _assert_note_hidden(dlg, thin_enabled=True, thin_checked=False)
        _select_data(dlg._end, END_MIDPLANE)
        _assert_note_hidden(dlg, thin_enabled=True, thin_checked=False)


def test_boss_up_to_face_hides_thin_unavailable_note(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_BOSS)
        dialogs.append(dlg)
        _select_data(dlg._kind, KIND_BOSS)
        _select_data(dlg._end, END_UP_TO_FACE)
        _assert_note_hidden(dlg, thin_enabled=True, thin_checked=False)
        _select_data(dlg._end, END_TWO_DIRECTION)
        _assert_note_hidden(dlg, thin_enabled=True, thin_checked=False)

        cut = _dialog(held, kind=KIND_CUT)
        dialogs.append(cut)
        _select_data(cut._kind, KIND_CUT)
        _select_data(cut._end, END_UP_TO_FACE)
        _assert_note_visible(cut)
        _select_data(cut._kind, KIND_BOSS)
        _assert_note_hidden(cut, thin_enabled=True, thin_checked=False)


def test_zero_and_invalid_draft_draw_no_taper(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_BOSS)
        dialogs.append(dlg)
        _select_data(dlg._end, END_BLIND)
        dlg._draft.setText('')
        QApplication.processEvents()
        assert dlg._preview._draft is False
        no_draft_half = _far_half(dlg._preview)

        dlg._draft.setText('0')
        QApplication.processEvents()
        assert dlg._preview._draft is False
        assert _far_half(dlg._preview) == no_draft_half

        dlg._draft.setText('abc')
        QApplication.processEvents()
        assert dlg._preview._draft is False
        assert _far_half(dlg._preview) == no_draft_half

        dlg._draft.setText('3')
        QApplication.processEvents()
        assert dlg._preview._draft is True
        assert dlg._preview._draft_outward is True
        assert _far_half(dlg._preview) != no_draft_half

        dlg._draft.setText('-3')
        QApplication.processEvents()
        assert dlg._preview._draft is True
        assert dlg._preview._draft_outward is False
        assert _far_half(dlg._preview) != no_draft_half


def _rect_in(widget, host):
    rect = widget.rect()
    rect.moveTopLeft(widget.mapTo(host, rect.topLeft()))
    return rect


def _assert_note_not_clipped(dlg) -> None:
    dlg.show()
    QApplication.processEvents()
    note = dlg._thin_unavailable
    assert note.isVisible() is True
    assert note.width() > 0
    needed = note.heightForWidth(note.width())
    assert needed > 0
    assert note.height() >= needed
    cap = dlg._available_dialog_height()
    assert dlg.height() >= min(dlg.minimumSizeHint().height(), cap)
    note_rect = _rect_in(note, dlg)
    next_rect = _rect_in(dlg._thickness, dlg)
    assert note_rect.bottom() < next_rect.top()
    visible = note.visibleRegion().boundingRect()
    assert visible.height() >= note.height()


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize(
    'toggle_after_show',
    [True, False],
    ids=('open-then-toggle', 'direct-open'),
)
def test_thin_unavailable_note_is_not_clipped(qapp, toggle_after_show):
    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialogs = []
    try:
        _close_dead_top_levels(app)
        held = _host()
        for theme in (PALETTE_A, PALETTE_B):
            _set_current_theme_no_app_repaint(theme)
            dlg = _dialog(held, kind=KIND_CUT)
            dialogs.append(dlg)
            dlg.setPalette(app.style().standardPalette())
            if toggle_after_show:
                dlg.show()
                QApplication.processEvents()
            _select_data(dlg._kind, KIND_CUT)
            _select_data(dlg._end, END_UP_TO_FACE)
            _assert_note_visible(dlg)
            _assert_note_not_clipped(dlg)
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        _cleanup(dialogs)
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme


def test_hiding_thin_unavailable_note_shrinks_to_default(qapp):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_CUT)
        dialogs.append(dlg)
        dlg.show()
        QApplication.processEvents()
        pre_h = dlg.height()
        assert pre_h == 720
        pre_band = (
            dlg._buttons.geometry().top() - dlg._name.geometry().bottom())
        _select_data(dlg._kind, KIND_CUT)
        _select_data(dlg._end, END_UP_TO_FACE)
        QApplication.processEvents()
        grown = dlg.height()
        _select_data(dlg._end, END_BLIND)
        assert grown >= pre_h
        QApplication.processEvents()
        hidden_h = dlg.height()
        assert hidden_h <= pre_h
        assert hidden_h >= 720
        band = dlg._buttons.geometry().top() - dlg._name.geometry().bottom()
        assert abs(band - pre_band) <= 8

        pair = None
        for _ in range(20):
            _select_data(dlg._end, END_UP_TO_FACE)
            QApplication.processEvents()
            up_h = dlg.height()
            _select_data(dlg._end, END_BLIND)
            QApplication.processEvents()
            current = (up_h, dlg.height())
            if pair is None:
                pair = current
            assert current == pair


def test_thin_unavailable_grow_clamps_to_available_geometry(qapp, monkeypatch):
    dialogs = []
    with _no_leak(qapp, dialogs):
        held = _host()
        dlg = _dialog(held, kind=KIND_CUT)
        dialogs.append(dlg)
        monkeypatch.setattr(dlg, '_available_dialog_height', lambda: 700)
        _select_data(dlg._kind, KIND_CUT)
        _select_data(dlg._end, END_UP_TO_FACE)
        dlg.show()
        QApplication.processEvents()
        assert dlg.height() <= 700


@pytest.mark.xdist_group('app_chrome')
def test_thin_unavailable_note_colors_and_screenshots(qapp):
    from kenforma.ui import product_extrude_conditions_dialog as dialog_mod

    assert '_THIN_UNAVAILABLE_NOTE' not in dialog_mod.__all__
    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialogs = []
    real_repaint = _theme_mod._repaint_application

    def _forbid_app_repaint(theme):
        raise AssertionError(
            f'_repaint_application({theme.name!r}) walked leftover widgets'
        )

    _theme_mod._repaint_application = _forbid_app_repaint
    try:
        _close_dead_top_levels(app)
        held = _host()
        for theme in (PALETTE_A, PALETTE_B):
            _set_current_theme_no_app_repaint(theme)
            dlg = _dialog(held, kind=KIND_CUT)
            dialogs.append(dlg)
            dlg.setPalette(app.style().standardPalette())
            _select_data(dlg._kind, KIND_CUT)
            _select_data(dlg._end, END_UP_TO_FACE)
            _assert_note_visible(dlg)
            pinned = _PINNED_NOTE_COLOR[theme.name]
            assert _rule_color(
                dlg.styleSheet(), 'QLabel#conditionsThinUnavailable',
            ) == pinned
            color = dlg._thin_unavailable.palette().color(
                QPalette.ColorRole.WindowText)
            assert color.name().upper() == pinned
            _shot(dlg, theme.name)
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        _theme_mod._repaint_application = real_repaint
        _cleanup(dialogs)
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
