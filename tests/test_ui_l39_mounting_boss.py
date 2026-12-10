"""
tests/test_ui_l39_mounting_boss.py
==================================
Ctrl+K Mounting Boss… — discovery, emit, typography, seed, clamp, live
validation, no-write Cancel / Esc, note heightForWidth, and the
13 → 26 → 13 px live==fresh pin at box typography and DejaVu.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS. No display
marker. No pixel-byte pins.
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
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_mounting_boss import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        AT_ORIGIN_CENTRE,
        AT_ORIGIN_PICK,
        DEFAULT_FINS,
        FACE_LABEL,
        FINS_LABEL,
        ID_NOT_SMALLER,
        KEY_MOUNTING_BOSS,
        MOUNTING_BOSS_KEYWORDS,
        NAME_LABEL,
        NEED_FACE,
        RESERVED_FEATURE_NAME,
        TITLE_MOUNTING_BOSS,
        MountingBossSpec,
        apply_mounting_boss,
        apply_mounting_boss_to_window,
        bad_od_message,
        bind_mounting_boss,
        format_mounting_boss_call,
        list_boss_faces,
        mounting_boss_command_enabled,
        mounting_boss_disabled_reason,
        mounting_boss_refusal_strings,
        parse_length_text,
        plain_error_text,
        seed_at_texts,
        seed_face_identifier,
        validate_mounting_boss_input,
    )
    from kenforma.ui.product_mounting_boss_dialog import (  # noqa: E402
        MountingBossDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    DEFAULT_FINS = 4
    ID_NOT_SMALLER = (
        'Inner diameter must be smaller than the outer diameter.'
    )
    KEY_MOUNTING_BOSS = 'mounting_boss'
    MOUNTING_BOSS_KEYWORDS = ()
    NEED_FACE = 'Run the part first.'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    TITLE_MOUNTING_BOSS = 'Mounting Boss…'
    AT_ORIGIN_CENTRE = 'face centre'
    AT_ORIGIN_PICK = 'pick'
    FACE_LABEL = '&Face'
    FINS_LABEL = 'Fi&ns'
    NAME_LABEL = 'Nam&e'
    MountingBossSpec = None
    apply_mounting_boss = None
    apply_mounting_boss_to_window = None
    bad_od_message = None
    bind_mounting_boss = None
    format_mounting_boss_call = None
    list_boss_faces = None
    mounting_boss_command_enabled = None
    mounting_boss_disabled_reason = None
    mounting_boss_refusal_strings = None
    parse_length_text = None
    plain_error_text = None
    seed_at_texts = None
    seed_face_identifier = None
    validate_mounting_boss_input = None
    MountingBossDialog = None


DIALOG = 'kenforma.ui.product_mounting_boss_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_67_mounting_boss'
DEFAULT_CALL = (
    "part.mounting_boss(part.named_face('Pad.top'), "
    "(20 * mm, 20 * mm), 10 * mm, 5 * mm, 6 * mm)"
)
NAMED_CALL = (
    "part.mounting_boss(part.named_face('Pad.top'), "
    "(20 * mm, 20 * mm), 10 * mm, 5 * mm, 6 * mm, name='Boss')"
)
FINS0_CALL = (
    "part.mounting_boss(part.named_face('Pad.top'), "
    "(20 * mm, 20 * mm), 10 * mm, 5 * mm, 6 * mm, fins=0)"
)
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-205</cachedir>
</fontconfig>
"""

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='plate',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='pad')
def pad(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ], name='pad_outline')
    return sk

