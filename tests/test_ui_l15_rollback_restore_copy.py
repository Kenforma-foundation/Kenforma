"""
tests/test_ui_l15_rollback_restore_copy.py
=========================================
L15 #5: a restore that raises keeps the edit and says so; real-window
rollback-raise matrix for the nine free seam callers.

Copy pins are the literals written here (Decision 5).
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt, shots_dir

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                              # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette            # noqa: E402
from PyQt6.QtTest import QTest                                   # noqa: E402
from PyQt6.QtWidgets import QApplication                         # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow            # noqa: E402
from kenforma.ui.picking import Refusal                          # noqa: E402
from kenforma.ui.product_derived_sketch import (                 # noqa: E402
    apply_derived_sketch_to_window,
)
from kenforma.ui.product_extrude_conditions import (             # noqa: E402
    apply_conditions_to_window,
)
from kenforma.ui.product_face_moves import (                     # noqa: E402
    apply_face_move_to_window,
)
from kenforma.ui.product_flex import apply_flex_to_window        # noqa: E402
from kenforma.ui.product_freeze import (                         # noqa: E402
    apply_freeze_to_window,
    capture_session,
)
from kenforma.ui.product_oring_groove import (                   # noqa: E402
    apply_oring_groove_to_window,
)
from kenforma.ui.product_pipe_flange import (                    # noqa: E402
    apply_pipe_flange_to_window,
)
from kenforma.ui.product_revolve import apply_revolve_to_window  # noqa: E402
from kenforma.ui.product_library import (                        # noqa: E402
    _apply_library_status_elide,
    _status_reserved_width,
)
from kenforma.ui.rebuild_after_edit import (                     # noqa: E402
    ROLLBACK_EDIT_KEPT,
    ROLLBACK_REBUILD_RAISED,
    ROLLBACK_RESTORE_RAISED,
    try_roll_back_edit,
)
from kenforma.ui.theme import (                                  # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from tests.test_ui_l11_seam_adoption import (                    # noqa: E402
    FREEZE_HOST,
    REVOLVE_HOST,
    _revolve_spec,
)
from tests.test_ui_l12_driven_pattern_seam import (              # noqa: E402
    NAMED_CURVE,
    _close_dialog,
    _open_count_dialog,
)
from tests.test_ui_l13_seam_adoption_a import (                  # noqa: E402
    EXTRUDE_HOST,
    ORING_HOST,
    PIPE_HOST,
    _extrude_spec,
    _load_source,
    _ok_result,
    _oring_spec,
    _pipe_spec,
    _run_part,
    _status_error,
)
from tests.test_ui_l13_seam_adoption_b import (                  # noqa: E402
    DERIVED_HOST,
    FACE_HOST,
    FLEX_HOST,
    _derived_spec,
    _face_spec,
    _flex_spec,
)
from ._ui_rollback_raise import (                                # noqa: E402
    REBUILD_MODES,
    RESTORE_MODES,
    arm_rollback_raise,
    seam_warnings,
)
from ._ui_window import closing, without_gl                      # noqa: E402


SEAM_LOGGER = 'kenforma.ui.rebuild_after_edit'
RUNNER_ERR = 'Execution error: l15 restore boom'
KEPT_STATUS = (
    'Use Undo (Ctrl+Z) before saving. The part did not rebuild, and '
    'the change could not be taken back out of the editor. '
    'Execution error: l15 restore boom'
)
PAINTED_REMEDY = 'Use Undo (Ctrl+Z)'
REVOLVE_REBUILD_STATUS = (
    'The part did not rebuild, so the revolve was not added. '
    'Execution error: l15 restore boom'
)
FREEZE_REBUILD_STATUS = (
    'The part did not rebuild, so the freeze boundary was not changed. '
    'Execution error: l15 restore boom'
)
FACE_REBUILD_STATUS = (
    'Nothing was written. '
    'Execution error: l15 restore boom'
)
DERIVED_REBUILD_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l15 restore boom'
)
PIPE_REBUILD_STATUS = (
    'The feature tree is unchanged. '
    'Execution error: l15 restore boom'
)

RESTORE_CALLERS = (
    'flex',
    'revolve',
    'face_moves',
    'extrude_conditions',
    'pipe_flange',
    'derived_sketch',
    'oring_groove',
    'freeze',
    'driven_pattern',
)
REBUILD_CALLERS = (
    'revolve',
    'freeze',
    'face_moves',
    'derived_sketch',
    'pipe_flange',
)

BEFORE = '# Classification: UNCONTROLLED\npart = Part(name="pad")\n'
AFTER = BEFORE + '# after the failed write\n'
SHOT_PREFIX = '/tmp/l15-rollback-restore'


class BufferHost:
    """No feature-undo stack. Restore goes through editor.setText."""

    def __init__(self, text: str, *, dirty=False, raise_on_run=False):
        self._buffer = text
        self._source = text
        self._dirty = dirty
        self._raise_on_run = raise_on_run
        self.rebuilds = 0
        self._editor = SimpleNamespace(
            text=lambda: self._buffer,
            setText=self._set_text,
        )

    def _set_text(self, value: str) -> None:
        self._buffer = value

    def _run_now_after_edit(self):
        self.rebuilds += 1
        if self._raise_on_run:
            raise RuntimeError('l14 rollback boom')

    def _update_title(self):
        return None


class RestoreBoomHost:
    """No feature-undo stack. setText raises so _restore_buffer reaches it."""

    def __init__(self, text: str):
        self._source = text
        self._dirty = False
        self._editor = SimpleNamespace(
            text=lambda: text,
            setText=self._boom,
        )

    def _boom(self, value: str) -> None:
        raise RuntimeError('l14 restore boom')


def _seam_records(caplog):
    return [rec for rec in caplog.records if rec.name == SEAM_LOGGER]


def _host_source(caller: str) -> str:
    return {
        'flex': FLEX_HOST,
        'revolve': REVOLVE_HOST,
        'face_moves': FACE_HOST,
        'extrude_conditions': EXTRUDE_HOST,
        'pipe_flange': PIPE_HOST,
        'derived_sketch': DERIVED_HOST,
        'oring_groove': ORING_HOST,
        'freeze': FREEZE_HOST,
        'driven_pattern': NAMED_CURVE,
    }[caller]


def _rebuild_status(caller: str) -> str:
    return {
        'revolve': REVOLVE_REBUILD_STATUS,
        'freeze': FREEZE_REBUILD_STATUS,
        'face_moves': FACE_REBUILD_STATUS,
        'derived_sketch': DERIVED_REBUILD_STATUS,
        'pipe_flange': PIPE_REBUILD_STATUS,
    }[caller]


def _apply_caller(window, caller: str, before: str, part):
    if caller == 'flex':
        return apply_flex_to_window(window, _flex_spec())
    if caller == 'revolve':
        return apply_revolve_to_window(window, _revolve_spec(before, part))
    if caller == 'face_moves':
        return apply_face_move_to_window(window, _face_spec())
    if caller == 'extrude_conditions':
        return apply_conditions_to_window(
            window, _extrude_spec(before, part))
    if caller == 'pipe_flange':
        return apply_pipe_flange_to_window(window, _pipe_spec())
    if caller == 'derived_sketch':
        return apply_derived_sketch_to_window(window, _derived_spec())
    if caller == 'oring_groove':
        return apply_oring_groove_to_window(window, _oring_spec())
    if caller == 'freeze':
        session = capture_session(window)
        return apply_freeze_to_window(window, 'Pad', session=session)
    raise AssertionError(caller)


def _pump(qapp):
    from PyQt6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    qapp.processEvents()
    qapp.processEvents()


def _seed_typist_chrome(window) -> None:
    """r1 typist-A DOF / time / badge seeds (compact long chrome)."""
    bar = window._statusbar
    bar._dof_label.setText('DOF: 12 · 3 unknown')
    bar._time_label.setText('Run: 1234.5ms')
    bar._badge_label.setText('▪ Uncontrolled')
    for child in (bar._dof_label, bar._time_label, bar._badge_label):
        child.adjustSize()


def _force_typist_label_width(window, win_w: int) -> int:
    """Pin the message label to the typist width minus live chrome."""
    bar = window._statusbar
    label = bar._msg_label
    bar.setFixedWidth(int(win_w))
    reserved = _status_reserved_width(bar, label)
    forced = max(1, int(win_w) - int(reserved))
    label.setFixedWidth(forced)
    return forced


def _grab(widget, name: str, tmp_path) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    paths = [f'{SHOT_PREFIX}-{name}.png']
    extra = os.path.join(shots_dir(tmp_path), f'l15-rollback-{name}.png')
    paths.append(extra)
    for path in paths:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        assert grabbed.save(path), path
        assert os.path.isfile(path) and os.path.getsize(path) > 0
    return paths[0]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _drop_palette_import():
    """MainWindow imports the palette; later library tests assert it is absent."""
    yield
    sys.modules.pop('kenforma.ui.command_palette', None)


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'rebuild-after-edit.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    closing(built, destroy=True)


def test_rollback_edit_kept_literal():
    assert ROLLBACK_EDIT_KEPT == (
        'Use Undo (Ctrl+Z) before saving. The part did not rebuild, and '
        'the change could not be taken back out of the editor.')
    assert ROLLBACK_EDIT_KEPT == (
        'Use Undo (Ctrl+Z) before saving. The part did not rebuild, and '
        'the change could not be taken back out of the editor.')
    assert KEPT_STATUS == (
        'Use Undo (Ctrl+Z) before saving. The part did not rebuild, and '
        'the change could not be taken back out of the editor. '
        'Execution error: l15 restore boom')
    assert REVOLVE_REBUILD_STATUS == (
        'The part did not rebuild, so the revolve was not added. '
        'Execution error: l15 restore boom')
    assert FREEZE_REBUILD_STATUS == (
        'The part did not rebuild, so the freeze boundary was not changed. '
        'Execution error: l15 restore boom')
    assert FACE_REBUILD_STATUS == (
        'Nothing was written. '
        'Execution error: l15 restore boom')
    assert DERIVED_REBUILD_STATUS == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l15 restore boom')
    assert PIPE_REBUILD_STATUS == (
        'The feature tree is unchanged. '
        'Execution error: l15 restore boom')


def test_try_roll_back_edit_fake_hosts(caplog):
    caplog.set_level('WARNING', logger=SEAM_LOGGER)

    clean = BufferHost(AFTER, dirty=True)
    assert try_roll_back_edit(
        clean, BEFORE, AFTER, prior_dirty=True, rebuild=True) is True
    assert clean._editor.text() == BEFORE
    assert _seam_records(caplog) == []

    caplog.clear()
    restore_host = RestoreBoomHost(AFTER)
    assert try_roll_back_edit(
        restore_host, BEFORE, AFTER, prior_dirty=True, rebuild=True) is False
    records = _seam_records(caplog)
    assert len(records) == 1
    assert records[0].levelname == 'WARNING'
    assert records[0].getMessage() == ROLLBACK_RESTORE_RAISED
    assert records[0].getMessage() == (
        'Rollback could not restore the editor buffer.')
    assert records[0].exc_info is not None

    caplog.clear()
    rebuild_host = BufferHost(AFTER, dirty=True, raise_on_run=True)
    assert try_roll_back_edit(
        rebuild_host, BEFORE, AFTER, prior_dirty=True, rebuild=True) is True
    assert rebuild_host._editor.text() == BEFORE
    records = _seam_records(caplog)
    assert len(records) == 1
    assert records[0].levelname == 'WARNING'
    assert records[0].getMessage() == ROLLBACK_REBUILD_RAISED
    assert records[0].getMessage() == (
        'Rollback restored the buffer, but its rebuild raised.')
    assert records[0].exc_info is not None


@pytest.mark.parametrize('caller', RESTORE_CALLERS)
@pytest.mark.parametrize('mode', RESTORE_MODES)
def test_restore_raise_says_edit_kept(
        window, monkeypatch, caplog, caller, mode):
    caplog.set_level('WARNING')
    host = _host_source(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_ERR, _ok_result)
    dlg = None
    try:
        if caller == 'driven_pattern':
            dlg = _open_count_dialog(window, before, part)
            assert dlg.apply_retarget() is False
            assert dlg.last_error == KEPT_STATUS
            assert dlg.last_error == (
                'Use Undo (Ctrl+Z) before saving. The part did not '
                'rebuild, and the change could not be taken back out of '
                'the editor. Execution error: l15 restore boom')
            status = dlg.last_error
        else:
            refused = _apply_caller(window, caller, before, part)
            assert isinstance(refused, Refusal)
            status = str(refused)
        assert status == KEPT_STATUS
        assert status == (
            'Use Undo (Ctrl+Z) before saving. The part did not rebuild, '
            'and the change could not be taken back out of the editor. '
            'Execution error: l15 restore boom')
        assert _status_error(window) == KEPT_STATUS
        assert _status_error(window) != RUNNER_ERR
        assert status.count(ROLLBACK_EDIT_KEPT) == 1
        assert status.count(
            'Use Undo (Ctrl+Z) before saving. The part did not rebuild, '
            'and the change could not be taken back out of the editor.') == 1
        assert not status.startswith('The feature was not added.')
        assert not status.startswith('Nothing was written.')
        assert not status.startswith('The freeze boundary is unchanged.')
        assert 'Rollback' not in status
        assert window._run_in_progress is False
        records = seam_warnings(caplog)
        assert len(records) == 1
        assert records[0].exc_info is not None
    finally:
        _close_dialog(dlg)


@pytest.mark.parametrize('caller', REBUILD_CALLERS)
@pytest.mark.parametrize('mode', REBUILD_MODES)
def test_rebuild_raise_keeps_module_sentence(
        window, monkeypatch, caplog, caller, mode):
    caplog.set_level('WARNING')
    host = _host_source(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    prior_dirty = window._dirty
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_ERR, _ok_result)
    refused = _apply_caller(window, caller, before, part)
    assert isinstance(refused, Refusal)
    expected = _rebuild_status(caller)
    assert str(refused) == expected
    assert _status_error(window) == expected
    assert _status_error(window) != RUNNER_ERR
    assert 'Rollback' not in _status_error(window)
    assert window._run_in_progress is False
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    records = seam_warnings(caplog)
    assert len(records) == 1
    assert records[0].exc_info is not None


@pytest.mark.xdist_group('app_chrome')
def test_restore_kept_status_screenshot(qapp, window, monkeypatch, tmp_path):
    original_sheet = qapp.styleSheet()
    original_palette = QPalette(qapp.palette())
    original_theme = current_theme()
    qapp.setPalette(qapp.style().standardPalette())
    sheet = qapp.styleSheet()
    palette = QPalette(qapp.palette())
    theme = current_theme()
    host = FLEX_HOST
    part = _run_part(host)
    before = _load_source(window, host, part)
    arm_rollback_raise(
        window, monkeypatch, before, 'restore_runtime', RUNNER_ERR, _ok_result)
    try:
        refused = apply_flex_to_window(window, _flex_spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == KEPT_STATUS
        _grab(window._statusbar, 'kept-edit', tmp_path)
        assert qapp.styleSheet() == sheet
        assert qapp.palette() == palette
        assert current_theme() is theme
        assert theme is original_theme
    finally:
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        qapp.setStyleSheet(original_sheet)
        qapp.setPalette(original_palette)


@pytest.mark.parametrize('caller', RESTORE_CALLERS)
@pytest.mark.parametrize('mode', RESTORE_MODES)
def test_restore_raise_keeps_edit_and_undo_restores(
        window, monkeypatch, tmp_path, caller, mode):
    host = _host_source(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    path = tmp_path / f'{caller}.kenforma'
    path.write_text(before, encoding='utf-8')
    window._file_path = path
    window._dirty = False
    window._update_title()
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_ERR, _ok_result)
    dlg = None
    try:
        if caller == 'driven_pattern':
            dlg = _open_count_dialog(window, before, part)
            assert dlg.apply_retarget() is False
            status = dlg.last_error
        else:
            refused = _apply_caller(window, caller, before, part)
            assert isinstance(refused, Refusal)
            status = str(refused)
        after = window._editor.text()
        assert status == KEPT_STATUS
        assert _status_error(window) == KEPT_STATUS
        assert status.startswith(ROLLBACK_EDIT_KEPT)
        assert after != before
        assert after.startswith(before) or before in after or (
            len(after) >= len(before))
        assert window._dirty is True
        assert ' *' in window.windowTitle()
        assert window.windowTitle() == (
            f'{caller}.kenforma * — Kenforma')
        assert path.read_text(encoding='utf-8') == before
        window._undo()
        QApplication.processEvents()
        restored = window._editor.text()
        assert restored == before, (caller, mode, restored[:80], before[:80])
        window._undo()
        QApplication.processEvents()
        assert window._editor.text() == before
        assert path.read_text(encoding='utf-8') == before
    finally:
        _close_dialog(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_flex_ctrl_z_also_restores(window, monkeypatch, qapp, tmp_path):
    host = FLEX_HOST
    part = _run_part(host)
    before = _load_source(window, host, part)
    path = tmp_path / 'flex.kenforma'
    path.write_text(before, encoding='utf-8')
    window._file_path = path
    window._dirty = False
    window._update_title()
    arm_rollback_raise(
        window, monkeypatch, before, 'restore_runtime', RUNNER_ERR, _ok_result)
    window.show()
    window.resize(1200, 800)
    qapp.processEvents()
    refused = apply_flex_to_window(window, _flex_spec())
    assert str(refused) == KEPT_STATUS
    assert window._editor.text() != before
    assert window._dirty is True
    assert ' *' in window.windowTitle()
    window._editor.setFocus()
    qapp.processEvents()
    QTest.keyClick(
        window._editor, Qt.Key.Key_Z,
        Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert window._editor.text() == before
    window._undo()
    qapp.processEvents()
    assert window._editor.text() == before


@pytest.fixture
def leaked_app_font(request, qapp):
    """The app font an earlier test on the worker can leave behind.

    Set before ``window`` builds the status bar (as a leak would be);
    ``None`` keeps the run's own font. Restored afterwards.
    """
    before = QFont(qapp.font())
    if request.param is not None:
        leaked = QFont(before)
        leaked.setPixelSize(int(request.param))
        qapp.setFont(leaked)
    yield request.param
    qapp.setFont(before)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('leaked_app_font', [None, 21],
                         ids=['app-font', 'app-21px'], indirect=True)
@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B])
def test_kept_status_fits_remedy_at_narrow_width(
        qapp, leaked_app_font, window, monkeypatch, tmp_path, palette):
    original_sheet = qapp.styleSheet()
    original_palette = QPalette(qapp.palette())
    original_theme = current_theme()
    qapp.setPalette(qapp.style().standardPalette())
    qapp.processEvents()
    set_current_theme(palette, settings=None)
    qapp.processEvents()
    sheet = qapp.styleSheet()
    themed_palette = QPalette(qapp.palette())
    theme = current_theme()
    assert theme is palette
    host = FLEX_HOST
    part = _run_part(host)
    before = _load_source(window, host, part)
    arm_rollback_raise(
        window, monkeypatch, before, 'restore_runtime', RUNNER_ERR, _ok_result)
    tag = 'a' if palette is PALETTE_A else 'b'
    try:
        window.show()
        bar = window._statusbar
        _seed_typist_chrome(window)
        label = bar._msg_label
        font = QFont(label.font())
        font.setPixelSize(13)
        label.setFont(font)
        # The typist budget is 720 / 800 px minus the DOF / time / badge
        # chrome, so that chrome is pinned to the same 13 px as the
        # message. Left on the app font, a font an earlier test on the
        # worker leaves at 16 pt (21 px) reserves ~620 px and the message
        # elides to '✗ Use Undo …' (hw quick, palette0).
        for chrome in (bar._dof_label, bar._time_label, bar._badge_label):
            chrome.setFont(font)
        _pump(qapp)
        refused = apply_flex_to_window(window, _flex_spec())
        assert isinstance(refused, Refusal)
        # Light baseline: show_error cleared DOF/time.
        light_w = _force_typist_label_width(window, 720)
        _pump(qapp)
        _apply_library_status_elide(label)
        _pump(qapp)
        light_shown = str(label.text() or '')
        # show_error clears DOF/time; re-seed the r1 typist-A chrome.
        _seed_typist_chrome(window)
        _pump(qapp)
        assert bar._dof_label.text() == 'DOF: 12 · 3 unknown'
        assert bar._time_label.text() == 'Run: 1234.5ms'
        assert bar._badge_label.text() == '▪ Uncontrolled'
        full = f'✗ {KEPT_STATUS}'
        remedy_head = '✗ Use Undo (Ctrl+Z) before saving.'
        widths = {}
        for width in (720, 800):
            forced = _force_typist_label_width(window, width)
            _pump(qapp)
            _apply_library_status_elide(label)
            _pump(qapp)
            shown = str(label.text() or '')
            assert int(label.width()) == forced
            assert int(label.width()) == int(label.minimumWidth())
            assert shown != full
            assert shown.endswith('…') or shown.endswith('...')
            assert PAINTED_REMEDY in shown
            assert 'Use Undo (Ctrl+Z)' in shown
            assert shown.startswith('✗ Use Undo (Ctrl+Z)')
            assert label.toolTip() == str(refused)
            assert label.toolTip() == KEPT_STATUS
            assert label.toolTip() == (
                'Use Undo (Ctrl+Z) before saving. The part did not '
                'rebuild, and the change could not be taken back out of '
                'the editor. Execution error: l15 restore boom')
            if width == 720:
                metrics = QFontMetrics(label.font())
                head_px = int(metrics.horizontalAdvance(remedy_head))
                assert forced < light_w, (forced, light_w)
                assert len(shown) < len(light_shown), (shown, light_shown)
                if forced < head_px:
                    assert label.toolTip() == KEPT_STATUS, (
                        f'heavy-chrome 720px label width {forced}px is '
                        f'narrower than {head_px}px remedy head; tooltip '
                        f'must stay the full sentence')
                elif shown.startswith(remedy_head):
                    pass
                else:
                    assert 'before sav' in shown, (
                        f'palette {tag} 720px painted {shown!r} '
                        f'width={forced} head_px={head_px}')
                _grab(label, f'kept-elide-720-heavy-{tag}', tmp_path)
            widths[width] = int(label.width())
            _grab(label, f'kept-elide-{width}-{tag}', tmp_path)
        assert widths[720] != widths[800]
        assert widths[720] < widths[800]
        assert qapp.styleSheet() == sheet
        assert qapp.palette() == themed_palette
        assert current_theme() is theme
        assert theme is palette
    finally:
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        set_current_theme(original_theme, settings=None)
        qapp.setStyleSheet(original_sheet)
        qapp.setPalette(original_palette)