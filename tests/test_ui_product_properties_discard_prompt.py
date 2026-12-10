"""
tests/test_ui_product_properties_discard_prompt.py
=================================================
Production dirty-close prompt for Part Properties… (Esc / Cancel / close).

The confirmation hook already existed; production never assigned
``_ask_discard``. This file drives the QMessageBox fallback the way a
user hits Esc, Cancel, or the window close button. It never blocks on
a real modal: ``QMessageBox.exec`` is monkeypatched to pick a button
by text, record the box, and return. A 10 s hang guard fails instead
of hanging. Headless/unshown dialogs never prompt.

Display limits
--------------
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()`` of
the prompt over the dialog (``/tmp/batch-l5-properties-discard-*.png``),
not a GPU viewport. Keyboard Esc uses ``xdist_group real_display_focus``.
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_qt

require_qt()

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt6.QtCore import QEvent, QTimer, Qt                  # noqa: E402
from PyQt6.QtGui import QPainter, QPalette, QPixmap          # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QMessageBox,
)

from kenforma.color import ColorRegistry                     # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui import product_properties_dialog as ppd     # noqa: E402
from kenforma.ui.product_properties_dialog import (          # noqa: E402
    ProductPropertiesDialog,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display

SHOT_PREFIX = '/tmp/batch-l5-properties-discard'
HANG_GUARD_MS = 10_000
HANG_GUARD_MSG = 'hang guard: QMessageBox.exec blocked for 10 s'

_PINNED_TITLE = 'Discard part property changes?'
_PINNED_TEXT = (
    'The part properties have unapplied changes. Apply them, discard them, '
    'or keep editing.'
)

_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
part.set_prop('Tilt', 45.0 * degree)
"""


def _part():
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part.set_prop('Width', 20.0 * mm)
    part.set_prop('Tilt', 45.0 * degree)
    return part


def _button_label(btn) -> str:
    return (btn.text() or '').replace('&', '')


def _reject_live_boxes(app) -> None:
    for widget in list(app.allWidgets()):
        try:
            if isinstance(widget, QMessageBox):
                widget.reject()
        except RuntimeError:
            pass


@pytest.fixture(autouse=True)
def hang_guard(qapp):
    """Fail after 10 s instead of hanging on a real modal.

    ``QMessageBox.exec`` runs a nested Qt loop, so a pytest.fail in the
    timer slot is swallowed. Reject any live box so exec returns, then
    fail from fixture teardown. A follow-up timer keeps rejecting so
    fixture close() cannot re-enter a modal.
    """
    timer = QTimer()
    timer.setSingleShot(True)
    follow = QTimer()
    follow.setInterval(50)
    state = {'fired': False}

    def _dismiss():
        _reject_live_boxes(qapp)

    def _boom():
        state['fired'] = True
        _dismiss()
        follow.start()

    timer.timeout.connect(_boom)
    follow.timeout.connect(_dismiss)
    timer.start(HANG_GUARD_MS)
    yield state
    timer.stop()
    follow.stop()
    _reject_live_boxes(qapp)
    if state['fired']:
        pytest.fail(HANG_GUARD_MSG)


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def no_leak(qapp):
    """Snapshot chrome, track widgets, assert no leak, then restore."""
    sheet = qapp.styleSheet()
    palette = QPalette(qapp.palette())
    theme = current_theme()
    tracked: list = []
    try:
        yield tracked
    finally:
        for widget in tracked:
            if widget is None:
                continue
            try:
                widget._ask_discard = lambda: True
            except Exception:
                pass
            try:
                widget._leaving = True
            except Exception:
                pass
            try:
                widget.close()
                widget.deleteLater()
            except RuntimeError:
                pass
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        QApplication.processEvents()
        assert qapp.styleSheet() == sheet
        assert qapp.palette() == palette
        assert current_theme() is theme
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)
        QApplication.processEvents()


def _make_dialog(*, dirty=False, invalid=False):
    part = _part()
    held = {'text': _SOURCE, 'part': part, 'edits': []}

    def apply_edit(edit):
        held['edits'].append(edit)
        held['text'] = edit.text
        return True

    dlg = ProductPropertiesDialog(
        None,
        target=part,
        source=_SOURCE,
        apply_edit=apply_edit,
        source_get=lambda: held['text'],
        target_get=lambda: held['part'],
    )
    if invalid:
        dlg.set_cell(0, 2, 'nan')
    elif dirty:
        dlg.set_cell(0, 2, '35')
    return dlg, held


def _track(no_leak, *widgets):
    for widget in widgets:
        if widget is not None and widget not in no_leak:
            no_leak.append(widget)


def _show(dlg):
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    QApplication.processEvents()
    assert QTest.qWaitForWindowActive(dlg, 2000)


