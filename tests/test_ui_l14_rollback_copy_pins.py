"""
tests/test_ui_l14_rollback_copy_pins.py
======================================
L14 #2: Flex and Derived Sketch say the not-added sentence once;
Derived Sketch keeps focus on a failed rebuild; Pipe Flange and
Face Moves dialog status is pinned.

Copy pins are the literals written here (Decision 5).
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_editor_qt, shots_dir

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.picking import Refusal                       # noqa: E402
from kenforma.runner import (                                 # noqa: E402
    Classification,
    KenformaRunner,
    RunResult,
)
from kenforma.ui.product_derived_sketch_dialog import (       # noqa: E402
    DerivedSketchDialog,
)
from kenforma.ui.product_face_moves import MODE_MOVE          # noqa: E402
from kenforma.ui.product_face_moves_dialog import (           # noqa: E402
    FaceMovesDialog,
)
from kenforma.ui.product_flex import FlexSpec, apply_flex     # noqa: E402
from kenforma.ui.product_flex_dialog import FlexDialog        # noqa: E402
from kenforma.ui.product_pipe_flange_dialog import (          # noqa: E402
    PipeFlangeDialog,
)
from kenforma.ui.viewport import KenformaViewport             # noqa: E402
from tests.test_ui_l13_seam_adoption_a import (               # noqa: E402
    PIPE_HOST,
    PIPE_STATUS,
    _arm_failing_runner as _arm_failing_runner_a,
    _close_dialog,
    _load_source,
    _run_part,
    _status_error,
)
from tests.test_ui_l13_seam_adoption_b import (               # noqa: E402
    DERIVED_HOST,
    FACE_HOST,
    FACE_STATUS,
    FLEX_HOST,
    _arm_failing_runner as _arm_failing_runner_b,
)
from tests.test_ui_product_flex import (                      # noqa: E402
    FlexHost,
    _dialog as _flex_dialog,
    _fill as _flex_fill,
    _teardown as _flex_teardown,
)
from ._ui_window import closing, without_gl                   # noqa: E402


UNCHANGED_ONCE = 'The feature was not added. The feature tree is unchanged.'
PIPE_STATUS_LIT = (
    'The feature tree is unchanged. Execution error: l13 seam boom'
)
FACE_STATUS_LIT = (
    'Nothing was written. Execution error: l13 seam boom'
)
PROBE_REASON = 'Execution error: probe kernel boom'
PROBE_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: probe kernel boom'
)

SHOT_PREFIX = '/tmp/batch-l14-rollback'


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
        from tests.test_ui_l13_seam_adoption_a import _ok_result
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


def _grab(widget, name: str, tmp_path) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    paths = [f'{SHOT_PREFIX}-{name}.png']
    extra = os.path.join(shots_dir(tmp_path), f'l14-rollback-{name}.png')
    paths.append(extra)
    for path in paths:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        assert grabbed.save(path), path
        assert os.path.isfile(path) and os.path.getsize(path) > 0
    return paths[0]


def _restore_load_part(window) -> None:
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)


def _poison_run(src: str):
    poisoned = src.rstrip('\n') + "\nraise ValueError('probe kernel boom')\n"
    return KenformaRunner().run_source(poisoned)


def _arm_real_after_write_fail(window, monkeypatch, before: str) -> None:
    """Real load_part and KenformaRunner; fail only the post-write rebuild."""
    _restore_load_part(window)
    real = KenformaRunner().run_source

    def boom(src, **_kwargs):
        if src != before and window._editor.text() == src:
            return _poison_run(src)
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)


def _arm_real_prewrite_fail(window, monkeypatch, before: str) -> None:
    """Real load_part and KenformaRunner; fail any proposed after-source."""
    _restore_load_part(window)
    real = KenformaRunner().run_source

    def boom(src, **_kwargs):
        if src != before:
            return _poison_run(src)
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)


def _arm_real_prewrite_bare_fail(window, monkeypatch, before: str) -> None:
    """Real load_part; fail proposed after-source with no error text."""
    _restore_load_part(window)
    real = KenformaRunner().run_source

    def boom(src, **_kwargs):
        if src != before:
            return RunResult(
                file_path='',
                classification=Classification.UNCONTROLLED,
                success=False,
                run_time=0.0,
                errors=[],
            )
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', boom)


def _assert_sentence_once_then_reason(text: str) -> None:
    assert text.count(UNCHANGED_ONCE) == 1
    assert text.count(
        'The feature was not added. The feature tree is unchanged.') == 1
    assert text.startswith(UNCHANGED_ONCE)
    assert text.startswith(
        'The feature was not added. The feature tree is unchanged.')
    assert not text.startswith('Execution error:')
    assert text.index(UNCHANGED_ONCE) < text.index(PROBE_REASON)
    assert text == PROBE_STATUS
    assert text == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: probe kernel boom')


def test_flex_import_helper_exception_is_one_sentence(qapp, monkeypatch, tmp_path):
    def boom(*_args, **_kwargs):
        raise SyntaxError('invalid syntax')

    monkeypatch.setattr(
        'kenforma.ui.product_flex.ensure_unit_import', boom)
    host = FlexHost()
    before = host._source
    dlg = _flex_dialog(host)
    try:
        _flex_fill(dlg, mode='bend', o1='10', o2='30', angle='90')
        assert dlg.commit() is False
        assert dlg.last_error == UNCHANGED_ONCE
        assert dlg.last_error == (
            'The feature was not added. The feature tree is unchanged.')
        assert host._source == before
        assert host._source.encode() == before.encode()
        assert host.writes == []
        _grab(dlg, 'flex-import-helper', tmp_path)
    finally:
        _flex_teardown(dlg)


def test_flex_block_assembly_compile_failure_is_one_sentence(monkeypatch):
    def boom(*_args, **_kwargs):
        raise SyntaxError('invalid syntax')

    monkeypatch.setattr(
        'kenforma.ui.product_flex.compile', boom, raising=False)
    part = _run_part(FLEX_HOST)
    spec = FlexSpec(
        body='Boss', mode='bend', trim_ref='XY',
        offset_1='10', offset_2='30', angle='90',
        length_unit='mm', angle_unit='degree',
    )
    result = apply_flex(FLEX_HOST, spec, part=part)
    assert isinstance(result, Refusal)
    assert str(result) == UNCHANGED_ONCE
    assert str(result) == (
        'The feature was not added. The feature tree is unchanged.')


def test_derived_sketch_write_refused_is_one_sentence(
        window, monkeypatch, tmp_path):
    part = _run_part(DERIVED_HOST)
    before = _load_source(window, DERIVED_HOST, part)

    def refuse(_after, *, label):
        return False

    monkeypatch.setattr(window, '_replace_feature_source', refuse)
    dlg = DerivedSketchDialog(
        None,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        assert dlg.commit() is False
        assert dlg.last_error == UNCHANGED_ONCE
        assert dlg.last_error == (
            'The feature was not added. The feature tree is unchanged.')
        assert dlg._note.text() == UNCHANGED_ONCE
        assert dlg._note.text() == (
            'The feature was not added. The feature tree is unchanged.')
        assert _status_error(window) == UNCHANGED_ONCE
        assert _status_error(window) == (
            'The feature was not added. The feature tree is unchanged.')
        assert window._editor.text() == before
        _grab(dlg, 'derived-write-refused', tmp_path)
    finally:
        _close_dialog(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_derived_sketch_failed_rebuild_keeps_offset_focus(
        window, qapp, monkeypatch, tmp_path):
    part = _run_part(DERIVED_HOST)
    before = _load_source(window, DERIVED_HOST, part)
    _arm_real_after_write_fail(window, monkeypatch, before)
    window.show()
    qapp.processEvents()
    dlg = DerivedSketchDialog(
        None,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        dlg.show()
        dlg.raise_()
        qapp.processEvents()
        dlg._offset.setText('0')
        dlg._offset.setFocus()
        qapp.processEvents()
        assert dlg._preflight_field(UNCHANGED_ONCE) == ''
        assert dlg._preflight_field(
            'The feature was not added. The feature tree is unchanged.') == ''
        assert dlg.commit() is False
        _assert_sentence_once_then_reason(dlg._note.text())
        _assert_sentence_once_then_reason(dlg.last_error)
        assert dlg.focusWidget() is dlg._offset
        assert dlg._offset.hasFocus() is True
        assert dlg._offset.objectName() == 'derivedOffsetEdit'
        assert dlg._name.hasFocus() is False
        assert window._editor.text() == before
        _grab(dlg, 'derived-failed-rebuild', tmp_path)
    finally:
        _close_dialog(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_flex_real_window_failed_rebuild_keeps_edited_field_focus(
        window, qapp, monkeypatch, tmp_path):
    part = _run_part(FLEX_HOST)
    before = _load_source(window, FLEX_HOST, part)
    _arm_real_after_write_fail(window, monkeypatch, before)
    window.show()
    qapp.processEvents()
    dlg = FlexDialog(
        None,
        window=window,
        source=before,
        part=part,
        source_get=lambda: window._editor.text(),
    )
    try:
        dlg.show()
        dlg.raise_()
        qapp.processEvents()
        _flex_fill(dlg, mode='bend', o1='10', o2='30', angle='90')
        dlg._angle.setFocus()
        qapp.processEvents()
        assert dlg.commit() is False
        _assert_sentence_once_then_reason(dlg.last_error)
        _assert_sentence_once_then_reason(dlg._note.text())
        assert dlg.focusWidget() is dlg._angle
        assert dlg._angle.hasFocus() is True
        assert dlg._angle.objectName() == 'flexAngle'
        assert dlg._name.hasFocus() is False
        assert window._editor.text() == before
        _grab(dlg, 'flex-failed-rebuild', tmp_path)
    finally:
        _close_dialog(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_derived_sketch_prewrite_kernel_failure_order_and_focus(
        window, qapp, monkeypatch, tmp_path):
    part = _run_part(DERIVED_HOST)
    before = _load_source(window, DERIVED_HOST, part)
    _arm_real_prewrite_fail(window, monkeypatch, before)
    window.show()
    qapp.processEvents()
    dlg = DerivedSketchDialog(
        None,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        dlg.show()
        dlg.raise_()
        qapp.processEvents()
        dlg._offset.setText('0')
        dlg._offset.setFocus()
        qapp.processEvents()
        assert dlg.commit() is False
        _assert_sentence_once_then_reason(dlg._note.text())
        _assert_sentence_once_then_reason(dlg.last_error)
        _assert_sentence_once_then_reason(_status_error(window))
        assert dlg.focusWidget() is dlg._offset
        assert dlg._offset.hasFocus() is True
        assert dlg._offset.objectName() == 'derivedOffsetEdit'
        assert dlg._name.hasFocus() is False
        assert window._editor.text() == before
        assert 'part.derived_sketch(' not in window._editor.text()
        _grab(dlg, 'derived-prewrite-after', tmp_path)
    finally:
        _close_dialog(dlg)


def test_derived_prewrite_bare_failure_once(window, monkeypatch, tmp_path):
    part = _run_part(DERIVED_HOST)
    before = _load_source(window, DERIVED_HOST, part)
    _arm_real_prewrite_bare_fail(window, monkeypatch, before)
    dlg = DerivedSketchDialog(
        None,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        assert dlg.commit() is False
        assert dlg._note.text() == UNCHANGED_ONCE
        assert dlg._note.text() == (
            'The feature was not added. The feature tree is unchanged.')
        assert dlg._note.text().count('The feature was not added.') == 1
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert 'part.derived_sketch(' not in window._editor.text()
        _grab(dlg, 'derived-prewrite-bare', tmp_path)
    finally:
        _close_dialog(dlg)


def test_pipe_flange_dialog_failed_rebuild_status(
        window, monkeypatch, tmp_path):
    part = _run_part(PIPE_HOST)
    before = _load_source(window, PIPE_HOST, part)
    _arm_failing_runner_a(window, monkeypatch, before, part)
    dlg = PipeFlangeDialog(
        None,
        source=before,
        part=part,
        window=window,
        source_get=lambda: window._editor.text(),
    )
    try:
        assert dlg.commit() is False
        assert dlg.last_error == dlg._note.text()
        assert dlg.last_error == PIPE_STATUS
        assert dlg.last_error == PIPE_STATUS_LIT
        assert dlg.last_error == (
            'The feature tree is unchanged. '
            'Execution error: l13 seam boom')
        assert dlg._note.text() == PIPE_STATUS
        _grab(dlg, 'pipe-flange-failed-rebuild', tmp_path)
    finally:
        _close_dialog(dlg)


def test_face_moves_dialog_failed_rebuild_status(
        window, monkeypatch, tmp_path):
    part = _run_part(FACE_HOST)
    before = _load_source(window, FACE_HOST, part)
    _arm_failing_runner_b(window, monkeypatch, before, part)
    dlg = FaceMovesDialog(
        None,
        mode=MODE_MOVE,
        source=before,
        part=part,
        window=window,
    )
    try:
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_distance('2')
        assert dlg.commit() is False
        assert dlg.last_error == FACE_STATUS
        assert dlg.last_error == FACE_STATUS_LIT
        assert dlg.last_error == (
            'Nothing was written. '
            'Execution error: l13 seam boom')
        assert dlg._note.text() == dlg.last_error
        assert dlg._note.text() == FACE_STATUS
        _grab(dlg, 'face-moves-failed-rebuild', tmp_path)
    finally:
        _close_dialog(dlg)
