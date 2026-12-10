"""
Freeze and Revolve adopt the #3902 rebuild-after-edit seam.

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
Failed rebuilds roll the write back; status copy is the refusal.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.runner import Classification, KenformaRunner, RunResult  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.picking import Refusal                       # noqa: E402
from kenforma.ui.product_freeze import (                      # noqa: E402
    REBUILD_ROLLED_BACK,
    apply_freeze_boundary,
    apply_freeze_to_window,
    capture_session,
)
from kenforma.ui.product_revolve import (                     # noqa: E402
    REBUILD_ROLLED_BACK as REVOLVE_REBUILD_ROLLED_BACK,
    RevolveSpec,
    apply_revolve,
    apply_revolve_to_window,
    list_sketches,
)
from kenforma.ui.rebuild_after_edit import REBUILD_BUSY       # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402

RUNNER_SEAM_ERROR = 'Execution error: l11 seam boom'

FREEZE_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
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
part.fillet(part.named_face('Pad.top'), radius=3.0 * mm, name='TopRound')
'''

REVOLVE_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
'''

REVOLVE_STATUS = (
    'The part did not rebuild, so the revolve was not added. '
    'Execution error: l11 seam boom'
)
FREEZE_STATUS = (
    'The part did not rebuild, so the freeze boundary was not changed. '
    'Execution error: l11 seam boom'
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


def _revolve_spec(source: str, part):
    lineno = None
    for option in list_sketches(source, part):
        if option.token == 'profile':
            lineno = option.lineno
            break
    assert lineno is not None
    return RevolveSpec(
        kind='boss',
        sketch_token='profile',
        sketch_lineno=lineno,
        axis='Z',
        angle=360.0,
        direction2=False,
        thin_on=False,
        length_unit='mm',
        angle_unit='degree',
        sketch_name='profile',
        name='Boss',
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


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


def _arm_failing_runner(window, monkeypatch, before: str, part) -> None:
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


def test_rebuild_rolled_back_literal():
    assert REBUILD_ROLLED_BACK == (
        'The part did not rebuild, so the freeze boundary was not changed.')
    assert REVOLVE_REBUILD_ROLLED_BACK == (
        'The part did not rebuild, so the revolve was not added.')
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')


def test_revolve_failed_rebuild_rolls_back_clean(window, monkeypatch):
    part = _run_part(REVOLVE_HOST)
    before = _load_source(window, REVOLVE_HOST, part)
    spec = _revolve_spec(before, part)
    preview = apply_revolve(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = apply_revolve_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == REVOLVE_STATUS
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


def test_revolve_failed_rebuild_preserves_dirty(
        window, tmp_path, monkeypatch):
    part = _run_part(REVOLVE_HOST)
    arm_dirty_named(window, tmp_path, REVOLVE_HOST, name='revolve.kenforma')
    window._last_part = part
    before = window._editor.text()
    spec = _revolve_spec(before, part)
    preview = apply_revolve(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = apply_revolve_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == REVOLVE_STATUS
    _assert_rolled_back(
        window, before, after, prior_dirty=True, saves=saves)


def test_revolve_busy_rolls_back(window, monkeypatch):
    part = _run_part(REVOLVE_HOST)
    before = _load_source(window, REVOLVE_HOST, part)
    spec = _revolve_spec(before, part)
    preview = apply_revolve(before, spec, part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    saves = count_saves(window, monkeypatch)
    window._run_in_progress = True
    try:
        refused = apply_revolve_to_window(window, spec)
    finally:
        window._run_in_progress = False
    assert isinstance(refused, Refusal)
    assert _status_error(window) == (
        f'{REVOLVE_REBUILD_ROLLED_BACK} {REBUILD_BUSY}')
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


def test_revolve_success_keeps_edit(window, monkeypatch):
    part = _run_part(REVOLVE_HOST)
    before = _load_source(window, REVOLVE_HOST, part)
    spec = _revolve_spec(before, part)

    def ok_run(src, **kwargs):
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    result = apply_revolve_to_window(window, spec)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() == result.text
    assert window._editor.text() != before
    assert 'part.revolve(' in window._editor.text()


def test_revolve_superseded_keeps_edit(window, monkeypatch):
    part = _run_part(REVOLVE_HOST)
    before = _load_source(window, REVOLVE_HOST, part)
    spec = _revolve_spec(before, part)

    def mutating(src, **kwargs):
        window._editor.setText(src + '\n# typed mid-run\n')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    result = apply_revolve_to_window(window, spec)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() != before
    assert 'part.revolve(' in window._editor.text()
    assert '# typed mid-run' in window._editor.text()


def test_freeze_failed_rebuild_rolls_back_clean(window, monkeypatch):
    part = _run_part(FREEZE_HOST)
    before = _load_source(window, FREEZE_HOST, part)
    preview = apply_freeze_boundary(before, 'Pad', part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    session = capture_session(window)
    refused = apply_freeze_to_window(window, 'Pad', session=session)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FREEZE_STATUS
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


def test_freeze_failed_rebuild_preserves_dirty(window, tmp_path, monkeypatch):
    part = _run_part(FREEZE_HOST)
    arm_dirty_named(window, tmp_path, FREEZE_HOST, name='freeze.kenforma')
    window._last_part = part
    before = window._editor.text()
    preview = apply_freeze_boundary(before, 'Pad', part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    session = capture_session(window)
    refused = apply_freeze_to_window(window, 'Pad', session=session)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FREEZE_STATUS
    _assert_rolled_back(
        window, before, after, prior_dirty=True, saves=saves)


def test_freeze_busy_rolls_back(window, monkeypatch):
    part = _run_part(FREEZE_HOST)
    before = _load_source(window, FREEZE_HOST, part)
    preview = apply_freeze_boundary(before, 'Pad', part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    saves = count_saves(window, monkeypatch)
    session = capture_session(window)
    window._run_in_progress = True
    try:
        refused = apply_freeze_to_window(window, 'Pad', session=session)
    finally:
        window._run_in_progress = False
    assert isinstance(refused, Refusal)
    assert _status_error(window) == f'{REBUILD_ROLLED_BACK} {REBUILD_BUSY}'
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


def test_freeze_success_keeps_edit(window, monkeypatch):
    part = _run_part(FREEZE_HOST)
    before = _load_source(window, FREEZE_HOST, part)

    def ok_run(src, **kwargs):
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    session = capture_session(window)
    result = apply_freeze_to_window(window, 'Pad', session=session)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() == result.text
    assert window._editor.text() != before
    assert "part.freeze(after='Pad')" in window._editor.text()


def test_idle_visibility_skips_frozen_sketch_write():
    from types import SimpleNamespace

    from kenforma.part._freeze import FREEZE_EDIT
    from kenforma.ui.sketch_normal_to import apply_idle_sketch_visibility

    source = FREEZE_HOST + "part.freeze(after='Pad')\n"
    part = _run_part(source)
    profile = next(
        feat for feat in part.features
        if getattr(feat, 'name', None) == 'pad_profile')
    with pytest.raises(
            ValueError, match=FREEZE_EDIT.format(name='pad_profile')):
        profile.visible = False
    host = SimpleNamespace(
        _viewport=SimpleNamespace(
            _user_sketch_visibility={},
            _part=part,
            sketch_plane=None,
            set_idle_sketches=lambda items: None,
        ),
        _last_part=part,
        _sketch_run=None,
        _editor=None,
        _file_path=None,
    )
    apply_idle_sketch_visibility(host, part)


def _restore_load_part(window) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)


def test_freeze_through_pad_keeps_edit_on_real_load_part(window, monkeypatch):
    from kenforma.part._freeze import FREEZE_EDIT

    _restore_load_part(window)
    part = _run_part(FREEZE_HOST)
    before = _load_source(window, FREEZE_HOST, part)

    def real_run(src, **kwargs):
        return KenformaRunner().run_source(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', real_run)
    session = capture_session(window)
    result = apply_freeze_to_window(window, 'Pad', session=session)
    assert isinstance(result, SourceEdit)
    assert "part.freeze(after='Pad')" in window._editor.text()
    assert window._editor.text() != before
    live = window._last_part
    assert live is not None
    assert live.freeze_after == 'Pad'
    assert REBUILD_ROLLED_BACK not in _status_error(window)
    profile = next(
        feat for feat in live.features
        if getattr(feat, 'name', None) == 'pad_profile')
    with pytest.raises(
            ValueError, match=FREEZE_EDIT.format(name='pad_profile')):
        profile.visible = True


def test_revolve_dialog_paints_str_refused(window, monkeypatch):
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog

    part = _run_part(REVOLVE_HOST)
    before = _load_source(window, REVOLVE_HOST, part)
    _arm_failing_runner(window, monkeypatch, before, part)
    dlg = RevolveCreateDialog(
        None,
        kind='boss',
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        assert dlg.commit() is False
        assert dlg.last_error == REVOLVE_STATUS
        assert dlg._note.text() == REVOLVE_STATUS
    finally:
        dlg.close()
        dlg.deleteLater()
        from PyQt6.QtCore import QEvent
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
