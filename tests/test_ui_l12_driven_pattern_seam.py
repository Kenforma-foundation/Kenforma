"""
Driven Pattern Apply adopts the #3902 rebuild-after-edit seam.

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
``load_part`` is not stubbed. Failed rebuilds roll the write back;
the options dialog stays open with the refusal.
"""

from __future__ import annotations

import os
import sys

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint                          # noqa: E402
from PyQt6.QtGui import QFont, QPalette                          # noqa: E402
from PyQt6.QtWidgets import (                                    # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.runner import Classification, KenformaRunner, RunResult  # noqa: E402
from kenforma.ui.app import application_stylesheet               # noqa: E402
from kenforma.ui.feature_edit import (                           # noqa: E402
    pattern_curve_edit_from_source,
)
from kenforma.ui.mainwindow import KenformaMainWindow            # noqa: E402
from kenforma.ui.picking import Refusal                          # noqa: E402
from kenforma.ui.product_freeze import (                         # noqa: E402
    apply_freeze_to_window,
    capture_session,
)
from kenforma.ui.product_driven_patterns import (                # noqa: E402
    REBUILD_ROLLED_BACK,
    DrivenPatternRetarget,
    rewrite_driven_pattern,
)
from kenforma.ui.product_driven_patterns_dialog import (         # noqa: E402
    PatternDrivenOptionsDialog,
)
from kenforma.ui.rebuild_after_edit import REBUILD_BUSY          # noqa: E402
from kenforma.ui.theme import (                                  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)
from ._ui_auto_off_no_save import arm_dirty_named, count_saves   # noqa: E402
from ._ui_rollback_raise import (                                # noqa: E402
    H1_MODES, arm_rollback_raise, seam_warnings,
)
from ._ui_window import closing, without_gl                      # noqa: E402

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

RUNNER_SEAM_ERROR = 'Execution error: l12 pattern boom'
FAILED_STATUS = (
    'The part did not rebuild, so the pattern was not changed. '
    'Execution error: l12 pattern boom'
)
BUSY_STATUS = (
    'The part did not rebuild, so the pattern was not changed. '
    'Another rebuild is still running. This edit was not rebuilt.'
)
SUPERSCRIPT_COUNT_REFUSAL = (
    'Part.pattern_curve(count=...) needs count >= 2. '
    'Give it a count of at least 2.'
)
SHOT_ROLLED_BACK = '/tmp/l12_driven_pattern_seam_rolled_back.png'
SHOT_REFUSAL = '/tmp/l12_driven_pattern_seam_refusal_{palette}.png'
DEFAULT_WIDTH = 480
NARROW_WIDTH = 320

_PAD = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='driven',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
size = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='Pad_sk')
def profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='Pad_outline')
    return sk

Pad = part.extrude(profile, depth=size, name='Pad')

@part.sketch(part.XY_plane, name='Boss_sk')
def boss_profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='Boss_outline')
    return sk

Boss = part.extrude(boss_profile, depth=size, name='Boss')
'''

NAMED_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

@part.sketch(part.XY_plane, name='path2')
def path2(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='P0')
    b = sk.point(90.0 * mm, 0.0 * mm, name='P1')
    sk.line(a, b, name='C2')
    return sk

path2()
part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me

@part.sketch(part.XY_plane, name='After_sk')
def after_profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='After_outline')
    return sk

After = part.extrude(after_profile, depth=size, name='After')
'''

FROZEN_CURVE = NAMED_CURVE.rstrip() + "\npart.freeze(after='Pad')\n"


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _run_part(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _curve_spec(*, seed='Pad', count=6):
    return DrivenPatternRetarget(
        kind='pattern_curve', name='Along', seed=seed, curve='guide',
        count=count, align='none', unit='mm')


def _preview_after(source: str, part, *, seed='Pad', count=6) -> str:
    got = rewrite_driven_pattern(
        source, _curve_spec(seed=seed, count=count), part=part)
    assert not isinstance(got, Refusal), got
    return got.text


def _feature_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_redo', None)):
        return marked
    return getattr(window, '_source_undo', None)


def _stack_counts(window):
    stack = _feature_stack(window)
    return (
        len(getattr(stack, '_undo', ()) or ()),
        len(getattr(stack, '_redo', ()) or ()),
    )


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


def _caret_line(window) -> int:
    line, _col = window._editor.getCursorPosition()
    return line + 1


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


def _shot(widget, path: str) -> str:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.show()
    widget.raise_()
    if app is not None:
        app.processEvents()
    grabbed = widget.grab()
    assert not grabbed.isNull(), path
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


def _snapshot_app(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _restore_app(app, sheet, palette, font, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setFont(font)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _apply_theme(app, theme) -> None:
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    set_current_theme(theme, settings=None)
    app.setStyleSheet(application_stylesheet(theme))


def _apply_probe_chrome(app, *, kind: str, size: int, theme=PALETTE_A) -> None:
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    set_current_theme(theme, settings=None)
    sheet = application_stylesheet(theme)
    font = QFont(app.font())
    if kind == 'px':
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}px;')
        font.setPixelSize(size)
    else:
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}pt;')
        font.setPointSize(size)
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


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
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    closing(built, destroy=True)


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _arm_failing_runner(monkeypatch, before: str, part) -> None:
    def fake_run(src, **kwargs):
        if src != before:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)


