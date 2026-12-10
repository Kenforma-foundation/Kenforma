"""
tests/test_ui_l39_symmetric_mate.py
===================================
Ctrl+K Symmetric Mate… — discovery, emit, seed, live refusals, typography.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS. DPI 144 and
DejaVu-only cells relaunch this file's own node in a subprocess.
No display marker.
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
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_symmetric_mate import (  # noqa: E402
        ASSEMBLY_ONLY,
        KEY,
        KEYWORDS,
        NEED_THREE_PARTS,
        NOT_SETTLED,
        NOT_WRITTEN,
        PLANE_PART,
        SAME_PART,
        TITLE,
        UNCHANGED,
        apply_symmetric_mate_to_window,
        bind_symmetric_mate,
        format_symmetric_mate_call,
        next_symmetric_name,
        not_settled_message,
        not_written_message,
        plan_symmetric_mate,
        seed_symmetric_mate_from_selection,
        symmetric_mate_command_enabled,
        symmetric_mate_disabled_reason,
        unchanged_message,
        validate_symmetric_mate,
    )
    from kenforma.ui.product_symmetric_mate_dialog import (  # noqa: E402
        SymmetricMateDialog,
    )
    _API = True
except ImportError:
    _API = False
    ASSEMBLY_ONLY = (
        'Symmetric Mate works on an assembly. Open an assembly document first.')
    KEY = 'symmetric_mate'
    KEYWORDS = ()
    NEED_THREE_PARTS = 'Symmetric Mate needs three components'
    NOT_SETTLED = 'The symmetric mate did not settle.'
    NOT_WRITTEN = 'The mate was not added: {error}. Nothing was written.'
    PLANE_PART = 'The plane must be on a third component.'
    SAME_PART = 'The first and second faces must be on different components.'
    TITLE = 'Symmetric Mate…'
    UNCHANGED = 'The mate was not added: {error}. The edit was rolled back.'
    apply_symmetric_mate_to_window = None
    bind_symmetric_mate = None
    format_symmetric_mate_call = None
    next_symmetric_name = None
    not_settled_message = None
    not_written_message = None
    plan_symmetric_mate = None
    seed_symmetric_mate_from_selection = None
    symmetric_mate_command_enabled = None
    symmetric_mate_disabled_reason = None
    unchanged_message = None
    validate_symmetric_mate = None
    SymmetricMateDialog = None


REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_symmetric_mate_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_69_symmetric_mate'
SYMMETRIC_CALL = (
    "asm.mate_symmetric(box_a.face('+X'), box_b.face('+X'), "
    "box_c.face('+X'), name='symmetric')"
)
KERNEL_PLANE_THIRD = (
    'Assembly.mate_symmetric: the plane must be on a third instance, '
    'not on face_a or face_b.'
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
    assert _API, 'Symmetric Mate command modules are missing on this pin'


def _assembly_body(*, host='asm', parts=3):
    lines = [
        f"{host} = Assembly(",
        "    name='three_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
        f"box_a = {host}.insert('box.kenforma', name='box_a')",
        "box_a.fixed()",
    ]
    if parts >= 2:
        lines.append(f"box_b = {host}.insert('box.kenforma', name='box_b')")
        lines.append('box_b.translate(15.0 * mm, 0.0 * mm, 80.0 * mm)')
    if parts >= 3:
        lines.append(f"box_c = {host}.insert('box.kenforma', name='box_c')")
        lines.append('box_c.translate(-30.0 * mm, 0.0 * mm, 160.0 * mm)')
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
    dest = folder / 'three_box.kenforma'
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
    dialog = SymmetricMateDialog(parent=window, window=window)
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
    return ('box_a', '+X', 'box_b', '+X', 'box_c', '+X')


THREE_FACE_PICK = (
    ('box_c', '+Y'), ('box_b', '-Y'), ('box_c', '-Z'), ('box_a', '+Z'),
)
THREE_FACE_ROLES = ('box_c', '+Y', 'box_b', '-Y', 'box_a', '+Z')
PAIR_PICK = (('box_c', '+Y'), ('box_a', '-Z'))
PAIR_ROLES = ('box_c', '+Y', 'box_a', '-Z', 'box_b', '+X')
SINGLE_PICK = (('box_b', '+Y'),)
SINGLE_ROLES = ('box_b', '+Y', 'box_a', '+X', 'box_c', '+X')
DEFAULT_ROLES = ('box_a', '+X', 'box_b', '+X', 'box_c', '+X')
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-216</cachedir>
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
    body = '' if text is None else str(text)
    assert 'asm.mate_symmetric' not in body
    assert 'mate_symmetric(' not in body
    assert 'Assembly.mate_symmetric' not in body
    assert 'face_a' not in body and 'face_b' not in body
    assert '..' not in body
    assert 'reopen' not in body.lower()


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _button_box(dialog):
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    return box


def _assert_buttons_clear_of_body(dialog):
    """Button rect ∩ every form row and the note scroller is empty."""
    box_r = _mapped_rect(_button_box(dialog), dialog)
    for combo in dialog._combos:
        combo_r = _mapped_rect(combo, dialog)
        assert box_r.intersected(combo_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap row {combo_r.getRect()}')
    body = getattr(dialog, '_body_scroll', None) or getattr(dialog, '_body', None)
    if body is not None:
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap body {body_r.getRect()}')
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and int(scroll.height()) > 1:
        note_r = _mapped_rect(scroll, dialog)
        assert box_r.intersected(note_r).isEmpty(), (
            f'buttons {box_r.getRect()} overlap note {note_r.getRect()}')


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert available.contains(frame), (frame.getRect(), available.getRect())
    box = _button_box(dialog)
    top = box.mapToGlobal(box.rect().topLeft())
    assert available.contains(QRect(top, box.size())), (
        f'OK/Cancel at {top.x(), top.y(), box.width(), box.height()} '
        f'past available {available.getRect()}')
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size()))
        assert widget.isVisible()


def _note_hfw(dialog) -> int:
    note = dialog._note
    width = max(int(note.width()), 1)
    return int(note.heightForWidth(width) or 0)


def _assert_note_reaches_hfw(dialog):
    """The note label reaches hfw, or the scroll content does; never clamped."""
    note = dialog._note
    assert note is not None and note.text(), 'expected a refusal note'
    hfw = _note_hfw(dialog)
    label_h = int(note.height())
    scroll = getattr(dialog, '_note_scroll', None)
    assert scroll is not None, 'note must sit in a scroll area'
    inner = scroll.widget()
    content_h = 0
    if inner is not None:
        content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert label_h >= hfw or content_h >= hfw, (
        f'note height {label_h} < hfw {hfw}; scroll content {content_h}; '
        f'text={note.text()!r}')
    assert int(note.maximumHeight()) >= hfw, (
        f'note label clamped to maximumHeight={note.maximumHeight()} '
        f'(hfw={hfw})')
    available = dialog.screen().availableGeometry()
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert available.contains(QRect(top, scroll.size())), (
        f'note scroller {(top.x(), top.y(), scroll.width(), scroll.height())} '
        f'not on screen {available.getRect()}')


def _park_at_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dy:
        dialog.move(dialog.x(), dialog.y() + dy)
    _settle(qapp, 4)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 240):
    env = os.environ.copy()
    if dpi is None:
        env.pop('QT_FONT_DPI', None)
    else:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['KENFORMA_L39_216_CHILD'] = '1'
    if dejavu:
        conf = Path('/tmp/l39-216-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-216').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def _child() -> bool:
    return os.environ.get('KENFORMA_L39_216_CHILD') == '1'


def _open_via_ctrl_k(window, qapp, monkeypatch):
    _require_api()
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    trigger = bind_symmetric_mate(window)
    dialog = trigger()
    _settle(qapp)
    return dialog


def _refusal_strings():
    return (
        SAME_PART,
        PLANE_PART,
        not_settled_message('box_a', '+X', 'box_b', '+X', 'box_c', '+X'),
        not_written_message(KERNEL_PLANE_THIRD),
        unchanged_message(KERNEL_PLANE_THIRD),
        NEED_THREE_PARTS,
    )


def _set(combo, value):
    combo.setCurrentIndex(_combo_index(combo, value))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-symmetric-mate.ini'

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
        assert TITLE == 'Symmetric Mate…'
        assert KEY == 'symmetric_mate'
        assert 'symmetric mate' in KEYWORDS
        assert 'mirror' in KEYWORDS
        assert ASSEMBLY_ONLY and NEED_THREE_PARTS and SAME_PART and PLANE_PART

    def test_next_name_increments(self):
        _require_api()
        empty = 'asm = Assembly(name="a", units=UnitSystem("mm", "degree"))\n'
        assert next_symmetric_name(empty) == 'symmetric'
        taken = empty + (
            "asm.mate_symmetric(a.face('+X'), b.face('+X'), "
            "c.face('+X'), name='symmetric')\n")
        assert next_symmetric_name(taken) == 'symmetric_2'

    def test_apply_copy_is_plain_sentences(self):
        _require_api()
        assert not_written_message(KERNEL_PLANE_THIRD) == (
            'The mate was not added: the plane must be on a third '
            'component, not on the first face or the second face. '
            'Nothing was written.')
        _assert_plain_copy(not_written_message(KERNEL_PLANE_THIRD))
        _assert_plain_copy(unchanged_message(KERNEL_PLANE_THIRD))
        assert '..' not in not_written_message(KERNEL_PLANE_THIRD)
        assert '..' not in unchanged_message(KERNEL_PLANE_THIRD)
        assert unchanged_message(KERNEL_PLANE_THIRD).endswith(
            'The edit was rolled back.')
        for text in (SAME_PART, PLANE_PART, NEED_THREE_PARTS, ASSEMBLY_ONLY,
                     not_settled_message(
                         'box_a', '+X', 'box_b', '+X', 'box_c', '+X')):
            _assert_plain_copy(text)


class TestValidate:
    def test_same_component_is_refused(self):
        _require_api()
        assert validate_symmetric_mate(
            inst_a='box_a', inst_b='box_a', inst_p='box_c') == SAME_PART

    def test_plane_on_first_or_second_is_refused(self):
        _require_api()
        assert validate_symmetric_mate(
            inst_a='box_a', inst_b='box_b', inst_p='box_a') == PLANE_PART
        assert validate_symmetric_mate(
            inst_a='box_a', inst_b='box_b', inst_p='box_b') == PLANE_PART

    def test_three_components_are_ok(self):
        _require_api()
        assert validate_symmetric_mate(
            inst_a='box_a', inst_b='box_b', inst_p='box_c') == ''


class TestEmit:
    def test_default_call(self):
        _require_api()
        assert format_symmetric_mate_call(
            'box_a', '+X', 'box_b', '+X', 'box_c', '+X', 'symmetric',
            host='asm') == SYMMETRIC_CALL

    def test_plan_appends_the_call(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path)
        edit = plan_symmetric_mate(
            source, 'box_a', '+X', 'box_b', '+X', 'box_c', '+X')
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text) == SYMMETRIC_CALL

    def test_plan_refuses_with_two_parts(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path, parts=2)
        refused = plan_symmetric_mate(
            source, 'box_a', '+X', 'box_b', '+X', 'box_c', '+X')
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_THREE_PARTS

    def test_emitted_mate_settles(self, tmp_path):
        _require_api()
        _dest, source = _write_stack(tmp_path)
        edit = plan_symmetric_mate(
            source, 'box_a', '+X', 'box_b', '+X', 'box_c', '+X')
        folder = tmp_path / 'asm'
        result = KenformaRunner().run_source(
            edit.text, str(folder / 'three_box.kenforma'))
        assert result.success, list(result.errors or [])
        from kenforma.ui.product_symmetric_mate import symmetric_did_not_settle
        assert symmetric_did_not_settle(result, 'symmetric') is False


class TestDiscovery:
    def test_one_symmetric_mate_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY]
        assert len(rows) == 1, 'Symmetric Mate command is missing on this pin'
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.origin.endswith('.cmd_69_symmetric_mate')
        assert cmd.spec.enabled is symmetric_mate_command_enabled
        assert cmd.disabled_reason is symmetric_mate_disabled_reason
        assert cmd.bind is bind_symmetric_mate
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('symmetric mate', specs)]
        assert keys.count(KEY) == 1
        hits = [item.key for item in filter_commands('mirror', specs)]
        assert KEY in hits

    def test_disabled_in_a_part_window(self):
        _require_api()
        part_window = SimpleNamespace(
            _file_path='box.kenforma',
            _mate_result=None,
            _editor=SimpleNamespace(text=lambda: 'part = Part(name="box")\n'),
            _last_part=object(),
        )
        assert symmetric_mate_disabled_reason(part_window) == ASSEMBLY_ONLY
        assert symmetric_mate_command_enabled(part_window) is False

    def test_disabled_with_two_components(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path, parts=2)
        _load_assembly(window, qapp, dest)
        assert symmetric_mate_disabled_reason(window) == NEED_THREE_PARTS
        dest3, _source3 = _write_stack(tmp_path / 'three')
        _load_assembly(window, qapp, dest3)
        assert symmetric_mate_disabled_reason(window) == ''


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        _require_api()
        base_key = 'kenforma.ui.product_clear_dialog_base'
        saved = {key: sys.modules[key] for key in (base_key, DIALOG)
                 if key in sys.modules}
        sys.modules.pop(base_key, None)
        sys.modules.pop(DIALOG, None)
        try:
            trigger = bind_symmetric_mate(SimpleNamespace())
            assert callable(trigger)
            assert base_key not in sys.modules
            assert DIALOG not in sys.modules
        finally:
            sys.modules.update(saved)


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window, qapp, tmp_path):
        _require_api()
        dest, source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        edit = apply_symmetric_mate_to_window(window, _selection())
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(window._editor.text()) == SYMMETRIC_CALL
        assert len(writes) == 1
        assert source in before

    def test_ok_click_writes_once(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            dialog._ok.click()
            _settle(qapp, 8)
            assert _last_stmt(window._editor.text()) == SYMMETRIC_CALL
            assert len(writes) == 1
        finally:
            _teardown(dialog)

    def test_plane_on_second_refuses_with_zero_writes(
            self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        refused = apply_symmetric_mate_to_window(
            window, ('box_a', '+X', 'box_b', '+X', 'box_b', '+X'))
        assert isinstance(refused, Refusal)
        assert writes == []
        assert window._editor.text() == before


class TestSeed:
    def test_three_instance_pick_order(self):
        _require_api()
        assert seed_symmetric_mate_from_selection(
            THREE_FACE_PICK) == THREE_FACE_ROLES

    def test_pair_leaves_plane_blank(self):
        _require_api()
        assert seed_symmetric_mate_from_selection(PAIR_PICK) == (
            'box_c', '+Y', 'box_a', '-Z', '', '')

    def test_empty_is_none(self):
        _require_api()
        assert seed_symmetric_mate_from_selection(()) is None
        assert seed_symmetric_mate_from_selection(None) is None


class TestPreselect:
    """Seeds from the real window.selection, not the last-pick helpers."""

    def test_non_first_pick_on_direct_open(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, THREE_FACE_PICK)
        assert list(window.selection) == list(THREE_FACE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == THREE_FACE_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_non_first_pick_via_ctrl_k(
            self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, THREE_FACE_PICK)
        dialog = _open_via_ctrl_k(window, qapp, monkeypatch)
        try:
            assert dialog is not None
            assert _dialog_roles(dialog) == THREE_FACE_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_pair_fills_plane_with_a_third_component(
            self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, PAIR_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == PAIR_ROLES
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_single_pick_seeds_first(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        _preselect(window, SINGLE_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == SINGLE_ROLES
            assert dialog._ok.isEnabled()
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
    def test_same_component_keeps_ok_off(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            _set(dialog._second, 'box_a')
            _settle(qapp)
            assert dialog._note.text()
            assert SAME_PART in strip(dialog._note.text())
            assert dialog._ok.isEnabled() is False
            _assert_plain_copy(dialog._note.text())
            _set(dialog._second, 'box_b')
            _settle(qapp)
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)

    def test_plane_on_first_keeps_ok_off(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            _set(dialog._plane, 'box_a')
            _settle(qapp)
            assert PLANE_PART in strip(dialog._note.text())
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)

    def test_mnemonics_are_unique(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            keys = []
            buddies = 0
            for label in dialog.findChildren(QLabel):
                if label.buddy() is None:
                    continue
                buddies += 1
                seq = QKeySequence.mnemonic(label.text())
                assert not seq.isEmpty(), label.text()
                keys.append(seq.toString())
            for button in (dialog._ok, dialog._cancel):
                seq = QKeySequence.mnemonic(button.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert buddies == 6
            assert len(keys) == len(set(keys)), keys
        finally:
            _teardown(dialog)


class TestCancel:
    def test_cancel_writes_nothing(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            dialog._cancel.click()
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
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


def strip(text: str) -> str:
    return (text or '').replace('\u200b', '')


def _live_vs_fresh(window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size(), ''
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open_dialog(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_26[0], (
            f'after 13 -> 26 px Symmetric Mate is {dialog.size()}; '
            f'a fresh 26 px open is {fresh_26[0]}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13[0], (
            f'after 13 -> 26 -> 13 px Symmetric Mate is {dialog.size()}; '
            f'a fresh 13 px open is {fresh_13[0]}')
    finally:
        _teardown(dialog)


class TestTypography:
    """1400x900 application QSS, real main window, both font sets."""

    def test_live_13_26_13_matches_fresh_box_fonts(
            self, window, qapp, tmp_path):
        _require_api()
        if _dejavu():
            pytest.skip('box-font cell')
        _live_vs_fresh(window, qapp, tmp_path)

    def test_live_13_26_13_matches_fresh_dejavu(
            self, window, qapp, tmp_path, request):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dejavu=True)
            return
        _live_vs_fresh(window, qapp, tmp_path)

    def test_empty_note_does_not_overlap_buttons(self, window, qapp, tmp_path):
        _require_api()
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note_scroll is not None
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


def _on_533(window, qapp, tmp_path, monkeypatch, *, live_grow: bool):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _chrome(qapp, '13px' if live_grow else '26px')
    dialog = _open_dialog(window, qapp)
    try:
        _settle(qapp, 8)
        if live_grow:
            _chrome(qapp, '26px')
            _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _assert_frame_and_buttons_on_screen(dialog)
        _assert_buttons_clear_of_body(dialog)
        _park_at_bottom(dialog, qapp)
        live = (
            (lambda: _set(dialog._second, dialog._first.currentData()),
             SAME_PART),
            (lambda: (_set(dialog._second, 'box_b'),
                      _set(dialog._plane, dialog._first.currentData())),
             PLANE_PART),
        )
        for trigger, text in live:
            trigger()
            _settle(qapp, 8)
            assert dialog._ok.isEnabled() is False
            assert text in strip(dialog._note.text())
            _assert_plain_copy(strip(dialog._note.text()))
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
        _set(dialog._first, 'box_a')
        _set(dialog._second, 'box_b')
        _set(dialog._plane, 'box_c')
        _settle(qapp, 4)
        for text in _refusal_strings():
            dialog.set_status(text)
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_plain_copy(strip(dialog._note.text()))
            _assert_note_reaches_hfw(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)
    finally:
        _teardown(dialog)


class TestOnScreen:
    """26 px / DPI 144 / 533x533, frame parked at the bottom edge."""

    def test_notes_on_533_box_fonts(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=False)

    def test_notes_on_533_dejavu(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=False)

    def test_live_grow_on_533_box_fonts(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=True)

    def test_live_grow_on_533_dejavu(
            self, window, qapp, tmp_path, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, tmp_path, monkeypatch, live_grow=True)


class TestSettleGate:
    def test_residual_over_limit_does_not_settle(self):
        _require_api()
        from kenforma.ui.product_symmetric_mate import symmetric_did_not_settle

        def result(converged, residuals):
            return SimpleNamespace(assembly_solve_result=SimpleNamespace(
                converged=converged, residuals=residuals))

        assert symmetric_did_not_settle(
            result(True, {'symmetric': 0.0}), 'symmetric') is False
        assert symmetric_did_not_settle(
            result(True, {'symmetric': 1e-3}), 'symmetric') is True
        assert symmetric_did_not_settle(
            result(False, {'symmetric': 0.0}), 'symmetric') is True
        assert symmetric_did_not_settle(
            result(True, {'other': 0.0}), 'symmetric') is True

    def test_preflight_reports_a_missing_component(self, tmp_path):
        _require_api()
        from kenforma.ui.product_symmetric_mate import preflight_symmetric_mate
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        assert preflight_symmetric_mate(
            assembly, 'box_a', '+X', 'box_b', '+X', 'box_c', '+X',
            'symmetric') == ''
        assert preflight_symmetric_mate(
            assembly, 'box_a', '+X', 'box_b', '+X', 'box_z', '+X',
            'symmetric') != ''
        assert len(assembly._mates) == 0
