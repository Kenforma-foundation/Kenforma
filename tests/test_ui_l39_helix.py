"""
tests/test_ui_l39_helix.py
==========================
Ctrl+K Helix… — discovery, emit, typography, seed, clamp, live
validation, no-write Cancel / Esc, and note heightForWidth.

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
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_helix import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        DEFAULT_HAND,
        DEFAULT_TURNS,
        END_RADIUS_SAME,
        HELIX_AXIS_NOTE,
        HELIX_KEYWORDS,
        KEY_HELIX,
        NEED_RADIUS,
        NONE_RADIUS_ITEM,
        RADIUS_FROM_BUDDY,
        RADIUS_FROM_LABEL,
        RESERVED_FEATURE_NAME,
        TITLE_HELIX,
        HelixSpec,
        apply_helix,
        apply_helix_to_window,
        bad_radius_message,
        bind_helix,
        format_helix_call,
        helix_command_enabled,
        helix_disabled_reason,
        helix_refusal_strings,
        default_radius_note,
        list_circle_sketches,
        parse_length_text,
        plain_helix_message,
        seed_circle_identifier,
        validate_helix_input,
    )
    from kenforma.ui.product_helix_dialog import (  # noqa: E402
        HelixDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    DEFAULT_HAND = 'right'
    DEFAULT_TURNS = 2.0
    END_RADIUS_SAME = (
        'Helix end radius must differ from the radius. Omit it for a cylinder.'
    )
    HELIX_AXIS_NOTE = 'The helix starts at the origin on +Z.'
    HELIX_KEYWORDS = ()
    KEY_HELIX = 'helix'
    NEED_RADIUS = 'Type a radius greater than 0.'
    NONE_RADIUS_ITEM = 'None (type a radius)'
    RADIUS_FROM_BUDDY = 'Radius f&rom'
    RADIUS_FROM_LABEL = 'Radius from'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    TITLE_HELIX = 'Helix…'
    HelixSpec = None
    apply_helix = None
    apply_helix_to_window = None
    bad_radius_message = None
    bind_helix = None
    format_helix_call = None
    helix_command_enabled = None
    helix_disabled_reason = None
    helix_refusal_strings = None
    default_radius_note = None
    list_circle_sketches = None
    parse_length_text = None
    plain_helix_message = None
    seed_circle_identifier = None
    validate_helix_input = None
    HelixDialog = None


DIALOG = 'kenforma.ui.product_helix_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_66_helix'
DEFAULT_CALL = 'part.helix(radius=10 * mm, pitch=15 * mm, turns=2)'
NAMED_CALL = "part.helix(radius=10 * mm, pitch=15 * mm, turns=2, name='Spring')"
LEFT_TAPER_CALL = (
    "part.helix(radius=20 * mm, pitch=15 * mm, turns=2, "
    "hand='left', end_radius=10 * mm)"
)
SEED_CALL = 'part.helix(radius=20 * mm, pitch=15 * mm, turns=2)'

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='coil',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='CircleA')
def circle_a(sk):
    origin = sk.point(0 * mm, 0 * mm, name='OA')
    sk.circle(origin, radius=10 * mm, name='a')
    return sk

@part.sketch(part.XY_plane, name='CircleB')
def circle_b(sk):
    origin = sk.point(0 * mm, 0 * mm, name='OB')
    sk.circle(origin, radius=20 * mm, name='b')
    return sk

circle_a()
circle_b()
"""

HOST_MIX = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='coil',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='Outline')
def outline(sk):
    zero = 0.0 * mm
    side = 40.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

@part.sketch(part.XY_plane, name='CircleA')
def circle_a(sk):
    origin = sk.point(0 * mm, 0 * mm, name='OA')
    sk.circle(origin, radius=10 * mm, name='a')
    return sk

@part.sketch(part.XY_plane, name='CircleB')
def circle_b(sk):
    origin = sk.point(0 * mm, 0 * mm, name='OB')
    sk.circle(origin, radius=20 * mm, name='b')
    return sk