def _open_count_dialog(window, source: str, part, *, count='6', seed=None):
    edit = pattern_curve_edit_from_source(source, 'Along')
    dlg = PatternDrivenOptionsDialog(
        window, kind='pattern_curve', edit=edit,
        host=window, part=part, source=source, unit='mm')
    if seed is not None:
        dlg._seed.setCurrentText(seed)
    dlg._count.setText(str(count))
    return dlg


def _assert_kept_edit(window, after: str, *, n_undo: int) -> None:
    assert window._editor.text() == after
    stack = _feature_stack(window)
    command = stack.peek_undo()
    assert command is not None
    assert command.after == after
    assert stack.peek_redo() is None
    assert _stack_counts(window) == (n_undo + 1, 0)


def _assert_rolled_back(window, before: str, after: str, *, prior_dirty: bool,
                        saves, n_undo: int) -> None:
    assert window._editor.text() == before
    stack = _feature_stack(window)
    assert stack.peek_redo() is None
    command = stack.peek_undo()
    assert command is None or command.after != after
    assert _stack_counts(window) == (n_undo, 0)
    window._undo()
    assert window._editor.text() != after
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    assert saves == []
    assert len(saves) == 0
    assert _stack_counts(window)[0] <= n_undo


def test_rebuild_rolled_back_literal():
    assert REBUILD_ROLLED_BACK == (
        'The part did not rebuild, so the pattern was not changed.')
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    assert RUNNER_SEAM_ERROR == 'Execution error: l12 pattern boom'
    assert FAILED_STATUS == (
        'The part did not rebuild, so the pattern was not changed. '
        'Execution error: l12 pattern boom')


def test_driven_pattern_failed_rebuild_rolls_back_clean(window, monkeypatch):
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    after = _preview_after(before, part)
    _arm_failing_runner(monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    n_undo, _n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, before, part)
    try:
        assert dlg.apply_retarget() is False
        assert dlg.consumed is False
        assert dlg.result() != int(QDialog.DialogCode.Accepted)
        assert dlg.last_error == FAILED_STATUS
        assert _status_error(window) == FAILED_STATUS
        _shot(dlg, SHOT_ROLLED_BACK)
        _assert_rolled_back(
            window, before, after, prior_dirty=False, saves=saves,
            n_undo=n_undo)
    finally:
        _close_dialog(dlg)


def test_driven_pattern_failed_rebuild_preserves_dirty(
        window, tmp_path, monkeypatch):
    part = _run_part(NAMED_CURVE)
    arm_dirty_named(window, tmp_path, NAMED_CURVE, name='driven.kenforma')
    window._last_part = part
    before = window._editor.text()
    after = _preview_after(before, part)
    _arm_failing_runner(monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    n_undo, _n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, before, part)
    try:
        assert dlg.apply_retarget() is False
        assert dlg.last_error == FAILED_STATUS
        assert _status_error(window) == FAILED_STATUS
        _assert_rolled_back(
            window, before, after, prior_dirty=True, saves=saves,
            n_undo=n_undo)
    finally:
        _close_dialog(dlg)


def test_driven_pattern_busy_rolls_back(window, monkeypatch):
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    after = _preview_after(before, part)
    saves = count_saves(window, monkeypatch)
    n_undo, _n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, before, part)
    window._run_in_progress = True
    try:
        assert dlg.apply_retarget() is False
    finally:
        window._run_in_progress = False
    try:
        assert dlg.last_error == BUSY_STATUS
        assert dlg.last_error.endswith(REBUILD_BUSY)
        assert REBUILD_BUSY == (
            'Another rebuild is still running. This edit was not rebuilt.')
        assert _status_error(window) == BUSY_STATUS
        _assert_rolled_back(
            window, before, after, prior_dirty=False, saves=saves,
            n_undo=n_undo)
    finally:
        _close_dialog(dlg)


