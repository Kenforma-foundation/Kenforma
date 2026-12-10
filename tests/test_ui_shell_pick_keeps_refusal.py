"""
tests/test_ui_shell_pick_keeps_refusal.py
========================================
A Shell thickness refusal stays on ``_note`` through viewport picks
until that field is corrected. Place/Edit use the production wrappers
and the live pick session; picks go through ``offer_pick``.

Offscreen Qt. Expected copy is the literals written here.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.feature_edit import ShellEdit  # noqa: E402
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, offer_pick,
)
from kenforma.ui.shell_dialog import open_shell_edit, open_shell_place  # noqa: E402
from kenforma.ui.shell_emit import apply_placement  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, current_theme, set_current_theme,
)


THICKNESS_FINITE = 'Shell thickness must be a finite number.'
OVERRIDE_FINITE = 'Override thickness must be a finite number.'
CLICK_HINT = 'Click a face to add an override.'
NAMED_FACE = 'Shell takes a named face.'
OPENING_COPY = "'Box.top' is an opening, so it has no wall thickness."
COMPUTED_COPY = 'Openings are computed in the file — edit them there.'
PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
part.extrude(profile, depth=10.0 * mm, name='Box')
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_pick_session_leak():
    yield
    close_for_run()
    assert active() is None


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = PART):
        self.source = source
        self.writes: list = []
        self.callbacks = 0

    def commit(self, placement):
        self.callbacks += 1
        result = apply_placement(self.source, placement)
        if not isinstance(result, SourceEdit):
            return result
        self.source = result.text
        self.writes.append(result)
        return result


def _click_ok(dialog):
    box = dialog.findChild(QDialogButtonBox)
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    ok.click()


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _restore_app(app, sheet, palette, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _close_dialog(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _cleanup(dialog, app, sheet, palette, theme) -> None:
    close_for_run()
    assert active() is None
    _close_dialog(dialog)
    _assert_app_unchanged(app, sheet, palette, theme)
    _restore_app(app, sheet, palette, theme)


def _refusal_style(dialog) -> str:
    return f'color: {dialog._refusal_hex}; font-weight: 600;'


def _assert_thickness_refusal(dialog) -> None:
    assert dialog._note.text() == THICKNESS_FINITE
    assert dialog._note.text() == 'Shell thickness must be a finite number.'
    assert dialog._note.styleSheet() == _refusal_style(dialog)


def _refuse_default_thickness(dialog, qapp, host=None):
    dialog._thickness.setText('inf')
    _click_ok(dialog)
    qapp.processEvents()
    _assert_thickness_refusal(dialog)
    if host is not None:
        assert host.callbacks == 0
        assert host.writes == []


def test_opening_pick_and_unpick_keep_default_thickness_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        assert active() is not None
        _refuse_default_thickness(dialog, qapp, host)
        before = dialog.openings()
        focused = dialog.focusWidget()
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert dialog.openings() != before
        assert 'Box.side_0' in dialog.openings()
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert 'Box.side_0' not in dialog.openings()
        assert dialog.focusWidget() is focused
        _click_ok(dialog)
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert host.callbacks == 0
        assert host.writes == []
        assert 'part.shell(' not in host.source
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_arm_override_hint_then_pick_restores_default_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        assert dialog._note.text() == CLICK_HINT
        assert dialog._note.text() == 'Click a face to add an override.'
        focused = dialog.focusWidget()
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert dialog.focusWidget() is focused
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_remove_override_row_keeps_thickness_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert dialog._override_list.count() == 1
        dialog._override_list.setCurrentRow(0)
        dialog._remove_override.click()
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert dialog._override_list.count() == 0
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_override_field_edit_keeps_thickness_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        dialog._override_thickness.setText('3 mm')
        dialog._override_thickness.textEdited.emit('3 mm')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_fixing_override_restores_thickness_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        dialog.arm_override()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == 'Override thickness is empty.'
        dialog._override_thickness.setText('3 mm')
        dialog._override_thickness.textEdited.emit('3 mm')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        offer_pick('Box.side_1')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        _click_ok(dialog)
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_armed_override_pick_keeps_stored_row_refusal(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=2.0, openings=('Box.top',),
        face_thickness=(('Box.bottom', float('inf'), 'mm'),),
    )
    dialog = open_shell_edit(
        None, edit, unit='mm', on_commit=committed.append)
    try:
        assert active() is not None
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_FINITE
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        assert dialog._note.text() == 'Click a face to add an override.'
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        assert dialog._note.styleSheet() == _refusal_style(dialog)
        assert committed == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_status_pick_messages_restore_refusal_when_cleared(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        offer_pick('xyz')
        qapp.processEvents()
        assert dialog._note.text() == NAMED_FACE
        assert dialog._note.text() == 'Shell takes a named face.'
        offer_pick('Box.side_0')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.top')
        qapp.processEvents()
        assert dialog._note.text() == OPENING_COPY
        assert dialog._note.text() == (
            "'Box.top' is an opening, so it has no wall thickness.")
        offer_pick('Box.side_1')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_computed_openings_pick_restores_refusal_when_status_clears(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=float('inf'),
        openings=('FACES',), openings_writable=False,
    )
    dialog = open_shell_edit(
        None, edit, unit='mm', on_commit=committed.append)
    try:
        _click_ok(dialog)
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == COMPUTED_COPY
        assert dialog._note.text() == (
            'Openings are computed in the file — edit them there.')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        _click_ok(dialog)
        qapp.processEvents()
        _assert_thickness_refusal(dialog)
        assert committed == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


def test_correction_clears_refusal_and_later_pick_stays_clear(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        _refuse_default_thickness(dialog, qapp, host)
        dialog._thickness.setText('2')
        dialog._thickness.textEdited.emit('2')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._pending_refusal is None
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._pending_refusal is None
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, theme)


@pytest.mark.xdist_group('real_display_focus')
def test_refusal_ink_survives_pick_on_kenforma_stylesheet(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = None
    try:
        dialog = open_shell_place(
            None, 'Box.top', unit='mm', on_commit=host.commit)
        dialog._thickness.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == 'Shell thickness must be a finite number.'
        offer_pick('Box.side_0')
        dialog.hide()
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dialog.show()
        qapp.processEvents()
        assert dialog._refusal_hex.lower() == '#ff8fae'
        assert dialog._note.styleSheet().lower() == (
            'color: #ff8fae; font-weight: 600;')
        assert host.callbacks == 0
        assert host.writes == []
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        close_for_run()
        assert active() is None
        _close_dialog(dialog)
        try:
            _assert_app_unchanged(qapp, sheet, palette, theme)
        finally:
            _restore_app(qapp, sheet, palette, theme)