def _focus_is_on_grid(grid, widget) -> bool:
    """True when focus is the grid or a cell editor parented under it.

    On a real X session the Type/Units QComboBox cell widgets take
    focus; that is still grid focus, not a leave.
    """
    if widget is None:
        return False
    try:
        if widget is grid or grid.hasFocus():
            return True
        return bool(grid.isAncestorOf(widget))
    except RuntimeError:
        return False


def _wait_focus_on_grid(dlg, timeout_ms: int = 2000) -> None:
    elapsed = 0
    step = 50
    while elapsed <= timeout_ms:
        QApplication.processEvents()
        if _focus_is_on_grid(dlg._grid, QApplication.focusWidget()):
            return
        QTest.qWait(step)
        elapsed += step
    focused = QApplication.focusWidget()
    name = type(focused).__name__ if focused is not None else None
    raise AssertionError(f'focus did not settle on the grid (got {name})')


def _install_exec(monkeypatch, recorded, pick, shot_name=None):
    """Pick a QMessageBox button by text. Never run a real modal."""

    def fake_exec(self):
        recorded.append(self)
        if shot_name:
            self.show()
            self.raise_()
            QApplication.processEvents()
            parent = self.parentWidget()
            box_grab = self.grab()
            assert not box_grab.isNull(), shot_name
            if parent is not None:
                dlg_grab = parent.grab()
                assert not dlg_grab.isNull(), shot_name
                combined = QPixmap(dlg_grab)
                painter = QPainter(combined)
                x = max(0, (combined.width() - box_grab.width()) // 2)
                y = max(0, (combined.height() - box_grab.height()) // 2)
                painter.drawPixmap(x, y, box_grab)
                painter.end()
            else:
                combined = box_grab
            path = f'{SHOT_PREFIX}-{shot_name}.png'
            assert combined.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 0
            box_path = f'{SHOT_PREFIX}-{shot_name}-box.png'
            assert box_grab.save(box_path), box_path
        want = (pick or '').replace('&', '')
        chosen = None
        for btn in self.buttons():
            standard = self.standardButton(btn)
            if want == 'Cancel' and standard == QMessageBox.StandardButton.Cancel:
                chosen = btn
                break
            if _button_label(btn) == want:
                chosen = btn
                break
        self.clickedButton = lambda chosen=chosen: chosen
        return 0

    monkeypatch.setattr(ppd.QMessageBox, 'exec', fake_exec)


def _leave(dlg, how: str) -> None:
    if how == 'esc':
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
    elif how == 'cancel_button':
        box = dlg.findChild(QDialogButtonBox)
        assert box is not None
        btn = box.button(QDialogButtonBox.StandardButton.Cancel)
        assert btn is not None
        btn.click()
    elif how == 'close':
        dlg.close()
    else:
        raise AssertionError(how)
    QApplication.processEvents()


def _assert_prompt(box):
    assert box.objectName() == 'productPropertiesDiscard'
    assert box.windowTitle() == _PINNED_TITLE
    assert box.text() == _PINNED_TEXT
    labels = [_button_label(btn) for btn in box.buttons()]
    assert labels == ['Apply', 'Cancel', 'Discard']
    by_label = {_button_label(btn): btn for btn in box.buttons()}
    assert box.buttonRole(by_label['Apply']) == QMessageBox.ButtonRole.AcceptRole
    assert box.buttonRole(by_label['Discard']) == QMessageBox.ButtonRole.DestructiveRole
    assert box.standardButton(by_label['Cancel']) == QMessageBox.StandardButton.Cancel
    assert box.defaultButton() is by_label['Cancel']
    assert box.escapeButton() is by_label['Cancel']


@pytest.mark.xdist_group('real_display_focus')
def test_dirty_esc_opens_discard_prompt(monkeypatch, no_leak):
    """Visible dirty dialog + Esc opens the production prompt once."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Cancel')
    _show(dlg)
    dlg.focus_cell(0, 2)
    QApplication.processEvents()
    _leave(dlg, 'esc')
    assert len(recorded) == 1
    _assert_prompt(recorded[0])
    _track(no_leak, recorded[0])
    assert dlg.isVisible() is True
    assert held['text'] == _SOURCE
    assert held['edits'] == []


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('how', ('esc', 'cancel_button', 'close'))
def test_dirty_cancel_stays_on_grid(monkeypatch, no_leak, how):
    """Cancel keeps the dialog, the grid, the source, and grid focus."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Cancel')
    _show(dlg)
    dlg.focus_cell(0, 2)
    _wait_focus_on_grid(dlg)
    before = dlg.grid_as_rows()
    _leave(dlg, how)
    assert len(recorded) == 1
    _track(no_leak, recorded[0])
    assert dlg.isVisible() is True
    assert dlg.grid_as_rows() == before
    assert held['text'] == _SOURCE
    assert held['edits'] == []
    _wait_focus_on_grid(dlg)
    focused = QApplication.focusWidget()
    assert _focus_is_on_grid(dlg._grid, focused)


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('how', ('esc', 'cancel_button', 'close'))
def test_dirty_discard_closes_rejected(monkeypatch, no_leak, how):
    """Discard closes with Rejected, no apply_edit, source unchanged."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Discard')
    _show(dlg)
    _leave(dlg, how)
    assert len(recorded) == 1
    _track(no_leak, recorded[0])
    assert dlg.isVisible() is False
    assert dlg.result() == QDialog.DialogCode.Rejected
    assert held['edits'] == []
    assert held['text'] == _SOURCE
    assert dlg.committed is False


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('how', ('esc', 'cancel_button', 'close'))
def test_dirty_apply_valid_commits_once(monkeypatch, no_leak, how):
    """Apply with valid rows writes once and marks committed."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Apply')
    _show(dlg)
    _leave(dlg, how)
    assert len(recorded) == 1
    _track(no_leak, recorded[0])
    assert len(held['edits']) == 1
    assert dlg.committed is True
    assert "set_prop('Width', 35.0 * mm)" in held['text']


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('how', ('esc', 'cancel_button', 'close'))
def test_dirty_apply_invalid_stays_with_error(monkeypatch, no_leak, how):
    """Apply with an invalid row stays open, shows the inline error, no write."""
    dlg, held = _make_dialog(invalid=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Apply')
    _show(dlg)
    _leave(dlg, how)
    assert len(recorded) == 1
    _track(no_leak, recorded[0])
    assert dlg.isVisible() is True
    assert dlg.committed is False
    assert held['edits'] == []
    assert held['text'] == _SOURCE
    assert dlg.last_error
    assert dlg._error_label.isVisible() is True


@pytest.mark.xdist_group('real_display_focus')
def test_clean_esc_closes_without_prompt(monkeypatch, no_leak):
    """A clean visible dialog Esc-closes with no box."""
    dlg, held = _make_dialog()
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Cancel')
    _show(dlg)
    _leave(dlg, 'esc')
    assert recorded == []
    assert dlg.isVisible() is False
    assert held['edits'] == []
    assert held['text'] == _SOURCE


@pytest.mark.xdist_group('real_display_focus')
def test_committed_dialog_close_without_prompt(monkeypatch, no_leak):
    """A committed dialog never prompts."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    recorded = []
    _install_exec(monkeypatch, recorded, pick='Discard')
    _show(dlg)
    assert dlg.commit() is True, dlg.last_error
    assert dlg.committed is True
    assert len(held['edits']) == 1
    recorded.clear()
    dlg.close()
    QApplication.processEvents()
    assert recorded == []


def test_dirty_unshown_close_without_prompt(no_leak):
    """A dirty but never-shown dialog close()s with no box (no hang)."""
    dlg, held = _make_dialog(dirty=True)
    _track(no_leak, dlg)
    assert dlg.isVisible() is False
    closed = dlg.close()
    QApplication.processEvents()
    assert closed is True
    assert dlg.isVisible() is False
    assert held['edits'] == []
    assert held['text'] == _SOURCE
    leftover = [
        w for w in QApplication.instance().allWidgets()
        if isinstance(w, QMessageBox)
        and w.objectName() == 'productPropertiesDiscard'
    ]
    assert leftover == []


@pytest.mark.xdist_group('real_display_focus')
def test_discard_prompt_screenshots_both_palettes(monkeypatch, no_leak, qapp):
    """Prompt over the dialog in futuristic_blue and ubuntu_purple."""
    previous = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    try:
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            qapp.processEvents()
            dlg, held = _make_dialog(dirty=True)
            _track(no_leak, dlg)
            recorded = []
            _install_exec(
                monkeypatch, recorded, pick='Cancel', shot_name=theme.name)
            _show(dlg)
            dlg.focus_cell(0, 2)
            QApplication.processEvents()
            _leave(dlg, 'esc')
            assert len(recorded) == 1
            _assert_prompt(recorded[0])
            _track(no_leak, recorded[0])
            path = f'{SHOT_PREFIX}-{theme.name}.png'
            assert os.path.isfile(path) and os.path.getsize(path) > 0
            dlg._ask_discard = lambda: True
            dlg.close()
            dlg.deleteLater()
            recorded[0].close()
            recorded[0].deleteLater()
            QApplication.processEvents()
    finally:
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(previous_sheet)
        qapp.setPalette(previous_palette)
        qapp.processEvents()
