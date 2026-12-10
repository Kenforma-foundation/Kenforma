"""
tests/test_ui_l39_sae_port.py
=============================
Ctrl+K SAE Port… — discovery, emit, typography.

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
from PyQt6.QtGui import QFont, QFontDatabase, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_sae_port import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        BAD_CENTER,
        BAD_SPEC,
        CENTER_TIP,
        COMMA_HINT,
        DEFAULT_SPEC,
        DIRECTION_TIP,
        KEY_SAE_PORT,
        NEED_BOTH_CENTER,
        NEED_PLANE,
        PLANE_OFFSET,
        PLANE_TIP,
        PLANE_XY,
        RESERVED_FEATURE_NAME,
        SAE_PORT_KEYWORDS,
        TITLE_SAE_PORT,
        TOO_CLOSE_TO_EDGE,
        SaePortSpec,
        apply_sae_port,
        apply_sae_port_to_window,
        bind_sae_port,
        canonicalize_sae_spec,
        format_sae_port_call,
        format_user_length,
        list_named_faces,
        list_sae_spec_rows,
        parse_length_text,
        plain_error_text,
        port_fit_refusal,
        sae_port_command_enabled,
        sae_port_disabled_reason,
        seed_center_xy,
        seed_face_identifier,
        spec_readout_text,
        validate_sae_port_input,
    )
    from kenforma.ui.product_sae_port_dialog import (  # noqa: E402
        SaePortDialog,
        _combo_edit_field_width,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    BAD_CENTER = 'Center {axis} must be a number in {length_unit}.'
    BAD_SPEC = "Cannot parse SAE port spec"
    COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
    CENTER_TIP = ''
    DEFAULT_SPEC = 'SAE-08'
    DIRECTION_TIP = ''
    KEY_SAE_PORT = 'sae_port'
    NEED_BOTH_CENTER = 'Type both Center X and Center Y'
    NEED_PLANE = 'Select the face the port enters through first.'
    PLANE_OFFSET = 'offset'
    PLANE_TIP = ''
    PLANE_XY = 'xy'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    SAE_PORT_KEYWORDS = ()
    TITLE_SAE_PORT = 'SAE Port…'
    TOO_CLOSE_TO_EDGE = '{spec} is too close to the edge of this face.'
    SaePortSpec = None
    apply_sae_port = None
    apply_sae_port_to_window = None
    bind_sae_port = None
    canonicalize_sae_spec = None
    format_sae_port_call = None
    list_named_faces = None
    parse_length_text = None
    plain_error_text = None
    sae_port_command_enabled = None
    sae_port_disabled_reason = None
    format_user_length = None
    list_sae_spec_rows = None
    port_fit_refusal = None
    seed_center_xy = None
    seed_face_identifier = None
    spec_readout_text = None
    validate_sae_port_input = None
    SaePortDialog = None
    _combo_edit_field_width = None


DIALOG = 'kenforma.ui.product_sae_port_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_65_sae_port'
REPO = Path(__file__).resolve().parents[1]
INCH_CALL = (
    "part.sae_port(plane=part.offset_plane(part.XY_plane, offset=1 * inch), "
    "center=(1 * inch, 1 * inch), spec='SAE-08')"
)
NAMED_CALL = (
    "part.sae_port(plane=part.offset_plane(part.XY_plane, offset=1 * inch), "
    "center=(1 * inch, 1 * inch), spec='SAE-08', name='Port1')"
)
KERNEL_PLANE = (
    "Part.sae_port(plane=...) is required: name the face "
    "the port enters through."
)

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * inch, 0 * inch), (2 * inch, 0 * inch),
        (2 * inch, 2 * inch), (0 * inch, 2 * inch),
    ])
    return sk

part.extrude(outline, depth=1.0 * inch, name='Block')
"""

MM_CUBE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='cube',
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

