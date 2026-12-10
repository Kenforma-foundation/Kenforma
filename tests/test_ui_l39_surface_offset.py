"""
tests/test_ui_l39_surface_offset.py
===================================
Ctrl+K Surface Offset… — discovery, numeric ruling, emit, typography.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS; a live
13 px → 26 px → 13 px refit is size-identical to a fresh 13 px open.
No display marker. No pixel-byte pins.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_surface_offset import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        KEY_SURFACE_OFFSET,
        NEED_FACE,
        RESERVED_FEATURE_NAME,
        SURFACE_OFFSET_KEYWORDS,
        TITLE_SURFACE_OFFSET,
        SurfaceOffsetSpec,
        apply_surface_offset,
        apply_surface_offset_to_window,
        bad_distance_message,
        bind_surface_offset,
        echo_distance_text,
        format_surface_offset_call,
        list_named_faces,
        parse_distance_text,
        seed_face_identifier,
        surface_offset_command_enabled,
        surface_offset_disabled_reason,
        validate_surface_offset_input,
    )
    from kenforma.ui.product_surface_offset_dialog import (  # noqa: E402
        SurfaceOffsetDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    KEY_SURFACE_OFFSET = 'surface_offset'
    NEED_FACE = 'Select a named face first.'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    SURFACE_OFFSET_KEYWORDS = ()
    TITLE_SURFACE_OFFSET = 'Surface Offset…'
    SurfaceOffsetSpec = None
    apply_surface_offset = None
    apply_surface_offset_to_window = None
    bad_distance_message = None
    bind_surface_offset = None
    echo_distance_text = None
    format_surface_offset_call = None
    list_named_faces = None
    parse_distance_text = None
    seed_face_identifier = None
    surface_offset_command_enabled = None
    surface_offset_disabled_reason = None
    validate_surface_offset_input = None
    SurfaceOffsetDialog = None


DIALOG = 'kenforma.ui.product_surface_offset_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_64_surface_offset'
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
MM_CALL = "part.surface_offset('Boss.top', 5 * mm)"
NAMED_CALL = "part.surface_offset('Boss.top', -2 * mm, name='Down')"
REPO = Path(__file__).resolve().parents[1]


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(outline, depth=10 * mm, name='Boss')
"""

EMPTY_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='empty',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""


def _require_api():
    assert _API, (
        'Surface Offset command is missing on this pin '
        '(kenforma.ui.product_surface_offset)'
    )


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(face: str = 'Boss.top', distance=5.0, name: str = '',
          length_unit: str = 'mm'):
    _require_api()
    return SurfaceOffsetSpec(
        face=face, distance=distance, name=name, length_unit=length_unit)


def _feature_call(source: str, name: str = 'surface_offset') -> str:
    prefix = f'part.{name}('
    found = [line.strip() for line in source.splitlines() if prefix in line]
    assert len(found) == 1, found
    return found[0]


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _relaunch_at_dpi(dpi, nodeid):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (frame.getRect(), available.getRect())
    assert frame.y() >= available.y(), (frame.getRect(), available.getRect())
    assert frame.x() + frame.width() <= avail_right, (
        f'frame {frame.getRect()} past available right {available.getRect()}')
    assert frame.y() + frame.height() <= avail_bottom, (
        f'frame {frame.getRect()} past available bottom {available.getRect()}')
    box = dialog._ok.parent()
    top = box.mapToGlobal(box.rect().topLeft())
    assert top.x() >= available.x()
    assert top.y() >= available.y()
    assert top.x() + box.width() <= avail_right, (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available {available.getRect()}')
    assert top.y() + box.height() <= avail_bottom, (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available bottom {available.getRect()}')


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = SurfaceOffsetDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-surface-offset.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    theme = None
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    try:
        from kenforma.ui.theme import current_theme
        theme = current_theme()
    except Exception:
        theme = None
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built)
    if theme is not None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


class TestLiterals:
    def test_disabled_reasons(self):
        _require_api()
        empty = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(EMPTY_HOST),
            _editor=SimpleNamespace(text=lambda: EMPTY_HOST),
        )
        assert surface_offset_disabled_reason(empty) == NEED_FACE
        assert surface_offset_command_enabled(empty) is False
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
            _editor=SimpleNamespace(text=lambda: HOST),
        )
        assert surface_offset_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        ready = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(HOST),
            _editor=SimpleNamespace(text=lambda: HOST),
        )
        assert 'Boss.top' in list_named_faces(ready._last_part)
        assert surface_offset_disabled_reason(ready) == ''
        assert surface_offset_command_enabled(ready) is True
        faces = list_named_faces(ready._last_part)
        assert faces[0] == 'Boss.bottom'
        assert seed_face_identifier(ready._last_part, selected='Boss.top') == (
            'Boss.top')
        assert seed_face_identifier(ready._last_part, selected='') == (
            'Boss.bottom')
        host = SimpleNamespace(_selected_face_identifier='Boss.side_0')
        assert seed_face_identifier(ready._last_part, host) == 'Boss.side_0'
        host._selected_face_identifier = 'Not.a.face'
        assert seed_face_identifier(ready._last_part, host) == 'Boss.bottom'


