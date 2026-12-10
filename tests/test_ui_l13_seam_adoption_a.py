"""
Pipe Flange, Extrude Conditions and O-Ring Groove adopt the #3902 seam.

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
from kenforma.ui.product_extrude_conditions import (          # noqa: E402
    END_BLIND,
    KIND_BOSS,
    UNCHANGED as CONDITIONS_UNCHANGED,
    ConditionsSpec,
    apply_conditions,
    apply_conditions_to_window,
    list_sketches,
)
from kenforma.ui.product_oring_groove import (                # noqa: E402
    MODE_FACE,
    UNCHANGED as ORING_UNCHANGED,
    ORingGrooveSpec,
    apply_oring_groove,
    apply_oring_groove_to_window,
)
from kenforma.ui.product_pipe_flange import (                 # noqa: E402
    UNCHANGED as PIPE_UNCHANGED,
    PipeFlangeSpec,
    apply_pipe_flange,
    apply_pipe_flange_to_window,
)
from kenforma.ui.rebuild_after_edit import REBUILD_BUSY       # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_rollback_raise import (                             # noqa: E402
    REBUILD_MODES, arm_rollback_raise, seam_warnings,
)
from ._ui_window import closing, without_gl                   # noqa: E402

RUNNER_SEAM_ERROR = 'Execution error: l13 seam boom'

PIPE_STATUS = (
    'The feature tree is unchanged. '
    'Execution error: l13 seam boom'
)
CONDITIONS_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l13 seam boom'
)
ORING_STATUS = (
    'The feature tree is unchanged. '
    'Execution error: l13 seam boom'
)

PIPE_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='flange',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
'''

EXTRUDE_HOST = '''\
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
'''

ORING_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='slab',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
neg = -30.0 * mm
pos = 30.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(neg, neg), (pos, neg), (pos, pos), (neg, pos)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
'''

CALLERS = ('pipe_flange', 'extrude_conditions', 'oring_groove')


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


def _feature_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_redo', None)):
        return marked
    return getattr(window, '_source_undo', None)


def _caller_host(caller: str) -> str:
    if caller == 'pipe_flange':
        return PIPE_HOST
    if caller == 'extrude_conditions':
        return EXTRUDE_HOST
    return ORING_HOST


def _caller_unchanged(caller: str) -> str:
    if caller == 'pipe_flange':
        return PIPE_UNCHANGED
    if caller == 'extrude_conditions':
        return CONDITIONS_UNCHANGED
    return ORING_UNCHANGED


def _caller_status(caller: str) -> str:
    if caller == 'pipe_flange':
        return PIPE_STATUS
    if caller == 'extrude_conditions':
        return CONDITIONS_STATUS
    return ORING_STATUS


def _caller_marker(caller: str) -> str:
    if caller == 'pipe_flange':
        return 'part.flange('
    if caller == 'extrude_conditions':
        return 'part.extrude('
    return 'part.oring_groove('


def _pipe_spec() -> PipeFlangeSpec:
    return PipeFlangeSpec(
        nps='4',
        pressure_class=150,
        face_type='RF',
        bolt_clearance=None,
        name='',
        length_unit='mm',
    )


def _extrude_spec(source: str, part) -> ConditionsSpec:
    lineno = None
    for option in list_sketches(source, part):
        if option.token == 'pad_profile':
            lineno = option.lineno
            break
    assert lineno is not None
    return ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='pad_profile',
        sketch_lineno=lineno,
        end=END_BLIND,
        depth=8.0,
        name='Pad',
        length_unit='mm',
        angle_unit='degree',
        sketch_name='pad_profile',
    )


def _oring_spec() -> ORingGrooveSpec:
    return ORingGrooveSpec(
        mode=MODE_FACE,
        spec='AS568-214',
        length_unit='mm',
        face_offset=10.0,
        direction='-Z',
    )


def _preview(caller: str, source: str, part) -> SourceEdit:
    if caller == 'pipe_flange':
        edit = apply_pipe_flange(source, _pipe_spec(), part=part)
    elif caller == 'extrude_conditions':
        edit = apply_conditions(source, _extrude_spec(source, part), part=part)
    else:
        edit = apply_oring_groove(source, _oring_spec(), part=part)
    assert isinstance(edit, SourceEdit), edit
    return edit


def _apply(window, caller: str, source: str, part):
    if caller == 'pipe_flange':
        return apply_pipe_flange_to_window(window, _pipe_spec())
    if caller == 'extrude_conditions':
        return apply_conditions_to_window(
            window, _extrude_spec(source, part))
    return apply_oring_groove_to_window(window, _oring_spec())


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
    stack = _feature_stack(window)
    command = stack.peek_undo()
    assert command is None or command.after != after
    assert stack.peek_redo() is None
    window._undo()
    assert window._editor.text() != after
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    assert saves == []
    assert len(saves) == 0


def test_rebuild_literals():
    assert PIPE_UNCHANGED == 'The feature tree is unchanged.'
    assert CONDITIONS_UNCHANGED == (
        'The feature was not added. The feature tree is unchanged.')
    assert ORING_UNCHANGED == 'The feature tree is unchanged.'
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    assert RUNNER_SEAM_ERROR == 'Execution error: l13 seam boom'
    assert PIPE_STATUS == (
        'The feature tree is unchanged. '
        'Execution error: l13 seam boom')
    assert CONDITIONS_STATUS == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l13 seam boom')
    assert ORING_STATUS == (
        'The feature tree is unchanged. '
        'Execution error: l13 seam boom')


@pytest.mark.parametrize('caller', CALLERS)
def test_failed_rebuild_rolls_back_clean(window, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    preview = _preview(caller, before, part)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = _apply(window, caller, before, part)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == _caller_status(caller)
    assert _status_error(window) == (
        f'{_caller_unchanged(caller)} {RUNNER_SEAM_ERROR}')
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


@pytest.mark.parametrize('caller', CALLERS)
def test_failed_rebuild_preserves_dirty(window, tmp_path, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    arm_dirty_named(window, tmp_path, host, name=f'{caller}.kenforma')
    window._last_part = part
    before = window._editor.text()
    preview = _preview(caller, before, part)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = _apply(window, caller, before, part)
    assert isinstance(refused, Refusal)
    assert _status_error(window) == _caller_status(caller)
    assert window._dirty is True
    _assert_rolled_back(
        window, before, after, prior_dirty=True, saves=saves)


@pytest.mark.parametrize('caller', CALLERS)
def test_busy_rolls_back(window, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    preview = _preview(caller, before, part)
    after = preview.text
    saves = count_saves(window, monkeypatch)
    window._run_in_progress = True
    try:
        refused = _apply(window, caller, before, part)
    finally:
        window._run_in_progress = False
    assert isinstance(refused, Refusal)
    assert _status_error(window) == (
        f'{_caller_unchanged(caller)} {REBUILD_BUSY}')
    assert _status_error(window).endswith(
        'Another rebuild is still running. This edit was not rebuilt.')
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


@pytest.mark.parametrize('caller', CALLERS)
def test_success_keeps_edit(window, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)

    def ok_run(src, **kwargs):
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    result = _apply(window, caller, before, part)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() == result.text
    assert window._editor.text() != before
    assert _caller_marker(caller) in window._editor.text()


@pytest.mark.parametrize('caller', CALLERS)
def test_superseded_keeps_edit(window, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)

    def mutating(src, **kwargs):
        window._editor.setText(src + '\n# typed mid-run\n')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    result = _apply(window, caller, before, part)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() != before
    assert _caller_marker(caller) in window._editor.text()
    assert '# typed mid-run' in window._editor.text()


def _close_dialog(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    from PyQt6.QtCore import QEvent
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _restore_load_part(window) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)


def _real(window, monkeypatch) -> None:
    _restore_load_part(window)
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: KenformaRunner().run_source(src))


FROZEN_SUFFIX = """
@part.sketch(part.XY_plane, name='base_sk')
def base_sk(sk):
    z = 0.0 * mm
    s = 4.0 * mm
    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='base_outline')
    return sk