part.extrude(outline, depth=10.0 * mm, name='Block')
"""

THIN_PLATE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='plate',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * inch, 0 * inch), (4 * inch, 0 * inch),
        (4 * inch, 4 * inch), (0 * inch, 4 * inch),
    ])
    return sk

part.extrude(outline, depth=0.2 * inch, name='Block')
"""

DEEP_SAE08_IN = (
    'SAE-08 needs 0.688 in of material; this face is 0.2 in thick.'
)
_DPI_AVAILABLE = {96: (800, 800), 120: (640, 640), 144: (533, 533)}
_DEJAVU_FONT = REPO / 'kenforma' / 'sketch' / 'fonts' / 'DejaVuSans.ttf'

BOSS_SAE32 = 'SAE-32 needs a 2.75 in boss; this face is 2 in wide.'
EDGE_SAE08 = 'SAE-08 is too close to the edge of this face.'
DEEP_SAE08_MM = (
    'SAE-08 needs 17.475 mm of material; this face is 10 mm thick.'
)
BOSS_SAE08_MM = (
    'SAE-08 needs a 22.225 mm boss; this face is 10 mm wide.'
)
FIT_REFUSALS = (
    BOSS_SAE32, EDGE_SAE08, DEEP_SAE08_MM, BOSS_SAE08_MM, DEEP_SAE08_IN,
)


def _require_api():
    assert _API, 'SAE Port command modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs):
    values = dict(
        plane=PLANE_OFFSET, offset=1.0, center_x=1.0, center_y=1.0,
        spec=DEFAULT_SPEC, direction='', name='', length_unit='inch',
    )
    values.update(kwargs)
    return SaePortSpec(**values)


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


def _chrome(qapp, font_spec, family=None):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    if family == 'dejavu':
        _ensure_dejavu()
        names = [
            name for name in QFontDatabase.families()
            if name.lower().startswith('dejavu sans')
            and 'mono' not in name.lower()
        ]
        assert names, 'DejaVu Sans is required for the DejaVu-only pin'
        font = QFont(names[0])
    else:
        font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _ensure_dejavu():
    if _DEJAVU_FONT.is_file():
        QFontDatabase.addApplicationFont(str(_DEJAVU_FONT))


def _patch_available(monkeypatch, dpi=None):
    dpi = int(dpi or _process_dpi())
    width, height = _DPI_AVAILABLE.get(dpi, (800, 800))
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self, _w=width, _h=height: QRect(0, 0, _w, _h))


def _assert_spec_rows_unelided(dialog):
    combo = dialog._spec
    field_w = _combo_edit_field_width(combo)
    assert field_w > 0, field_w
    metrics = combo.fontMetrics()
    assert combo.count() == 13
    for index in range(combo.count()):
        full = combo.itemText(index)
        elided = metrics.elidedText(
            full, Qt.TextElideMode.ElideRight, field_w)
        assert elided == full, (
            f'{full!r} elided to {elided!r} at field {field_w}px '
            f'(advance {metrics.horizontalAdvance(full)})')


def _assert_readout_hfw(dialog):
    readout = dialog._readout
    assert readout is not None and readout.text()
    assert readout.maximumHeight() >= 16777215
    width = max(readout.width(), 1)
    hfw = readout.heightForWidth(width)
    if readout.height() >= hfw or readout.minimumHeight() >= hfw:
        return
    parent = readout.parentWidget()
    in_scroll = False
    content_h = 0
    while parent is not None:
        if isinstance(parent, QScrollArea):
            in_scroll = True
            content = parent.widget()
            content_h = 0 if content is None else int(content.height())
            break
        parent = parent.parentWidget()
    assert in_scroll, (
        f'readout {readout.height()}x{width} < hfw {hfw}')
    assert content_h >= hfw or readout.minimumHeight() >= hfw, (
        f'scroll content {content_h} / min {readout.minimumHeight()} < hfw {hfw}')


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