class TestNumericRuling:
    def test_validator_distance_pins(self):
        _require_api()
        part = _run(HOST)
        bad = bad_distance_message('mm')
        for raw in ('0', '-0', '', 'nan', '10²'):
            spec, error, field = validate_surface_offset_input(
                face='Boss.top', distance_text=raw, length_unit='mm',
                part=part, source=HOST)
            assert spec is None, raw
            assert error == bad, (raw, error)
            assert field == 'distance'
        spec, error, field = validate_surface_offset_input(
            face='Boss.top', distance_text='2,5', length_unit='mm',
            part=part, source=HOST)
        assert spec is None
        assert error == COMMA_HINT
        spec, error, field = validate_surface_offset_input(
            face='Boss.top', distance_text='-2', length_unit='mm',
            part=part, source=HOST)
        assert error == ''
        assert spec is not None
        assert spec.distance == -2.0
        assert echo_distance_text(' 5 ') == '5'
        parsed, msg = parse_distance_text(5, bad_message=bad)
        assert parsed == 5.0
        assert msg == ''
        missing, error, field = validate_surface_offset_input(
            face='Not.a.face', distance_text=5, length_unit='mm',
            part=part, source=HOST)
        assert missing is None
        assert error == NEED_FACE
        assert field == 'face'


class TestEmit:
    def test_mm_negative_and_optional_name(self):
        _require_api()
        part = _run(HOST)
        edit = apply_surface_offset(
            HOST, _spec(), part=part, geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == MM_CALL
        assert edit.summary == 'Surface offset Boss.top'
        assert format_surface_offset_call('part', _spec()) == MM_CALL
        named = apply_surface_offset(
            HOST, _spec(distance=-2, name='Down'), part=part, geometry=False)
        assert isinstance(named, SourceEdit), named
        assert _feature_call(named.text) == NAMED_CALL
        reserved = apply_surface_offset(
            HOST, _spec(name='part'), part=part, geometry=False)
        assert isinstance(reserved, Refusal)
        assert reserved.message == RESERVED_FEATURE_NAME


class TestDiscovery:
    def test_one_surface_offset_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_SURFACE_OFFSET]
        assert len(rows) == 1, (
            'Surface Offset command is missing on this pin')
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_SURFACE_OFFSET
        assert cmd.spec.keywords == SURFACE_OFFSET_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_64_surface_offset')
        assert cmd.spec.enabled is surface_offset_command_enabled
        assert cmd.disabled_reason is surface_offset_disabled_reason
        assert cmd.bind is bind_surface_offset
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('surface offset', specs)]
        assert KEY_SURFACE_OFFSET in keys
        assert keys.count(KEY_SURFACE_OFFSET) == 1


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            'assert cmd.__name__ == %r\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'print("ok")\n'
        ) % CMD_MODULE
        proc = subprocess.run(
            [sys.executable, '-c', script],
            check=False,
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        edit = apply_surface_offset_to_window(
            window, _spec(), geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == MM_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'


class TestDialogNumeric:
    def test_ok_writes_negative_named(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = SurfaceOffsetDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_face('Boss.top')
            dlg.set_distance('-2')
            dlg.set_name('Down')
            _settle(qapp)
            assert dlg._ok.isEnabled() is True, dlg.last_error
            assert dlg.commit() is True, dlg.last_error
            assert _feature_call(window._editor.text()) == NAMED_CALL
        finally:
            _teardown(dlg)

    def test_zero_distance_keeps_ok_off(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = SurfaceOffsetDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_distance('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == bad_distance_message('mm')
            assert dlg.commit() is False
        finally:
            _teardown(dlg)

    def test_cancel_and_escape_write_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = SurfaceOffsetDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_face('Boss.top')
            dlg.set_distance('5')
            _settle(qapp)
            dlg._cancel.click()
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)
        dlg = SurfaceOffsetDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_face('Boss.top')
            dlg.set_distance('5')
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestSeedSelection:
    def test_combo_seeds_a_non_first_selected_face(self, window, qapp,
                                                   monkeypatch):
        _require_api()
        part = _run(HOST)
        faces = list_named_faces(part)
        first = faces[0]
        chosen = 'Boss.top'
        assert chosen != first
        window._selected_face_identifier = chosen
        _load_source(window, HOST, part)

        dlg = SurfaceOffsetDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == chosen
        finally:
            _teardown(dlg)

        monkeypatch.setattr(
            SurfaceOffsetDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('surface offset')
        _settle(qapp)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_surface_offset_dialog', None)
        try:
            assert dlg is not None
            assert dlg.selected_face() == chosen
        finally:
            _teardown(dlg)
            if pal is not None:
                pal.hide()
                _settle(qapp)


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp):
        _require_api()
        part = _run(HOST)

        def fresh(font_spec):
            _chrome(qapp, font_spec)
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                return dialog.size()
            finally:
                _teardown(dialog)

        fresh_13_size = fresh('13px')
        fresh_26_size = fresh('26px')

        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert dialog.width() == fresh_26_size.width(), (
                f'after 13 -> 26 px Surface Offset is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px Surface Offset is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)

    def test_zero_distance_note_stays_on_533_screen_at_dpi_144(
            self, window, qapp, request, monkeypatch):
        _require_api()
        if _process_dpi() != 144:
            _relaunch_at_dpi(144, request.node.nodeid)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        _chrome(qapp, '26px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert available.width() == 533 and available.height() == 533
            frame = dialog.frameGeometry()
            slack = available.bottom() - frame.bottom()
            if slack > 0:
                dialog.move(dialog.x(), dialog.y() + slack)
                _settle(qapp, 4)
            dialog.set_distance('0')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)
