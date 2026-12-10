"""
Cosmetic Thread adopts the #3902 rebuild-after-edit seam.

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
Failed rebuilds roll the write back; a previously-dirty document stays
dirty. Status copy is UNCHANGED plus the runner error.
"""

from __future__ import annotations

import sys

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.runner import Classification, KenformaRunner, RunResult  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.picking import Refusal                       # noqa: E402
from kenforma.ui.product_cosmetic_thread import (             # noqa: E402
    UNCHANGED,
    CosmeticThreadSpec,
    apply_cosmetic_thread,
    apply_cosmetic_thread_to_window,
    list_thread_candidates,
)
from kenforma.ui.rebuild_after_edit import REBUILD_BUSY        # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402

RUNNER_SEAM_ERROR = 'Execution error: l12 thread boom'
FAILED_STATUS = (
    'The feature tree is unchanged. Execution error: l12 thread boom'
)

BOSS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 3.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * mm, 0.0 * mm)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')
"""

FROZEN_PREFIX = BOSS_SOURCE.replace("part.extrude(pad_profile", """\
@part.sketch(part.XY_plane, name='base_sk')
def base_sk(sk):
    z = 0.0 * mm
    s = 4.0 * mm
    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='outline')
    return sk

part.extrude(base_sk, depth=1.0 * mm, name='Base')
part.extrude(pad_profile""") + "part.freeze(after='Base')\n"

BUSY_STATUS = (
    'The feature tree is unchanged. '
    'Another rebuild is still running. This edit was not rebuilt.'
)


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


def _run_part(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _boss_wall(part) -> str:
    names = [face.identifier for face in part.named_faces()]
    for ident in names:
        if ident.endswith('.lateral') or ident.endswith('.side'):
            return ident
    cylinders = list_thread_candidates(part)
    assert cylinders, names
    return cylinders[0].identifier


def _spec(face: str) -> CosmeticThreadSpec:
    return CosmeticThreadSpec(
        face=face, spec='M6x1', depth=None, hand='right', length_unit='mm',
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


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _real(window, monkeypatch) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)

    def real_run(src, **kwargs):
        return KenformaRunner().run_source(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', real_run)


def _arm_failing_runner(monkeypatch, before: str, part) -> None:
    def fake_run(src, **kwargs):
        if src != before:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)


def _assert_rolled_back(window, before: str, after: str, *, prior_dirty: bool,
                        saves) -> None:
    assert window._editor.text() == before
    stack = window._source_undo
    command = stack.peek_undo()
    assert command is None or command.after != after
    assert stack.peek_redo() is None
    window._undo()
    assert window._editor.text() != after
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    assert saves == []
    assert len(saves) == 0


def test_unchanged_literal():
    assert UNCHANGED == 'The feature tree is unchanged.'
    assert RUNNER_SEAM_ERROR == 'Execution error: l12 thread boom'
    assert FAILED_STATUS == UNCHANGED + ' Execution error: l12 thread boom'
    assert FAILED_STATUS == (
        'The feature tree is unchanged. Execution error: l12 thread boom')
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    assert BUSY_STATUS == f'{UNCHANGED} {REBUILD_BUSY}'
    assert BUSY_STATUS == (
        'The feature tree is unchanged. '
        'Another rebuild is still running. This edit was not rebuilt.')


def test_cosmetic_thread_failed_rebuild_rolls_back_clean(window, monkeypatch):
    part = _run_part(BOSS_SOURCE)
    before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FAILED_STATUS
    assert _status_error(window) == UNCHANGED + ' Execution error: l12 thread boom'
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


def test_cosmetic_thread_failed_rebuild_preserves_dirty(
        window, tmp_path, monkeypatch):
    part = _run_part(BOSS_SOURCE)
    arm_dirty_named(window, tmp_path, BOSS_SOURCE, name='thread.kenforma')
    window._last_part = part
    before = window._editor.text()
    spec = _spec(_boss_wall(part))
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FAILED_STATUS
    assert _status_error(window) == UNCHANGED + ' Execution error: l12 thread boom'
    _assert_rolled_back(
        window, before, after, prior_dirty=True, saves=saves)


def test_failed_rebuild_re_runs_on_real_window(window, monkeypatch):
    part = _run_part(BOSS_SOURCE)
    before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))
    _arm_failing_runner(monkeypatch, before, part)
    calls = []
    original = window._run_now_after_edit

    def spy():
        calls.append(1)
        return original()

    monkeypatch.setattr(window, '_run_now_after_edit', spy)
    refused = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert calls == [1, 1]


def test_success_real_load_part_keeps_edit(window, monkeypatch):
    _real(window, monkeypatch)
    part = _run_part(BOSS_SOURCE)
    before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    result = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() == preview.text
    assert window._editor.text() != before
    assert UNCHANGED not in _status_error(window)
    assert window._dirty is True
    live = window._last_part
    assert live is not None
    assert live is not part


def test_success_real_load_part_preserves_dirty(
        window, tmp_path, monkeypatch):
    _real(window, monkeypatch)
    part = _run_part(BOSS_SOURCE)
    arm_dirty_named(window, tmp_path, BOSS_SOURCE, name='thread.kenforma')
    window._last_part = part
    before = window._editor.text()
    spec = _spec(_boss_wall(part))
    saves = count_saves(window, monkeypatch)
    result = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() != before
    assert window._dirty is True
    assert saves == []


def test_frozen_prefix_real_load_part_keeps_edit(window, monkeypatch):
    _real(window, monkeypatch)
    part = _run_part(FROZEN_PREFIX)
    assert getattr(part, 'freeze_after', None) == 'Base'
    before = _load_source(window, FROZEN_PREFIX, part)
    ids = [row.identifier for row in list_thread_candidates(part)]
    boss = [ident for ident in ids if ident.startswith('Boss1')]
    assert boss, ids
    spec = _spec(boss[0])
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit), preview
    direct = KenformaRunner().run_source(preview.text)
    assert direct.success, list(direct.errors or [])
    result = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() == preview.text
    assert UNCHANGED not in _status_error(window)
    assert getattr(window._last_part, 'freeze_after', None) == 'Base'


@pytest.mark.parametrize('dirty', (False, True))
def test_busy_rolls_back(window, tmp_path, monkeypatch, dirty):
    part = _run_part(BOSS_SOURCE)
    if dirty:
        arm_dirty_named(window, tmp_path, BOSS_SOURCE, name='busy.kenforma')
        window._last_part = part
        before = window._editor.text()
    else:
        before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    saves = count_saves(window, monkeypatch)
    window._run_in_progress = True
    try:
        refused = apply_cosmetic_thread_to_window(window, spec)
    finally:
        window._run_in_progress = False
    assert isinstance(refused, Refusal)
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    assert _status_error(window) == BUSY_STATUS
    assert _status_error(window) == f'{UNCHANGED} {REBUILD_BUSY}'
    assert _status_error(window) == (
        'The feature tree is unchanged. '
        'Another rebuild is still running. This edit was not rebuilt.')
    _assert_rolled_back(
        window, before, after, prior_dirty=dirty, saves=saves)


def test_superseded_keeps_edit(window, monkeypatch):
    part = _run_part(BOSS_SOURCE)
    before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))

    def mutating(src, **kwargs):
        window._editor.setText(src + '\n# typed mid-run\n')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    result = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() != before
    assert "part.cosmetic_thread(" in window._editor.text()
    assert '# typed mid-run' in window._editor.text()
    assert UNCHANGED not in _status_error(window)


def test_real_runner_failure_rolls_back(window, monkeypatch):
    _real(window, monkeypatch)
    part = _run_part(BOSS_SOURCE)
    before = _load_source(window, BOSS_SOURCE, part)
    spec = _spec(_boss_wall(part))
    preview = apply_cosmetic_thread(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    real = KenformaRunner().run_source

    def boom(src, **kwargs):
        if src != before:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)
    saves = count_saves(window, monkeypatch)
    refused = apply_cosmetic_thread_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FAILED_STATUS
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)
    assert window._last_part is not None