part.extrude(pad, depth=8 * mm, name='Pad')
"""

REPO = Path(__file__).resolve().parents[1]


def _require_api():
    assert _API, 'Mounting Boss command modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs):
    values = dict(
        face='Pad.top', at_u=20.0, at_v=20.0, od=10.0, inner=5.0,
        height=6.0, fins=DEFAULT_FINS, name=None, length_unit='mm',
    )
    values.update(kwargs)
    return MountingBossSpec(**values)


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


def _relaunch_at_dpi(dpi, nodeid, *, dejavu=False, tmp_path=None,
                     timeout: int = 240):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        base = Path(tmp_path) if tmp_path is not None else Path('/tmp')
        conf = base / 'fonts-dejavu-only.conf'
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-205').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=timeout)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _relaunch_under_dejavu(nodeid, tmp_path):
    env = os.environ.copy()
    conf = tmp_path / 'fonts-dejavu-only.conf'
    conf.write_text(DEJAVU_CONF, encoding='utf-8')
    Path('/tmp/fc-dejavu-only-l39-205').mkdir(parents=True, exist_ok=True)
    env['FONTCONFIG_FILE'] = str(conf)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = dialog._button_box()
    assert box is not None
    box_r = _mapped_rect(box, dialog)
    body = getattr(dialog, '_body_scroll', None)
    if body is None:
        body = getattr(dialog, '_body', None)
    if body is not None:
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap body {body_r.getRect()}')
    note_scroll = getattr(dialog, '_note_scroll', None)
    if note_scroll is not None:
        note_r = _mapped_rect(note_scroll, dialog)
        if not note_r.isEmpty() and int(note_scroll.height()) > 1:
            overlap = box_r.intersected(note_r)
            assert overlap.isEmpty(), (
                f'buttons {box_r.getRect()} overlap note {note_r.getRect()}')
    face = getattr(dialog, '_face', None)
    if face is not None:
        face_r = _mapped_rect(face, dialog)
        assert box_r.intersected(face_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap Face {face_r.getRect()}')


def _assert_face_visible(dialog):
    face = dialog._face
    assert face is not None and face.isVisible()
    face_r = _mapped_rect(face, dialog)
    vis = dialog.rect()
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        vis = _mapped_rect(body, dialog)
    assert vis.intersects(face_r), (
        f'Face {face_r.getRect()} not visible in {vis.getRect()}')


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
    assert label_h >= hfw or content_h >= needed, (
        f'note height {label_h} < hfw {hfw}; scroll content {content_h} '
        f'< needed {needed}; text={note.text()!r}')
    assert int(note.maximumHeight()) >= max(hfw, 16777215) or int(
        note.maximumHeight()) >= needed, (
        f'note label was clamped to maximumHeight={note.maximumHeight()} '
        f'(hfw={hfw})')
    if scroll is not None:
        vp_h = int(scroll.viewport().height()) if scroll.viewport() else 0
        scroll_h = int(scroll.height())
        assert max(label_h, content_h, vp_h, scroll_h) >= hfw, (
            f'note viewport {vp_h} / scroll {scroll_h} < hfw {hfw}')
        _assert_note_scroller_on_screen(dialog, hfw=hfw)


def _assert_note_scroller_on_screen(dialog, *, hfw: int | None = None):
    """Note scroller is fully on the 533 screen and not a 1 px sliver."""
    scroll = getattr(dialog, '_note_scroll', None)
    note = getattr(dialog, '_note', None)
    assert scroll is not None and note is not None and note.text(), (
        'expected a refusal note scroller')
    width = int(note.width()) if int(note.width()) > 1 else 1
    if hasattr(dialog, '_inner_note_width'):
        width = max(width, int(dialog._inner_note_width()))
    if hfw is None:
        hfw = int(note.heightForWidth(max(width, 1)) or 0)
        if hasattr(dialog, 'note_needed_height'):
            hfw = max(hfw, int(dialog.note_needed_height(width) or 0))
    scroll_h = int(scroll.height())
    vp_h = int(scroll.viewport().height()) if scroll.viewport() else 0
    assert scroll_h >= hfw, (
        f'note scroller height {scroll_h} is a sliver; hfw={hfw} '
        f'y={_mapped_rect(scroll, dialog).y()} text={note.text()!r}')
    assert vp_h >= hfw, (
        f'note viewport {vp_h} is a sliver; hfw={hfw} '
        f'text={note.text()!r}')
    note_r = _mapped_rect(scroll, dialog)
    dlg_r = dialog.rect()
    assert dlg_r.contains(note_r), (
        f'note scroller {note_r.getRect()} not fully in dialog '
        f'{dlg_r.getRect()} (y off-screen)')
    available = dialog.screen().availableGeometry()
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    note_g = QRect(top, scroll.size())
    assert available.contains(note_g), (
        f'note scroller {note_g.getRect()} not fully on screen '
        f'{available.getRect()}')


def _assert_plain_user_copy(text: str) -> None:
    body = '' if text is None else str(text)
    assert 'Part.mounting_boss:' not in body
    assert not body.startswith('Part.mounting_boss')
    assert 'NONPOSITIVE_' not in body
    assert 'ID_NOT_SMALLER' not in body
    assert 'FINS_NOT_INT' not in body
    assert 'FINS_NEGATIVE' not in body
    assert 'NULL_FINS' not in body
    assert 'OFF_FACE' not in body
    assert 'OVERHANGING' not in body
    assert 'NOT_PLANAR' not in body
    assert 'NO_FACE' not in body
    assert 'NO_OCC' not in body
    assert 'NO_SOLID' not in body
    assert 'NO_OUTLINE' not in body
    assert 'DISJOINT' not in body


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = MountingBossDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


def _assert_live_matches_fresh(window, qapp, part):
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
            f'after 13 -> 26 px Mounting Boss is '
            f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
            f'{fresh_26_size.width()}x{fresh_26_size.height()}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        live_size = dialog.size()
        assert live_size == fresh_13_size, (
            f'after 13 -> 26 -> 13 px Mounting Boss is '
            f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
            f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
    finally:
        _teardown(dialog)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-mounting-boss.ini'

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
        assert TITLE_MOUNTING_BOSS == 'Mounting Boss…'
        assert KEY_MOUNTING_BOSS == 'mounting_boss'
        assert 'boss' in MOUNTING_BOSS_KEYWORDS
        assert DEFAULT_FINS == 4

    def test_plain_message_strips_kernel_prefix(self):
        _require_api()
        assert 'Part.mounting_boss:' not in plain_error_text(
            'Part.mounting_boss: unexpected kernel failure')
        assert 'Part.mounting_boss' not in plain_error_text(
            'Part.mounting_boss(od=...) needs a positive outer diameter.')
        assert 'NONPOSITIVE_OD' not in plain_error_text('NONPOSITIVE_OD')
        assert plain_error_text('NONPOSITIVE_OD') == bad_od_message('mm')


class TestValidate:
    def test_zero_od_is_refused_with_plain_copy(self):
        _require_api()
        part = _run(HOST)
        spec, error, field = validate_mounting_boss_input(
            face='Pad.top', at_u_text='20', at_v_text='20',
            od_text='0', id_text='5', height_text='6', part=part)
        assert spec is None
        assert field == 'od'
        _assert_plain_user_copy(error)
        assert error == bad_od_message('mm')

    def test_id_not_smaller_is_refused(self):
        _require_api()
        part = _run(HOST)
        spec, error, field = validate_mounting_boss_input(
            face='Pad.top', at_u_text='20', at_v_text='20',
            od_text='10', id_text='10', height_text='6', part=part)
        assert spec is None
        assert field == 'id'
        _assert_plain_user_copy(error)
        assert error == ID_NOT_SMALLER


class TestSeedHelper:
    def test_seed_prefers_a_non_first_live_face(self):
        _require_api()
        part = _run(HOST)
        faces = list_boss_faces(part)
        first = faces[0]
        chosen = 'Pad.top'
        assert chosen != first
        assert seed_face_identifier(part, selected='Pad.top') == 'Pad.top'
        assert seed_face_identifier(part, selected='') == first
        host = SimpleNamespace(_selected_face_identifier='Pad.top')
        assert seed_face_identifier(part, host) == 'Pad.top'
        host._selected_face_identifier = ''
        host._selected_face_identifiers = ('Pad.bottom', 'Pad.top')
        assert seed_face_identifier(part, host) == 'Pad.top'


class TestEmit:
    def test_default_named_and_fins0_calls(self):
        _require_api()
        assert format_mounting_boss_call(_spec()) == DEFAULT_CALL
        assert format_mounting_boss_call(_spec(name='Boss')) == NAMED_CALL
        assert format_mounting_boss_call(_spec(fins=0)) == FINS0_CALL

    def test_plan_appends_the_call(self):
        _require_api()
        part = _run(HOST)
        edit = apply_mounting_boss(HOST, _spec(), part=part)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == DEFAULT_CALL


class TestDiscovery:
    def test_one_mounting_boss_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_MOUNTING_BOSS]
        assert len(rows) == 1, 'Mounting Boss command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_MOUNTING_BOSS
        assert cmd.spec.keywords == MOUNTING_BOSS_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_67_mounting_boss')
        assert cmd.spec.enabled is mounting_boss_command_enabled
        assert cmd.disabled_reason is mounting_boss_disabled_reason
        assert cmd.bind is bind_mounting_boss
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('mounting boss', specs)]
        assert KEY_MOUNTING_BOSS in keys
        assert keys.count(KEY_MOUNTING_BOSS) == 1

    def test_disabled_in_an_assembly_window(self):
        _require_api()
        assembly_window = SimpleNamespace(
            _file_path='two_box.kenforma',
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: 'asm = Assembly(name="a")\n'),
            _last_part=None,
        )
        assert mounting_boss_disabled_reason(assembly_window) == ASSEMBLY_REFUSAL
        assert mounting_boss_command_enabled(assembly_window) is False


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
            trigger = bind_mounting_boss(SimpleNamespace())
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
        edit = apply_mounting_boss_to_window(window, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == DEFAULT_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'


class TestLiveValidation:
    def test_zero_od_keeps_ok_off_with_plain_copy(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_od('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error == bad_od_message('mm')
            assert dlg.commit() is False
            assert dlg.committed is False
        finally:
            _teardown(dlg)

    def test_off_face_keeps_ok_off_with_plain_copy(self, window, qapp):
        """Pin (c): a kernel preflight miss (Mc) must disable OK live."""
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_face('Pad.top')
            dlg.set_at('500', '500')
            dlg.set_od('10')
            dlg.set_id('5')
            dlg.set_height('6')
            dlg.set_fins('4')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            _assert_plain_user_copy(dlg.last_error)
            assert dlg.last_error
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
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_od('12')
            dlg.set_name('Boss')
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
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_od('12')
            dlg.set_name('Boss')
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestSeedAt:
    def test_centroid_of_pad_top_is_20_20_mm(self):
        _require_api()
        part = _run(HOST)
        u, v, origin = seed_at_texts(part, 'Pad.top', None, 'mm')
        assert origin == AT_ORIGIN_CENTRE
        assert u == '20' and v == '20'

    def test_pick_point_wins_over_centroid(self):
        _require_api()
        part = _run(HOST)
        pick = SimpleNamespace(point=(0.010, 0.008, 0.008))
        host = SimpleNamespace(
            _viewport=SimpleNamespace(_last_pick_result=pick),
            selection=(),
            _selected_face_identifier='Pad.top',
        )
        u, v, origin = seed_at_texts(part, 'Pad.top', host, 'mm')
        assert origin == AT_ORIGIN_PICK
        assert u == '10' and v == '8'


class TestSeedSelection:
    def test_combo_seeds_from_window_selection_only(self, window, qapp):
        _require_api()
        part = _run(HOST)
        names = list_boss_faces(part)
        first = names[0]
        chosen = 'Pad.top'
        assert chosen != first
        window._selected_face_identifier = ''
        window._selected_face_identifiers = ()
        window.selection.clear()
        window.selection.replace(None, chosen)
        _load_source(window, HOST, part)
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == chosen
            assert AT_ORIGIN_CENTRE in dlg._at_u_label.text()
            assert AT_ORIGIN_CENTRE in dlg._at_v_label.text()
        finally:
            _teardown(dlg)

    def test_mnemonics_are_unique_and_face_has_one(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            texts = []
            keys = []
            for label in dlg.findChildren(type(dlg._face_label)):
                if label.buddy() is None:
                    continue
                texts.append(label.text())
                seq = QKeySequence.mnemonic(label.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert FACE_LABEL in texts
            assert FINS_LABEL in texts
            assert NAME_LABEL in texts
            assert len(keys) == len(set(keys)), keys
            assert keys, 'expected at least Face and Fins mnemonics'
        finally:
            _teardown(dlg)

    def test_combo_seeds_a_non_first_selected_face(self, window, qapp,
                                                   monkeypatch):
        _require_api()
        part = _run(HOST)
        names = list_boss_faces(part)
        first = names[0]
        chosen = 'Pad.top'
        assert chosen != first
        window._selected_face_identifier = chosen
        _load_source(window, HOST, part)

        dlg = MountingBossDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_face() == chosen
        finally:
            _teardown(dlg)

        monkeypatch.setattr(
            MountingBossDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('mounting boss')
        _settle(qapp)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_mounting_boss_dialog', None)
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

    def test_ctor_resize_is_not_a_user_width_request(self, qapp):
        """Fails on the pre-#4199 Mounting Boss ctor: resize(420, 360)
        left ``_requested_width`` set, so a live 13→26 px open stayed
        531×531 against a fresh 26 px 420×531 (#4204 x #4199)."""
        _require_api()
        dlg = MountingBossDialog(source='', part=None)
        try:
            assert dlg._requested_width is None
        finally:
            _teardown(dlg)

    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp, request):
        _require_api()
        part = _run(HOST)
        _assert_live_matches_fresh(window, qapp, part)
        if _process_dpi() != 144:
            _relaunch_at_dpi(144, request.node.nodeid)

    def test_live_13_26_13_matches_a_fresh_open_under_dejavu(
            self, window, qapp, request, tmp_path):
        _require_api()
        if not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_under_dejavu(request.node.nodeid, tmp_path)
            return
        if _process_dpi() != 144:
            _relaunch_at_dpi(
                144, request.node.nodeid, dejavu=True, tmp_path=tmp_path)
            return
        part = _run(HOST)
        _assert_live_matches_fresh(window, qapp, part)

    def test_zero_od_note_stays_on_533_screen_at_dpi_144(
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
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_face_visible(dialog)
            frame = dialog.frameGeometry()
            slack = available.bottom() - frame.bottom()
            if slack > 0:
                dialog.move(dialog.x(), dialog.y() + slack)
                _settle(qapp, 4)
            dialog.set_od('0')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            _assert_plain_user_copy(dialog.last_error)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_note_scroller_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_face_visible(dialog)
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
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_face_visible(dialog)
            frame = dialog.frameGeometry()
            slack = available.bottom() - frame.bottom()
            if slack > 0:
                dialog.move(dialog.x(), dialog.y() + slack)
                _settle(qapp, 4)
            live_triggers = (
                lambda: dialog.set_od('0'),
                lambda: dialog.set_od(''),
                lambda: (dialog.set_od('10'), dialog.set_id('0')),
                lambda: dialog.set_id('12'),
                lambda: (dialog.set_id('5'), dialog.set_height('0')),
                lambda: (dialog.set_height('6'), dialog.set_at('abc', '20')),
                lambda: (dialog.set_at('20', '20'), dialog.set_od('2,5')),
                lambda: (dialog.set_od('10'), dialog.set_fins('-1')),
                lambda: (dialog.set_fins('4'), dialog.set_name('part')),
                lambda: (dialog.set_name(''), dialog.set_at('500', '500')),
            )
            for trigger in live_triggers:
                trigger()
                _settle(qapp, 8)
                assert dialog._ok.isEnabled() is False
                _assert_plain_user_copy(dialog.last_error)
                _assert_note_reaches_hfw(dialog)
                _assert_note_scroller_on_screen(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_face_visible(dialog)
            dialog.set_face('Pad.top')
            dialog.set_at('20', '20')
            dialog.set_od('10')
            dialog.set_id('5')
            dialog.set_height('6')
            dialog.set_fins('4')
            dialog.set_name('')
            _settle(qapp, 4)
            for text in mounting_boss_refusal_strings('mm'):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain_user_copy(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_note_scroller_on_screen(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_face_visible(dialog)
            from kenforma.ui.product_mounting_boss import apply_mounting_boss
            refused = apply_mounting_boss(
                HOST, _spec(od=0), part=_run(HOST))
            assert isinstance(refused, Refusal)
            dialog.set_status(str(refused))
            _settle(qapp, 8)
            _assert_plain_user_copy(dialog.last_error)
            _assert_note_reaches_hfw(dialog)
            _assert_note_scroller_on_screen(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_face_visible(dialog)
        finally:
            _teardown(dialog)

    def test_live_grow_refusal_notes_stay_on_533_screen_at_dpi_144(
            self, window, qapp, request, monkeypatch, tmp_path):
        """After 13→26 at DPI 144 / 533, every refusal note is on screen.

        A button∩body area-0 check misses a 1 px-off note scroller at
        y=763. This pin maps the scroller into availableGeometry and
        requires height >= hfw.
        """
        _require_api()
        if _process_dpi() != 144:
            _relaunch_at_dpi(144, request.node.nodeid)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        part = _run(HOST)
        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert available.width() == 533 and available.height() == 533
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_face_visible(dialog)
            frame = dialog.frameGeometry()
            slack = available.bottom() - frame.bottom()
            if slack > 0:
                dialog.move(dialog.x(), dialog.y() + slack)
                _settle(qapp, 4)
            for text in mounting_boss_refusal_strings('mm'):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain_user_copy(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_note_scroller_on_screen(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_face_visible(dialog)
        finally:
            _teardown(dialog)
        if not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(
                144, request.node.nodeid, dejavu=True, tmp_path=tmp_path)
