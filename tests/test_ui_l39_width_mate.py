"""
tests/test_ui_l39_width_mate.py
===============================
Ctrl+K Width Mate… — discovery, emit, typography.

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

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_width_mate import (  # noqa: E402
        ASSEMBLY_ONLY,
        KEY,
        KEYWORDS,
        NEED_TWO_PARTS,
        NOT_SETTLED,
        NOT_WRITTEN_PARALLEL,
        NOT_WRITTEN_PLANE,
        SAME_PART,
        SLOT_FACES,
        TAB_FACES,
        TITLE,
        UNCHANGED_PLANE,
        apply_width_mate_to_window,
        bind_width_mate,
        format_width_mate_call,
        next_width_name,
        not_settled_message,
        not_written_message,
        plan_width_mate,
        seed_width_mate_from_selection,
        unchanged_message,
        validate_width_mate,
        width_mate_command_enabled,
        width_mate_disabled_reason,
    )
    from kenforma.ui.product_width_mate_dialog import (  # noqa: E402
        WidthMateDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_ONLY = 'Width Mate works on an assembly. Open an assembly document first.'
    KEY = 'width_mate'
    KEYWORDS = ()
    NEED_TWO_PARTS = 'Width Mate needs two components'
    NOT_SETTLED = 'The width mate did not settle.'
    NOT_WRITTEN_PARALLEL = 'faces are not parallel. Nothing was written.'
    NOT_WRITTEN_PLANE = 'faces lie in one plane. Nothing was written.'
    SAME_PART = 'The slot and tab face pairs must be on different components.'
    SLOT_FACES = (
        'Slot face 2 must be a different face, parallel to Slot face 1.')
    TAB_FACES = (
        'Tab face 2 must be a different face, parallel to Tab face 1.')
    TITLE = 'Width Mate…'
    UNCHANGED_PLANE = 'faces lie in one plane. The edit was rolled back.'
    apply_width_mate_to_window = None
    bind_width_mate = None
    format_width_mate_call = None
    next_width_name = None
    not_settled_message = None
    not_written_message = None
    plan_width_mate = None
    seed_width_mate_from_selection = None
    unchanged_message = None
    validate_width_mate = None
    width_mate_command_enabled = None
    width_mate_disabled_reason = None
    WidthMateDialog = None


DIALOG = 'kenforma.ui.product_width_mate_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_63_width_mate'
WIDTH_CALL = (
    "asm.mate_width(box_a.face('-X'), box_a.face('+X'), "
    "box_b.face('-X'), box_b.face('+X'), name='width')"
)

PART_BLOCK = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='box_outline',
    )
    return sk

part.extrude(outline, depth=side, name='Box')
"""


def _require_api():
    assert _API, 'Width Mate command modules are missing on this pin'


def _assembly_body(
    *,
    host='asm',
    second=True,
    translate=True,
):
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
        f"box_a = {host}.insert('box.kenforma', name='box_a')",
        "box_a.fixed()",
    ]
    if second:
        lines.append(f"box_b = {host}.insert('box.kenforma', name='box_b')")
        if translate:
            lines.append('box_b.translate(15.0 * mm, 0.0 * mm, 80.0 * mm)')
    body = '\n'.join(lines) + '\n'
    header = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "\n"
    )
    return header + body


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')
    source = _assembly_body(**kwargs)
    dest = folder / 'two_box.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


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


def _load_assembly(window, qapp, dest):
    window._load_file(dest)
    _settle(qapp, 8)
    if getattr(getattr(window, '_mate_result', None), 'assembly', None) is None:
        window._run_now_after_edit()
        _settle(qapp, 8)
    return dest


