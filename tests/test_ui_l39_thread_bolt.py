"""
tests/test_ui_l39_thread_bolt.py
================================
Ctrl+K Bolt… — discovery, emit, typography, seed, clamp, live
validation, no-write Cancel / Esc, unique mnemonics, and note
heightForWidth.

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
    from kenforma.ui.product_thread_bolt import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        BOLT_AXIS_NOTE,
        DEFAULT_HAND,
        DEFAULT_HEAD,
        HEADS,
        KEY_THREAD_BOLT,
        MATCH_HOLE_BUDDY,
        MATCH_HOLE_LABEL,
        NONE_HOLE_ITEM,
        RESERVED_FEATURE_NAME,
        THREAD_BOLT_KEYWORDS,
        TITLE_THREAD_BOLT,
        BoltSpec,
        apply_thread_bolt,
        apply_thread_bolt_to_window,
        bad_length_message,
        bind_thread_bolt,
        default_thread_length_note,
        format_thread_bolt_call,
        list_tapped_holes,
        name_taken_message,
        note_tree_pick,
        parse_length_text,
        plain_bolt_message,
        seed_hole_identifier,
        thread_bolt_command_enabled,
        thread_bolt_disabled_reason,
        thread_bolt_refusal_strings,
        thread_too_long_message,
        unknown_spec_message,
        validate_bolt_input,
    )
    from kenforma.ui.product_thread_bolt_dialog import (  # noqa: E402
        ThreadBoltDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    BOLT_AXIS_NOTE = ''
    DEFAULT_HAND = 'right'
    DEFAULT_HEAD = 'hex'
    HEADS = ()
    KEY_THREAD_BOLT = 'thread_bolt'
    MATCH_HOLE_BUDDY = '&Match hole'
    MATCH_HOLE_LABEL = 'Match hole'
    NONE_HOLE_ITEM = 'None (type a spec)'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    THREAD_BOLT_KEYWORDS = ()
    TITLE_THREAD_BOLT = 'Bolt…'
    BoltSpec = None
    apply_thread_bolt = None
    apply_thread_bolt_to_window = None
    bad_length_message = None
    bind_thread_bolt = None
    default_thread_length_note = None
    format_thread_bolt_call = None
    list_tapped_holes = None
    name_taken_message = None
    note_tree_pick = None
    parse_length_text = None
    plain_bolt_message = None
    seed_hole_identifier = None
    thread_bolt_command_enabled = None
    thread_bolt_disabled_reason = None
    thread_bolt_refusal_strings = None
    thread_too_long_message = None
    unknown_spec_message = None
    validate_bolt_input = None
    ThreadBoltDialog = None


DIALOG = 'kenforma.ui.product_thread_bolt_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_71_thread_bolt'
DEFAULT_CALL = "part.thread_bolt(spec='M8x1.25', length=30 * mm)"
NAMED_CALL = "part.thread_bolt(spec='M8x1.25', length=30 * mm, name='B1')"
FULL_CALL = (
    "part.thread_bolt(spec='M10', length=40 * mm, thread_length=25 * mm, "
    "head='socket_cap', runout=False, tip_chamfer=False, hand='left', "
    "name='B2')"
)

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='Outline')
def outline(sk):
    zero = 0.0 * mm
    side = 60.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

outline()
part.extrude(outline, depth=10.0 * mm, name='Block')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=10 * mm),
    center=(15 * mm, 15 * mm), spec='M6x1', depth=10 * mm,
    through=True, name='TapA')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=10 * mm),
    center=(40 * mm, 40 * mm), spec='M10x1.5', depth=10 * mm,
    through=True, hand='left', name='TapB')
"""

REPO = Path(__file__).resolve().parents[1]
_DEJAVU_FONT = REPO / 'kenforma' / 'sketch' / 'fonts' / 'DejaVuSans.ttf'


def _spec(**kwargs):
    values = dict(
        spec='M8x1.25', length=30.0, thread_length=None, head=DEFAULT_HEAD,
        runout=True, tip_chamfer=True, hand=DEFAULT_HAND, hole='', name='',
        length_unit='mm',
    )
    values.update(kwargs)
    return BoltSpec(**values)


def _require_api():
    assert _API, 'Bolt command modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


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
    return os.environ.get('KENFORMA_BOLT_FONT') or 'box'