part.extrude(base_sk, depth=1.0 * mm, name='Base')
part.freeze(after='Base')
"""


def _frozen_host(caller: str) -> str:
    return _caller_host(caller) + FROZEN_SUFFIX


def test_extrude_conditions_dialog_paints_str_refused(window, monkeypatch):
    from kenforma.ui.product_extrude_conditions_dialog import (
        ExtrudeConditionsDialog,
    )

    host = EXTRUDE_HOST
    part = _run_part(host)
    before = _load_source(window, host, part)
    _arm_failing_runner(window, monkeypatch, before, part)
    dlg = ExtrudeConditionsDialog(
        None,
        kind=KIND_BOSS,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        assert dlg.commit() is False
        assert dlg.last_error == CONDITIONS_STATUS
        assert dlg.last_error == (
            'The feature was not added. The feature tree is unchanged. '
            'Execution error: l13 seam boom')
        assert dlg._note.text() == CONDITIONS_STATUS
        assert dlg._note.text() == (
            'The feature was not added. The feature tree is unchanged. '
            'Execution error: l13 seam boom')
        assert dlg._note.text() != CONDITIONS_UNCHANGED
        assert _status_error(window) == CONDITIONS_STATUS
    finally:
        _close_dialog(dlg)


@pytest.mark.parametrize('caller', CALLERS)
def test_real_success_clean(window, monkeypatch, caller):
    _real(window, monkeypatch)
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    prev = _preview(caller, before, part)
    chk = KenformaRunner().run_source(prev.text)
    assert chk.success, chk.errors
    saves = count_saves(window, monkeypatch)
    res = _apply(window, caller, before, part)
    assert isinstance(res, SourceEdit), _status_error(window)
    assert window._editor.text() == prev.text
    assert _caller_unchanged(caller) not in _status_error(window)
    assert window._dirty is True
    assert window._last_part is not None and window._last_part is not part
    assert saves == []


@pytest.mark.parametrize('caller', CALLERS)
def test_real_success_dirty_named(window, tmp_path, monkeypatch, caller):
    _real(window, monkeypatch)
    host = _caller_host(caller)
    part = _run_part(host)
    arm_dirty_named(window, tmp_path, host, name=f'{caller}.kenforma')
    window._last_part = part
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    res = _apply(window, caller, before, part)
    assert isinstance(res, SourceEdit), _status_error(window)
    assert window._editor.text() != before
    assert _caller_marker(caller) in window._editor.text()
    assert window._dirty is True
    assert saves == []


@pytest.mark.parametrize('caller', CALLERS)
def test_real_frozen_prefix_success(window, monkeypatch, caller):
    _real(window, monkeypatch)
    host = _frozen_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    prev = _preview(caller, before, part)
    chk = KenformaRunner().run_source(prev.text)
    assert chk.success, chk.errors
    res = _apply(window, caller, before, part)
    assert isinstance(res, SourceEdit), _status_error(window)
    assert window._editor.text() == prev.text
    assert getattr(window._last_part, 'freeze_after', None) == 'Base'
    assert _caller_unchanged(caller) not in _status_error(window)


@pytest.mark.parametrize('caller', CALLERS)
def test_real_runner_failure_exact_and_reruns(window, monkeypatch, caller):
    _real(window, monkeypatch)
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    after = _preview(caller, before, part).text
    real = KenformaRunner().run_source
    seen = []

    def boom(src, **k):
        seen.append(src)
        if src != before:
            return _ok_result(success=False, errors=['Execution error: x'])
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)
    saves = count_saves(window, monkeypatch)
    res = _apply(window, caller, before, part)
    assert isinstance(res, Refusal)
    assert _status_error(window) == (
        f'{_caller_unchanged(caller)} Execution error: x')
    assert seen == [after, before]
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)
    assert window._last_part is not None


@pytest.mark.parametrize('caller', CALLERS)
def test_exception_rolls_back(window, monkeypatch, caller):
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    after = _preview(caller, before, part).text

    def raising(src, **k):
        if src != before:
            raise RuntimeError('kaboom')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', raising)
    saves = count_saves(window, monkeypatch)
    res = _apply(window, caller, before, part)
    assert isinstance(res, Refusal)
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


@pytest.mark.parametrize('caller', ('extrude_conditions', 'oring_groove'))
@pytest.mark.parametrize('mode', REBUILD_MODES)
def test_rollback_reraise_stays_one_sentence(
        window, monkeypatch, caplog, caller, mode):
    caplog.set_level('WARNING')
    host = _caller_host(caller)
    part = _run_part(host)
    before = _load_source(window, host, part)
    _preview(caller, before, part)
    prior_dirty = window._dirty
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_SEAM_ERROR, _ok_result)
    refused = _apply(window, caller, before, part)
    assert isinstance(refused, Refusal)
    expected = _caller_status(caller)
    assert str(refused) == expected
    assert _status_error(window) == expected
    assert _status_error(window) != RUNNER_SEAM_ERROR
    assert 'Rollback' not in _status_error(window)
    assert window._run_in_progress is False
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    records = seam_warnings(caplog)
    assert len(records) == 1
    assert records[0].exc_info is not None