def test_driven_pattern_success_keeps_edit(window, monkeypatch):
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    after = _preview_after(before, part)

    def ok_run(src, **kwargs):
        return KenformaRunner().run_source(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    n_undo, _n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, before, part)
    try:
        assert dlg.apply_retarget() is True
        assert dlg.consumed is True
        assert dlg.result() == int(QDialog.DialogCode.Accepted)
        assert window._editor.text() != before
        assert 'count=6' in window._editor.text()
        _assert_kept_edit(window, after, n_undo=n_undo)
        edit = dlg.last_edit
        assert edit is not None and edit.call_line
        assert _caret_line(window) == edit.call_line
    finally:
        _close_dialog(dlg)


def test_driven_pattern_superseded_keeps_edit(window, monkeypatch):
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)

    def mutating(src, **kwargs):
        window._editor.setText(src + '\n# typed mid-run\n')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    dlg = _open_count_dialog(window, before, part)
    try:
        assert dlg.apply_retarget() is True
        assert dlg.consumed is True
        assert window._editor.text() != before
        assert 'count=6' in window._editor.text()
        assert '# typed mid-run' in window._editor.text()
    finally:
        _close_dialog(dlg)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
def test_driven_pattern_refusal_screenshot_themes(
        qapp, window, monkeypatch, theme):
    sheet, palette, font, previous = _snapshot_app(qapp)
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    _arm_failing_runner(monkeypatch, before, part)
    dlg = None
    try:
        _apply_theme(qapp, theme)
        dlg = _open_count_dialog(window, before, part)
        assert dlg.apply_retarget() is False
        assert dlg.last_error == FAILED_STATUS
        _shot(dlg, SHOT_REFUSAL.format(palette=theme.name))
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(dlg)
        _restore_app(qapp, sheet, palette, font, previous)


def test_driven_pattern_count_superscript_two_refused(window):
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    n_undo, n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, before, part, count='10²')
    try:
        assert dlg.apply_retarget() is False
        assert dlg.last_error == SUPERSCRIPT_COUNT_REFUSAL
        assert dlg.last_error == (
            'Part.pattern_curve(count=...) needs count >= 2. '
            'Give it a count of at least 2.')
        assert window._editor.text() == before
        assert _stack_counts(window) == (n_undo, n_redo)
    finally:
        _close_dialog(dlg)