outline()
circle_a()
circle_b()
part.extrude(outline, depth=8.0 * mm, name='Block')
"""

REPO = Path(__file__).resolve().parents[1]
_DEJAVU_FONT = REPO / 'kenforma' / 'sketch' / 'fonts' / 'DejaVuSans.ttf'


def _require_api():
    assert _API, 'Helix command modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs):
    values = dict(
        radius=10.0, pitch=15.0, turns=2.0, hand=DEFAULT_HAND,
        end_radius=None, circle='', name='', length_unit='mm',
    )
    values.update(kwargs)
    return HelixSpec(**values)


def _feature_call(source: str) -> str:
    lines = [line for line in source.splitlines() if line.strip()]
    return lines[-1] if lines else ''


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


def _process_font_kind():
    return os.environ.get('KENFORMA_HELIX_FONT') or 'box'


def _dejavu_fontconfig() -> str:
    font_dir = str(_DEJAVU_FONT.parent)
    conf = Path(os.environ.get('TMPDIR', '/tmp')) / (
        f'kenforma-fc-dejavu-helix-{os.getpid()}.conf')
    conf.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM '
        '"fonts.dtd"><fontconfig>'
        f'<dir>{font_dir}</dir></fontconfig>',
        encoding='utf-8')
    return str(conf)


def _relaunch_at_dpi(dpi, nodeid, *, font_kind: str | None = None,
                     timeout: int = 240, extra_env=None):
    if font_kind is None:
        font_kind = _process_font_kind()
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['KENFORMA_HELIX_FONT'] = font_kind
    if font_kind == 'dejavu':
        assert _DEJAVU_FONT.is_file(), 'bundled DejaVu not on this host'
        # Set before QApplication in the child. Do not pop an inherited
        # DejaVu FONTCONFIG_FILE: the 13→26 pin must stay on DejaVu.
        env['FONTCONFIG_FILE'] = _dejavu_fontconfig()
    elif font_kind == 'box':
        env.pop('FONTCONFIG_FILE', None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=timeout)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _park_dialog(dialog, available, park: str) -> None:
    frame = dialog.frameGeometry()
    x, y = int(frame.x()), int(frame.y())
    if park in ('bottom', 'bottom-right'):
        y = int(available.y() + available.height() - frame.height())
        y = max(int(available.y()), y)
    if park == 'bottom-right':
        x = int(available.x() + available.width() - frame.width())
        x = max(int(available.x()), x)
    dialog.move(x, y)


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


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note is not None and note.text(), 'expected a refusal note'
    width = int(note.width()) if int(note.width()) > 1 else 1
    if hasattr(dialog, '_inner_note_width'):
        width = max(width, int(dialog._inner_note_width()))
    hfw = int(note.heightForWidth(max(width, 1)) or 0)
    needed = hfw
    if hasattr(dialog, 'note_needed_height'):
        needed = max(needed, int(dialog.note_needed_height(width) or 0))
    label_h = int(note.height())
    content_h = 0
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None:
        widget = scroll.widget()
        if widget is not None:
            content_h = max(
                int(widget.height()),
                int(widget.minimumHeight()),
                int(widget.sizeHint().height()),
            )
        content_h = max(content_h, int(scroll.widget().height() if scroll.widget() is not None else 0))
    assert label_h >= hfw or content_h >= needed, (
        f'note height {label_h} < hfw {hfw}; scroll content {content_h} '
        f'< needed {needed}; text={note.text()!r}')
    assert int(note.maximumHeight()) >= max(hfw, 16777215) or int(
        note.maximumHeight()) >= needed, (
        f'note label was clamped to maximumHeight={note.maximumHeight()} '
        f'(hfw={hfw})')


def _assert_plain_user_copy(text: str) -> None:
    body = '' if text is None else str(text)
    assert 'Part.helix:' not in body
    assert not body.startswith('Part.helix')
    assert 'HELIX_' not in body
    assert 'END_RADIUS_SAME' not in body
    assert 'HAND_VALUE' not in body


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = HelixDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-helix.ini'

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
    closing(built, destroy=True)
    if theme is not None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


class TestLiterals:
    def test_title_and_key(self):
        _require_api()
        assert TITLE_HELIX == 'Helix…'
        assert KEY_HELIX == 'helix'
        assert 'helix' in HELIX_KEYWORDS
        assert DEFAULT_HAND == 'right'
        assert DEFAULT_TURNS == 2.0
        assert RADIUS_FROM_LABEL == 'Radius from'
        assert RADIUS_FROM_BUDDY == 'Radius f&rom'
        assert RADIUS_FROM_BUDDY.replace('&', '') == RADIUS_FROM_LABEL
        assert default_radius_note('mm') == (
            'Radius defaults to 20 mm when no circle is selected.')

    def test_plain_message_strips_kernel_prefix(self):
        _require_api()
        assert 'Part.helix:' not in plain_helix_message(
            'Part.helix: radius must be greater than 0.')
        assert 'Part.helix' not in plain_helix_message(
            'Part.helix(radius=...) requires a length Quantity.')
        assert 'HELIX_POSITIVE' not in plain_helix_message('HELIX_POSITIVE')


class TestNumericRuling:
    def test_radius_refuses_underscore_and_comma(self):
        _require_api()
        value, error = parse_length_text(
            '1_0', bad_message=bad_radius_message('mm'))
        assert value is None and error
        value, error = parse_length_text(
            '2,5', bad_message=bad_radius_message('mm'))
        assert value is None and error


class TestValidate:
    def test_reserved_name_and_zero_radius(self):
        _require_api()
        refused = validate_helix_input(_spec(name='part'))
        assert isinstance(refused, Refusal)
        assert RESERVED_FEATURE_NAME in str(refused)
        refused = validate_helix_input(_spec(radius=0))
        assert isinstance(refused, Refusal)
        _assert_plain_user_copy(str(refused))
        refused = validate_helix_input(_spec(radius=20, end_radius=20))
        assert isinstance(refused, Refusal)
        assert str(refused) == END_RADIUS_SAME
        _assert_plain_user_copy(str(refused))


class TestSeedHelper:
    def test_seeds_a_non_first_listed_circle(self):
        _require_api()
        part = _run(HOST)
        names = list_circle_sketches(part)
        assert names[0] == 'CircleA'
        assert 'CircleB' in names and 'CircleB' != names[0]
        assert seed_circle_identifier(part, selected='CircleB') == 'CircleB'
        assert seed_circle_identifier(part, selected='') == ''
        host = SimpleNamespace(_selected_sketch_name='CircleB')
        assert seed_circle_identifier(part, host) == 'CircleB'
        host._selected_sketch_name = 'Not.a.sketch'
        host._selected_sketch_names = ('CircleA', 'CircleB')
        assert seed_circle_identifier(part, host) == 'CircleB'

    def test_face_or_outline_does_not_seed_first_circle(self):
        _require_api()
        part = _run(HOST_MIX)
        names = list_circle_sketches(part)
        assert names[0] == 'CircleA'
        host = SimpleNamespace(
            _selected_face_identifier='Block.top',
            _selected_sketch_name='',
            _selected_sketch_names=(),
        )
        assert seed_circle_identifier(part, host) == ''
        host = SimpleNamespace(
            _selected_face_identifier='',
            _selected_sketch_name='Outline',
        )
        assert seed_circle_identifier(part, host) == ''
        host = SimpleNamespace(_selected_sketch_name='NotACircle')
        assert seed_circle_identifier(part, host) == ''


class TestEmit:
    def test_default_named_and_left_taper_calls(self):
        _require_api()
        assert format_helix_call('part', _spec()) == DEFAULT_CALL
        assert format_helix_call('part', _spec(name='Spring')) == NAMED_CALL
        assert format_helix_call(
            'part',
            _spec(radius=20, hand='left', end_radius=10),
        ) == LEFT_TAPER_CALL

    def test_plan_appends_the_call(self):
        _require_api()
        part = _run(HOST)
        edit = apply_helix(HOST, _spec(), part=part, geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == DEFAULT_CALL


class TestDiscovery:
    def test_one_helix_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_HELIX]
        assert len(rows) == 1, 'Helix command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_HELIX
        assert cmd.spec.keywords == HELIX_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_66_helix')
        assert cmd.spec.enabled is helix_command_enabled
        assert cmd.disabled_reason is helix_disabled_reason
        assert cmd.bind is bind_helix
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('helix', specs)]
        assert KEY_HELIX in keys
        assert keys.count(KEY_HELIX) == 1

    def test_disabled_in_an_assembly_window(self):
        _require_api()
        assembly_window = SimpleNamespace(
            _file_path='two_box.kenforma',
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: 'asm = Assembly(name="a")\n'),
            _last_part=None,
        )
        assert helix_disabled_reason(assembly_window) == ASSEMBLY_REFUSAL
        assert helix_command_enabled(assembly_window) is False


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

    def test_bind_does_not_import_dialog(self):
        _require_api()
        dialog_key = DIALOG
        saved = {
            key: sys.modules[key]
            for key in (dialog_key,)
            if key in sys.modules
        }
        sys.modules.pop(dialog_key, None)
        try:
            trigger = bind_helix(SimpleNamespace())
            assert callable(trigger)
            assert dialog_key not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        edit = apply_helix_to_window(window, _spec(), geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == DEFAULT_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'


class TestLiveValidation:
    def test_zero_radius_keeps_ok_off_with_plain_copy(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = HelixDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_radius('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error == bad_radius_message('mm')
            assert dlg.commit() is False
            assert dlg.committed is False
        finally:
            _teardown(dlg)


class TestCancelWritesNothing:
    def test_cancel_writes_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = HelixDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_radius('20')
            dlg.set_name('Spring')
            _settle(qapp)
            dlg._cancel.click()
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestEscWritesNothing:
    def test_escape_writes_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = HelixDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_radius('20')
            dlg.set_name('Spring')
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestSeedSelection:
    def test_combo_seeds_a_non_first_selected_circle(self, window, qapp,
                                                     monkeypatch):
        _require_api()
        part = _run(HOST)
        names = list_circle_sketches(part)
        first = names[0]
        chosen = 'CircleB'
        assert chosen != first
        window._selected_sketch_name = chosen
        _load_source(window, HOST, part)

        dlg = HelixDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_circle() == chosen
            assert dlg.radius_text().strip() in ('20', '20.0')
        finally:
            _teardown(dlg)

        monkeypatch.setattr(
            HelixDialog, 'exec', lambda self: (self.show() or 0))
        monkeypatch.setattr(
            QDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('helix')
        _settle(qapp)
        titles = pal.visible_titles()
        current = pal._list.currentRow()
        current_title = (
            titles[current] if 0 <= current < len(titles) else None)
        assert current_title == TITLE_HELIX, (
            f'palette current/top row is not {TITLE_HELIX!r}; '
            f'currentRow={current} current={current_title!r} visible={titles!r}'
        )
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_helix_dialog', None)
        try:
            assert dlg is not None
            assert dlg.selected_circle() == chosen
            assert dlg.radius_text().strip() in ('20', '20.0')
        finally:
            _teardown(dlg)
            if pal is not None:
                pal.hide()
                _settle(qapp)

    def test_block_top_or_outline_does_not_seed_circle_a(
            self, window, qapp):
        _require_api()
        part = _run(HOST_MIX)
        names = list_circle_sketches(part)
        assert names[0] == 'CircleA'
        window._selected_face_identifier = 'Block.top'
        window._selected_sketch_name = ''
        window._selected_sketch_names = ()
        _load_source(window, HOST_MIX, part)
        dlg = HelixDialog(
            parent=window, window=window, source=HOST_MIX, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_circle() == ''
            assert dlg._circle.currentText() == NONE_RADIUS_ITEM
            assert dlg._circle_label.text() == RADIUS_FROM_BUDDY
            label = dlg._circle_label.text().replace('&', '')
            assert label == RADIUS_FROM_LABEL
            assert dlg._circle_label.isVisible()
            note = dlg._axis_note.text()
            assert note == HELIX_AXIS_NOTE
            assert 'origin' in note and '+Z' in note
            assert dlg._axis_note.isVisible()
            radius_note = default_radius_note('mm')
            assert '20' in radius_note and 'mm' in radius_note
            assert 'no circle' in radius_note
            assert dlg._radius.placeholderText() == radius_note
            assert dlg._radius.toolTip() == radius_note
        finally:
            _teardown(dlg)

        window._selected_face_identifier = ''
        window._selected_sketch_name = 'Outline'
        dlg = HelixDialog(
            parent=window, window=window, source=HOST_MIX, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_circle() == ''
            assert dlg._circle.currentText() == NONE_RADIUS_ITEM
            assert dlg._circle_label.text() == RADIUS_FROM_BUDDY
            assert dlg._circle_label.text().replace('&', '') == RADIUS_FROM_LABEL
            assert dlg._axis_note.text() == HELIX_AXIS_NOTE
            assert dlg._axis_note.isVisible()
        finally:
            _teardown(dlg)


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_keep_frame_runs_after_note_cap(self):
        """Moving ``_keep_frame_on_screen`` before the note cap must fail."""
        _require_api()
        import inspect
        src = inspect.getsource(HelixDialog._fit_note)
        cap = src.find('self._cap_note_scroll_to_screen()')
        keep = src.find('self._keep_frame_on_screen()')
        assert cap != -1 and keep != -1
        assert cap < keep, (
            'HelixDialog._fit_note must call _cap_note_scroll_to_screen '
            'before _keep_frame_on_screen')


    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp, request):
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

        def _combo_shows_full_none(dialog) -> None:
            combo = dialog._circle
            text = combo.currentText()
            assert text == NONE_RADIUS_ITEM
            from PyQt6.QtWidgets import QStyle
            arrow = int(combo.style().pixelMetric(
                QStyle.PixelMetric.PM_MenuButtonIndicator, None, combo) or 0)
            usable = max(1, int(combo.width()) - arrow - 8)
            elided = combo.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, usable)
            assert elided == text, (
                f'{_process_font_kind()} dpi={_process_dpi()} closed combo '
                f'elided {text!r} to {elided!r} (usable {usable})')

        fresh_13_size = fresh('13px')
        fresh_26_size = fresh('26px')

        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert dialog.size() == fresh_26_size, (
                f'after 13 -> 26 px Helix is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _combo_shows_full_none(dialog)
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px Helix is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)

        if os.environ.get('KENFORMA_HELIX_132613_CELL'):
            return
        dpi = _process_dpi()
        font_kind = _process_font_kind()
        cells = (
            (96, 'box'), (120, 'box'), (144, 'box'),
            (96, 'dejavu'), (120, 'dejavu'), (144, 'dejavu'),
        )
        for cell_dpi, cell_font in cells:
            if cell_dpi == dpi and cell_font == font_kind:
                continue
            if cell_font == 'dejavu' and not _DEJAVU_FONT.is_file():
                pytest.skip('bundled DejaVu not on this host')
            _relaunch_at_dpi(
                cell_dpi, request.node.nodeid, font_kind=cell_font,
                extra_env={'KENFORMA_HELIX_132613_CELL': '1'})

    def test_zero_radius_note_stays_on_533_screen_at_dpi_144(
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
            dialog.set_radius('0')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            _assert_plain_user_copy(dialog.last_error)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)

    def test_every_refusal_note_reaches_hfw_on_533_screen_at_dpi_144(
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
            # Live refusals first, then every apply/live string.
            live_triggers = (
                lambda: dialog.set_radius('0'),
                lambda: dialog.set_radius(''),
                lambda: (dialog.set_radius('20'), dialog.set_pitch('0')),
                lambda: (dialog.set_pitch('15'), dialog.set_turns('0')),
                lambda: (dialog.set_turns('2'), dialog.set_end_radius('20'),
                         dialog.set_radius('20')),
                lambda: (dialog.set_end_radius(''), dialog.set_name('part')),
                lambda: (dialog.set_name(''), dialog.set_radius('2,5')),
            )
            seen = []
            for trigger in live_triggers:
                trigger()
                _settle(qapp, 8)
                assert dialog._ok.isEnabled() is False
                _assert_plain_user_copy(dialog.last_error)
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                seen.append(dialog.last_error)
            # Reset to a valid radius so set_status is the only change.
            dialog.set_radius('20')
            dialog.set_pitch('15')
            dialog.set_turns('2')
            dialog.set_end_radius('')
            dialog.set_name('')
            _settle(qapp, 4)
            for text in helix_refusal_strings('mm'):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain_user_copy(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
            # One apply refusal through the window path.
            from kenforma.ui.product_helix import apply_helix, HelixSpec
            refused = apply_helix(
                HOST, HelixSpec(radius=0, pitch=15, turns=2, length_unit='mm'),
                part=_run(HOST), geometry=False)
            from kenforma.ui.picking import Refusal as _Refusal
            assert isinstance(refused, _Refusal)
            dialog.set_status(str(refused))
            _settle(qapp, 8)
            _assert_plain_user_copy(dialog.last_error)
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)

    def test_parked_note_stays_on_screen(
            self, window, qapp, request, monkeypatch):
        """Bottom and bottom-right parks at 13 px / 14 pt / 26 px.

        DPI 96 uses an 800×800 screen; DPI 144 uses 533×533. Box
        typography at the process DPI runs in-process; the other
        font/DPI cells relaunch one at a time so FONTCONFIG_FILE is
        set before QApplication and xdist cannot fan out the matrix.
        """
        _require_api()
        dpi = _process_dpi()
        font_kind = _process_font_kind()
        side = 533 if dpi == 144 else 800
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, side, side))
        part = _run(HOST)
        parks = ('bottom', 'bottom-right')
        for font_spec in ('13px', '14pt', '26px'):
            _chrome(qapp, font_spec)
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                available = dialog.screen().availableGeometry()
                assert available.width() == side and available.height() == side
                for park in parks:
                    _park_dialog(dialog, available, park)
                    _settle(qapp, 4)
                    dialog.set_radius('0')
                    _settle(qapp, 8)
                    assert dialog._ok.isEnabled() is False, (
                        f'{font_kind} dpi={dpi} {font_spec} {park}')
                    _assert_plain_user_copy(dialog.last_error)
                    _assert_note_reaches_hfw(dialog)
                    _assert_frame_and_buttons_on_screen(dialog)
            finally:
                _teardown(dialog)
        if os.environ.get('KENFORMA_HELIX_PARK_CELL'):
            return
        cells = ((144, 'box'), (96, 'dejavu'), (144, 'dejavu'))
        for cell_dpi, cell_font in cells:
            if cell_dpi == dpi and cell_font == font_kind:
                continue
            if cell_font == 'dejavu' and not _DEJAVU_FONT.is_file():
                pytest.skip('bundled DejaVu not on this host')
            _relaunch_at_dpi(
                cell_dpi, request.node.nodeid, font_kind=cell_font,
                extra_env={'KENFORMA_HELIX_PARK_CELL': '1'})

    def test_none_radius_item_fits_closed_combo_at_26px_dpi_144(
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
            dialog.set_circle('')
            _settle(qapp, 4)
            combo = dialog._circle
            text = combo.currentText()
            assert text == NONE_RADIUS_ITEM
            from PyQt6.QtWidgets import QStyle
            arrow = int(combo.style().pixelMetric(
                QStyle.PixelMetric.PM_MenuButtonIndicator, None, combo) or 0)
            usable = max(1, int(combo.width()) - arrow - 8)
            elided = combo.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, usable)
            assert elided == text, (
                f'{text!r} elided to {elided!r} at usable={usable} '
                f'combo.width={combo.width()}')
        finally:
            _teardown(dialog)

