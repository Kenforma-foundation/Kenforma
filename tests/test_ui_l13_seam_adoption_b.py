"""
Flex, Move/Rotate Face, Derived Sketch and Modelled Thread adopt #3902.

Real KenformaMainWindow via the Auto-off no-save harness. Auto off.
Failed rebuilds roll the write back; status copy is the refusal.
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
from kenforma.ui.product_derived_sketch import (              # noqa: E402
    DerivedSketchSpec,
    apply_derived_sketch,
    apply_derived_sketch_to_window,
)
from kenforma.ui.product_face_moves import (                  # noqa: E402
    AXIS_WORLD,
    FaceMoveSpec,
    MODE_MOVE,
    apply_face_move,
    apply_face_move_to_window,
)
from kenforma.ui.product_flex import (                        # noqa: E402
    FlexSpec,
    apply_flex,
    apply_flex_to_window,
)
from kenforma.ui.product_modelled_thread import (             # noqa: E402
    ThreadDraft,
    apply_thread,
    apply_thread_to_window,
)
from kenforma.ui.rebuild_after_edit import REBUILD_BUSY       # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit                # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_rollback_raise import (                             # noqa: E402
    REBUILD_MODES, arm_rollback_raise, seam_warnings,
)
from ._ui_window import closing, without_gl                   # noqa: E402

RUNNER_SEAM_ERROR = 'Execution error: l13 seam boom'

FLEX_UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
FACE_UNCHANGED = 'Nothing was written.'
DERIVED_UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
THREAD_UNCHANGED = 'The modelled thread was not written.'

FLEX_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l13 seam boom'
)
FACE_STATUS = (
    'Nothing was written. '
    'Execution error: l13 seam boom'
)
DERIVED_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l13 seam boom'
)
THREAD_STATUS = (
    'The modelled thread was not written. '
    'Execution error: l13 seam boom'
)

FLEX_BUSY = (
    'The feature was not added. The feature tree is unchanged. '
    'Another rebuild is still running. This edit was not rebuilt.'
)
FACE_BUSY = (
    'Nothing was written. '
    'Another rebuild is still running. This edit was not rebuilt.'
)
DERIVED_BUSY = (
    'The feature was not added. The feature tree is unchanged. '
    'Another rebuild is still running. This edit was not rebuilt.'
)
THREAD_BUSY = (
    'The modelled thread was not written. '
    'Another rebuild is still running. This edit was not rebuilt.'
)

BUSY_BY_KEY = {
    'flex': FLEX_BUSY,
    'face': FACE_BUSY,
    'derived': DERIVED_BUSY,
    'thread': THREAD_BUSY,
}

_FROZEN_BASE = '''
@part.sketch(part.XY_plane, name='base_sk')
def base_sk(sk):
    sk.polyline([(1 * mm, 1 * mm), (2 * mm, 1 * mm), (2 * mm, 2 * mm), (1 * mm, 2 * mm)])
    return sk

part.extrude(base_sk, depth=1 * mm, name='Base')

'''

FLEX_HOST = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=40 * mm, name='Boss')
'''

FACE_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=10.0 * mm, name='Boss')
'''

DERIVED_HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='PadProfile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
'''

THREAD_HOST = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='shaft',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * mm, 0 * mm)
    sk.circle(c, radius=3.0 * mm)
    return sk

part.extrude(outline, depth=20.0 * mm, name='Boss')
'''


def _flex_spec():
    return FlexSpec(
        body='Boss', mode='bend', trim_ref='XY',
        offset_1='10', offset_2='30', angle='90',
        length_unit='mm', angle_unit='degree',
    )


def _face_spec():
    return FaceMoveSpec(
        mode=MODE_MOVE,
        faces=('Boss.top',),
        distance='2',
        axis_kind=AXIS_WORLD,
        length_unit='mm',
        angle_unit='degree',
    )


def _derived_spec():
    return DerivedSketchSpec(
        source='PadProfile',
        name='OnXZ',
        target_kind='plane',
        plane='XZ',
        offset=0.0,
        offset_text='0',
        face='',
        length_unit='mm',
        name_explicit=True,
    )


def _thread_draft():
    return ThreadDraft(
        selector='Boss.top.edge_0',
        spec='M6x1',
        length=10,
        method='cut',
        offset=0,
        name='',
        length_unit='mm',
    )


CALLERS = (
    ('flex', FLEX_HOST, FLEX_UNCHANGED, FLEX_STATUS, 'part.flex(',
     _flex_spec, apply_flex, apply_flex_to_window, 'flex.kenforma'),
    ('face', FACE_HOST, FACE_UNCHANGED, FACE_STATUS, 'part.move_face(',
     _face_spec, apply_face_move, apply_face_move_to_window, 'face.kenforma'),
    ('derived', DERIVED_HOST, DERIVED_UNCHANGED, DERIVED_STATUS,
     'part.derived_sketch(',
     _derived_spec, apply_derived_sketch, apply_derived_sketch_to_window,
     'derived.kenforma'),
    ('thread', THREAD_HOST, THREAD_UNCHANGED, THREAD_STATUS, 'part.thread(',
     _thread_draft, apply_thread, apply_thread_to_window, 'thread.kenforma'),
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


def _arm_failing_runner(window, monkeypatch, before: str, part) -> None:
    def fake_run(src, **kwargs):
        if src != before and window._editor.text() == src:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)


def _preview(apply_fn, source: str, spec, part) -> SourceEdit:
    preview = apply_fn(source, spec, part=part)
    assert isinstance(preview, SourceEdit), preview
    return preview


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


def test_rebuild_rolled_back_literal():
    from kenforma.ui.product_derived_sketch import UNCHANGED as DERIVED_LIT
    from kenforma.ui.product_face_moves import UNCHANGED as FACE_LIT
    from kenforma.ui.product_flex import UNCHANGED as FLEX_LIT
    from kenforma.ui.product_modelled_thread import UNCHANGED as THREAD_LIT

    assert FLEX_LIT == (
        'The feature was not added. The feature tree is unchanged.')
    assert FACE_LIT == 'Nothing was written.'
    assert DERIVED_LIT == (
        'The feature was not added. The feature tree is unchanged.')
    assert THREAD_LIT == 'The modelled thread was not written.'
    assert REBUILD_BUSY == (
        'Another rebuild is still running. This edit was not rebuilt.')
    assert RUNNER_SEAM_ERROR == 'Execution error: l13 seam boom'
    assert FLEX_STATUS == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l13 seam boom')
    assert FACE_STATUS == (
        'Nothing was written. '
        'Execution error: l13 seam boom')
    assert DERIVED_STATUS == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l13 seam boom')
    assert THREAD_STATUS == (
        'The modelled thread was not written. '
        'Execution error: l13 seam boom')
    assert FLEX_BUSY == (
        'The feature was not added. The feature tree is unchanged. '
        'Another rebuild is still running. This edit was not rebuilt.')
    assert FACE_BUSY == (
        'Nothing was written. '
        'Another rebuild is still running. This edit was not rebuilt.')
    assert DERIVED_BUSY == (
        'The feature was not added. The feature tree is unchanged. '
        'Another rebuild is still running. This edit was not rebuilt.')
    assert THREAD_BUSY == (
        'The modelled thread was not written. '
        'Another rebuild is still running. This edit was not rebuilt.')


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_failed_rebuild_rolls_back_clean(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    part = _run_part(source)
    before = _load_source(window, source, part)
    spec = spec_fn()
    preview = _preview(apply_fn, before, spec, part)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = window_fn(window, spec)
    assert isinstance(refused, Refusal)
    assert refused.message == unchanged
    assert _status_error(window) == status
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_failed_rebuild_preserves_dirty(
        window, tmp_path, monkeypatch, key, source, unchanged, status,
        needle, spec_fn, apply_fn, window_fn, name):
    part = _run_part(source)
    arm_dirty_named(window, tmp_path, source, name=name)
    window._last_part = part
    before = window._editor.text()
    spec = spec_fn()
    preview = _preview(apply_fn, before, spec, part)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    refused = window_fn(window, spec)
    assert isinstance(refused, Refusal)
    assert refused.message == unchanged
    assert _status_error(window) == status
    _assert_rolled_back(
        window, before, after, prior_dirty=True, saves=saves)


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_busy_rolls_back(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    part = _run_part(source)
    before = _load_source(window, source, part)
    spec = spec_fn()
    preview = _preview(apply_fn, before, spec, part)
    after = preview.text
    saves = count_saves(window, monkeypatch)
    window._run_in_progress = True
    try:
        refused = window_fn(window, spec)
    finally:
        window._run_in_progress = False
    assert isinstance(refused, Refusal)
    assert refused.message == unchanged
    assert _status_error(window) == BUSY_BY_KEY[key]
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_success_keeps_edit(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    part = _run_part(source)
    before = _load_source(window, source, part)
    spec = spec_fn()

    def ok_run(src, **kwargs):
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', ok_run)
    result = window_fn(window, spec)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() == result.text
    assert window._editor.text() != before
    assert needle in window._editor.text()


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_superseded_keeps_edit(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    part = _run_part(source)
    before = _load_source(window, source, part)
    spec = spec_fn()

    def mutating(src, **kwargs):
        window._editor.setText(src + '\n# typed mid-run\n')
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', mutating)
    result = window_fn(window, spec)
    assert isinstance(result, SourceEdit)
    assert window._editor.text() != before
    assert needle in window._editor.text()
    assert '# typed mid-run' in window._editor.text()


def test_face_moves_rollback_has_no_phantom_undo(window, monkeypatch):
    part = _run_part(FACE_HOST)
    original = _load_source(window, FACE_HOST, part)
    prior = original.rstrip('\n') + '\n# prior edit\n'
    assert window._replace_feature_source(prior, label='prior edit') is True
    window._dirty = True
    window._update_title()
    before = window._editor.text()
    assert before != original
    spec = _face_spec()
    preview = _preview(apply_face_move, before, spec, part)
    after = preview.text
    _arm_failing_runner(window, monkeypatch, before, part)
    saves = count_saves(window, monkeypatch)
    n_undo, n_redo = _stack_counts(window)
    refused = apply_face_move_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert window._editor.text() == before
    stack = _feature_stack(window)
    assert stack.peek_redo() is None
    command = stack.peek_undo()
    assert command is not None
    assert command.after == before
    assert command.after != after
    assert _stack_counts(window) == (n_undo, 0)
    assert n_redo == 0
    window._undo()
    assert window._editor.text() == original
    assert window._editor.text() != after
    assert window._editor.text() != before
    assert saves == []
    assert len(saves) == 0


def _frozen(source: str) -> str:
    index = source.index('@part.sketch')
    return (
        source[:index]
        + _FROZEN_BASE.lstrip('\n')
        + source[index:]
        + "part.freeze(after='Base')\n"
    )


def _real(window, monkeypatch) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: KenformaRunner().run_source(src),
    )


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_real_success_clean(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    _real(window, monkeypatch)
    part = _run_part(source)
    before = _load_source(window, source, part)
    preview = _preview(apply_fn, before, spec_fn(), part)
    assert KenformaRunner().run_source(preview.text).success
    result = window_fn(window, spec_fn())
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() == preview.text
    assert unchanged not in _status_error(window)
    assert window._dirty is True
    assert window._last_part is not None and window._last_part is not part


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_real_success_dirty_named(
        window, tmp_path, monkeypatch, key, source, unchanged, status,
        needle, spec_fn, apply_fn, window_fn, name):
    _real(window, monkeypatch)
    part = _run_part(source)
    arm_dirty_named(window, tmp_path, source, name=name)
    window._last_part = part
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    result = window_fn(window, spec_fn())
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() != before
    assert window._dirty is True
    assert saves == []


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_real_frozen_prefix_success(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    _real(window, monkeypatch)
    src = _frozen(source)
    ran = KenformaRunner().run_source(src)
    assert ran.success, ran.errors
    assert getattr(ran.part, 'freeze_after', None) == 'Base'
    before = _load_source(window, src, ran.part)
    preview = _preview(apply_fn, before, spec_fn(), ran.part)
    direct = KenformaRunner().run_source(preview.text)
    assert direct.success, direct.errors
    result = window_fn(window, spec_fn())
    assert isinstance(result, SourceEdit), _status_error(window)
    assert window._editor.text() == preview.text
    assert getattr(window._last_part, 'freeze_after', None) == 'Base'


@pytest.mark.parametrize(
    'key,source,unchanged,status,needle,spec_fn,apply_fn,window_fn,name',
    CALLERS,
    ids=[row[0] for row in CALLERS],
)
def test_real_failure_exact_rollback_and_rerun(
        window, monkeypatch, key, source, unchanged, status, needle,
        spec_fn, apply_fn, window_fn, name):
    _real(window, monkeypatch)
    part = _run_part(source)
    before = _load_source(window, source, part)
    after = _preview(apply_fn, before, spec_fn(), part).text
    real = KenformaRunner().run_source
    seen = []

    def boom(src, **k):
        seen.append(src)
        if src != before and window._editor.text() == src:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)
    saves = count_saves(window, monkeypatch)
    refused = window_fn(window, spec_fn())
    assert isinstance(refused, Refusal)
    assert _status_error(window) == status
    assert seen[-2:] == [after, before]
    _assert_rolled_back(
        window, before, after, prior_dirty=False, saves=saves)
    assert window._last_part is not None


@pytest.mark.parametrize('mode', REBUILD_MODES)
def test_flex_rollback_reraise_stays_one_sentence(
        window, monkeypatch, caplog, mode):
    caplog.set_level('WARNING')
    part = _run_part(FLEX_HOST)
    before = _load_source(window, FLEX_HOST, part)
    spec = _flex_spec()
    _preview(apply_flex, before, spec, part)
    prior_dirty = window._dirty
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_SEAM_ERROR, _ok_result)
    refused = apply_flex_to_window(window, spec)
    assert isinstance(refused, Refusal)
    assert str(refused) == FLEX_STATUS
    assert _status_error(window) == FLEX_STATUS
    assert _status_error(window) != RUNNER_SEAM_ERROR
    assert 'Rollback' not in _status_error(window)
    assert window._run_in_progress is False
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    records = seam_warnings(caplog)
    assert len(records) == 1
    assert records[0].exc_info is not None