def _dejavu_fontconfig() -> str:
    font_dir = str(_DEJAVU_FONT.parent)
    conf = Path(os.environ.get('TMPDIR', '/tmp')) / (
        f'kenforma-fc-dejavu-bolt-{os.getpid()}.conf')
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
    env['KENFORMA_BOLT_FONT'] = font_kind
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


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    """Button rect ∩ the body scroller and the note scroller is empty."""
    from PyQt6.QtWidgets import QDialogButtonBox
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    box_r = _mapped_rect(box, dialog)
    body = getattr(dialog, '_body_scroll', None) or getattr(dialog, '_body', None)
    if body is not None and body.isVisible():
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap body {body_r.getRect()}')
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and scroll.isVisible() and int(scroll.height()) > 1:
        note_r = _mapped_rect(scroll, dialog)
        assert box_r.intersected(note_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap note {note_r.getRect()}')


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
    _assert_buttons_clear_of_body(dialog)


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
    assert 'Part.thread_bolt' not in body
    assert 'thread_bolt(' not in body
    assert 'Cannot parse thread spec' not in body
    assert 'Duplicate sketch name' not in body
    assert 'Unknown head style' not in body


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = ThreadBoltDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-thread-bolt.ini'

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
    def test_title_key_and_defaults(self):
        _require_api()
        assert TITLE_THREAD_BOLT == 'Bolt…'
        assert KEY_THREAD_BOLT == 'thread_bolt'
        assert 'bolt' in THREAD_BOLT_KEYWORDS
        assert 'screw' in THREAD_BOLT_KEYWORDS
        assert DEFAULT_HAND == 'right'
        assert DEFAULT_HEAD == 'hex'
        assert [key for key, _label in HEADS] == [
            'hex', 'socket_cap', 'flat', 'button', 'none']
        assert MATCH_HOLE_BUDDY.replace('&', '') == MATCH_HOLE_LABEL
        assert default_thread_length_note('M8x1.25', 30, 'mm') == (
            'Empty for the standard 22 mm')
        assert default_thread_length_note('M8x1.25', 10, 'mm') == (
            'Empty for the standard 10 mm')
        assert thread_too_long_message(40, 30, 'mm') == (
            'Shorten Thread length to 30 mm or less, or lengthen the bolt.')

    def test_plain_message_maps_kernel_sentences(self):
        _require_api()
        text = plain_bolt_message(
            "Cannot parse thread spec 'M9q'. Recognised forms: M8, M8x1.25.")
        assert text == unknown_spec_message('M9q')
        _assert_plain_user_copy(text)
        text = plain_bolt_message(
            "Duplicate sketch name 'B_head_sk'. A sketch with this name was "
            'already registered in this part. This usually means ...')
        _assert_plain_user_copy(text)
        assert 'B_head_sk' in text
        _assert_plain_user_copy(plain_bolt_message(
            "Unknown head style 'torx'. Use 'hex', 'socket_cap', ..."))
        _assert_plain_user_copy(plain_bolt_message(
            'Part.thread_bolt: length must be a Quantity.'))


class TestNumericRuling:
    def test_length_refuses_underscore_and_comma(self):
        _require_api()
        value, error = parse_length_text(
            '3_0', bad_message=bad_length_message('mm'))
        assert value is None and error
        value, error = parse_length_text(
            '2,5', bad_message=bad_length_message('mm'))
        assert value is None and error


class TestValidate:
    def test_dialog_refusals_the_kernel_does_not_make(self):
        _require_api()
        part = _run(HOST)
        refused = validate_bolt_input(_spec(name='part'), part=part)
        assert str(refused) == RESERVED_FEATURE_NAME
        # The kernel builds a 0 mm or -1 mm bolt without complaint.
        for bad in (0.0, -1.0):
            refused = validate_bolt_input(_spec(length=bad), part=part)
            assert isinstance(refused, Refusal)
            assert str(refused) == bad_length_message('mm')
        refused = validate_bolt_input(
            _spec(length=30, thread_length=40), part=part)
        assert str(refused) == thread_too_long_message(40, 30, 'mm')
        refused = validate_bolt_input(_spec(spec='M9q'), part=part)
        assert str(refused) == unknown_spec_message('M9q')
        # 'TapA' exists; the kernel would only prefix it.
        refused = validate_bolt_input(_spec(name='TapA'), part=part)
        assert isinstance(refused, Refusal)
        _assert_plain_user_copy(str(refused))
        assert validate_bolt_input(_spec(name='B1'), part=part) is None

    def test_derived_name_collision_is_refused_before_the_kernel(self):
        _require_api()
        part = _run(HOST)
        from kenforma.units import mm
        part.thread_bolt('M8x1.25', length=30 * mm, name='B1')
        refused = validate_bolt_input(_spec(name='B1'), part=part)
        assert str(refused) == name_taken_message('B1', 'B1_head')
        refused = validate_bolt_input(
            _spec(name='B1', head='none'), part=part)
        assert str(refused) == name_taken_message('B1', 'B1_shaft')


class TestSeedHelper:
    def test_seeds_a_non_first_listed_hole(self):
        _require_api()
        part = _run(HOST)
        names = list_tapped_holes(part)
        assert names == ('TapA', 'TapB')
        assert seed_hole_identifier(part, selected='TapB') == 'TapB'
        assert seed_hole_identifier(part, selected='') == ''
        host = SimpleNamespace(_selected_feature_name='TapB')
        assert seed_hole_identifier(part, host) == 'TapB'

    def test_3d_face_pick_seeds_owning_hole(self):
        _require_api()
        from kenforma.ui.selection import FaceSelection
        part = _run(HOST)
        names = list_tapped_holes(part)
        assert names == ('TapA', 'TapB')
        for face in ('TapB.wall', 'TapB.bore'):
            sel = FaceSelection()
            sel.replace(None, face)
            host = SimpleNamespace(
                selection=sel, _selected_feature_name='',
                _selected_feature_names=())
            assert seed_hole_identifier(part, host) == 'TapB', face

    def test_stale_tree_pick_loses_to_later_face(self):
        _require_api()
        from kenforma.ui.selection import FaceSelection
        part = _run(HOST)
        sel = FaceSelection()
        sel.replace(None, 'Block.top')
        host = SimpleNamespace(
            selection=sel, _selected_feature_name='TapB',
            _selected_feature_names=('TapB',))
        assert seed_hole_identifier(part, host) == ''

    def test_later_tree_pick_beats_a_stale_face(self):
        _require_api()
        from kenforma.ui.selection import FaceSelection
        part = _run(HOST)
        sel = FaceSelection()
        sel.replace(None, 'TapB.wall')
        host = SimpleNamespace(
            selection=sel, _selected_feature_name='',
            _selected_feature_names=())
        assert seed_hole_identifier(part, host) == 'TapB'
        note_tree_pick(host, 'TapA')
        assert seed_hole_identifier(part, host) == 'TapA'

    def test_several_tapped_holes_seed_the_last(self):
        _require_api()
        from kenforma.ui.selection import FaceSelection
        part = _run(HOST)
        sel = FaceSelection()
        sel.replace(None, 'TapA.wall')
        sel.add(None, 'TapB.bore')
        host = SimpleNamespace(
            selection=sel, _selected_feature_name='',
            _selected_feature_names=())
        assert seed_hole_identifier(part, host) == 'TapB'
        tree = SimpleNamespace(
            selection=FaceSelection(),
            _selected_feature_name='',
            _selected_feature_names=('TapA', 'TapB'))
        assert seed_hole_identifier(part, tree) == 'TapB'

    def test_block_or_unknown_selection_does_not_seed_first_hole(self):
        _require_api()
        part = _run(HOST)
        for picked in ('Block', 'Outline', 'NotAFeature', ''):
            host = SimpleNamespace(_selected_feature_name=picked)
            assert seed_hole_identifier(part, host) == '', picked


class TestEmit:
    def test_default_named_and_full_calls(self):
        _require_api()
        assert format_thread_bolt_call('part', _spec()) == DEFAULT_CALL
        assert format_thread_bolt_call('part', _spec(name='B1')) == NAMED_CALL
        assert format_thread_bolt_call(
            'part',
            _spec(spec='M10', length=40, thread_length=25, head='socket_cap',
                  runout=False, tip_chamfer=False, hand='left', name='B2'),
        ) == FULL_CALL

    def test_plan_appends_a_call_that_rebuilds(self):
        _require_api()
        part = _run(HOST)
        edit = apply_thread_bolt(HOST, _spec(name='B1'), part=part)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == NAMED_CALL
        built = _run(edit.text)
        names = [f.name for f in built._features]
        for suffix in ('_head_sk', '_head', '_shaft_sk', '_shaft'):
            assert f'B1{suffix}' in names


class TestDiscovery:
    def test_one_bolt_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_THREAD_BOLT]
        assert len(rows) == 1, 'Bolt command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_THREAD_BOLT
        assert cmd.spec.keywords == THREAD_BOLT_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_71_thread_bolt')
        assert cmd.spec.enabled is thread_bolt_command_enabled
        assert cmd.disabled_reason is thread_bolt_disabled_reason
        assert cmd.bind is bind_thread_bolt
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('bolt', specs)]
        assert keys.count(KEY_THREAD_BOLT) == 1

    def test_disabled_in_an_assembly_window(self):
        _require_api()
        assembly_window = SimpleNamespace(
            _file_path='two_box.kenforma',
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: 'asm = Assembly(name="a")\n'),
            _last_part=None,
        )
        assert thread_bolt_disabled_reason(assembly_window) == ASSEMBLY_REFUSAL
        assert thread_bolt_command_enabled(assembly_window) is False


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
        saved = {DIALOG: sys.modules[DIALOG]} if DIALOG in sys.modules else {}
        sys.modules.pop(DIALOG, None)
        try:
            trigger = bind_thread_bolt(SimpleNamespace())
            assert callable(trigger)
            assert DIALOG not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        edit = apply_thread_bolt_to_window(window, _spec(), geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == DEFAULT_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'

    def test_dialog_ok_writes_one_call(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_name('B1')
            _settle(qapp)
            assert dlg._ok.isEnabled() is True, dlg.last_error
            assert dlg.commit() is True
            assert len(writes) == 1
            assert _feature_call(window._editor.text()) == NAMED_CALL
        finally:
            _teardown(dlg)


class TestLiveValidation:
    def test_bad_inputs_keep_ok_off_with_plain_copy(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg._ok.isEnabled() is True
            cases = (
                (lambda: dlg.set_length('0'), bad_length_message('mm')),
                (lambda: dlg.set_length('-1'), bad_length_message('mm')),
                (lambda: (dlg.set_length('30'), dlg.set_thread_length('40')),
                 thread_too_long_message(40, 30, 'mm')),
                (lambda: (dlg.set_thread_length(''), dlg.set_spec('M9q')),
                 unknown_spec_message('M9q')),
                (lambda: (dlg.set_spec('M8x1.25'), dlg.set_name('part')),
                 RESERVED_FEATURE_NAME),
            )
            for trigger, expected in cases:
                trigger()
                _settle(qapp)
                assert dlg._ok.isEnabled() is False, expected
                _assert_plain_user_copy(dlg.last_error)
                assert dlg.last_error == expected
            assert dlg.commit() is False
            assert dlg.committed is False
            dlg.set_name('')
            _settle(qapp)
            assert dlg._ok.isEnabled() is True
            # The thread-length placeholder follows spec and length.
            dlg.set_length('10')
            _settle(qapp)
            assert dlg._thread_length.placeholderText() == (
                default_thread_length_note('M8x1.25', 10, 'mm'))
        finally:
            _teardown(dlg)


class TestCancelWritesNothing:
    def test_cancel_writes_nothing(self, window, qapp):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_length('40')
            dlg.set_name('B1')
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
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_length('40')
            dlg.set_name('B1')
            _settle(qapp)
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            _settle(qapp)
            assert dlg.committed is False
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dlg)


class TestMnemonics:
    def test_every_mnemonic_is_unique(self, window, qapp):
        _require_api()
        from PyQt6.QtWidgets import QAbstractButton, QLabel
        dialog = _open_dialog(window, qapp)
        try:
            letters = []
            texts = [w.text() for w in dialog.findChildren(QLabel)
                     if w.buddy() is not None]
            texts += [w.text() for w in dialog.findChildren(QAbstractButton)]
            for text in texts:
                idx = text.replace('&&', '').find('&')
                if idx != -1 and idx + 1 < len(text.replace('&&', '')):
                    letters.append(text.replace('&&', '')[idx + 1].lower())
            assert len(letters) >= 9, texts
            dupes = sorted({c for c in letters if letters.count(c) > 1})
            assert not dupes, (dupes, texts)
        finally:
            _teardown(dialog)


class TestSeedSelection:
    def test_combo_seeds_a_non_first_selected_hole(self, window, qapp,
                                                   monkeypatch):
        _require_api()
        part = _run(HOST)
        names = list_tapped_holes(part)
        chosen = 'TapB'
        assert names[0] != chosen
        window._selected_feature_name = chosen
        _load_source(window, HOST, part)

        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_hole() == chosen
            assert dlg.spec_text() == 'M10'
            assert dlg.hand() == 'left'
            assert dlg._ok.isEnabled() is True
        finally:
            _teardown(dlg)

        # Through the real palette: window.selection drives the seed.
        monkeypatch.setattr(
            ThreadBoltDialog, 'exec', lambda self: (self.show() or 0))
        _clear_product_command_cache()
        window._selected_feature_name = chosen
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('bolt')
        _settle(qapp)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _settle(qapp, 8)
        dlg = getattr(window, '_thread_bolt_dialog', None)
        try:
            assert dlg is not None
            assert dlg.selected_hole() == chosen
            assert dlg.spec_text() == 'M10'
            assert dlg.hand() == 'left'
        finally:
            _teardown(dlg)
            if pal is not None:
                pal.hide()
                _settle(qapp)

    def test_combo_seeds_a_3d_picked_hole(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        window._selected_feature_name = ''
        window._selected_feature_names = ()
        for face in ('TapB.wall', 'TapB.bore'):
            window.selection.replace(None, face)
            dlg = ThreadBoltDialog(
                parent=window, window=window, source=HOST, part=part)
            try:
                dlg.show()
                _settle(qapp)
                assert dlg.selected_hole() == 'TapB', face
                assert dlg.spec_text() == 'M10', face
                assert dlg.hand() == 'left', face
                assert dlg._ok.isEnabled() is True
            finally:
                _teardown(dlg)

    def test_later_face_click_beats_a_stale_tree_pick(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        window._selected_feature_name = 'TapB'
        window._selected_feature_names = ('TapB',)
        window.selection.replace(None, 'Block.top')
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_hole() == ''
            assert dlg._hole.currentText() == NONE_HOLE_ITEM
            assert dlg.spec_text() == 'M8x1.25'
            assert dlg.hand() == 'right'
        finally:
            _teardown(dlg)

    def test_later_tree_click_beats_a_stale_face_pick(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        window.selection.replace(None, 'TapB.wall')
        window._on_feature_selected('TapA')
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_hole() == 'TapA'
            assert dlg.spec_text().startswith('M6')
            assert dlg.hand() == 'right'
        finally:
            _teardown(dlg)

    def test_tree_pick_survives_a_missed_viewport_click(self, window, qapp):
        """A click on empty space (no faces to clear) keeps the tree seed."""
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        window._on_feature_selected('TapA')
        assert window._clear_selection() is False
        window.selection.replace(None, 'TapB.wall')
        assert window._clear_selection() is True
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            _settle(qapp)
            assert dlg.selected_hole() == 'TapA'
        finally:
            _teardown(dlg)

    def test_block_selection_does_not_seed_tap_a(self, window, qapp):
        _require_api()
        part = _run(HOST)
        assert list_tapped_holes(part)[0] == 'TapA'
        for picked in ('Block', 'Outline'):
            window._selected_feature_name = picked
            _load_source(window, HOST, part)
            dlg = ThreadBoltDialog(
                parent=window, window=window, source=HOST, part=part)
            try:
                dlg.show()
                _settle(qapp)
                assert dlg.selected_hole() == '', picked
                assert dlg._hole.currentText() == NONE_HOLE_ITEM
                assert dlg.spec_text() == 'M8x1.25'
                assert dlg.hand() == 'right'
                assert dlg._hole_label.text() == MATCH_HOLE_BUDDY
                assert dlg._hole_label.isVisible()
                note = dlg._axis_note.text()
                assert note == BOLT_AXIS_NOTE
                assert 'origin' in note and '-Z' in note
                assert dlg._axis_note.isVisible()
            finally:
                _teardown(dlg)

    def test_picking_a_hole_copies_its_spec_and_hand(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = ThreadBoltDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.show()
            dlg.set_hole('TapA')
            _settle(qapp)
            assert dlg.spec_text() == 'M6'
            assert dlg.hand() == 'right'
            dlg.set_hole('TapB')
            _settle(qapp)
            assert dlg.spec_text() == 'M10'
            assert dlg.hand() == 'left'
        finally:
            _teardown(dlg)


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_keep_frame_runs_after_note_cap(self):
        """Moving ``_keep_frame_on_screen`` before the note cap must fail."""
        _require_api()
        import inspect
        src = inspect.getsource(ThreadBoltDialog._fit_note)
        cap = src.find('self._cap_note_scroll_to_screen()')
        keep = src.find('self._keep_frame_on_screen()')
        assert cap != -1 and keep != -1
        assert cap < keep, (
            'ThreadBoltDialog._fit_note must call _cap_note_scroll_to_screen '
            'before _keep_frame_on_screen')

    def test_live_26px_field_heights_match_a_fresh_open(self, window, qapp):
        """A live 13 -> 26 px grow keeps every field at its fresh height."""
        _require_api()
        part = _run(HOST)
        from PyQt6.QtWidgets import QCheckBox, QComboBox, QLineEdit

        def heights(dialog):
            return {
                w.objectName(): int(w.height())
                for w in dialog.findChildren((QComboBox, QLineEdit, QCheckBox))
                if w.objectName() and w.isVisible()
            }

        try:
            _chrome(qapp, '26px')
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                fresh = heights(dialog)
            finally:
                _teardown(dialog)
            _chrome(qapp, '13px')
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                _chrome(qapp, '26px')
                _settle(qapp, 8)
                live = heights(dialog)
            finally:
                _teardown(dialog)
        finally:
            _chrome(qapp, '13px')
        assert fresh and live == fresh, (
            f'{_process_font_kind()} dpi={_process_dpi()} live 26 px field '
            f'heights {live} differ from a fresh 26 px open {fresh}')

    def test_error_note_visible_at_scroll_zero_on_533_screen(
            self, window, qapp, request, monkeypatch):
        """Pinned refusal stays on the first screen at 26 px / DPI 144 / 533."""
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
            dialog.set_length('30')
            dialog.set_thread_length('40')
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert dialog.last_error == thread_too_long_message(40, 30, 'mm')
            body = getattr(dialog, '_body_scroll', None)
            if body is not None:
                bar = body.verticalScrollBar()
                bar.setValue(0)
                _settle(qapp, 4)
                assert int(bar.value()) == 0
            host = getattr(dialog, '_note_scroll', None) or dialog._note
            assert host.isVisible()
            if body is not None:
                assert not body.isAncestorOf(host)
            r = _mapped_rect(host, dialog)
            assert r.top() >= 0, r.getRect()
            assert r.bottom() <= int(dialog.height()), (
                f'note {r.getRect()} below dialog height {dialog.height()}')
            dlg_r = QRect(0, 0, dialog.width(), dialog.height())
            assert not r.intersected(dlg_r).isEmpty(), r.getRect()
            _assert_plain_user_copy(dialog.last_error)
            _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)

    def test_live_grow_into_scroller_keeps_enter_on_ok(
            self, window, qapp, request):
        """A live 13->26 px grow that scrolls the body keeps OK the default
        button and focus on the form, so Enter still accepts (#4233 r1)."""
        _require_api()
        if _process_dpi() != 144:
            _relaunch_at_dpi(144, request.node.nodeid)
            return
        from PyQt6.QtCore import Qt as _Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication
        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            before = QApplication.focusWidget()
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert getattr(dialog, '_body_scroll', None) is not None
            assert dialog._ok.isEnabled()
            assert dialog._ok.isDefault(), 'live grow dropped the default OK'
            assert QApplication.focusWidget() is before
            accepted = []
            dialog.accepted.connect(lambda: accepted.append(True))
            QTest.keyClick(QApplication.focusWidget() or dialog,
                           _Qt.Key.Key_Return)
            _settle(qapp, 4)
            assert accepted == [True], 'Enter no longer accepts after live grow'
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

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
            combo = dialog._hole
            text = combo.currentText()
            assert text == NONE_HOLE_ITEM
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
                f'after 13 -> 26 px Bolt is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _combo_shows_full_none(dialog)
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px Bolt is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)

        if os.environ.get('KENFORMA_BOLT_132613_CELL'):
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
                extra_env={'KENFORMA_BOLT_132613_CELL': '1'})

    def test_zero_length_note_stays_on_533_screen_at_dpi_144(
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
            dialog.set_length('0')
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
                lambda: dialog.set_length('0'),
                lambda: dialog.set_length(''),
                lambda: (dialog.set_length('30'), dialog.set_thread_length('40')),
                lambda: (dialog.set_thread_length(''), dialog.set_spec('M9q')),
                lambda: (dialog.set_spec(''),),
                lambda: (dialog.set_spec('M8x1.25'), dialog.set_name('part')),
                lambda: dialog.set_name('TapA'),
                lambda: (dialog.set_name(''), dialog.set_length('2,5')),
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
            assert len(set(seen)) == len(seen), seen
            # Reset to valid input so set_status is the only change.
            dialog.set_length('30')
            dialog.set_thread_length('')
            dialog.set_spec('M8x1.25')
            dialog.set_name('')
            _settle(qapp, 4)
            for text in thread_bolt_refusal_strings('mm'):
                dialog.set_status(text)
                _settle(qapp, 8)
                assert dialog._note.text()
                _assert_plain_user_copy(dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
            # One apply refusal through the window path.
            refused = apply_thread_bolt(
                HOST, _spec(length=0), part=_run(HOST), geometry=False)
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
                    dialog.set_length('0')
                    _settle(qapp, 8)
                    assert dialog._ok.isEnabled() is False, (
                        f'{font_kind} dpi={dpi} {font_spec} {park}')
                    _assert_plain_user_copy(dialog.last_error)
                    _assert_note_reaches_hfw(dialog)
                    _assert_frame_and_buttons_on_screen(dialog)
            finally:
                _teardown(dialog)
        if os.environ.get('KENFORMA_BOLT_PARK_CELL'):
            return
        cells = ((144, 'box'), (96, 'dejavu'), (144, 'dejavu'))
        for cell_dpi, cell_font in cells:
            if cell_dpi == dpi and cell_font == font_kind:
                continue
            if cell_font == 'dejavu' and not _DEJAVU_FONT.is_file():
                pytest.skip('bundled DejaVu not on this host')
            _relaunch_at_dpi(
                cell_dpi, request.node.nodeid, font_kind=cell_font,
                extra_env={'KENFORMA_BOLT_PARK_CELL': '1'})

    def test_none_hole_item_fits_closed_combo_at_26px_dpi_144(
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
            dialog.set_hole('')
            _settle(qapp, 4)
            combo = dialog._hole
            text = combo.currentText()
            assert text == NONE_HOLE_ITEM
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

    def test_rows_unclipped_and_first_label_shown_at_26px_dpi_144(
            self, window, qapp, request, monkeypatch):
        """l39_219 bar: fresh and live 13 -> 26 px, box and DejaVu fonts."""
        _require_api()
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QFormLayout, QLabel, QScrollArea
        dpi = _process_dpi()
        font_kind = _process_font_kind()
        if dpi != 144:
            _relaunch_at_dpi(144, request.node.nodeid, font_kind='box')
            if _DEJAVU_FONT.is_file():
                _relaunch_at_dpi(144, request.node.nodeid, font_kind='dejavu')
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
        part = _run(HOST)
        problems = {}
        for mode in ('fresh', 'live'):
            _chrome(qapp, '26px' if mode == 'fresh' else '13px')
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                if mode == 'live':
                    _chrome(qapp, '26px')
                    _settle(qapp, 8)
                for form in dialog.findChildren(QFormLayout):
                    for row in range(form.rowCount()):
                        item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                        label = item.widget() if item is not None else None
                        if not isinstance(label, QLabel) or not label.isVisible():
                            continue
                        if not label.wordWrap() or not label.text():
                            continue
                        need = int(label.heightForWidth(max(1, int(label.width()))))
                        if int(label.height()) < need:
                            problems.setdefault(mode, []).append(
                                (label.text(), int(label.height()), need))
                scroll = getattr(dialog, '_body_scroll', None)
                if mode == 'fresh' and isinstance(scroll, QScrollArea):
                    value = int(scroll.verticalScrollBar().value())
                    top = dialog._hole_label.mapTo(dialog, QPoint(0, 0)).y()
                    if value != 0 or int(top) < 0:
                        problems.setdefault(mode, []).append(
                            ('first row', value, int(top)))
                _assert_frame_and_buttons_on_screen(dialog)
            finally:
                _teardown(dialog)
        _chrome(qapp, '13px')
        assert problems == {}, (font_kind, problems)
