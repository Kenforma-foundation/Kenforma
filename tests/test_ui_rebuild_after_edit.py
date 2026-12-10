"""
Rebuild-after-edit seam: success / failed / not-run / superseded,
plus dirty-preserving rollback (#3894 N2).

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
No screenshots — the user-visible change is a status / HostApplyResult
sentence, not chrome.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.runner import Classification, RunResult         # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.product_library import (                     # noqa: E402
    REBUILD_FAILED,
    apply_insert_to_host,
)
from kenforma.ui.product_loft_options import (                # noqa: E402
    LoftAdvancedWrite,
    apply_loft_advanced,
    commit_loft_advanced,
)
from kenforma.ui.rebuild_after_edit import (                  # noqa: E402
    REBUILD_BUSY,
    REBUILD_NO_HOST,
    REBUILD_STOPPED,
    RebuildOutcome,
    roll_back_edit,
    run_after_edit,
)
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402

EXTRUDE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth=12.0 * mm, name='Boss1')
'''

VALID_PLATE = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
'''

LOFT_HEADER = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='duct',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='s0')
def s0(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

top = part.offset_plane(part.XY_plane, offset=20 * mm)

@part.sketch(top, name='s1')
def s1(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

@part.sketch(part.XZ_plane, name='rail')
def rail(sk):
    a = sk.point(0 * mm, 0 * mm, name='a')
    b = sk.point(0 * mm, 20 * mm, name='b')
    sk.line(a, b, name='g')
    return sk

rail()

@part.sketch(part.XZ_plane, name='C1')
def c1(sk):
    a = sk.point(5 * mm, 0 * mm, name='a')
    b = sk.point(5 * mm, 20 * mm, name='b')
    sk.line(a, b, name='cl')
    return sk

c1()
'''

LOFT_SOURCE = LOFT_HEADER + "part.loft(s0, s1, name='Duct')\n"

LIBRARY_HOST = VALID_PLATE.replace("name='plate'", "name='host'")

LOFT_REBUILD_UNDO = (
    'The loft options were written, but the part did not rebuild. '
    'Use Undo to restore the previous source.'
)
LIBRARY_SWALLOWED = (
    'Part did not rebuild. '
    'Undo (Ctrl+Z) restores the file, not library side effects.'
)
RUNNER_SEAM_ERROR = 'Execution error: l9 seam boom'
PAINT_BOOM = 'l9 paint boom'


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


def _tiny_part():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem
    return Part(
        name='plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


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


def test_outcome_properties():
    built = RebuildOutcome('built', object(), '')
    failed = RebuildOutcome('failed', None, REBUILD_STOPPED)
    idle = RebuildOutcome('not_run', None, REBUILD_BUSY)
    skipped = RebuildOutcome('superseded', None, '')
    assert built.ok is True
    assert built.should_roll_back is False
    assert failed.ok is False
    assert failed.should_roll_back is True
    assert idle.should_roll_back is True
    assert skipped.ok is False
    assert skipped.should_roll_back is False


def test_no_host_is_failed():
    outcome = run_after_edit(SimpleNamespace())
    assert outcome.state == 'failed'
    assert outcome.result is None
    assert outcome.message == REBUILD_NO_HOST
    assert outcome.message == 'This window cannot rebuild the part.'


def test_built(window):
    window._editor.setText(EXTRUDE)
    outcome = run_after_edit(window)
    assert outcome.state == 'built'
    assert outcome.result is not None
    assert outcome.result.success is True
    assert outcome.message == ''


def test_failed_runner(window, monkeypatch):
    def real_run(source, **kwargs):
        from kenforma.runner import KenformaRunner
        return KenformaRunner().run_source(source)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', real_run)
    window._editor.setText(VALID_PLATE + "raise ValueError('l9 seam boom')\n")
    outcome = run_after_edit(window)
    assert outcome.state == 'failed'
    assert 'l9 seam boom' in outcome.message
    assert outcome.message == RUNNER_SEAM_ERROR


def test_failed_swallowed(window, monkeypatch):
    part = _tiny_part()

    def ok_with_part(source, **kwargs):
        return _ok_result(part=part)

    def boom(*args, **kwargs):
        raise RuntimeError(PAINT_BOOM)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_with_part)
    monkeypatch.setattr(window._viewport, 'load_part', boom)
    window._editor.setText(VALID_PLATE)
    outcome = run_after_edit(window)
    assert outcome.state == 'failed'
    assert outcome.message == REBUILD_STOPPED
    assert outcome.message == (
        'The rebuild stopped with an error before it finished.')


def test_not_run(window, monkeypatch):
    calls = []
    original = window._run_now_after_edit

    def spy():
        calls.append(1)
        return original()

    monkeypatch.setattr(window, '_run_now_after_edit', spy)
    window._run_in_progress = True
    try:
        outcome = run_after_edit(window)
        assert outcome.state == 'not_run'
        assert outcome.message == REBUILD_BUSY
        assert outcome.message == (
            'Another rebuild is still running. This edit was not rebuilt.')
        assert calls == []
    finally:
        window._run_in_progress = False


def test_superseded(window, monkeypatch):
    def mutating(source, **kwargs):
        window._editor.setText(source + '\n# typed mid-run\n')
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    window._editor.setText(EXTRUDE)
    outcome = run_after_edit(window)
    assert outcome.state == 'superseded'
    assert outcome.message == ''
    assert outcome.result is None


def _source_counts(window):
    stack = getattr(window, '_source_undo', None)
    return (
        len(getattr(stack, '_undo', ()) or ()),
        len(getattr(stack, '_redo', ()) or ()),
    )


def _write_then_fail(window, monkeypatch, source, *, extra='# failed edit\n'):
    def fail_run(src, **kwargs):
        return _ok_result(success=False, errors=['rebuild refused'])

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fail_run)
    window._editor.setText(source)
    before = window._editor.text()
    after = before.rstrip('\n') + '\n' + extra
    n_undo, n_redo = _source_counts(window)
    assert window._replace_feature_source(after, label='test write') is True
    window._dirty = True
    window._update_title()
    failed = run_after_edit(window)
    assert failed.state == 'failed'
    return before, after, n_undo, n_redo


def _assert_rollback_stacks_and_redo_noop(
        window, before, after, *, prior_dirty, n_undo):
    roll_back_edit(window, before, after, prior_dirty=prior_dirty)
    assert window._dirty is prior_dirty
    assert window._editor.text() == before
    assert _source_counts(window) == (n_undo, 0)
    stack = window._source_undo
    assert stack.can_redo is False
    assert stack.peek_redo() is None
    window._redo()
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    assert _source_counts(window) == (n_undo, 0)
    window._undo()
    assert window._editor.text() != after


def test_roll_back_edit_preserves_clean_and_dirty(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    window.save_document(modal=False)
    assert window._dirty is False
    saves = count_saves(window, monkeypatch)
    before, after, n_undo, _n_redo = _write_then_fail(
        window, monkeypatch, window._editor.text())
    _assert_rollback_stacks_and_redo_noop(
        window, before, after, prior_dirty=False, n_undo=n_undo)
    assert saves == []

    arm_dirty_named(window, tmp_path, EXTRUDE, name='dirty-plate.kenforma')
    assert window._dirty is True
    saves_dirty = count_saves(window, monkeypatch)
    before, after, n_undo, _n_redo = _write_then_fail(
        window, monkeypatch, window._editor.text())
    _assert_rollback_stacks_and_redo_noop(
        window, before, after, prior_dirty=True, n_undo=n_undo)
    assert window.windowTitle().startswith('dirty-plate.kenforma *')
    assert saves_dirty == []
    del path


def test_successful_write_pushes_one_undo(window, monkeypatch):
    window._editor.setText(EXTRUDE)
    before = window._editor.text()
    n_undo, n_redo = _source_counts(window)
    after = before.rstrip('\n') + '\n# ok edit\n'
    calls = []
    original = window._run_now_after_edit

    def spy():
        calls.append(1)
        return original()

    monkeypatch.setattr(window, '_run_now_after_edit', spy)
    assert window._replace_feature_source(after, label='ok write') is True
    window._dirty = True
    window._update_title()
    outcome = run_after_edit(window)
    assert outcome.state == 'built'
    assert calls == [1]
    assert window._dirty is True
    assert window._editor.text() == after
    assert _source_counts(window) == (n_undo + 1, 0)


def test_loft_rebuild_failure_shows_undo(window, monkeypatch):
    def fail_run(source, **kwargs):
        return _ok_result(success=False, errors=['loft did not rebuild'])

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fail_run)
    window._editor.setText(LOFT_SOURCE)
    edit = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            guides=('rail',),
            live_sketches=('s0', 's1', 'rail', 'C1'),
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert not isinstance(edit, Exception)
    assert getattr(edit, 'text', None)
    refused = commit_loft_advanced(window, edit)
    assert refused is None
    assert _status_error(window) == LOFT_REBUILD_UNDO
    assert LOFT_REBUILD_UNDO == (
        'The loft options were written, but the part did not rebuild. '
        'Use Undo to restore the previous source.')


def test_library_swallowed_rebuild(window, monkeypatch):
    part = _tiny_part()

    def ok_with_part(source, **kwargs):
        return _ok_result(part=part)

    def boom(*args, **kwargs):
        raise RuntimeError(PAINT_BOOM)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_with_part)
    monkeypatch.setattr(window._viewport, 'load_part', boom)
    before = LIBRARY_HOST
    window._editor.setText(before)
    after = before.rstrip('\n') + '\n# library insert\n'
    edit = SourceEdit(
        text=after, call_line=1, summary='Insert library feature', base=before)
    outcome = apply_insert_to_host(window, edit)
    assert outcome.wrote is True
    assert outcome.error == LIBRARY_SWALLOWED
    assert outcome.error == REBUILD_FAILED
    assert _status_error(window) == REBUILD_FAILED
    assert outcome.error == (
        'Part did not rebuild. '
        'Undo (Ctrl+Z) restores the file, not library side effects.')
    assert window._statusbar._msg_label.toolTip() == REBUILD_FAILED
    panel = window._error_panel
    panel_text = f'{panel._title.text()}\n{panel._body.toPlainText()}'
    assert REBUILD_FAILED in panel_text