def _assert_note_hfw_or_scroll(dialog):
    note = dialog._note
    assert note.maximumHeight() >= 16777215
    width = max(note.width(), 1)
    hfw = note.heightForWidth(width)
    parent = note.parentWidget()
    in_scroll = False
    content_h = 0
    while parent is not None:
        if isinstance(parent, QScrollArea):
            in_scroll = True
            content = parent.widget()
            content_h = 0 if content is None else int(content.height())
            break
        parent = parent.parentWidget()
    if note.height() >= hfw or note.minimumHeight() >= hfw:
        return
    assert in_scroll, (
        f'note height {note.height()} < hfw {hfw} and not in a scroll area')
    assert content_h >= hfw or note.minimumHeight() >= hfw, (
        f'scroll content {content_h} / min {note.minimumHeight()} < hfw {hfw}')


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = SaePortDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sae-port.ini'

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
        assert TITLE_SAE_PORT == 'SAE Port…'
        assert KEY_SAE_PORT == 'sae_port'
        assert 'sae port' in SAE_PORT_KEYWORDS
        assert 'o-ring port' in SAE_PORT_KEYWORDS
        assert 'iso 11926' in SAE_PORT_KEYWORDS
        assert 'straight thread port' in SAE_PORT_KEYWORDS
        assert 'boss' in SAE_PORT_KEYWORDS
        assert DEFAULT_SPEC == 'SAE-08'
        rows = dict(list_sae_spec_rows())
        assert rows[DEFAULT_SPEC] == 'SAE-08 · 3/4-16 UNF'
        assert spec_readout_text('SAE-08', 'inch').startswith('Tap drill Ø')
        assert '0.391 in' in spec_readout_text('SAE-08', 'inch')
        assert '0.562 in' in spec_readout_text('SAE-08', 'inch')
        assert '0.875' in spec_readout_text('SAE-08', 'inch')
        assert format_user_length(2.75, 'inch') == '2.75 in'
        assert format_user_length(2.0, 'inch') == '2 in'

    def test_spec_canonical_and_unknown(self):
        _require_api()
        name, error = canonicalize_sae_spec('8')
        assert name == 'SAE-08' and error == ''
        name, error = canonicalize_sae_spec('SAE-99')
        assert name == '' and error
        assert 'Part.sae_port' not in error


class TestNumericRuling:
    def test_center_refuses_underscore_and_comma(self):
        _require_api()
        value, error = parse_length_text(
            '1_0', bad_message='Center X must be a number in inch.')
        assert value is None and error
        value, error = parse_length_text(
            '2,5', bad_message='Center X must be a number in inch.')
        assert value is None and error
        assert error == COMMA_HINT


class TestValidate:
    def test_reserved_name_and_half_center(self):
        _require_api()
        refused = validate_sae_port_input(_spec(name='part'))
        assert isinstance(refused, Refusal)
        assert RESERVED_FEATURE_NAME in str(refused)
        refused = validate_sae_port_input(_spec(center_x=1.0, center_y=None))
        assert isinstance(refused, Refusal)
        assert str(refused) == NEED_BOTH_CENTER

    def test_seed_face_uses_live_selection(self):
        _require_api()
        part = _run(HOST)
        faces = list_named_faces(part)
        assert faces
        first = faces[0]
        chosen = 'Block.top'
        assert chosen in faces and chosen != first
        assert seed_face_identifier(part, selected=chosen) == chosen
        assert seed_face_identifier(part, selected='') == first
        host = SimpleNamespace(_selected_face_identifier=chosen)
        assert seed_face_identifier(part, host) == chosen
        host._selected_face_identifier = 'Not.a.face'
        assert seed_face_identifier(part, host) == first
        cx, cy = seed_center_xy(part, 'Block.top', length_unit='inch')
        assert abs(cx) < 1e-9 and abs(cy) < 1e-9
        sx, sy = seed_center_xy(part, 'Block.side_0', length_unit='inch')
        assert abs(sx) < 1e-9 and abs(sy) < 1e-9
        refused = port_fit_refusal(
            _spec(plane='Block.top', spec='SAE-32', center_x=0.0, center_y=0.0),
            part=part)
        assert refused == BOSS_SAE32
        refused = port_fit_refusal(
            _spec(plane='Block.top', spec='SAE-08', center_x=0.0, center_y=0.0),
            part=part)
        assert refused == ''
        refused = port_fit_refusal(
            _spec(plane='Block.top', spec='SAE-08', center_x=1.0, center_y=1.0),
            part=part)
        assert refused == EDGE_SAE08
        inch = 0.0254
        picked = SimpleNamespace(
            _viewport=SimpleNamespace(_last_pick_result=SimpleNamespace(
                face='Block.top',
                point=(0.4 * inch, 0.7 * inch, 1.0 * inch),
            )))
        px, py = seed_center_xy(
            part, 'Block.top', window=picked, length_unit='inch')
        assert px == pytest.approx(-0.6)
        assert py == pytest.approx(-0.3)