def test_driven_pattern_success_with_frozen_prefix(window, monkeypatch):
    def ok_run(src, **kwargs):
        return KenformaRunner().run_source(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    part = _run_part(FROZEN_CURVE)
    assert getattr(part, 'freeze_after', None) == 'Pad'
    source = _load_source(window, FROZEN_CURVE, part)
    assert "part.freeze(after='Pad')" in source
    session = capture_session(window)
    frozen = apply_freeze_to_window(window, 'Pad', session=session)
    assert not isinstance(frozen, Refusal), frozen
    assert "part.freeze(after='Pad')" in window._editor.text()
    source = window._editor.text()
    live = window._last_part
    assert getattr(live, 'freeze_after', None) == 'Pad'
    after_pad = _preview_after(source, live, seed='Pad', count=6)
    n_undo, _n_redo = _stack_counts(window)
    dlg = _open_count_dialog(window, source, live, count='6', seed='Pad')
    try:
        assert dlg.apply_retarget() is True
        _assert_kept_edit(window, after_pad, n_undo=n_undo)
        assert 'count=6' in window._editor.text()
        assert "part.pattern_curve('Pad'" in window._editor.text() or (
            'part.pattern_curve(Pad,' in window._editor.text())
    finally:
        _close_dialog(dlg)

    source_boss = window._editor.text()
    live_boss = window._last_part
    after_boss = _preview_after(source_boss, live_boss, seed='Boss', count=6)
    n_undo_boss, _n_redo_boss = _stack_counts(window)
    dlg_boss = _open_count_dialog(
        window, source_boss, live_boss, count='6', seed='Boss')
    try:
        assert dlg_boss.apply_retarget() is True
        _assert_kept_edit(window, after_boss, n_undo=n_undo_boss)
        assert "part.pattern_curve('Boss'" in window._editor.text() or (
            'part.pattern_curve(Boss,' in window._editor.text())
    finally:
        _close_dialog(dlg_boss)


def _note_cases():
    return (
        ('px', 13, None, '13px-default'),
        ('px', 13, NARROW_WIDTH, '13px-narrow'),
        ('pt', 12, None, '12pt-default'),
        ('pt', 12, NARROW_WIDTH, '12pt-narrow'),
        ('pt', 14, None, '14pt-default'),
        ('pt', 14, NARROW_WIDTH, '14pt-narrow'),
    )


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize(
    'kind,size,width',
    [(k, s, w) for k, s, w, _id in _note_cases()],
    ids=[_id for _k, _s, _w, _id in _note_cases()],
)
def test_driven_pattern_note_unclipped(
        qapp, window, monkeypatch, kind, size, width):
    sheet, palette, font, theme = _snapshot_app(qapp)
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    _arm_failing_runner(monkeypatch, before, part)
    dlg = None
    try:
        _apply_probe_chrome(qapp, kind=kind, size=size)
        dlg = _open_count_dialog(window, before, part)
        dlg.show()
        qapp.processEvents()
        assert dlg.apply_retarget() is False
        assert dlg.last_error == FAILED_STATUS
        assert dlg._note.text() == FAILED_STATUS
        target = DEFAULT_WIDTH if width is None else width
        dlg.resize(target, max(dlg.height(), 1))
        dlg._ensure_note_height()
        qapp.processEvents()
        note = dlg._note
        assert note.wordWrap() is True
        needed = note.heightForWidth(max(note.width(), 1))
        assert needed > 8
        assert note.height() >= needed
        assert note.minimumHeight() >= needed
        box = dlg.findChild(QDialogButtonBox)
        assert box is not None
        bottom = note.mapTo(dlg, note.rect().bottomRight()).y()
        button_top = box.mapTo(dlg, box.rect().topLeft()).y()
        assert bottom < button_top, (bottom, button_top, dlg.height())
        top_left = box.mapTo(dlg, QPoint(0, 0))
        inner = box.rect().adjusted(0, 0, -1, -1)
        bottom_right = box.mapTo(dlg, inner.bottomRight())
        assert dlg.rect().contains(top_left), (top_left, dlg.rect())
        assert dlg.rect().contains(bottom_right), (
            bottom_right, dlg.rect(), dlg.size())
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dlg)
        _restore_app(qapp, sheet, palette, font, theme)


REWRITE_FAILED_PREFIX = 'Could not rewrite this file'


@pytest.mark.parametrize('mode', H1_MODES)
def test_rollback_oserror_and_keyerror_one_sentence(
        window, monkeypatch, caplog, mode):
    caplog.set_level('WARNING')
    part = _run_part(NAMED_CURVE)
    before = _load_source(window, NAMED_CURVE, part)
    _preview_after(before, part)
    prior_dirty = window._dirty
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_SEAM_ERROR, _ok_result)
    dlg = _open_count_dialog(window, before, part)
    try:
        assert dlg.apply_retarget() is False
        if mode == 'restore_keyerror':
            expected = (
                'Use Undo (Ctrl+Z) before saving. The part did not '
                'rebuild, and the change could not be taken back out of '
                'the editor. Execution error: l12 pattern boom')
            assert dlg.last_error == expected
            assert dlg.last_error == (
                'Use Undo (Ctrl+Z) before saving. The part did not '
                'rebuild, and the change could not be taken back out of '
                'the editor. Execution error: l12 pattern boom')
        else:
            expected = FAILED_STATUS
            assert dlg.last_error == FAILED_STATUS
            assert dlg.last_error == (
                'The part did not rebuild, so the pattern was not changed. '
                'Execution error: l12 pattern boom')
        assert _status_error(window) == expected
        assert dlg.last_error != RUNNER_SEAM_ERROR
        assert _status_error(window) != RUNNER_SEAM_ERROR
        assert REWRITE_FAILED_PREFIX not in dlg.last_error
        assert REWRITE_FAILED_PREFIX not in _status_error(window)
        assert 'Rollback' not in dlg.last_error
        assert 'Rollback' not in _status_error(window)
        assert window._run_in_progress is False
        if mode.startswith('rebuild_'):
            assert window._editor.text() == before
            assert window._dirty is prior_dirty
        records = seam_warnings(caplog)
        assert len(records) == 1
        assert records[0].exc_info is not None
        driven = [
            rec for rec in caplog.records
            if rec.name == 'kenforma.ui.product_driven_patterns'
        ]
        assert driven == []
    finally:
        _close_dialog(dlg)
