"""
tests/test_ui_product_stl_export.py
===================================
Ctrl+K Export STL… — discovery, settings, and export outcomes.

Offscreen Qt. Copy pins are independent string literals written here
(not imported module constants) for the ITAR title, linear refusal,
Export Complete title, disabled reason, and the triangle-count
completion line. UXC reviews wording and layout in futuristic_blue
and ubuntu_purple; this file does not author a UXC verdict.

Screenshots: /tmp/batch-l7-stl-export-*.png
"""

from __future__ import annotations

import ast
import inspect
import math
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.export import (
    ExportError,
    ExportUnavailableError,
    ITARViolationError,
)
from kenforma.export.stl import (
    BAD_DEFLECTION_SENTENCE,
    DEFAULT_ANGULAR_DEFLECTION_RAD,
    StlExportResult,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_stl_export import (
    CHOOSER_FILTERS,
    CHOOSER_SUFFIX,
    CHOOSER_TITLE,
    DEFAULT_ANGULAR_DEG,
    KEY_EXPORT_STL,
    KIND_OK,
    StlExportSettings,
    attempt_stl_export,
    bind_stl_export,
    call_export_stl,
    format_summary,
    parse_export_settings,
    stl_command_enabled,
    stl_disabled_reason,
    success_message,
)

_DEFAULT_SETTINGS = StlExportSettings(
    binary=True, custom=False, linear_mm=None,
    angular_deg=DEFAULT_ANGULAR_DEG,
)
from kenforma.ui.source_undo import SourceUndoStack
from kenforma.units import UnitSystem, mm


DIALOG = 'kenforma.ui.product_stl_export_dialog'
SHOT_PREFIX = '/tmp/batch-l7-stl-export'
SOURCE = 'from kenforma.part import Part\npart = Part(name="Bracket")\n'


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _close(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _snapshot_app(app):
    from PyQt6.QtGui import QPalette

    from kenforma.ui.theme import current_theme
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _restore_app(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import current_theme
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _box():
    from kenforma.part import Part

    part = Part(name='box', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(profile, depth=10 * mm, name='Box')
    return part


class ExportHost:
    """Window seams without constructing KenformaMainWindow or QSettings."""

    def __init__(self, target=None, *, source=SOURCE, chosen_path=None):
        self._target = (
            target if target is not None
            else SimpleNamespace(name='Bracket')
        )
        self._source = source
        self._editor = SimpleNamespace(text=lambda: self._source)
        self._dirty = False
        self.stack = SourceUndoStack()
        self.chosen_path = chosen_path
        self.choose_calls = []
        self.remember_calls = []
        self.wait_calls = 0

    def _export_step_target(self):
        return self._target

    def _choose_export_path(self, title, suffix, filters, target=None):
        self.choose_calls.append((title, suffix, filters, target))
        return self.chosen_path

    def _with_wait_cursor(self, action):
        self.wait_calls += 1
        return action()

    def _remember_export_dir(self, path):
        self.remember_calls.append(path)

    def _feature_source_undo(self):
        return self.stack


def _readonly_snap(host):
    return (host._editor.text(), len(host.stack._undo), host._dirty)


def _fake_result(path, *, binary=True, n_triangles=12, n_solids=1):
    out = Path(path)
    payload = b'solid units=mm\nendsolid\n'
    out.write_bytes(payload)
    return StlExportResult(
        path=out,
        n_triangles=n_triangles,
        n_solids=n_solids,
        binary=binary,
        deflection_mm=0.01,
        angular_deflection_rad=DEFAULT_ANGULAR_DEFLECTION_RAD,
        file_size_bytes=out.stat().st_size,
    )


def _patch_export(monkeypatch, impl):
    monkeypatch.setattr(
        'kenforma.ui.product_stl_export.export_stl', impl)


def _patch_boxes(monkeypatch):
    from PyQt6.QtWidgets import QFileDialog, QMessageBox

    trap = SimpleNamespace(calls=[])

    def record(kind):
        def _fn(parent, title, text, *args, **kwargs):
            trap.calls.append((kind, title, text))
            return QMessageBox.StandardButton.Ok
        return _fn

    for name in ('information', 'critical', 'warning'):
        monkeypatch.setattr(QMessageBox, name, staticmethod(record(name)))
    monkeypatch.setattr(
        QMessageBox, 'question', staticmethod(record('question')))
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName',
        staticmethod(lambda *a, **k: ('', '')),
    )
    return trap


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == KEY_EXPORT_STL]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == 'Export STL…'
        assert cmd.origin.endswith('.cmd_32_stl_export')
        keys = [row.spec.key for row in found]
        assert keys.count(KEY_EXPORT_STL) == 1
        assert 'export_step' not in keys
        assert 'export_iges' not in keys
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert DIALOG not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before

    def test_bind_simple_namespace_does_not_import_dialog(self):
        sys.modules.pop(DIALOG, None)
        trigger = bind_stl_export(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        source = inspect.getsource(bind_stl_export)
        head, _sep, body = source.partition('def _run')
        assert 'product_stl_export_dialog' not in head
        assert 'product_stl_export_dialog' in body

    def test_no_collision_with_shipped_export_rows(self):
        from kenforma.ui.command_palette import bind_catalog
        from kenforma.ui.primary_chrome import COMMAND_REGISTRY

        shipped = {spec.key for spec in COMMAND_REGISTRY}
        assert 'export_step' in shipped
        assert 'export_iges' in shipped
        assert KEY_EXPORT_STL not in shipped
        product_keys = {
            cmd.spec.key for cmd in discover_product_commands(force=True)
        }
        assert KEY_EXPORT_STL in product_keys
        assert 'export_step' not in product_keys
        assert 'export_iges' not in product_keys
        window = SimpleNamespace(
            _export_step_target=lambda: SimpleNamespace(name='Bracket'),
        )
        bound = bind_catalog(window, context='part')
        assert [row.spec.key for row in bound].count(KEY_EXPORT_STL) == 1
        drawing = bind_catalog(window, context='drawing')
        assert all(row.spec.key != KEY_EXPORT_STL for row in drawing)

    def test_disabled_reason_when_target_is_none(self):
        missing = SimpleNamespace(_export_step_target=lambda: None)
        assert stl_disabled_reason(missing) == (
            'Nothing to export yet. Run the part first.')
        assert stl_command_enabled(missing) is False
        assert stl_disabled_reason(SimpleNamespace()) == (
            'Nothing to export yet. Run the part first.')
        assert stl_disabled_reason(None) == (
            'Nothing to export yet. Run the part first.')
        ready = SimpleNamespace(
            _export_step_target=lambda: SimpleNamespace(name='Bracket'),
        )
        assert stl_disabled_reason(ready) == ''
        assert stl_command_enabled(ready) is True


class TestSettings:
    def test_summary_literal_for_bracket_defaults(self):
        target = SimpleNamespace(name='Bracket')
        text = format_summary(
            target, binary=True, custom=False,
            linear_text='', angular_text='28.6',
        )
        assert text == 'Part Bracket · Binary · Automatic deflection'

    def test_assembly_scope_and_custom_summary(self):
        target = SimpleNamespace(
            name='Gearbox', instances=(), n_instances=0,
        )
        text = format_summary(
            target, binary=False, custom=True,
            linear_text='0.05', angular_text='10',
        )
        assert text == 'Assembly Gearbox · ASCII · Deflection 0.05 mm, 10°'

    def test_custom_blank_linear_does_not_render_empty_deflection(self):
        target = SimpleNamespace(name='Bracket')
        text = format_summary(
            target, binary=True, custom=True,
            linear_text='', angular_text='28.6',
        )
        assert 'Deflection  mm' not in text
        assert text == (
            'Part Bracket · Binary · Deflection — mm (enter a value)')

    def test_default_angular_display_is_one_decimal_from_half_radian(self):
        assert DEFAULT_ANGULAR_DEG == round(
            math.degrees(DEFAULT_ANGULAR_DEFLECTION_RAD), 1)
        assert DEFAULT_ANGULAR_DEG == 28.6


class TestValidation:
    @pytest.mark.parametrize('typed', ['0', '-1', 'nan', 'abc', ''])
    def test_custom_linear_literals(self, typed):
        settings, error, focus = parse_export_settings(
            binary=True, custom=True,
            linear_text=typed, angular_text='28.6',
        )
        assert settings is None
        assert error == 'Linear deflection must be a positive number in mm.'
        assert focus == 'linear'

    @pytest.mark.parametrize('typed', ['0.0005', '0.0009', '1e-4'])
    def test_custom_linear_below_minimum(self, typed):
        settings, error, focus = parse_export_settings(
            binary=True, custom=True,
            linear_text=typed, angular_text='28.6',
        )
        assert settings is None
        assert error == 'Linear deflection must be at least 0.001 mm.'
        assert focus == 'linear'

    def test_custom_linear_minimum_is_accepted(self):
        settings, error, focus = parse_export_settings(
            binary=True, custom=True,
            linear_text='0.001', angular_text='28.6',
        )
        assert error is None
        assert focus is None
        assert settings is not None
        assert settings.linear_mm == 0.001

    @pytest.mark.parametrize('typed', ['0', '181', 'nan'])
    def test_angular_literals(self, typed):
        settings, error, focus = parse_export_settings(
            binary=True, custom=False,
            linear_text='', angular_text=typed,
        )
        assert settings is None
        assert error == (
            'Angular deflection must be a positive number of degrees, '
            'at most 180.')
        assert focus == 'angular'


class TestCallArgs:
    def test_defaults_omit_deflection_and_send_radians(self, monkeypatch):
        calls = []

        def fake(part, path, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(path=Path(path))

        _patch_export(monkeypatch, fake)
        settings = StlExportSettings(
            binary=True, custom=False, linear_mm=None,
            angular_deg=DEFAULT_ANGULAR_DEG,
        )
        result = call_export_stl(
            SimpleNamespace(name='Bracket'), 'out.stl', settings)
        assert result.path.name == 'out.stl'
        assert calls == [{
            'deflection': None,
            'angular_deflection': math.radians(DEFAULT_ANGULAR_DEG),
            'binary': True,
        }]
        assert calls[0]['angular_deflection'] == pytest.approx(
            0.5, abs=0.002)
        assert 'allow_itar' not in calls[0]
        tree = ast.parse(inspect.getsource(call_export_stl))
        calls_ast = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and getattr(node.func, 'id', None) == 'export_stl'
        ]
        assert calls_ast
        for node in calls_ast:
            assert all(kw.arg != 'allow_itar' for kw in node.keywords)

    def test_custom_ascii_sends_millimetres_and_radians(self, monkeypatch):
        calls = []

        def fake(part, path, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(path=Path(path))

        _patch_export(monkeypatch, fake)
        settings = StlExportSettings(
            binary=False, custom=True, linear_mm=0.05, angular_deg=10.0,
        )
        call_export_stl(object(), 'mesh.stl', settings)
        assert calls == [{
            'deflection': 0.05,
            'angular_deflection': math.radians(10),
            'binary': False,
        }]


class TestDialogValidation:
    def _dialog(self, host=None):
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        return StlExportDialog(window=host or ExportHost())

    @pytest.mark.parametrize('typed', ['0', '-1', 'nan', 'abc', ''])
    def test_custom_linear_opens_no_chooser(self, qapp, monkeypatch, typed):
        _patch_boxes(monkeypatch)
        calls = []
        _patch_export(monkeypatch, lambda *a, **k: calls.append((a, k)))
        host = ExportHost()
        dlg = self._dialog(host)
        try:
            dlg.show()
            qapp.processEvents()
            dlg.set_custom(True)
            dlg._linear.setText(typed)
            assert dlg.try_export() is False
            assert dlg.last_error == (
                'Linear deflection must be a positive number in mm.')
            assert host.choose_calls == []
            assert calls == []
            assert dlg.focusWidget() is dlg._linear or dlg._linear.hasFocus()
            assert not dlg.committed
        finally:
            _close(dlg)

    @pytest.mark.parametrize('typed', ['0', '181', 'nan'])
    def test_angular_opens_no_chooser(self, qapp, monkeypatch, typed):
        _patch_boxes(monkeypatch)
        calls = []
        _patch_export(monkeypatch, lambda *a, **k: calls.append((a, k)))
        host = ExportHost()
        dlg = self._dialog(host)
        try:
            dlg.show()
            qapp.processEvents()
            dlg._angular.setText(typed)
            assert dlg.try_export() is False
            assert dlg.last_error == (
                'Angular deflection must be a positive number of degrees, '
                'at most 180.')
            assert host.choose_calls == []
            assert calls == []
            assert dlg.focusWidget() is dlg._angular or dlg._angular.hasFocus()
        finally:
            _close(dlg)

    def test_summary_widget_defaults(self, qapp):
        dlg = self._dialog()
        try:
            assert dlg.summary_text() == (
                'Part Bracket · Binary · Automatic deflection')
            assert dlg._summary.objectName() == 'stlSummary'
            assert dlg._linear.isEnabled() is False
            assert dlg._angular.text() == '28.6'
            assert dlg._binary.isChecked() is True
        finally:
            _close(dlg)

    def test_custom_blank_linear_summary_and_minimum(self, qapp, monkeypatch):
        _patch_boxes(monkeypatch)
        calls = []
        _patch_export(monkeypatch, lambda *a, **k: calls.append((a, k)))
        host = ExportHost()
        dlg = self._dialog(host)
        try:
            dlg.show()
            qapp.processEvents()
            dlg.set_custom(True)
            qapp.processEvents()
            assert dlg._linear.text() == ''
            assert 'Deflection  mm' not in dlg.summary_text()
            assert dlg.summary_text() == (
                'Part Bracket · Binary · Deflection — mm (enter a value)')
            dlg._linear.setText('0.0005')
            assert dlg.try_export() is False
            assert dlg.last_error == (
                'Linear deflection must be at least 0.001 mm.')
            assert host.choose_calls == []
            assert calls == []
        finally:
            _close(dlg)


class TestDialogOutcomes:
    def test_itar_refuses_and_does_not_remember(self, qapp, monkeypatch,
                                                tmp_path):
        trap = _patch_boxes(monkeypatch)

        def boom(*_a, **_k):
            raise ITARViolationError("Part 'Bracket' is ITAR.")

        _patch_export(monkeypatch, boom)
        dest = tmp_path / 'part.stl'
        host = ExportHost(chosen_path=dest)
        snap = _readonly_snap(host)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert trap.calls == [
                ('critical', 'Export Refused — Export Controlled',
                 "Part 'Bracket' is ITAR."),
            ]
            assert host.remember_calls == []
            assert dest.exists() is False
            assert _readonly_snap(host) == snap
            assert dlg.committed is False
        finally:
            _close(dlg)

    def test_export_error_does_not_claim_complete(self, qapp, monkeypatch,
                                                  tmp_path):
        trap = _patch_boxes(monkeypatch)

        def boom(*_a, **_k):
            raise ExportError(BAD_DEFLECTION_SENTENCE)

        _patch_export(monkeypatch, boom)
        dest = tmp_path / 'part.stl'
        host = ExportHost(chosen_path=dest)
        snap = _readonly_snap(host)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert trap.calls == [
                ('critical', 'Export Failed', BAD_DEFLECTION_SENTENCE),
            ]
            titles = [title for _kind, title, _text in trap.calls]
            assert 'Export Complete' not in titles
            texts = ' '.join(text for _k, _t, text in trap.calls)
            assert 'Export Complete' not in texts
            assert host.remember_calls == []
            assert _readonly_snap(host) == snap
        finally:
            _close(dlg)

    def test_unavailable_title(self, qapp, monkeypatch, tmp_path):
        trap = _patch_boxes(monkeypatch)

        def boom(*_a, **_k):
            raise ExportUnavailableError('STL export requires pythonocc-core.')

        _patch_export(monkeypatch, boom)
        host = ExportHost(chosen_path=tmp_path / 'part.stl')
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert trap.calls[0][0] == 'critical'
            assert trap.calls[0][1] == 'Export Unavailable'
        finally:
            _close(dlg)

    def test_success_remembers_and_is_read_only(self, qapp, monkeypatch,
                                                tmp_path):
        trap = _patch_boxes(monkeypatch)
        dest = tmp_path / 'bracket.stl'
        recorded = []

        def fake(part, path, **kwargs):
            recorded.append(kwargs)
            return _fake_result(path)

        _patch_export(monkeypatch, fake)
        host = ExportHost(chosen_path=dest)
        snap = _readonly_snap(host)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is True
            assert host.wait_calls == 1
            assert host.choose_calls == [
                (CHOOSER_TITLE, CHOOSER_SUFFIX, CHOOSER_FILTERS, host._target),
            ]
            assert host.remember_calls == [dest]
            assert trap.calls[0][0] == 'information'
            assert trap.calls[0][1] == 'Export Complete'
            assert trap.calls[0][2].startswith('Wrote ' + dest.name)
            assert '12 triangles, 1 solid(s), millimetres' in trap.calls[0][2]
            assert recorded[0]['deflection'] is None
            assert recorded[0]['binary'] is True
            assert _readonly_snap(host) == snap
            assert dlg.committed is True
        finally:
            _close(dlg)

    def test_chooser_none_writes_nothing(self, qapp, monkeypatch, tmp_path):
        _patch_boxes(monkeypatch)
        calls = []
        _patch_export(monkeypatch, lambda *a, **k: calls.append((a, k)))
        host = ExportHost(chosen_path=None)
        snap = _readonly_snap(host)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert host.choose_calls
            assert calls == []
            assert list(tmp_path.iterdir()) == []
            assert _readonly_snap(host) == snap
        finally:
            _close(dlg)

    def test_cancel_and_escape_write_nothing(self, qapp, monkeypatch, tmp_path):
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QKeyEvent

        _patch_boxes(monkeypatch)
        calls = []
        _patch_export(monkeypatch, lambda *a, **k: calls.append((a, k)))
        host = ExportHost(chosen_path=tmp_path / 'nope.stl')
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            dlg.show()
            qapp.processEvents()
            dlg.reject()
            assert dlg.committed is False
            assert calls == []
            assert list(tmp_path.iterdir()) == []
        finally:
            _close(dlg)
        dlg = StlExportDialog(window=host)
        try:
            dlg.show()
            qapp.processEvents()
            dlg.keyPressEvent(QKeyEvent(
                QEvent.Type.KeyPress,
                Qt.Key.Key_Escape,
                Qt.KeyboardModifier.NoModifier,
            ))
            qapp.processEvents()
            assert dlg.committed is False
            assert calls == []
            assert list(tmp_path.iterdir()) == []
        finally:
            _close(dlg)

    def test_custom_ten_degree_ascii_call(self, qapp, monkeypatch, tmp_path):
        _patch_boxes(monkeypatch)
        recorded = []

        def fake(part, path, **kwargs):
            recorded.append(kwargs)
            return _fake_result(path, binary=False)

        _patch_export(monkeypatch, fake)
        host = ExportHost(chosen_path=tmp_path / 'mesh.stl')
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            dlg.set_binary(False)
            dlg.set_custom(True)
            dlg._linear.setText('0.05')
            dlg._angular.setText('10')
            assert dlg.summary_text() == (
                'Part Bracket · ASCII · Deflection 0.05 mm, 10°')
            assert dlg.try_export() is True
            assert recorded == [{
                'deflection': 0.05,
                'angular_deflection': math.radians(10),
                'binary': False,
            }]
        finally:
            _close(dlg)

    def test_stub_that_writes_nothing_fails_with_path_in_body(
            self, qapp, monkeypatch, tmp_path):
        trap = _patch_boxes(monkeypatch)
        dest = tmp_path / 'missing.stl'

        def fake(part, path, **kwargs):
            return StlExportResult(
                path=Path(path),
                n_triangles=12,
                n_solids=1,
                binary=True,
                deflection_mm=0.01,
                angular_deflection_rad=DEFAULT_ANGULAR_DEFLECTION_RAD,
                file_size_bytes=4096,
            )

        _patch_export(monkeypatch, fake)
        host = ExportHost(chosen_path=dest)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert dest.exists() is False
            assert trap.calls
            kind, title, text = trap.calls[0]
            assert kind == 'critical'
            assert title == 'Export Failed'
            assert text.strip()
            assert str(dest) in text or dest.name in text
            assert host.remember_calls == []
            assert dlg.committed is False
        finally:
            _close(dlg)

    def test_stub_that_writes_zero_bytes_fails(
            self, qapp, monkeypatch, tmp_path):
        trap = _patch_boxes(monkeypatch)
        dest = tmp_path / 'empty.stl'

        def fake(part, path, **kwargs):
            out = Path(path)
            out.write_bytes(b'')
            return StlExportResult(
                path=out,
                n_triangles=12,
                n_solids=1,
                binary=True,
                deflection_mm=0.01,
                angular_deflection_rad=DEFAULT_ANGULAR_DEFLECTION_RAD,
                file_size_bytes=0,
            )

        _patch_export(monkeypatch, fake)
        host = ExportHost(chosen_path=dest)
        from kenforma.ui.product_stl_export_dialog import StlExportDialog
        dlg = StlExportDialog(window=host)
        try:
            assert dlg.try_export() is False
            assert dest.exists() is True
            assert dest.stat().st_size == 0
            kind, title, text = trap.calls[0]
            assert kind == 'critical'
            assert title == 'Export Failed'
            assert text.strip()
            assert str(dest) in text or dest.name in text
            assert 'Export Complete' not in title
            assert host.remember_calls == []
        finally:
            _close(dlg)


class TestWrittenFileGate:
    def test_missing_file_is_export_failed(self, monkeypatch, tmp_path):
        dest = tmp_path / 'missing.stl'

        def fake(part, path, **kwargs):
            return StlExportResult(
                path=Path(path),
                n_triangles=12,
                n_solids=1,
                binary=True,
                deflection_mm=0.01,
                angular_deflection_rad=DEFAULT_ANGULAR_DEFLECTION_RAD,
                file_size_bytes=4096,
            )

        _patch_export(monkeypatch, fake)
        outcome = attempt_stl_export(object(), dest, _DEFAULT_SETTINGS)
        assert outcome.kind == 'failed'
        assert outcome.title == 'Export Failed'
        assert outcome.text.strip()
        assert str(dest) in outcome.text
        assert dest.exists() is False

    def test_empty_file_is_export_failed(self, monkeypatch, tmp_path):
        dest = tmp_path / 'empty.stl'

        def fake(part, path, **kwargs):
            Path(path).write_bytes(b'')
            return StlExportResult(
                path=Path(path),
                n_triangles=12,
                n_solids=1,
                binary=True,
                deflection_mm=0.01,
                angular_deflection_rad=DEFAULT_ANGULAR_DEFLECTION_RAD,
                file_size_bytes=0,
            )

        _patch_export(monkeypatch, fake)
        outcome = attempt_stl_export(object(), dest, _DEFAULT_SETTINGS)
        assert outcome.kind == 'failed'
        assert outcome.title == 'Export Failed'
        assert outcome.text.strip()
        assert str(dest) in outcome.text
        assert dest.stat().st_size == 0

    def test_success_only_when_stub_writes_the_file(
            self, monkeypatch, tmp_path):
        dest = tmp_path / 'ok.stl'

        def fake(part, path, **kwargs):
            return _fake_result(path)

        _patch_export(monkeypatch, fake)
        outcome = attempt_stl_export(object(), dest, _DEFAULT_SETTINGS)
        assert outcome.kind == KIND_OK
        assert dest.exists() and dest.stat().st_size > 0
        assert outcome.title == 'Export Complete'
        assert '12 triangles, 1 solid(s), millimetres' in outcome.text


@pytest.mark.occ
class TestRealExport:
    def test_box_file_and_wrote_message(self, tmp_path):
        pytest.importorskip(
            'OCC.Core.BRepMesh',
            reason='pythonocc-core is required for STL export.',
        )
        part = _box()
        dest = tmp_path / 'box.stl'
        settings = StlExportSettings(
            binary=True, custom=False, linear_mm=None,
            angular_deg=DEFAULT_ANGULAR_DEG,
        )
        outcome = attempt_stl_export(part, dest, settings)
        assert outcome.kind == KIND_OK
        assert dest.exists()
        assert dest.stat().st_size == outcome.result.file_size_bytes
        assert outcome.text.startswith('Wrote ' + dest.name)
        assert success_message(outcome.result).startswith(
            'Wrote ' + dest.name)


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_both_palettes(qapp, monkeypatch):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_stl_export_dialog import StlExportDialog
    from kenforma.ui.theme import PALETTE_A, PALETTE_B, set_current_theme

    _patch_boxes(monkeypatch)
    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for pal in (PALETTE_A, PALETTE_B):
            set_current_theme(pal, settings=None)
            qapp.setStyleSheet(application_stylesheet(pal))
            host = ExportHost()
            defaults = StlExportDialog(window=host)
            dialogs.append(defaults)
            defaults.show()
            qapp.processEvents()
            pix = defaults.grab()
            assert not pix.isNull(), pal.name
            path = f'{SHOT_PREFIX}-defaults-{pal.name}.png'
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100

            custom = StlExportDialog(window=host)
            dialogs.append(custom)
            custom.set_binary(False)
            custom.set_custom(True)
            custom._linear.setText('0.05')
            custom._angular.setText('10')
            custom.show()
            qapp.processEvents()
            pix = custom.grab()
            assert not pix.isNull(), pal.name
            path = f'{SHOT_PREFIX}-custom-{pal.name}.png'
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100

            refusal = StlExportDialog(window=host)
            dialogs.append(refusal)
            refusal.set_custom(True)
            refusal._linear.setText('0')
            refusal.show()
            qapp.processEvents()
            assert refusal.try_export() is False
            qapp.processEvents()
            pix = refusal.grab()
            assert not pix.isNull(), pal.name
            path = f'{SHOT_PREFIX}-refusal-{pal.name}.png'
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _assert_app_unchanged(qapp, sheet, palette, theme)
        _restore_app(qapp, sheet, palette, theme)