def _open_dialog(window, qapp):
    _require_api()
    dialog = WidthMateDialog(parent=window, window=window)
    dialog.show()
    _settle(qapp)
    return dialog


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _last_stmt(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ''


def _selection():
    return ('box_a', '-X', '+X', 'box_b', '-X', '+X')


FOUR_FACE_PICK = (
    ('box_b', '+Y'), ('box_b', '-Y'), ('box_a', '+Z'), ('box_a', '-Z'),
)
FOUR_FACE_ROLES = ('box_b', '+Y', '-Y', 'box_a', '+Z', '-Z')
PAIR_PICK = (('box_b', '+Y'), ('box_a', '-Z'))
PAIR_ROLES = ('box_b', '+Y', '+X', 'box_a', '-Z', '+X')
SINGLE_PICK = (('box_b', '+Y'),)
SINGLE_ROLES = ('box_b', '+Y', '+X', 'box_a', '-X', '+X')
DEFAULT_ROLES = ('box_a', '-X', '+X', 'box_b', '-X', '+X')
KERNEL_ONE_PLANE = (
    "Assembly.mate_width: '-X' and '-X' lie in one plane. "
    "A width pair needs two faces a distance apart."
)
KERNEL_NOT_PARALLEL = (
    "Assembly.mate_width: '-X' and '+Y' are not parallel. "
    "A width pair is two parallel faces."
)
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-199</cachedir>
</fontconfig>
"""


def _dialog_roles(dialog):
    return tuple(combo.currentData() for combo in dialog._combos)


def _preselect(window, faces):
    sel = getattr(window, 'selection', None)
    if sel is not None and hasattr(sel, 'replace_all'):
        sel.replace_all(faces)
    elif sel is not None and hasattr(sel, 'clear') and hasattr(sel, 'add'):
        sel.clear()
        for inst, face in faces:
            sel.add(inst, face)
    if faces:
        window._selected_instance_name = faces[-1][0]
        window._selected_face_identifier = faces[-1][1]
    else:
        window._selected_instance_name = ''
        window._selected_face_identifier = ''


def _combo_index(combo, value) -> int:
    index = combo.findData(value)
    assert index >= 0, (value, [combo.itemData(i) for i in range(combo.count())])
    return index


def _assert_plain_copy(text: str) -> None:
    assert 'asm.mate_width' not in text
    assert 'mate_width(' not in text
    assert 'Assembly.mate_width' not in text
    assert '..' not in text
    assert 'reopen' not in text.lower()


def _assert_note_readable(dialog):
    note = getattr(dialog, '_note', None)
    assert note is not None
    if not note.text():
        return
    width = max(int(note.width()), 1)
    hfw = int(note.heightForWidth(width) or 0)
    if int(note.height()) >= hfw:
        return
    scroll = getattr(dialog, '_note_scroll', None)
    assert scroll is not None, (
        f'note clipped without a scroller: h={note.height()} hfw={hfw} '
        f'text={note.text()!r}')
    content = int(note.minimumHeight()) or int(note.height())
    inner = getattr(scroll, 'widget', lambda: None)()
    if inner is not None:
        content = max(content, int(inner.height()), int(inner.minimumHeight()))
    assert content >= hfw, (
        f'scroll content {content} < hfw {hfw}; viewport {scroll.height()}')


def _assert_note_button_gap(dialog):
    buttons = dialog.findChild(QDialogButtonBox)
    assert buttons is not None
    host = getattr(dialog, '_note_scroll', None) or getattr(dialog, '_note', None)
    assert host is not None
    note_rect = host.geometry()
    btn_rect = buttons.geometry()
    assert not note_rect.intersects(btn_rect), (note_rect, btn_rect)


def _park_at_bottom(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dy:
        dialog.move(dialog.x(), dialog.y() + dy)


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (frame, available)
    assert frame.y() >= available.y(), (frame, available)
    assert frame.x() + frame.width() <= avail_right, (frame, available)
    assert frame.y() + frame.height() <= avail_bottom, (frame, available)
    buttons = dialog.findChild(QDialogButtonBox)
    assert buttons is not None
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    assert top.x() >= available.x(), (top, available)
    assert top.y() >= available.y(), (top, available)
    assert top.x() + buttons.width() <= avail_right, (top, buttons.size(), available)
    assert top.y() + buttons.height() <= avail_bottom, (
        top, buttons.size(), available)
    ok = getattr(dialog, '_ok', None)
    cancel = getattr(dialog, '_cancel', None)
    for widget in (ok, cancel):
        if widget is None:
            continue
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert corner.x() >= available.x()
        assert corner.y() >= available.y()
        assert corner.x() + widget.width() <= avail_right
        assert corner.y() + widget.height() <= avail_bottom


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _relaunch_at_dpi(dpi, nodeid, *, dejavu=False):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        conf = Path('/tmp/l39-199-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-199').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def _open_via_ctrl_k(window, qapp, monkeypatch):
    _require_api()
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    trigger = bind_width_mate(window)
    dialog = trigger()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-width-mate.ini'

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
        assert TITLE == 'Width Mate…'
        assert KEY == 'width_mate'
        assert 'width mate' in KEYWORDS
        assert 'center' in KEYWORDS
        assert 'centre' in KEYWORDS
        assert 'symmetric' in KEYWORDS
        assert SAME_PART
        assert ASSEMBLY_ONLY
        assert NEED_TWO_PARTS

    def test_next_name_increments(self):
        _require_api()
        empty = 'asm = Assembly(name="a", units=UnitSystem("mm", "degree"))\n'
        assert next_width_name(empty) == 'width'
        taken = empty + "asm.mate_width(a.face('-X'), a.face('+X'), b.face('-X'), b.face('+X'), name='width')\n"
        assert next_width_name(taken) == 'width_2'


class TestValidate:
    def test_same_component_is_refused(self):
        _require_api()
        assert validate_width_mate(inst_a='box_a', inst_b='box_a') == SAME_PART

    def test_two_components_are_ok(self):
        _require_api()
        assert validate_width_mate(inst_a='box_a', inst_b='box_b') == ''

    def test_same_face_is_refused(self):
        _require_api()
        assert validate_width_mate(
            inst_a='box_a', inst_b='box_b',
            face_a1='-X', face_a2='-X',
            face_b1='-X', face_b2='+X',
        ) == SLOT_FACES
        assert validate_width_mate(
            inst_a='box_a', inst_b='box_b',
            face_a1='-X', face_a2='+X',
            face_b1='+Y', face_b2='+Y',
        ) == TAB_FACES

    def test_non_parallel_is_refused(self):
        _require_api()
        assert validate_width_mate(
            inst_a='box_a', inst_b='box_b',
            face_a1='-X', face_a2='+Y',
            face_b1='-X', face_b2='+X',
        ) == SLOT_FACES
        assert validate_width_mate(
            inst_a='box_a', inst_b='box_b',
            face_a1='-X', face_a2='+X',
            face_b1='-X', face_b2='+Y',
        ) == TAB_FACES

    def test_opposed_pairs_are_ok(self):
        _require_api()
        assert validate_width_mate(
            inst_a='box_a', inst_b='box_b',
            face_a1='-X', face_a2='+X',
            face_b1='+Y', face_b2='-Y',
        ) == ''

    def test_apply_copy_is_plain_sentences(self):
        _require_api()
        settled = not_settled_message(
            'box_a', '-X', '+X', 'box_b', '-X', '+X')
        plane = not_written_message(
            KERNEL_ONE_PLANE, inst_a='box_a', face_a1='-X', face_a2='+X')
        rolled = unchanged_message(
            KERNEL_ONE_PLANE, inst_a='box_a', face_a1='-X', face_a2='+X')
        assert settled == NOT_SETTLED.format(
            slot='box_a', a1='-X', a2='+X', tab='box_b', b1='-X', b2='+X')
        assert plane == NOT_WRITTEN_PLANE.format(
            slot='box_a', a1='-X', a2='+X')
        assert rolled == UNCHANGED_PLANE.format(
            slot='box_a', a1='-X', a2='+X')
        for text in (settled, plane, rolled, SAME_PART, SLOT_FACES, TAB_FACES):
            _assert_plain_copy(text)
        assert SLOT_FACES == (
            'Slot face 2 must be a different face, parallel to Slot face 1.')
        assert TAB_FACES == (
            'Tab face 2 must be a different face, parallel to Tab face 1.')
        parallel = not_written_message(
            KERNEL_NOT_PARALLEL, inst_a='box_a', face_a1='-X', face_a2='+Y')
        assert parallel == NOT_WRITTEN_PARALLEL.format(
            slot='box_a', a1='-X', a2='+Y')
        _assert_plain_copy(parallel)


class TestEmit:
    def test_default_call(self):
        _require_api()
        assert format_width_mate_call(
            'box_a', '-X', '+X', 'box_b', '-X', '+X', 'width',
            host='asm',
        ) == WIDTH_CALL

    def test_plan_appends_the_call(self, tmp_path):
        _require_api()
        dest, source = _write_stack(tmp_path)
        edit = plan_width_mate(source, 'box_a', '-X', '+X', 'box_b', '-X', '+X')
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text) == WIDTH_CALL
        assert dest.name == 'two_box.kenforma'


class TestDiscovery:
    def test_one_width_mate_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY]
        assert len(rows) == 1, (
            'Width Mate command is missing on this pin')
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.origin.endswith('.cmd_63_width_mate')
        assert cmd.spec.enabled is width_mate_command_enabled
        assert cmd.disabled_reason is width_mate_disabled_reason
        assert cmd.bind is bind_width_mate
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('width mate', specs)]
        assert KEY in keys
        assert keys.count(KEY) == 1
        for query in ('center', 'centre', 'symmetric'):
            hits = [item.key for item in filter_commands(query, specs)]
            assert KEY in hits, query

    def test_disabled_in_a_part_window(self):
        _require_api()
        part_window = SimpleNamespace(
            _file_path='box.kenforma',
            _mate_result=None,
            _editor=SimpleNamespace(text=lambda: 'part = Part(name="box")\n'),
            _last_part=object(),
        )
        assert width_mate_disabled_reason(part_window) == ASSEMBLY_ONLY
        assert width_mate_command_enabled(part_window) is False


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
        base_key = 'kenforma.ui.product_clear_dialog_base'
        dialog_key = DIALOG
        saved = {
            key: sys.modules[key]
            for key in (base_key, dialog_key)
            if key in sys.modules
        }
        sys.modules.pop(base_key, None)
        sys.modules.pop(dialog_key, None)
        try:
            trigger = bind_width_mate(SimpleNamespace())
            assert callable(trigger)
            assert base_key not in sys.modules
            assert dialog_key not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window, qapp, tmp_path):
        _require_api()
        dest, source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        edit = apply_width_mate_to_window(window, _selection())
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(window._editor.text()) == WIDTH_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'
        assert source in before


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)

        def fresh(font_spec):
            _chrome(qapp, font_spec)
            dialog = _open_dialog(window, qapp)
            try:
                _settle(qapp, 8)
                return dialog.size()
            finally:
                _teardown(dialog)

        fresh_13_size = fresh('13px')
        fresh_26_size = fresh('26px')

        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert dialog.width() == fresh_26_size.width(), (
                f'after 13 -> 26 px Width Mate is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px Width Mate is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)


class TestSeed:
    def test_four_face_pick_order(self):
        _require_api()
        assert seed_width_mate_from_selection(FOUR_FACE_PICK) == FOUR_FACE_ROLES

    def test_two_face_pair_leaves_second_faces_blank(self):
        _require_api()
        assert seed_width_mate_from_selection(PAIR_PICK) == (
            'box_b', '+Y', '', 'box_a', '-Z', '')

    def test_single_component_leaves_tab_blank(self):
        _require_api()
        assert seed_width_mate_from_selection(SINGLE_PICK) == (
            'box_b', '+Y', '', '', '', '')


class TestPreselect:
    def test_four_face_non_first_on_direct_open(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, FOUR_FACE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == FOUR_FACE_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_four_face_non_first_via_ctrl_k(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, FOUR_FACE_PICK)
        dialog = _open_via_ctrl_k(window, qapp, monkeypatch)
        try:
            assert dialog is not None
            assert _dialog_roles(dialog) == FOUR_FACE_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_two_face_pair_seeds_first_faces(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, PAIR_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == PAIR_ROLES
        finally:
            _teardown(dialog)

    def test_single_component_seeds_slot(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, SINGLE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == SINGLE_ROLES
            assert dialog._slot.currentData() == 'box_b'
            assert dialog._slot_face_1.currentData() == '+Y'
        finally:
            _teardown(dialog)

    def test_empty_selection_keeps_defaults(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, ())
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == DEFAULT_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)


class TestLiveDialog:
    def test_same_face_keeps_ok_off(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            dialog._slot_face_2.setCurrentIndex(
                _combo_index(dialog._slot_face_2, '-X'))
            _settle(qapp)
            assert dialog._note.text()
            assert SLOT_FACES in dialog._error
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)


class TestCancel:
    def test_cancel_writes_nothing(self, window, qapp, tmp_path):
        _require_api()
        dest, source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            dialog._cancel.click()
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert source in before
        finally:
            _teardown(dialog)

    def test_escape_writes_nothing(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
        finally:
            _teardown(dialog)


class TestFirstShow:
    def test_empty_note_does_not_overlap_buttons(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note_scroll is not None
            _assert_note_button_gap(dialog)
        finally:
            _teardown(dialog)


class TestOnScreen:
    """26 px / DPI 144 / 533×533: live notes keep the frame on screen."""

    def _refusal_strings(self):
        settled = not_settled_message(
            'box_a', '-X', '+X', 'box_b', '-X', '+X')
        plane = not_written_message(
            KERNEL_ONE_PLANE, inst_a='box_a', face_a1='-X', face_a2='+X')
        rolled = unchanged_message(
            KERNEL_ONE_PLANE, inst_a='box_a', face_a1='-X', face_a2='+X')
        parallel = not_written_message(
            KERNEL_NOT_PARALLEL, inst_a='box_a', face_a1='-X', face_a2='+Y')
        return (
            ('live SAME_PART', SAME_PART, 'live_same_part'),
            ('live SLOT_FACES', SLOT_FACES, 'live_slot'),
            ('live TAB_FACES', TAB_FACES, 'live_tab'),
            ('apply NOT_SETTLED', settled, 'apply'),
            ('apply NOT_WRITTEN_PLANE', plane, 'apply'),
            ('apply UNCHANGED_PLANE', rolled, 'apply'),
            ('apply NOT_WRITTEN_PARALLEL', parallel, 'apply'),
        )

    def _show_refusal(self, dialog, qapp, kind, text):
        if kind == 'live_same_part':
            dialog._tab.setCurrentIndex(dialog._slot.currentIndex())
        elif kind == 'live_slot':
            dialog._tab.setCurrentIndex(
                1 if dialog._slot.currentIndex() == 0 else 0)
            dialog._slot_face_2.setCurrentIndex(
                _combo_index(dialog._slot_face_2, '-X'))
            dialog._slot_face_1.setCurrentIndex(
                _combo_index(dialog._slot_face_1, '-X'))
        elif kind == 'live_tab':
            dialog._tab.setCurrentIndex(
                1 if dialog._slot.currentIndex() == 0 else 0)
            dialog._slot_face_1.setCurrentIndex(
                _combo_index(dialog._slot_face_1, '-X'))
            dialog._slot_face_2.setCurrentIndex(
                _combo_index(dialog._slot_face_2, '+X'))
            dialog._tab_face_1.setCurrentIndex(
                _combo_index(dialog._tab_face_1, '-X'))
            dialog._tab_face_2.setCurrentIndex(
                _combo_index(dialog._tab_face_2, '-X'))
        else:
            dialog._tab.setCurrentIndex(
                1 if dialog._slot.currentIndex() == 0 else 0)
            dialog._slot_face_1.setCurrentIndex(
                _combo_index(dialog._slot_face_1, '-X'))
            dialog._slot_face_2.setCurrentIndex(
                _combo_index(dialog._slot_face_2, '+X'))
            dialog.set_status(text)
        _settle(qapp, 8)

    def _trigger_notes(self, window, qapp, tmp_path):
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _chrome(qapp, '26px')
        available = None
        for label, text, kind in self._refusal_strings():
            dialog = _open_dialog(window, qapp)
            try:
                _settle(qapp, 8)
                available = dialog.screen().availableGeometry()
                assert (available.width(), available.height()) == (533, 533), (
                    f'expected 533x533 available at DPI 144, got '
                    f'{available.width()}x{available.height()}')
                _park_at_bottom(dialog)
                _settle(qapp, 4)
                _assert_note_button_gap(dialog)
                self._show_refusal(dialog, qapp, kind, text)
                _park_at_bottom(dialog)
                _settle(qapp, 4)
                shown = dialog._error or (dialog._note.text() if dialog._note is not None else '')
                assert text in shown, (label, shown)
                _assert_plain_copy(shown)
                _assert_on_screen(dialog)
                _assert_note_readable(dialog)
                _assert_note_button_gap(dialog)
                assert dialog._ok.isVisible()
                assert dialog._cancel.isVisible()
                frame = dialog.frameGeometry()
                assert frame.y() + frame.height() <= available.y() + available.height()
            finally:
                _teardown(dialog)

    def test_notes_stay_inside_available_box(self, window, qapp, tmp_path,
                                             request):
        _require_api()
        if _process_dpi() != 144 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, dejavu=False)
            return
        self._trigger_notes(window, qapp, tmp_path)

    def test_notes_stay_inside_available_dejavu(self, window, qapp, tmp_path,
                                                request):
        _require_api()
        if _process_dpi() != 144 or not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, dejavu=True)
            return
        self._trigger_notes(window, qapp, tmp_path)