class TestEmit:
    def test_default_and_named_calls(self):
        _require_api()
        assert format_sae_port_call('part', _spec()) == INCH_CALL
        assert format_sae_port_call('part', _spec(name='Port1')) == NAMED_CALL
        face_call = format_sae_port_call('part', _spec(plane='Block.top'))
        assert "plane=part.plane_from_face('Block.top')" in face_call

    def test_plan_appends_the_call(self):
        _require_api()
        part = _run(HOST)
        edit = apply_sae_port(HOST, _spec(), part=part, geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == INCH_CALL


class TestDiscovery:
    def test_one_sae_port_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_SAE_PORT]
        assert len(rows) == 1, 'SAE Port command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_SAE_PORT
        assert cmd.spec.keywords == SAE_PORT_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_65_sae_port')
        assert cmd.spec.enabled is sae_port_command_enabled
        assert cmd.disabled_reason is sae_port_disabled_reason
        assert cmd.bind is bind_sae_port
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('sae port', specs)]
        assert KEY_SAE_PORT in keys
        assert keys.count(KEY_SAE_PORT) == 1

    def test_disabled_in_an_assembly_window(self):
        _require_api()
        assembly_window = SimpleNamespace(
            _file_path='two_box.kenforma',
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: 'asm = Assembly(name="a")\n'),
            _last_part=None,
        )
        assert sae_port_disabled_reason(assembly_window) == ASSEMBLY_REFUSAL
        assert sae_port_command_enabled(assembly_window) is False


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
            trigger = bind_sae_port(SimpleNamespace())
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
        edit = apply_sae_port_to_window(window, _spec(), geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == INCH_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'


class TestDialogNumeric:
    def test_invalid_center_keeps_ok_off_with_plain_copy(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg._center_x.setText('2,5')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == COMMA_HINT
            assert dlg._note.text() == COMMA_HINT
            assert dlg._note.toolTip() == COMMA_HINT
            assert 'Part.sae_port' not in dlg.last_error
            dlg._center_x.setText('1')
            dlg._center_y.setText('')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == NEED_BOTH_CENTER
            dlg._name.setText('part')
            dlg._center_y.setText('1')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert RESERVED_FEATURE_NAME in dlg.last_error
            assert 'Part.sae_port' not in dlg.last_error
        finally:
            _teardown(dlg)

    def test_ok_shows_plain_copy_not_kernel_prefix(
            self, window, qapp, monkeypatch):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)

        def boom(*_a, **_k):
            raise TypeError(KERNEL_PLANE)

        monkeypatch.setattr(
            'kenforma.ui.product_sae_port._call_sae_port_on_part', boom)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.commit() is False
            assert 'Part.sae_port' not in dlg.last_error
            assert dlg.last_error == NEED_PLANE
            assert dlg._note.text() == NEED_PLANE
            assert dlg._ok.isEnabled() is False
        finally:
            _teardown(dlg)

    def test_cancel_and_escape_write_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            dlg._cancel.click()
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)

    def test_sae32_and_corner_keep_ok_off_good_fit_writes(
            self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg._spec.currentText() == 'SAE-08 · 3/4-16 UNF'
            assert 'Tap drill' in dlg._readout.text()
            assert PLANE_TIP in (dlg._plane.toolTip() or '')
            assert CENTER_TIP in (dlg._center_x.toolTip() or '')
            assert DIRECTION_TIP in (dlg._direction.toolTip() or '')
            assert 'face center' in dlg._cx_label.text()
            texts = [
                dlg._direction.itemText(i)
                for i in range(dlg._direction.count())]
            assert dlg._direction.count() == 2
            assert texts.count('−Z') == 1
            assert 'Default' not in ''.join(texts)
            assert dlg._ok.isEnabled() is True
            idx = dlg._spec.findData('SAE-32')
            assert idx >= 0
            dlg._spec.setCurrentIndex(idx)
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == BOSS_SAE32
            assert 'Part.sae_port' not in dlg.last_error
            dlg._spec.setCurrentIndex(dlg._spec.findData(DEFAULT_SPEC))
            dlg._center_x.setText('1')
            dlg._center_y.setText('1')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == EDGE_SAE08
            dlg._center_x.setText('0')
            dlg._center_y.setText('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is True
            assert dlg.commit() is True
            assert writes, 'expected one feature-source write'
            assert 'part.sae_port' in window._editor.text()
            assert "spec='SAE-08'" in window._editor.text()
            assert window._editor.text() != before
        finally:
            _teardown(dlg)

    def test_mm_cube_center_is_seeded_inside_the_face(
            self, window, qapp):
        _require_api()
        part = _run(MM_CUBE)
        _load_source(window, MM_CUBE, part)
        dlg = SaePortDialog(
            parent=window, window=window, source=MM_CUBE, part=part)
        try:
            dlg.show()
            _settle(qapp)
            cx = float(dlg._center_x.text())
            cy = float(dlg._center_y.text())
            assert abs(cx) < 1e-6 and abs(cy) < 1e-6
            if dlg._ok.isEnabled():
                assert dlg.commit() is True
                assert 'part.sae_port' in window._editor.text()
            else:
                assert dlg.last_error
                assert 'Part.sae_port' not in dlg.last_error
                assert 'FeatureBuildError' not in dlg.last_error
        finally:
            _teardown(dlg)

    def test_block_top_face_only_writes_at_world_centroid(
            self, window, qapp):
        _require_api()
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        window._selected_face_identifier = 'Block.top'
        writes = _count_writes(window)
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == 'Block.top'
            assert float(dlg._center_x.text()) == pytest.approx(0.0)
            assert float(dlg._center_y.text()) == pytest.approx(0.0)
            assert 'face center' in dlg._cx_label.text()
            assert dlg._ok.isEnabled() is True
            assert dlg.commit() is True
            text = window._editor.text()
            assert writes
            assert text != before
            assert "plane=part.plane_from_face('Block.top')" in text
            assert 'center=(0 * inch, 0 * inch)' in text
            assert "spec='SAE-08'" in text
            origin = sketch_plane_frame(
                part.plane_from_face('Block.top')).origin
            inch = 0.0254
            assert origin[0] == pytest.approx(1.0 * inch)
            assert origin[1] == pytest.approx(1.0 * inch)
            assert origin[2] == pytest.approx(1.0 * inch)
        finally:
            _teardown(dlg)

    def test_side_0_seeds_its_centroid(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        window._selected_face_identifier = 'Block.side_0'
        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == 'Block.side_0'
            assert float(dlg._center_x.text()) == pytest.approx(0.0)
            assert float(dlg._center_y.text()) == pytest.approx(0.0)
        finally:
            _teardown(dlg)

    def test_thin_plate_refuses_sae08_depth(self, window, qapp):
        _require_api()
        part = _run(THIN_PLATE)
        before = _load_source(window, THIN_PLATE, part)
        writes = _count_writes(window)
        window._selected_face_identifier = 'Block.top'
        dlg = SaePortDialog(
            parent=window, window=window, source=THIN_PLATE, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == DEEP_SAE08_IN
            assert dlg.commit() is False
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
        chosen = 'Block.top'
        assert chosen != first
        window._selected_face_identifier = chosen
        _load_source(window, HOST, part)

        dlg = SaePortDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == chosen
        finally:
            _teardown(dlg)

        monkeypatch.setattr(
            SaePortDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('sae port')
        _settle(qapp)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_sae_port_dialog', None)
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

    def test_live_13_26_13_matches_a_fresh_open(
            self, window, qapp, request, monkeypatch):
        _require_api()
        dpi = _process_dpi()
        _patch_available(monkeypatch, dpi)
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
                f'after 13 -> 26 px SAE Port is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _assert_readout_hfw(dialog)
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px SAE Port is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)
        if dpi == 96:
            _relaunch_at_dpi(120, request.node.nodeid)
            _relaunch_at_dpi(144, request.node.nodeid)

    @pytest.mark.parametrize('font_kind', ('box', 'dejavu'))
    def test_spec_combo_shows_full_thread_at_13px(
            self, window, qapp, request, monkeypatch, font_kind):
        _require_api()
        dpi = _process_dpi()
        _patch_available(monkeypatch, dpi)
        _chrome(qapp, '13px', family=font_kind)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_spec_rows_unelided(dialog)
            assert dialog._spec.currentData() == DEFAULT_SPEC
            assert dialog._spec.currentText() == 'SAE-08 · 3/4-16 UNF'
        finally:
            _teardown(dialog)
        if dpi == 96:
            _relaunch_at_dpi(120, request.node.nodeid)
            _relaunch_at_dpi(144, request.node.nodeid)

    def test_second_26px_fit_keeps_rows_at_dpi_144(
            self, window, qapp, request, monkeypatch):
        """Two FontChange fits at 26 px / DPI 144 / cap 533 must not
        collapse to ~63 px. 13→26→13 still matches a fresh 13 px open.
        """
        _require_api()
        if _process_dpi() != 144:
            _relaunch_at_dpi(144, request.node.nodeid)
            return
        _patch_available(monkeypatch, 144)
        part = _run(HOST)

        def fresh(font_spec):
            _chrome(qapp, font_spec)
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                return dialog.size()
            finally:
                _teardown(dialog)

        fresh_13 = fresh('13px')
        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            QApplication.sendEvent(dialog, QEvent(QEvent.Type.FontChange))
            _settle(qapp, 8)
            QApplication.sendEvent(dialog, QEvent(QEvent.Type.FontChange))
            _settle(qapp, 8)
            size = dialog.size()
            assert size.height() >= 160, (
                f'second 26 px FontChange at DPI 144 / 533 collapsed to '
                f'{size.width()}x{size.height()}')
            assert dialog._plane.isVisible()
            assert dialog._spec.isVisible()
            assert dialog._center_x.isVisible()
            assert dialog._center_y.isVisible()
            assert dialog._readout.isVisible() and dialog._readout.text()
            assert dialog._ok.isVisible()
            _assert_readout_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_13 = dialog.size()
            assert live_13 == fresh_13, (
                f'after 13 -> 26 -> 13 px SAE Port is '
                f'{live_13.width()}x{live_13.height()}; a fresh 13 px '
                f'open is {fresh_13.width()}x{fresh_13.height()}')
        finally:
            _teardown(dialog)

    def test_note_stays_on_533_screen_at_dpi_144(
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
            dialog._name.setText('part')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert dialog._note.text()
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_note_hfw_or_scroll(dialog)
            for text in FIT_REFUSALS:
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text() == text
                assert dialog._note.maximumHeight() >= 16777215
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_note_hfw_or_scroll(dialog)
            idx = dialog._spec.findData('SAE-32')
            dialog._spec.setCurrentIndex(idx)
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_note_hfw_or_scroll(dialog)
        finally:
            _teardown(dialog)
