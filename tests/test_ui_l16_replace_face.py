"""
tests/test_ui_l16_replace_face.py
================================
Batch L16 #3: Ctrl+K Replace Face… for shipped Part.replace_face.

Literals, combos, emit, seam write, real-window undo / rollback,
palette grey rows, import hygiene. Preflight OCC-evaluates so a
miss refuses before any write. OCC pins the reachable Box + Cap
cutter path end-to-end.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND
from kenforma.part.surfaces import BODY_KIND_SURFACE, REPLACE_FACE_VIEWPORT_UNAVAILABLE
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_replace_face import (
    ASSEMBLY_REFUSAL,
    INVALID_FEATURE_NAME,
    KEY_REPLACE_FACE,
    NEED_FACE,
    NEED_INPUTS,
    NEED_SURFACE,
    NEED_SURFACE_BODY,
    REPLACE_FACE_KEYWORDS,
    RESERVED_FEATURE_NAME,
    SURFACE_MISS,
    TITLE_REPLACE_FACE,
    UNCHANGED,
    ReplaceFaceSpec,
    apply_replace_face,
    apply_replace_face_to_window,
    bind_replace_face,
    emit_replace_face_call,
    list_solid_named_faces,
    list_surface_features,
    preflight_replace_face,
    replace_face_command_enabled,
    replace_face_disabled_reason,
    validate_replace_face_input,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack
from ._qt import require_editor_qt, shots_dir

require_editor_qt()

from PyQt6.QtCore import Qt                                    # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette          # noqa: E402
from PyQt6.QtTest import QTest                                 # noqa: E402
from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402


DIALOG = 'kenforma.ui.product_replace_face_dialog'
SHOT_PREFIX = '/tmp/batch-l16-replace-face'
RUNNER_SEAM_ERROR = 'Execution error: l16 replace boom'
FAILED_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l16 replace boom'
)
EMIT_NAMED = "part.replace_face('Box.top', 'Cap', name='Trim')"
EMIT_BARE = "part.replace_face('Box.top', 'Cap')"

HOST = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=10.0 * mm, name='Box')

@part.sketch(part.XZ_plane)
def cap_profile(sk):
    sk.polyline(
        [(zero, 8.0 * mm), (side, 8.0 * mm)],
        closed=False,
        name='span',
    )
    return sk

part.surface_extrude(cap_profile, depth=side, direction='+Y', name='Cap')
'''

LATER_HOST = HOST + '''
@part.sketch(part.XY_plane)
def later_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='later_outline',
    )
    return sk

part.extrude(later_profile, depth=1.0 * mm, name='Later')
'''

SOLID_ONLY = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=10.0 * mm, name='Box')
'''


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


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


def _spec(**kwargs) -> ReplaceFaceSpec:
    values = dict(face='Box.top', surface='Cap', name='')
    values.update(kwargs)
    return ReplaceFaceSpec(**values)


class ReplaceHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        return command


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l16-replace-face.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built._viewport.load_part = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    yield built
    closing(built)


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


def _real_runner(window, monkeypatch) -> None:
    window._viewport.load_part = lambda *a, **k: None
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: KenformaRunner().run_source(src))


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _discovered_replace():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    rows = [cmd for cmd in found if cmd.spec.key == 'replace_face']
    assert len(rows) == 1
    return found, rows[0]


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(
        f'no row {key!r} in {[row.spec.key for row in pal._visible]}')


def _apply_list_font(pal, qapp, *, css: str, pixel=None, point=None,
                     stretch=None):
    previous_sheet = pal.styleSheet()
    previous_font = QFont(pal._list.font())
    font = QFont(pal._list.font())
    if pixel is not None:
        font.setPixelSize(pixel)
    if point is not None:
        font.setPointSize(point)
    if stretch is not None:
        font.setStretch(stretch)
    pal._list.setFont(font)
    pal.setStyleSheet(
        previous_sheet.replace('font-size: 12px;', f'font-size: {css};'))
    pal._rebuild_list()
    _pump(qapp)
    return previous_sheet, previous_font


def _restore_list_font(pal, qapp, previous_sheet, previous_font):
    pal._list.setFont(previous_font)
    pal.setStyleSheet(previous_sheet)
    pal._rebuild_list()
    _pump(qapp)


def _snapshot_app(app):
    from kenforma.ui.theme import current_theme
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import current_theme
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _restore_app(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.processEvents()


def _assert_full_or_elided_fill(item, pal, *, title: str, reason: str,
                                expect_full: bool | None = None):
    shown = item.text()
    metrics = QFontMetrics(pal._list.font())
    available = max(0, pal._list.viewport().width() - 20)
    full = f'{title}    {reason}'
    full_width = metrics.horizontalAdvance(full)
    shown_width = metrics.horizontalAdvance(shown)
    elided = shown.endswith('…') or shown.endswith('...')
    assert item.toolTip() == reason
    if expect_full is True or (expect_full is None and full_width <= available):
        assert shown == full
        assert not elided
        assert full_width <= available
        assert shown_width <= available
    else:
        assert elided
        assert shown != full
    bar = pal._list.horizontalScrollBar()
    assert bar is not None
    assert not bar.isVisible()
    return shown, full, available


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_REPLACE_FACE == 'replace_face'
        assert TITLE_REPLACE_FACE == 'Replace Face…'
        assert REPLACE_FACE_KEYWORDS == (
            'replace face', 'replace', 'surface', 'trim to surface', 'face',
        )
        assert ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert NEED_INPUTS == 'Add a solid and a surface body first.'
        assert UNCHANGED == (
            'The feature was not added. The feature tree is unchanged.')
        assert NEED_FACE == 'Choose a solid face to replace.'
        assert NEED_SURFACE == 'Choose a replacement surface.'
        assert INVALID_FEATURE_NAME == (
            'A feature name must be a Python identifier.')
        assert RESERVED_FEATURE_NAME == "A feature name cannot be 'part'."
        assert SURFACE_MISS == 'Pick a face the surface fully covers.'
        assert BODY_KIND_SURFACE == 'surface'
        assert REPLACE_FACE_VIEWPORT_UNAVAILABLE == (
            'Replace face built; viewport preview unavailable for this body')
        assert VIEWPORT_UNAVAILABLE_BY_KIND['replace_face'] == (
            REPLACE_FACE_VIEWPORT_UNAVAILABLE)

    def test_emitted_statement_with_and_without_name(self):
        assert emit_replace_face_call(_spec(name='Trim')) == EMIT_NAMED
        assert emit_replace_face_call(_spec(name='')) == EMIT_BARE
        assert emit_replace_face_call(_spec()) == EMIT_BARE
        assert "name=''" not in emit_replace_face_call(_spec(name=''))
        assert emit_replace_face_call(_spec(name='Trim')) == (
            "part.replace_face('Box.top', 'Cap', name='Trim')")
        assert emit_replace_face_call(_spec()) == (
            "part.replace_face('Box.top', 'Cap')")


class TestCombos:
    def test_face_combo_excludes_surface_body_faces(self):
        part = _run(HOST)
        faces = list_solid_named_faces(part)
        assert 'Box.top' in faces
        assert 'Cap.side_0' not in faces
        assert all(not ident.startswith('Cap.') for ident in faces)
        surfaces = list_surface_features(part)
        assert surfaces == ('Cap',)
        assert 'Box' not in surfaces

    def test_solid_only_has_no_surface(self):
        part = _run(SOLID_ONLY)
        assert 'Box.top' in list_solid_named_faces(part)
        assert list_surface_features(part) == ()


class TestEmitInsertion:
    def test_inserts_after_later_of_face_and_surface(self):
        part = _run(HOST)
        edit = apply_replace_face(HOST, _spec(name='Trim'), part=part)
        assert isinstance(edit, SourceEdit), edit
        assert EMIT_NAMED in edit.text
        cap_line = edit.text.split('\n').index(
            "part.surface_extrude(cap_profile, depth=side, direction='+Y', name='Cap')")
        call_line = edit.text.split('\n').index(EMIT_NAMED)
        assert call_line > cap_line

    def test_surface_after_face_is_not_referenced_before_it_exists(self):
        part = _run(LATER_HOST)
        edit = apply_replace_face(LATER_HOST, _spec(), part=part)
        assert isinstance(edit, SourceEdit), edit
        lines = edit.text.split('\n')
        cap = lines.index(
            "part.surface_extrude(cap_profile, depth=side, direction='+Y', name='Cap')")
        call = lines.index(EMIT_BARE)
        later = lines.index(
            "part.extrude(later_profile, depth=1.0 * mm, name='Later')")
        assert cap < call < later

    def test_blank_name_omits_name_keyword(self):
        part = _run(HOST)
        edit = apply_replace_face(HOST, _spec(name=''), part=part)
        assert isinstance(edit, SourceEdit), edit
        assert EMIT_BARE in edit.text
        assert "name=''" not in edit.text
        assert "name=" not in [
            line for line in edit.text.split('\n') if 'replace_face' in line][0]


class TestName:
    def test_reserved_part_and_non_identifier(self):
        part = _run(HOST)
        spec, error, field = validate_replace_face_input(
            face='Box.top', surface='Cap', name='part', part=part)
        assert spec is None
        assert field == 'name'
        assert error == "A feature name cannot be 'part'."
        spec, error, field = validate_replace_face_input(
            face='Box.top', surface='Cap', name='Trim 1', part=part)
        assert spec is None
        assert field == 'name'
        assert error == 'A feature name must be a Python identifier.'

    def test_nfkc_fullwidth_box_and_part(self):
        part = _run(HOST)
        spec, error, field = validate_replace_face_input(
            face='Box.top', surface='Cap', name='Ｂox', part=part)
        assert spec is None
        assert field == 'name'
        assert error == "A feature named 'Box' already exists in this part."
        spec, error, field = validate_replace_face_input(
            face='Box.top', surface='Cap', name='ｐart', part=part)
        assert spec is None
        assert field == 'name'
        assert error == "A feature name cannot be 'part'."
        assert error == RESERVED_FEATURE_NAME


class TestDiscovery:
    def test_exactly_one_replace_face_row(self):
        found, cmd = _discovered_replace()
        keys = [row.spec.key for row in found]
        assert keys.count('replace_face') == 1
        assert cmd.spec.key == 'replace_face'
        assert cmd.spec.title == 'Replace Face…'
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == (
            'replace face', 'replace', 'surface', 'trim to surface', 'face',
        )
        assert cmd.spec.enabled is replace_face_command_enabled
        assert cmd.disabled_reason is replace_face_disabled_reason
        assert cmd.bind is bind_replace_face
        assert cmd.origin.endswith('.cmd_43_replace_face')

    def test_filter_commands_replace_is_exactly_this_row(self):
        found, _cmd = _discovered_replace()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [cmd.key for cmd in filter_commands('replace', specs)]
        assert keys == ['replace_components', 'replace_face']


class TestGreyRows:
    def test_assembly_and_need_inputs(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        missing = SimpleNamespace(_mate_result=None, _last_part=None)
        solid_only = SimpleNamespace(
            _mate_result=None, _last_part=_run(SOLID_ONLY))
        ready = SimpleNamespace(_mate_result=None, _last_part=_run(HOST))
        assert replace_face_disabled_reason(None) == (
            'Add a solid and a surface body first.')
        assert replace_face_disabled_reason(None) == NEED_INPUTS
        assert replace_face_command_enabled(None) is False
        assert replace_face_disabled_reason(assembly) == (
            'Open a part document first.')
        assert replace_face_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert replace_face_command_enabled(assembly) is False
        assert replace_face_disabled_reason(missing) == NEED_INPUTS
        assert replace_face_disabled_reason(solid_only) == NEED_SURFACE_BODY
        assert replace_face_disabled_reason(ready) == ''
        assert replace_face_command_enabled(ready) is True
        _found, cmd = _discovered_replace()
        assert spec_should_grey(cmd.spec, None) is True
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, solid_only) is True
        assert spec_should_grey(cmd.spec, ready) is False


class TestPreflightAndUndo:
    def test_argument_error_writes_nothing(self):
        part = _run(HOST)
        message = preflight_replace_face(part, _spec(face='Missing.top'))
        assert message == NEED_FACE
        host = ReplaceHost()
        before = host._source
        refused = apply_replace_face_to_window(host, _spec(face='Missing.top'))
        assert isinstance(refused, Refusal)
        assert host._source.encode() == before.encode()
        assert host.writes == []
        assert host.rebuilds == 0

    def test_membership_guards(self):
        part = _run(HOST)
        assert preflight_replace_face(part, _spec(surface='Box')) == NEED_SURFACE
        assert preflight_replace_face(
            part, _spec(face='Cap.side_0')) == NEED_FACE
        spec, error, field = validate_replace_face_input(
            face='Box.top', surface='Box', name='', part=part)
        assert spec is None
        assert field == 'surface'
        assert error == NEED_SURFACE
        spec, error, field = validate_replace_face_input(
            face='Cap.side_0', surface='Cap', name='', part=part)
        assert spec is None
        assert field == 'face'
        assert error == NEED_FACE

    def test_preflight_evaluate_is_cold(self, monkeypatch):
        part = _run(HOST)
        seen = []

        class FakeEval:
            def __init__(self, _part, *, posed=True):
                pass

            def evaluate(self, **kwargs):
                seen.append(dict(kwargs))
                return (None, [])

        import kenforma.export._step.evaluator as ev
        monkeypatch.setattr(ev, 'FeatureEvaluator', FakeEval)
        message = preflight_replace_face(part, _spec(face='Box.top'))
        assert message == ''
        assert seen == [{'use_cache': False}]
        seen.clear()
        refused = preflight_replace_face(part, _spec(face='Box.side_0'))
        assert refused == ''
        assert seen == [{'use_cache': False}]

    def test_one_write_one_undo_restores_bytes(self):
        host = ReplaceHost()
        before = host._source
        edit = apply_replace_face_to_window(host, _spec(name='Trim'))
        assert isinstance(edit, SourceEdit), edit
        assert host.rebuilds == 1
        assert host.writes == ['Replace Face Box.top']
        assert len(host.writes) == 1
        assert EMIT_NAMED in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before


class TestRealWindow:
    def test_success_one_ctrl_z_restores_bytes(self, window, monkeypatch):
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        _real_runner(window, monkeypatch)
        result = apply_replace_face_to_window(window, _spec(name='Trim'))
        assert isinstance(result, SourceEdit), result
        assert EMIT_NAMED in window._editor.text()
        assert window._editor.text() != before
        window._editor.undo()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()

    def test_failed_rebuild_preserves_dirty_and_status(
            self, window, tmp_path, monkeypatch):
        part = _run(HOST)
        arm_dirty_named(window, tmp_path, HOST, name='replace_face.kenforma')
        window._last_part = part
        before = window._editor.text()
        preview = apply_replace_face(before, _spec(name='Trim'), part=part)
        assert isinstance(preview, SourceEdit)
        after = preview.text
        _arm_failing_runner(window, monkeypatch, before, part)
        saves = count_saves(window, monkeypatch)
        refused = apply_replace_face_to_window(window, _spec(name='Trim'))
        assert isinstance(refused, Refusal)
        assert _status_error(window) == FAILED_STATUS
        assert _status_error(window) == (
            'The feature was not added. The feature tree is unchanged. '
            'Execution error: l16 replace boom')
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert window._dirty is True
        assert window._editor.text() != after
        assert saves == []


class TestDialog:
    def test_ok_enabled_and_commit_writes(self, qapp):
        from kenforma.ui.product_replace_face_dialog import ReplaceFaceDialog

        host = ReplaceHost()
        before = host._source
        dlg = ReplaceFaceDialog(window=host)
        dlg.show()
        qapp.processEvents()
        assert dlg._face.currentIndex() == -1
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == NEED_FACE
        assert dlg.last_error == 'Choose a solid face to replace.'
        assert 'Box.top' in [
            dlg._face.itemText(i) for i in range(dlg._face.count())]
        assert 'Cap.side_0' not in [
            dlg._face.itemText(i) for i in range(dlg._face.count())]
        assert [dlg._surface.itemText(i) for i in range(dlg._surface.count())] == [
            'Cap']
        dlg.set_face('Box.top')
        dlg.set_surface('Cap')
        dlg.set_name('Trim')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        assert dlg.commit() is True
        assert dlg.committed is True
        assert host.writes == ['Replace Face Box.top']
        assert len(host.writes) == 1
        assert host._source.count('.replace_face(') == 1
        assert EMIT_NAMED in host._source
        assert host._source != before
        _teardown(dlg)

    def test_reserved_name_disables_ok(self, qapp):
        from kenforma.ui.product_replace_face_dialog import ReplaceFaceDialog

        host = ReplaceHost()
        before = host._source
        dlg = ReplaceFaceDialog(window=host)
        dlg.show()
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        dlg.set_face('Box.top')
        dlg.set_surface('Cap')
        dlg.set_name('part')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == "A feature name cannot be 'part'."
        assert dlg.commit() is False
        assert host._source.encode() == before.encode()
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dlg.committed is False
        _teardown(dlg)

    def test_name_keystrokes_do_not_evaluate(self, qapp, monkeypatch):
        from kenforma.ui import product_replace_face as m
        from kenforma.ui.product_replace_face_dialog import ReplaceFaceDialog

        calls = []
        real = m._occ_evaluate_replace_face
        monkeypatch.setattr(
            m, '_occ_evaluate_replace_face',
            lambda part: (calls.append(1), real(part))[1])
        host = ReplaceHost()
        dlg = ReplaceFaceDialog(window=host)
        dlg.show()
        qapp.processEvents()
        dlg.set_surface('Cap')
        dlg.set_face('Box.top')
        qapp.processEvents()
        after_face = len(calls)
        assert after_face >= 1
        for char in 'Trim':
            dlg.set_name(dlg.name_text() + char)
            qapp.processEvents()
        assert len(calls) == after_face
        assert dlg._ok.isEnabled() is True
        assert dlg.commit() is True
        assert len(calls) == after_face
        _teardown(dlg)


class TestMapping:
    def test_plain_geometry_maps_only_a_genuine_miss(self):
        from kenforma.part.surfaces import (
            REPLACE_NO_SEPARATE, REPLACE_NO_SURFACE,
        )
        from kenforma.ui.product_replace_face import _plain_replace_geometry

        miss = REPLACE_NO_SEPARATE.format(
            name='Trim', old='Box.side_0', new='Cap')
        dropped = REPLACE_NO_SURFACE.format(
            name='ReplaceFace1', surface='Cap')
        assert _plain_replace_geometry(miss) == SURFACE_MISS
        assert _plain_replace_geometry(miss) == (
            'Pick a face the surface fully covers.')
        assert _plain_replace_geometry(dropped) == dropped
        assert _plain_replace_geometry(dropped) != SURFACE_MISS
        assert 'not a surface body' in _plain_replace_geometry(dropped)


class TestRealPaletteElide:
    @pytest.mark.xdist_group('app_chrome')
    def test_grey_reasons_full_at_520px_12px(self, window, qapp, tmp_path):
        _clear_product_command_cache()
        app = qapp
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        sheet, palette, theme = _snapshot_app(app)
        pal = None
        try:
            window._last_part = None
            window.resize(1200, 800)
            window.show()
            _pump(qapp)
            window._open_command_palette()
            _pump(qapp)
            pal = window._command_palette
            pal.setFixedWidth(520)
            pal.resize(520, pal.height())
            _pump(qapp)
            previous = _apply_list_font(pal, qapp, css='12px', pixel=12)
            try:
                pal._query.setText('replace')
                _pump(qapp)
                item, row = _row_item(pal, 'replace_face')
                assert row.spec.title == 'Replace Face…'
                shown, full, available = _assert_full_or_elided_fill(
                    item, pal, title=TITLE_REPLACE_FACE, reason=NEED_INPUTS,
                    expect_full=True)
                assert shown == 'Replace Face…    Add a solid and a surface body first.'
                assert shown == full
                metrics = QFontMetrics(pal._list.font())
                assert metrics.horizontalAdvance(full) <= available
                shot = Path(shots_dir(tmp_path)) / 'l16-palette-520-12px-need-inputs.png'
                _render_image(pal).save(str(shot))
            finally:
                _restore_list_font(pal, qapp, *previous)
            window._mate_result = SimpleNamespace(assembly=object())
            window._last_part = object()
            previous = _apply_list_font(pal, qapp, css='12px', pixel=12)
            try:
                pal._query.setText('replace')
                _pump(qapp)
                item, row = _row_item(pal, 'replace_face')
                shown, full, available = _assert_full_or_elided_fill(
                    item, pal, title=TITLE_REPLACE_FACE, reason=ASSEMBLY_REFUSAL,
                    expect_full=True)
                assert shown == 'Replace Face…    Open a part document first.'
                shot = Path(shots_dir(tmp_path)) / 'l16-palette-520-12px-assembly.png'
                _render_image(pal).save(str(shot))
            finally:
                _restore_list_font(pal, qapp, *previous)
            _assert_app_unchanged(app, sheet, palette, theme)
        finally:
            _assert_app_unchanged(app, sheet, palette, theme)
            if pal is not None:
                pal.hide()
            _restore_app(app, sheet, palette, theme)

    @pytest.mark.xdist_group('app_chrome')
    @pytest.mark.parametrize('css,pixel,stretch', (
        ('16px', 16, None),
        ('13px', 13, 116),
        ('16px', 16, 116),
    ))
    def test_need_inputs_elides_at_520px(
            self, window, qapp, css, pixel, stretch):
        _clear_product_command_cache()
        app = qapp
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        sheet, palette, theme = _snapshot_app(app)
        pal = None
        try:
            window._last_part = None
            window.resize(1200, 800)
            window.show()
            _pump(qapp)
            window._open_command_palette()
            _pump(qapp)
            pal = window._command_palette
            pal.setFixedWidth(520)
            pal.resize(520, pal.height())
            _pump(qapp)
            previous = _apply_list_font(
                pal, qapp, css=css, pixel=pixel, stretch=stretch)
            try:
                pal._query.setText('replace')
                _pump(qapp)
                item, row = _row_item(pal, 'replace_face')
                assert row.spec.title == 'Replace Face…'
                shown, full, available = _assert_full_or_elided_fill(
                    item, pal, title=TITLE_REPLACE_FACE, reason=NEED_INPUTS,
                    expect_full=None)
                # Fill-or-elide: a narrower font may fit the full row.
                assert shown == item.text()
                if shown != full:
                    assert shown.endswith('…') or shown.endswith('...')
                assert item.toolTip() == NEED_INPUTS
                metrics = QFontMetrics(pal._list.font())
                if shown != full:
                    assert metrics.horizontalAdvance(full) > available
            finally:
                _restore_list_font(pal, qapp, *previous)
            _assert_app_unchanged(app, sheet, palette, theme)
        finally:
            _assert_app_unchanged(app, sheet, palette, theme)
            if pal is not None:
                pal.hide()
            _restore_app(app, sheet, palette, theme)


class TestThemedDialog:
    @pytest.mark.xdist_group('app_chrome')
    def test_offscreen_screenshots_both_palettes(self, qapp):
        from kenforma.ui.product_replace_face_dialog import ReplaceFaceDialog
        from kenforma.ui.theme import (
            PALETTE_A, PALETTE_B, current_theme, set_current_theme,
        )

        app = qapp
        previous_sheet = app.styleSheet()
        previous_palette = QPalette(app.palette())
        previous_theme = current_theme()
        dialogs = []
        shots = []
        try:
            app.setPalette(app.style().standardPalette())
            app.processEvents()
            host = ReplaceHost()
            for theme in (PALETTE_A, PALETTE_B):
                set_current_theme(theme, settings=None)
                dlg = ReplaceFaceDialog(window=host)
                dialogs.append(dlg)
                dlg.set_face('Box.top')
                dlg.set_surface('Cap')
                dlg.set_name('Trim')
                dlg.show()
                qapp.processEvents()
                shots.append(_shot(dlg, f'ok-{theme.name}'))
                dlg.set_name('part')
                qapp.processEvents()
                assert dlg.commit() is False
                qapp.processEvents()
                from kenforma.ui.theme import contrast_ratio
                bg = dlg.palette().color(QPalette.ColorRole.Window).name()
                assert contrast_ratio(dlg._refusal_hex, bg) >= 4.5
                sheet = dlg._note.styleSheet()
                assert 'font-weight: 600' in sheet
                assert dlg._refusal_hex.lower() in sheet.lower()
                shots.append(_shot(dlg, f'refusal-{theme.name}'))
            set_current_theme(previous_theme, settings=None)
            app.setStyleSheet(previous_sheet)
            app.setPalette(previous_palette)
            app.processEvents()
            assert app.styleSheet() == previous_sheet
            assert app.palette() == previous_palette
            assert current_theme() is previous_theme
        finally:
            for dlg in dialogs:
                _teardown(dlg)
            assert app.styleSheet() == previous_sheet
            assert app.palette() == previous_palette
            assert current_theme() is previous_theme
            set_current_theme(previous_theme, settings=None)
            app.setStyleSheet(previous_sheet)
            app.setPalette(previous_palette)
            from PyQt6.QtCore import QEvent
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        assert len(shots) == 4


def _render_image(widget):
    from PyQt6.QtGui import QImage
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    widget.render(image)
    return image


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    image = _render_image(widget)
    assert not image.isNull(), name
    assert image.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


class TestImportHygiene:
    def test_bind_does_not_import_dialog_or_qtwidgets(self):
        script = (
            'from types import SimpleNamespace\n'
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_43_replace_face\n'
            'from kenforma.ui.product_replace_face import bind_replace_face\n'
            'bind_replace_face(SimpleNamespace())\n'
            'assert "kenforma.ui.product_replace_face_dialog" not in sys.modules\n'
            'widgets = [n for n in sys.modules if n.endswith(".QtWidgets")]\n'
            'assert "kenforma.ui.product_replace_face_dialog" not in widgets\n'
            'print("bind_ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'bind_ok' in proc.stdout
        assert 'kenforma.ui.product_replace_face_dialog' not in proc.stdout

    def test_discovery_does_not_import_dialog(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == KEY_REPLACE_FACE]
        assert len(rows) == 1
        trigger = rows[0].bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before


def _open_real_window(tmp_path, monkeypatch, source=HOST):
    from PyQt6.QtCore import QSettings
    from kenforma.ui.viewport import KenformaViewport

    settings_file = tmp_path / 'l16-e2e.ini'
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(settings_file), QSettings.Format.IniFormat))
    with without_gl():
        window = KenformaMainWindow()
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    window._auto_run_cb.setChecked(False)
    res = KenformaRunner().run_source(source)
    assert res.success and res.part is not None, list(res.errors or [])
    window._editor.setText(source)
    window._last_part = res.part
    window._dirty = False
    window._update_title()
    return window


def _evaluate_last_part(part):
    from kenforma.export._step.surfaces import shape_has_solid
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    compound, shapes = FeatureEvaluator(part, posed=False).evaluate(
        use_cache=False)
    solid = next(s for s in list(shapes or []) + [compound]
                 if s is not None and shape_has_solid(s))
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return bool(BRepCheck_Analyzer(solid).IsValid()), float(props.Mass())


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
def test_reachable_box_cap_cutter_is_valid_solid():
    from kenforma.export._step.surfaces import shape_has_solid
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    part = _run(HOST)
    edit = apply_replace_face(HOST, _spec(name='Trim'), part=part)
    assert isinstance(edit, SourceEdit), edit
    rebuilt = KenformaRunner().run_source(edit.text)
    assert rebuilt.success and rebuilt.part is not None, rebuilt.errors
    compound, shapes = FeatureEvaluator(rebuilt.part, posed=False).evaluate()
    solid = None
    for item in list(shapes or []) + [compound]:
        if item is not None and shape_has_solid(item):
            solid = item
            break
    assert solid is not None
    assert bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    volume = float(props.Mass())
    assert volume > 0.0
    assert volume == pytest.approx(800.0, abs=1e-2)


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
@pytest.mark.parametrize('name,emit', [('Trim', EMIT_NAMED), ('', EMIT_BARE)])
def test_e2e_dialog_ok_rebuild_valid_solid(
        qapp, tmp_path, monkeypatch, name, emit):
    pytest.importorskip('OCC')
    import kenforma.ui.runner as kur
    from kenforma.ui.product_replace_face import bind_replace_face
    from kenforma.ui.product_replace_face_dialog import open_replace_face_dialog

    window = _open_real_window(tmp_path, monkeypatch)
    loads, runs, writes = [], [], []
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(a), real_write(*a, **k))[1])
    before_part = window._last_part
    try:
        assert replace_face_disabled_reason(window) == ''
        assert callable(bind_replace_face(window))
        dlg = open_replace_face_dialog(window, exec_dialog=False)
        dlg.show()
        qapp.processEvents()
        dlg.set_face('Box.top')
        dlg.set_surface('Cap')
        dlg.set_name(name)
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg._ok.click()
        qapp.processEvents()
        assert dlg.committed is True, dlg.last_error
        text = window._editor.text()
        assert len(writes) == 1
        assert text.count('.replace_face(') == 1
        assert emit in text
        assert len(runs) == 1
        assert len(loads) == 1
        assert window._last_part is not before_part
        kinds = [getattr(f, 'kind', None) for f in window._last_part.features]
        assert 'replace_face' in kinds, kinds
        valid, vol = _evaluate_last_part(window._last_part)
        assert valid is True
        assert vol == pytest.approx(800.0, abs=1e-2)
    finally:
        closing(window)


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
@pytest.mark.parametrize('checkpoints', ['1', '0'])
def test_side_miss_refuses_with_zero_writes(
        qapp, tmp_path, monkeypatch, checkpoints):
    pytest.importorskip('OCC')
    from kenforma.ui.product_replace_face_dialog import open_replace_face_dialog

    _arm_brep_cache(monkeypatch, tmp_path, checkpoints=checkpoints)
    _evaluate_host_once(HOST)
    window = _open_real_window(tmp_path, monkeypatch, source=HOST)
    writes = []
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(a), real_write(*a, **k))[1])
    before = window._editor.text()
    before_part = window._last_part
    try:
        refused = apply_replace_face_to_window(
            window, _spec(face='Box.side_0', name='Trim'))
        assert isinstance(refused, Refusal)
        assert refused.message == SURFACE_MISS
        assert SURFACE_MISS == 'Pick a face the surface fully covers.'
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert writes == []
        assert window._last_part is before_part
        assert preflight_replace_face(
            before_part, _spec(face='Box.side_0')) == SURFACE_MISS
        dlg = open_replace_face_dialog(window, exec_dialog=False)
        dlg.show()
        qapp.processEvents()
        dlg.set_surface('Cap')
        dlg.set_face('Box.side_0')
        dlg.set_name('Trim')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == SURFACE_MISS
        assert dlg.commit() is False
        assert writes == []
        assert window._editor.text().count('.replace_face(') == 0
    finally:
        closing(window)


def _arm_brep_cache(monkeypatch, tmp_path, *, checkpoints='1'):
    from kenforma.geometry import disk_cache

    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', checkpoints)
    assert disk_cache.cache_enabled() is True
    assert disk_cache.checkpoints_enabled() is (checkpoints == '1')


def _evaluate_host_once(source):
    from kenforma.export.step import FeatureEvaluator

    part = KenformaRunner().run_source(source).part
    assert part is not None
    FeatureEvaluator(part, posed=False).evaluate()
    return part


def _dialog_ok_replace_face(qapp, window, *, name='', emit=EMIT_BARE):
    from kenforma.ui.product_replace_face_dialog import open_replace_face_dialog

    writes = []
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(a), real_write(*a, **k))[1])
    before = window._editor.text()
    dlg = open_replace_face_dialog(window, exec_dialog=False)
    assert dlg is not None
    dlg.show()
    qapp.processEvents()
    dlg.set_face('Box.top')
    dlg.set_surface('Cap')
    dlg.set_name(name)
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True, dlg.last_error
    dlg._ok.click()
    qapp.processEvents()
    assert dlg.committed is True, dlg.last_error
    text = window._editor.text()
    assert len(writes) == 1
    assert text.count('.replace_face(') == 1
    assert emit in text
    kinds = [getattr(f, 'kind', None) for f in window._last_part.features]
    assert 'replace_face' in kinds, kinds
    valid, vol = _evaluate_last_part(window._last_part)
    assert valid is True
    assert vol == pytest.approx(800.0, abs=1e-2)
    return writes, before


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
def test_e2e_dialog_cache_on_host(qapp, tmp_path, monkeypatch):
    """H-1 cache-on: temp B-rep cache, checkpoints on, host evaluated first."""
    pytest.importorskip('OCC')
    _arm_brep_cache(monkeypatch, tmp_path, checkpoints='1')
    _evaluate_host_once(HOST)
    window = _open_real_window(tmp_path, monkeypatch, source=HOST)
    try:
        _dialog_ok_replace_face(qapp, window, name='', emit=EMIT_BARE)
    finally:
        closing(window)


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
def test_preflight_order_bottom_top_side_with_checkpoints_on(
        qapp, tmp_path, monkeypatch):
    """Preflight must not poison the next face via B-rep checkpoints."""
    pytest.importorskip('OCC')
    import copy
    from kenforma.ui.product_replace_face_dialog import open_replace_face_dialog

    _arm_brep_cache(monkeypatch, tmp_path, checkpoints='1')
    _evaluate_host_once(HOST)
    window = _open_real_window(tmp_path, monkeypatch, source=HOST)
    try:
        host_part = window._last_part
        bottom_clone = copy.deepcopy(host_part)
        bottom_clone.replace_face('Box.bottom', 'Cap', name='Low')
        b_valid, b_vol = _evaluate_last_part(bottom_clone)
        assert b_valid is True
        assert b_vol == pytest.approx(200.0, abs=1e-2)
        top_clone = copy.deepcopy(host_part)
        top_clone.replace_face('Box.top', 'Cap', name='Trim')
        t_valid, t_vol = _evaluate_last_part(top_clone)
        assert t_valid is True
        assert t_vol == pytest.approx(800.0, abs=1e-2)

        dlg = open_replace_face_dialog(window, exec_dialog=False)
        dlg.show()
        qapp.processEvents()
        assert dlg._face.currentIndex() == -1
        assert dlg._ok.isEnabled() is False
        dlg.set_surface('Cap')
        dlg.set_face('Box.bottom')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg.set_face('Box.top')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg.close()

        dlg = open_replace_face_dialog(window, exec_dialog=False)
        dlg.show()
        qapp.processEvents()
        dlg.set_surface('Cap')
        dlg.set_face('Box.top')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg.set_face('Box.bottom')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg.set_face('Box.side_0')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        assert dlg.last_error == SURFACE_MISS
        dlg.set_face('Box.top')
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True, dlg.last_error
        dlg.set_name('Trim')
        qapp.processEvents()
        dlg._ok.click()
        qapp.processEvents()
        assert dlg.committed is True, dlg.last_error
        valid, vol = _evaluate_last_part(window._last_part)
        assert valid is True
        assert vol == pytest.approx(800.0, abs=1e-2)
        assert window._editor.text().count('.replace_face(') == 1
    finally:
        closing(window)


# #3942 (checkpoint resume keeps surface bodies) is on main: this cell
# is a plain pass pin now.
@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
def test_e2e_dialog_cache_on_later_host(qapp, tmp_path, monkeypatch):
    """LATER_HOST with checkpoints on: Cap is not last, so resume drops it."""
    pytest.importorskip('OCC')
    _arm_brep_cache(monkeypatch, tmp_path, checkpoints='1')
    _evaluate_host_once(LATER_HOST)
    window = _open_real_window(tmp_path, monkeypatch, source=LATER_HOST)
    try:
        writes, before = _dialog_ok_replace_face(
            qapp, window, name='', emit=EMIT_BARE)
        assert len(writes) == 1
        text = window._editor.text()
        cap = text.split('\n').index(
            "part.surface_extrude(cap_profile, depth=side, "
            "direction='+Y', name='Cap')")
        call = text.split('\n').index(EMIT_BARE)
        later = text.split('\n').index(
            "part.extrude(later_profile, depth=1.0 * mm, name='Later')")
        assert cap < call < later
        window._undo()
        assert window._editor.text().encode() == before.encode()
    finally:
        closing(window)
