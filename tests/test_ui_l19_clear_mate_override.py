"""
tests/test_ui_l19_clear_mate_override.py
=======================================
Ctrl+K Clear Mate Override… — discovery, emit, shared ComboClearDialog.

Always-append ``Assembly.clear_mate_override`` at end of script.
Qt-free pins run without a display. Real-window e2e uses Ctrl+K / OK /
Ctrl+Z. Screenshots land under ``tmp_path``.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.configuration import is_config_id_key, mate_config_key
from kenforma.geometry.disk_cache import clear_cache
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands, spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_clear_mate_override import (
    ASSEMBLY_ONLY,
    CTX,
    GROUP,
    KEY_CLEAR_MATE_OVERRIDE,
    KEYWORDS,
    NEED_NAMED_MATE,
    NEED_OVERRIDE,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    added_line_message,
    apply_clear_mate_override,
    apply_clear_mate_override_to_window,
    clear_mate_override_command_enabled,
    clear_mate_override_disabled_reason,
    configuration_combo_rows,
    emit_clear_mate_override_call,
    override_combo_rows,
    plan_clear_mate_override,
    unchanged_message,
    verify_failed_message,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack
from kenforma.units import mm


UI = Path('kenforma/ui')
CMD_50 = UI / 'product_commands' / 'cmd_50_clear_mate_override.py'
ADAPTER = UI / 'product_clear_mate_override.py'
RUNNER_SEAM_ERROR = 'Execution error: l19 mate boom'
GAP_OFFSET_ROW = 'gap — offset = 2 mm'

_PART_BLOCK = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

INSERTS_BLOCK = """block_1 = assembly.insert('block.kenforma', name='block_1')
block_1.fixed()
block_2 = assembly.insert('block.kenforma', name='block_2')
block_2.translate(11.0 * mm, 0.0 * mm, 0.0 * mm)
"""
GAP_BLOCK = """assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='gap',
)
"""
TILT_BLOCK = """assembly.mate_angle(
    block_1.face('+Z'),
    block_2.face('+Z'),
    45 * degree,
    name='tilt',
)
"""
CFG_BLOCK = "assembly.add_configuration('Light')\n"
OVERRIDE_BLOCK = (
    "assembly.set_mate_override('Light', 'gap', 'offset', 2 * mm)\n"
)
HEAVY = (
    "assembly.add_configuration('Heavy')\n"
    "assembly.set_mate_override('Heavy', 'tilt', 'angle', 30 * degree)\n"
)
TILT_ROW = 'tilt — angle = 30 degree'
LONG_MATE = 'VeryLongChamberIdentificationGapDistance'
LONG_GAP_BLOCK = f"""assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='{LONG_MATE}',
)
"""
LONG_OVERRIDE = (
    f"assembly.set_mate_override('Light', '{LONG_MATE}', 'offset', 2 * mm)\n"
)
UNNAMED_GAP_BLOCK = """gap = assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
)
"""
NAMED_GAP_BLOCK = """gap = assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='gap',
)
"""
UNNAMED_OVERRIDE = "assembly.set_mate_override('Light', gap, 'offset', 2 * mm)\n"


def _src_body(tmp_path, body, *, host='assembly', lu='mm', au='degree') -> str:
    (tmp_path / 'block.kenforma').write_text(_PART_BLOCK, encoding='utf-8')
    units = 'from kenforma.units import UnitSystem, degree, mm'
    return (
        "from kenforma.assembly import Assembly\n"
        f"{units}\n"
        "\n"
        f"{host} = Assembly(\n"
        "    name='stack',\n"
        f"    units=UnitSystem({lu!r}, {au!r}),\n"
        f"    base_path={str(tmp_path)!r},\n"
        ")\n"
        + body.replace('assembly.', f'{host}.')
    )


def _override_source(tmp_path, extra='', *, host='assembly') -> str:
    body = INSERTS_BLOCK + GAP_BLOCK + TILT_BLOCK + CFG_BLOCK + OVERRIDE_BLOCK + extra
    return _src_body(tmp_path, body, host=host)


def _bare_source(tmp_path) -> str:
    return _src_body(tmp_path, INSERTS_BLOCK + GAP_BLOCK + CFG_BLOCK)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


def _ok_result(*, assembly=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=None,
        assembly=assembly,
        errors=list(errors),
    )


def _empty_cache(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    clear_cache(root)
    return root


def _append_line(source: str) -> int:
    body = source if source.endswith('\n') else source + '\n'
    return body.count('\n') + 1


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    return raw[2:] if raw.startswith('✗ ') else raw


def _teardown(dialog, window=None) -> None:
    """Close and delete ``dialog`` without leaving the window a stale focus.

    ``KenformaMainWindow`` remembers the last focused widget for Undo
    (``_undo_focus_widget``). The base's OK/Cancel are C++-created
    ``QDialogButtonBox`` buttons, so sip does not see them die: hand
    focus back to the editor *before* the dialog is deleted, or the next
    ``_refresh_undo_redo_actions`` calls into freed memory.
    """
    if dialog is None:
        return
    if window is not None:
        try:
            dialog.hide()
            from ._ui_window import focus_for_keys
            focus_for_keys(window, window._editor)
        except (AssertionError, RuntimeError, AttributeError):
            pass
        if getattr(window, '_clear_mate_override_dialog', None) is dialog:
            window._clear_mate_override_dialog = None
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _dispose_live_window(window) -> None:
    """Close, then destroy a ``_live_window`` here, not in a later GC pass.

    The test wraps ``_replace_feature_source`` / ``load_assembly`` in
    closures that keep the window in a reference cycle. Left to the
    cyclic GC, the C++ window is destroyed at an arbitrary point in a
    later test's setup or teardown (seen as a segfault in
    ``runtestprotocol``). Delete it now and flush the deferred delete.
    """
    import gc
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    from tests._ui_window import closing

    if window is None:
        return
    window._dirty = False
    closing(window)
    for name in ('_replace_feature_source',):
        window.__dict__.pop(name, None)
    viewport = getattr(window, '_viewport', None)
    if viewport is not None:
        viewport.__dict__.pop('load_assembly', None)
    try:
        window.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.processEvents()
    gc.collect()


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _click_combo_row(combo, index, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    combo.setFocus()
    _pump(qapp, 2)
    combo.showPopup()
    view = None
    for _ in range(24):
        qapp.processEvents()
        view = combo.view()
        if view is not None and view.isVisible():
            break
    assert view is not None and view.isVisible(), 'combo popup did not open'
    model_index = combo.model().index(index, combo.modelColumn())
    view.scrollTo(model_index)
    _pump(qapp, 2)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view.visualRect(model_index).center(),
    )
    _pump(qapp, 6)
    assert combo.currentIndex() == index


def _patch_exec_show(monkeypatch):
    from PyQt6.QtWidgets import QDialog

    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])


def _open_product_dialog(window, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._ui_window import focus_for_keys, present_active

    present_active(window)
    focus_for_keys(window, window._editor)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear mate override')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp, 20)
    dlg = getattr(window, '_clear_mate_override_dialog', None)
    assert isinstance(dlg, ComboClearDialog)
    return dlg


def _load_assembly_source(window, qapp, source):
    window._editor.setText(source)
    window._dirty = False
    window._run_now_after_edit()
    window.resize(1200, 800)
    window.show()
    _pump(qapp)


def _dejavu_12px_or_skip():
    from PyQt6.QtGui import QFont, QFontDatabase, QFontInfo

    try:
        families = set(QFontDatabase.families())
    except TypeError:
        families = set(QFontDatabase().families())
    if 'DejaVu Sans' not in families:
        pytest.skip('DejaVu Sans is not installed')
    font = QFont('DejaVu Sans')
    font.setPixelSize(12)
    if QFontInfo(font).family() != 'DejaVu Sans':
        pytest.skip('DejaVu Sans is not installed')
    assert font.pixelSize() == 12
    return font


def _module_level_import_from(path: Path, module: str) -> list:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == module:
            found.append(ast.dump(node))
    return found


def _defined_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def _qdialog_subclasses(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for base in node.bases:
            text = ast.unparse(base) if hasattr(ast, 'unparse') else getattr(base, 'id', '')
            if 'QDialog' in str(text):
                found.append(node.name)
    return found


class ClearHost:
    def __init__(self, source: str, assembly):
        self._source = source
        self._assembly = assembly
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self.gone_to = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
            go_to_line=lambda n: setattr(self, 'gone_to', n),
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            messages=[],
            show_error=lambda m: self._statusbar.errors.append(m),
            show_message=lambda m, error=False: self._statusbar.messages.append(m),
        )
        self._mate_result = SimpleNamespace(assembly=assembly)
        self._last_part = None
        self._file_path = None
        self._dirty = False

    def _update_title(self):
        return None

    def _feature_source_undo(self):
        return self.stack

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
        if self.fail_rebuild:
            raise RuntimeError(RUNNER_SEAM_ERROR)
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.assembly is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._assembly = result.assembly
        self._mate_result = result

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._assembly = _run(self._source)
        self._mate_result = SimpleNamespace(assembly=self._assembly)
        return command


@pytest.fixture
def qapp():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(tmp_path / 'l19.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        _dispose_live_window(built)


def _live_window(qapp, tmp_path, monkeypatch, *, real_load=True):
    from PyQt6.QtCore import QSettings
    import kenforma.ui.runner as kur
    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import without_gl

    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'p.ini'), QSettings.Format.IniFormat))
    with without_gl():
        window = KenformaMainWindow()
    window._auto_run_cb.setChecked(False)
    counts = {'runs': 0, 'writes': 0, 'loads': 0}
    real_run = kur.run_editor_buffer

    def run(*a, **k):
        counts['runs'] += 1
        return real_run(*a, **k)
    monkeypatch.setattr(kur, 'run_editor_buffer', run)
    real_write = window._replace_feature_source

    def write(*a, **k):
        counts['writes'] += 1
        return real_write(*a, **k)
    window._replace_feature_source = write
    rl = window._viewport.load_assembly

    def load(*a, **k):
        counts['loads'] += 1
        return rl(*a, **k) if real_load else None
    window._viewport.load_assembly = load
    return window, counts


class TestLiterals:
    def test_spec_constants(self):
        assert KEY_CLEAR_MATE_OVERRIDE == 'clear_mate_override'
        assert TITLE == 'Clear Mate Override…'
        assert KEYWORDS == (
            'clear mate override', 'remove override', 'delete override',
            'mate override', 'reset mate',
        )
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert ASSEMBLY_ONLY == (
            'Clear Mate Override works on an assembly. Open an assembly document first.')
        assert NEED_OVERRIDE == (
            'No configuration overrides a mate value. Override one first '
            '(Ctrl+K Configure Mate…).')
        assert 'dialog' not in NEED_OVERRIDE.lower()
        assert NEED_NAMED_MATE == (
            'This override is on an unnamed mate. Give the mate a name= in '
            'the script, then reopen Clear Mate Override…')
        assert NEED_NAMED_MATE.endswith('then reopen Clear Mate Override…')
        assert VERIFY_FAILED == (
            'The override is still set after {line!r} at line {lineno}. The '
            'edit was rolled back. Delete the override line by hand in the '
            'editor, or press OK to try again.')
        assert UNCHANGED == (
            'The override was not cleared: {error} (line {lineno}). Fix that '
            'line, then press OK again.')
        assert OK_TOOLTIP == 'Clear the selected override and rebuild.'
        assert OBJECT_NAME == 'clearMateOverrideDialog'
        assert emit_clear_mate_override_call(
            'asm', 'Light', 'gap', 'offset') == (
            "asm.clear_mate_override('Light', 'gap', 'offset')")
        assert emit_clear_mate_override_call('asm', 'Light', 'gap') == (
            "asm.clear_mate_override('Light', 'gap')")
        line = "asm.clear_mate_override('Light', 'gap', 'offset')"
        assert added_line_message(line, 31) == (
            "Added asm.clear_mate_override('Light', 'gap', 'offset') at line 31.")
        assert verify_failed_message(line, 31) == VERIFY_FAILED.format(
            line=line, lineno=31)
        assert unchanged_message('boom', 31) == UNCHANGED.format(
            error='boom', lineno=31)


class TestDiscovery:
    def test_exactly_one_clear_mate_override_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'clear_mate_override']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == GROUP
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_50_clear_mate_override')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('remove override', specs)[0].key == KEY_CLEAR_MATE_OVERRIDE
        assert filter_commands('delete override', specs)[0].key == KEY_CLEAR_MATE_OVERRIDE
        assert filter_commands('clear mate override', specs)[0].title == TITLE


class TestGreyRows:
    def test_assembly_only_need_override_and_ready(self, tmp_path):
        ready_src = _override_source(tmp_path)
        ready_asm = _run(ready_src)
        bare_asm = _run(_bare_source(tmp_path))
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None, _file_path=None)
        part = SimpleNamespace(
            _mate_result=None, _last_part=object(), _file_path=None)
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(), _file_path='sheet.kendraw')
        bare = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=bare_asm),
            _last_part=None, _file_path=None)
        assert clear_mate_override_disabled_reason(None) == ASSEMBLY_ONLY
        assert clear_mate_override_disabled_reason(part) == ASSEMBLY_ONLY
        assert clear_mate_override_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert clear_mate_override_disabled_reason(bare) == NEED_OVERRIDE
        assert clear_mate_override_command_enabled(bare) is False
        assert clear_mate_override_disabled_reason(assembly) == ''
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY_CLEAR_MATE_OVERRIDE)
        assert spec_should_grey(cmd.spec, assembly) is False
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, bare) is True
        from kenforma.ui.command_palette import bind_catalog
        drawing_rows = bind_catalog(SimpleNamespace(), context='drawing')
        assert all(row.spec.key != KEY_CLEAR_MATE_OVERRIDE for row in drawing_rows)
        part_rows = bind_catalog(part, context='part')
        ours = [row for row in part_rows if row.spec.key == KEY_CLEAR_MATE_OVERRIDE]
        if ours:
            assert spec_should_grey(ours[0].spec, part) is True
            assert clear_mate_override_disabled_reason(part) == ASSEMBLY_ONLY

    def test_active_configuration_listed_first(self, tmp_path):
        assembly = _run(_override_source(tmp_path, HEAVY))
        assembly.activate_configuration('Heavy')
        rows = configuration_combo_rows(assembly)
        assert rows[0][0] == 'Heavy'
        assert 'Light' in [row[0] for row in rows]


class TestSharedBaseAst:
    def test_no_local_dialog_chrome(self):
        for path in (ADAPTER, CMD_50):
            names = _defined_names(path)
            assert '_refusal_ink' not in names
            assert '_theme_colors' not in names
            assert '_fit_note' not in names
            assert 'ElidedComboBox' not in names
            assert _qdialog_subclasses(path) == []
        assert _module_level_import_from(
            ADAPTER, 'kenforma.ui.product_clear_dialog_base') == []
        assert _module_level_import_from(
            CMD_50, 'kenforma.ui.product_clear_dialog_base') == []
        assert _module_level_import_from(ADAPTER, 'kenforma.runner') == []
        assert _module_level_import_from(CMD_50, 'kenforma.runner') == []


class TestEmit:
    def test_param_and_all_forms_one_appended_line(self, tmp_path):
        source = _override_source(tmp_path)
        assembly = _run(source)
        extra = (
            "assembly.set_mate_override('Light', 'gap', 'angle', 30 * degree)\n")
        both = _override_source(tmp_path, extra)
        both_asm = _run(both)
        param_edit = apply_clear_mate_override(
            source, 'Light', 'gap', 'offset', assembly=assembly)
        all_edit = apply_clear_mate_override(
            both, 'Light', 'gap', None, assembly=both_asm)
        assert isinstance(param_edit, SourceEdit), param_edit
        assert isinstance(all_edit, SourceEdit), all_edit
        assert param_edit.text.count('clear_mate_override(') == 1
        assert all_edit.text.count('clear_mate_override(') == 1
        assert param_edit.text.rstrip().endswith(
            "assembly.clear_mate_override('Light', 'gap', 'offset')")
        assert all_edit.text.rstrip().endswith(
            "assembly.clear_mate_override('Light', 'gap')")
        labels = [row[0] for row in override_combo_rows(both_asm, 'Light')]
        assert GAP_OFFSET_ROW in labels
        assert 'gap — all overrides' in labels
        line = _append_line(source)
        assert param_edit.call_line == line
        assert param_edit.summary == (
            f"Added assembly.clear_mate_override('Light', 'gap', 'offset') "
            f'at line {line}.')

    def test_host_a_writes_a_clear(self, tmp_path):
        source = _override_source(tmp_path, host='a')
        assembly = _run(source)
        edit = apply_clear_mate_override(
            source, 'Light', 'gap', 'offset', assembly=assembly)
        assert isinstance(edit, SourceEdit), edit
        assert "a.clear_mate_override('Light', 'gap', 'offset')" in edit.text
        assert 'assembly.clear_mate_override' not in edit.text
        assert edit.text.count('clear_mate_override(') == 1

    def test_set_clear_leaves_other_param(self, tmp_path):
        extra = (
            "for param, value in (('angle', 30 * degree),):\n"
            "    assembly.set_mate_override('Light', 'gap', param, value)\n")
        source = _override_source(tmp_path, extra)
        assembly = _run(source)
        bag = assembly.configuration_overrides('Light')['mates']
        inner = next(iter(bag.values()))
        assert 'offset_si' in inner and 'angle_rad' in inner
        edit = apply_clear_mate_override(
            source, 'Light', 'gap', 'offset', assembly=assembly)
        rebuilt = _run(edit.text)
        left = rebuilt.configuration_overrides('Light')['mates']
        leftover = next(iter(left.values())) if left else {}
        assert 'offset_si' not in leftover
        assert 'angle_rad' in leftover

    def test_unnamed_mate_refuses_without_write(self, tmp_path):
        body = (
            INSERTS_BLOCK
            + """assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
)
"""
            + CFG_BLOCK
        )
        source = _src_body(tmp_path, body)
        assembly = _run(source)
        unnamed = next(
            m for m in assembly.mates
            if not str(getattr(m, 'name', '') or '').strip())
        assembly.set_mate_override('Light', unnamed, 'offset', 2 * mm)
        key = mate_config_key(assembly, unnamed)
        assert is_config_id_key(key)
        before = source.encode()
        edit = apply_clear_mate_override(
            source, 'Light', key, 'offset', assembly=assembly)
        assert isinstance(edit, Refusal)
        assert str(edit) == NEED_NAMED_MATE
        assert source.encode() == before


class TestApply:
    def test_write_one_undo_and_status_line(self, tmp_path):
        source = _override_source(tmp_path)
        assembly = _run(source)
        host = ClearHost(source, assembly)
        before = host._source
        line = _append_line(before)
        env_before = dict(os.environ)
        edit = apply_clear_mate_override_to_window(
            host, ('Light', ('gap', 'offset')))
        assert dict(os.environ) == env_before
        assert isinstance(edit, SourceEdit), edit
        call = "assembly.clear_mate_override('Light', 'gap', 'offset')"
        assert host.writes == [added_line_message(call, line)]
        assert host._assembly.configuration_overrides('Light')['mates'] == {}
        host._assembly.activate_configuration('Light')
        assert host._assembly.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.001, abs=1e-12)
        assert host._statusbar.messages == [added_line_message(call, line)]
        assert host.gone_to == line
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        source = _override_source(tmp_path)
        assembly = _run(source)
        host = ClearHost(source, assembly)
        before = host._source.encode()
        line = _append_line(source)
        call = "assembly.clear_mate_override('Light', 'gap', 'offset')"
        monkeypatch.setattr(
            Assembly, 'clear_mate_override', lambda *a, **k: None)
        env_before = dict(os.environ)
        refused = apply_clear_mate_override_to_window(
            host, ('Light', ('gap', 'offset')))
        assert dict(os.environ) == env_before
        assert isinstance(refused, Refusal)
        assert str(refused) == verify_failed_message(call, line)
        assert host._source.encode() == before

    def test_rebuild_raise_is_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        source = _override_source(tmp_path)
        assembly = _run(source)
        host = ClearHost(source, assembly)
        host.fail_rebuild = True
        before = host._source.encode()
        line = _append_line(source)
        refused = apply_clear_mate_override_to_window(
            host, ('Light', ('gap', 'offset')))
        assert isinstance(refused, Refusal)
        assert str(refused) == unchanged_message(RUNNER_SEAM_ERROR, line)
        assert host._source.encode() == before


class TestImportHygiene:
    def test_cmd_50_leaves_base_runner_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_50_clear_mate_override\n'
            'from types import SimpleNamespace\n'
            'from kenforma.ui.product_clear_mate_override import (\n'
            '    bind_clear_mate_override)\n'
            'bind_clear_mate_override(SimpleNamespace())\n'
            'assert "kenforma.ui.product_clear_dialog_base" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


@pytest.mark.xdist_group('app_chrome')
def test_two_field_refill(qapp, tmp_path, monkeypatch):
    from ._qt import shots_dir

    source = _override_source(tmp_path, HEAVY)
    window, _counts = _live_window(qapp, tmp_path, monkeypatch)
    dialog = None
    try:
        _patch_exec_show(monkeypatch)
        _load_assembly_source(window, qapp, source)
        dialog = _open_product_dialog(window, qapp)
        assert dialog.objectName() == OBJECT_NAME
        assert dialog._ok.toolTip() == OK_TOOLTIP
        cfg, ovr = dialog._combos
        configs = [cfg.itemText(i) for i in range(cfg.count())]
        assert configs[0] == 'Light'
        assert 'Heavy' in configs
        light_rows = [ovr.itemText(i) for i in range(ovr.count())]
        assert light_rows == [GAP_OFFSET_ROW]
        _click_combo_row(cfg, configs.index('Heavy'), qapp)
        heavy_rows = [ovr.itemText(i) for i in range(ovr.count())]
        assert heavy_rows == [TILT_ROW]
        assert GAP_OFFSET_ROW not in heavy_rows
        shot = Path(shots_dir(tmp_path)) / 'clear-mate-override-dialog.png'
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
    finally:
        _teardown(dialog, window)
        _dispose_live_window(window)


@pytest.mark.xdist_group('app_chrome')
def test_unnamed_ok_refuses(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    source = _src_body(
        tmp_path, INSERTS_BLOCK + UNNAMED_GAP_BLOCK + CFG_BLOCK + UNNAMED_OVERRIDE)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    dialog = None
    try:
        _patch_exec_show(monkeypatch)
        _load_assembly_source(window, qapp, source)
        dialog = _open_product_dialog(window, qapp)
        before = window._editor.text().encode()
        for key in counts:
            counts[key] = 0
        assert dialog._ok.isEnabled()
        QTest.mouseClick(dialog._ok, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert dialog.committed is False
        assert dialog.last_error == NEED_NAMED_MATE
        assert window._editor.text().encode() == before
        assert counts['writes'] == 0
    finally:
        _teardown(dialog, window)
        _dispose_live_window(window)


@pytest.mark.xdist_group('app_chrome')
def test_unnamed_name_then_reopen_writes(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    unnamed = _src_body(
        tmp_path, INSERTS_BLOCK + UNNAMED_GAP_BLOCK + CFG_BLOCK + UNNAMED_OVERRIDE)
    named = _src_body(
        tmp_path, INSERTS_BLOCK + NAMED_GAP_BLOCK + CFG_BLOCK + UNNAMED_OVERRIDE)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    dialog = None
    try:
        _patch_exec_show(monkeypatch)
        _load_assembly_source(window, qapp, unnamed)
        dialog = _open_product_dialog(window, qapp)
        QTest.mouseClick(dialog._ok, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert dialog.committed is False
        assert dialog.last_error == NEED_NAMED_MATE
        dialog.reject()
        _teardown(dialog, window)
        dialog = None
        _load_assembly_source(window, qapp, named)
        for key in counts:
            counts[key] = 0
        dialog = _open_product_dialog(window, qapp)
        assert dialog._ok.isEnabled() is True
        assert dialog._combos[1].currentText() == GAP_OFFSET_ROW
        QTest.mouseClick(dialog._ok, Qt.MouseButton.LeftButton)
        _pump(qapp, 20)
        assert dialog.committed is True, dialog.last_error
        assert counts['writes'] == 1
        text = window._editor.text()
        assert "clear_mate_override('Light', 'gap', 'offset')" in text
        rebuilt = window._mate_result.assembly
        assert rebuilt.configuration_overrides('Light')['mates'] == {}
    finally:
        _teardown(dialog, window)
        _dispose_live_window(window)


_GREY_REASONS = (ASSEMBLY_ONLY, NEED_OVERRIDE, NEED_NAMED_MATE)


def _force_dejavu_list_font(pal, font):
    from kenforma.ui.command_palette import _MONO

    pal.setStyleSheet(pal.styleSheet().replace(_MONO, '"DejaVu Sans"'))
    pal._list.setFont(font)
    rebuild = getattr(pal, '_rebuild_list', None)
    if callable(rebuild):
        rebuild()
    pal._list.setFont(font)


def _assert_grey_row_at_520(pal, reason, *, font):
    from PyQt6.QtGui import QFontInfo, QFontMetrics

    assert pal.width() == 520
    assert QFontInfo(font).family() == 'DejaVu Sans'
    assert font.pixelSize() == 12
    assert QFontInfo(pal._list.font()).family() == 'DejaVu Sans'
    assert pal._list.font().pixelSize() == 12
    item, _row = _row_item(pal, KEY_CLEAR_MATE_OVERRIDE)
    assert item.toolTip() == reason
    full = f'{TITLE}    {reason}'
    metrics = QFontMetrics(pal._list.font())
    available = pal._row_text_available_width()
    shown = item.text()
    if metrics.horizontalAdvance(full) <= available:
        assert shown == full
        assert '…' not in shown
    else:
        assert shown.endswith('…') or shown.endswith('...')
        assert item.toolTip() == reason
    return item


@pytest.mark.xdist_group('app_chrome')
def test_grey_reasons_fit_at_520px_12px(window, qapp, tmp_path):
    from PyQt6.QtGui import QFontInfo, QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    pal_sheet = ''
    font = _dejavu_12px_or_skip()
    assert QFontInfo(font).family() == 'DejaVu Sans'
    assert font.pixelSize() == 12
    try:
        window._last_part = object()
        window._mate_result = None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal_sheet = pal.styleSheet()
        pal.resize(520, pal.height())
        _force_dejavu_list_font(pal, font)
        pal._query.setText('clear mate override')
        _pump(qapp)
        _assert_grey_row_at_520(pal, ASSEMBLY_ONLY, font=font)
        shot = Path(shots_dir(tmp_path)) / 'clear-mate-override-palette-520-12px.png'
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0

        bare = _run(_bare_source(tmp_path))
        pal.hide()
        window._mate_result = SimpleNamespace(assembly=bare)
        window._last_part = None
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        _force_dejavu_list_font(pal, font)
        pal._query.setText('clear mate override')
        _pump(qapp)
        _assert_grey_row_at_520(pal, NEED_OVERRIDE, font=font)
        shot2 = Path(shots_dir(tmp_path)) / (
            'clear-mate-override-need-override-520-12px.png')
        pal.grab().save(str(shot2))
        assert shot2.is_file() and shot2.stat().st_size > 0

        from PyQt6.QtCore import Qt
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        for reason in _GREY_REASONS:
            full = f'{TITLE}    {reason}'
            width = metrics.horizontalAdvance(full)
            if width > available:
                elided = metrics.elidedText(
                    full, Qt.TextElideMode.ElideRight, available)
                assert elided.endswith('…') or elided.endswith('...')
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        if pal is not None:
            pal.setStyleSheet(pal_sheet)
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


def _ctrl_k_clear(win, qapp, action):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._ui_window import focus_for_keys, present_active

    present_active(win)
    focus_for_keys(win, win._editor)
    win._open_command_palette()
    _pump(qapp)
    pal = win._command_palette
    seen = {'pal_visible': pal.isVisible()}
    if not pal.isVisible():
        return seen
    QTest.keyClicks(pal._query, 'clear mate override')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = True
                widget.reject()

    def inside():
        dlg = getattr(win, '_clear_mate_override_dialog', None)
        seen['dlg'] = dlg
        seen['is_combo'] = isinstance(dlg, ComboClearDialog)
        if dlg is None:
            return
        seen['config'] = dlg._combos[0].currentText()
        seen['override'] = dlg._combos[1].currentText()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        action(dlg, seen)
    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, inside)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    return seen


def _click_ok(dlg, seen):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    if dlg._ok.isEnabled():
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['clicked'] = True
    else:
        seen['clicked'] = False
        QTest.mouseClick(dlg._cancel, Qt.MouseButton.LeftButton)
    seen['note_after'] = dlg._note.text()


def _ctrl_z(win, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._ui_window import focus_for_keys, present_active
    present_active(win)
    focus_for_keys(win, win._editor)
    QTest.keyClick(win._editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_off', 'cache_ckpt_on'])
def test_success_e2e(qapp, tmp_path, monkeypatch, cache):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from tests._ui_auto_off_no_save import count_saves

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)

    source = _override_source(tmp_path)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    dlg = None
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        assert window._mate_result is not None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        saves = count_saves(window, monkeypatch)
        for key in counts:
            counts[key] = 0
        env_before = dict(os.environ)
        seen = _ctrl_k_clear(window, qapp, _click_ok)
        assert 'failsafe' not in seen
        assert dict(os.environ) == env_before
        dlg = seen.get('dlg')
        assert seen.get('pal_visible') is True
        assert seen.get('first') == TITLE
        assert seen.get('is_combo') is True
        assert isinstance(dlg, ComboClearDialog)
        assert seen.get('config') == 'Light'
        assert seen.get('override') == GAP_OFFSET_ROW
        assert seen.get('clicked') is True
        assert dict(counts) == {'runs': 1, 'writes': 1, 'loads': 1}
        rebuilt = window._mate_result.assembly
        assert rebuilt.configuration_overrides('Light')['mates'] == {}
        rebuilt.activate_configuration('Light')
        assert rebuilt.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.001, abs=1e-12)
        assert saves == []
        before = source
        _ctrl_z(window, qapp)
        assert window._editor.text().encode() == before.encode()
    finally:
        _teardown(dlg, window)
        _dispose_live_window(window)


@pytest.mark.xdist_group('app_chrome')
def test_success_e2e_from_configure_mate(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from kenforma.ui.product_mate_configuration import TITLE_MATE_CONFIGURATION

    source = _bare_source(tmp_path)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    dlg = None
    cfg = None
    try:
        window._editor.setText(source)
        window._dirty = False
        window._run_now_after_edit()
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        from PyQt6.QtWidgets import QDialog
        from tests._ui_window import focus_for_keys, present_active
        monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'configure mate')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE_MATE_CONFIGURATION
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp)
        cfg = window._mate_configuration_dialog
        cfg.set_configuration('Light')
        cfg.set_mate('gap')
        cfg.set_value('2')
        _pump(qapp)
        QTest.mouseClick(cfg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp)
        assert cfg.committed is True, cfg.last_error
        for key in counts:
            counts[key] = 0
        present_active(window)
        focus_for_keys(window, window._editor)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'clear mate override')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
        dlg = getattr(window, '_clear_mate_override_dialog', None)
        assert isinstance(dlg, ComboClearDialog)
        assert dlg._combos[0].currentText() == 'Light'
        assert dlg._combos[1].currentText() == GAP_OFFSET_ROW
        seen = {}
        _click_ok(dlg, seen)
        assert seen.get('clicked') is True
        assert counts['writes'] == 1
        rebuilt = window._mate_result.assembly
        assert rebuilt.configuration_overrides('Light')['mates'] == {}
        rebuilt.activate_configuration('Light')
        assert rebuilt.resolved_mate_param(
            'gap', 'offset') == pytest.approx(0.001, abs=1e-12)
        _ctrl_z(window, qapp)
        text = window._editor.text()
        assert "clear_mate_override(" not in text
        assert "set_mate_override('Light', 'gap', 'offset'" in text
    finally:
        _teardown(dlg, window)
        _teardown(cfg, window)
        _dispose_live_window(window)


@pytest.mark.xdist_group('app_chrome')
def test_need_override_return_opens_no_dialog(window, qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog

    _load_assembly_source(window, qapp, _bare_source(tmp_path))
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear mate override')
    _pump(qapp)
    item, _row = _row_item(pal, KEY_CLEAR_MATE_OVERRIDE)
    assert item.toolTip() == NEED_OVERRIDE
    assert 'dialog' not in item.toolTip().lower()
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp, 12)
    assert getattr(window, '_clear_mate_override_dialog', None) is None
    assert not any(
        isinstance(widget, ComboClearDialog) and widget.isVisible()
        for widget in QApplication.topLevelWidgets())
    assert not any(
        isinstance(widget, QDialog) and widget is not pal and widget.isVisible()
        and widget.objectName() == OBJECT_NAME
        for widget in QApplication.topLevelWidgets())
    pal.hide()


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_off', 'cache_ckpt_on'])
def test_popup_click_ok_ctrl_z_model(qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from tests._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    source = _override_source(tmp_path, HEAVY)
    window, counts = _live_window(qapp, tmp_path, monkeypatch)
    seen = {}
    try:
        _load_assembly_source(window, qapp, source)
        for key in counts:
            counts[key] = 0
        env_before = dict(os.environ)
        present_active(window)
        focus_for_keys(window, window._editor)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        QTest.keyClicks(pal._query, 'clear mate override')
        _pump(qapp)
        assert pal.visible_titles()[0] == TITLE

        def failsafe():
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, QDialog) and widget.isVisible():
                    seen['failsafe'] = True
                    widget.reject()

        def drive():
            dlg = window._clear_mate_override_dialog
            seen['dlg'] = dlg
            cfg, ovr = dlg._combos
            seen['cfg_rows'] = [cfg.itemText(i) for i in range(cfg.count())]
            seen['light_rows'] = [ovr.itemText(i) for i in range(ovr.count())]
            _click_combo_row(cfg, seen['cfg_rows'].index('Heavy'), qapp)
            seen['heavy_rows'] = [ovr.itemText(i) for i in range(ovr.count())]
            _click_combo_row(ovr, seen['heavy_rows'].index(TILT_ROW), qapp)
            seen['ok'] = dlg._ok.isEnabled()
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
            seen['committed'] = dlg.committed
            seen['err'] = dlg.last_error

        from ._failsafe import owned_failsafe
        with owned_failsafe(failsafe):
            QTimer.singleShot(0, drive)
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            _pump(qapp, 20)
        assert 'failsafe' not in seen
        assert seen['cfg_rows'][0] == 'Light' and 'Heavy' in seen['cfg_rows']
        assert seen['light_rows'] == [GAP_OFFSET_ROW]
        assert seen['heavy_rows'] == [TILT_ROW]
        assert seen['ok'] is True
        assert seen['committed'] is True, seen['err']
        assert dict(os.environ) == env_before
        assert dict(counts) == {'runs': 1, 'writes': 1, 'loads': 1}
        text = window._editor.text()
        assert text.rstrip().endswith(
            "assembly.clear_mate_override('Heavy', 'tilt', 'angle')")
        cursor_line, _col = window._editor.getCursorPosition()
        assert cursor_line + 1 == len(text.splitlines())
        rebuilt = window._mate_result.assembly
        assert rebuilt.configuration_overrides('Heavy')['mates'] == {}
        assert rebuilt.configuration_overrides('Light')['mates'] != {}
        present_active(window)
        focus_for_keys(window, window._editor)
        QTest.keyClick(
            window._editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        _pump(qapp, 12)
        assert window._editor.text().encode() == source.encode()
        undone = window._mate_result.assembly
        bag = undone.configuration_overrides('Heavy')['mates']
        assert len(bag) == 1 and 'angle_rad' in next(iter(bag.values())), (
            'model after Ctrl+Z still shows the override cleared', counts)
    finally:
        _teardown(seen.get('dlg'), window)
        _dispose_live_window(window)


def test_verify_rerun_sees_checkpoints_off_and_env_restored(tmp_path, monkeypatch):
    from kenforma.runner import KenformaRunner

    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    src = _override_source(tmp_path)
    host = ClearHost(src, _run(src))
    seen = []
    real_run = KenformaRunner.run
    real_source = KenformaRunner.run_source

    def spy_run(self, *a, **k):
        seen.append(os.environ.get('KENFORMA_FEATURE_CHECKPOINTS'))
        return real_run(self, *a, **k)

    def spy_source(self, *a, **k):
        seen.append(os.environ.get('KENFORMA_FEATURE_CHECKPOINTS'))
        return real_source(self, *a, **k)

    monkeypatch.setattr(KenformaRunner, 'run', spy_run)
    monkeypatch.setattr(KenformaRunner, 'run_source', spy_source)
    edit = apply_clear_mate_override_to_window(
        host, ('Light', ('gap', 'offset')))
    assert isinstance(edit, SourceEdit), edit
    assert seen[-1] == '0', seen
    assert os.environ['KENFORMA_FEATURE_CHECKPOINTS'] == '1'


def test_preflight_refuses_before_any_write(tmp_path, monkeypatch):
    src = _override_source(tmp_path)
    host = ClearHost(src, _run(src))

    def boom(self, *a, **k):
        raise ValueError('preflight boom')

    monkeypatch.setattr(Assembly, 'clear_mate_override', boom)
    refused = apply_clear_mate_override_to_window(
        host, ('Light', ('gap', 'offset')))
    assert isinstance(refused, Refusal)
    assert str(refused) == unchanged_message('preflight boom', _append_line(src))
    assert host.writes == [] and host.rebuilds == 0
    assert host._source.encode() == src.encode()


def _shrink_width_floor(dialog):
    """Font/layout width floor from the dialog's own minimumSizeHint.

    Call after setMinimumWidth(0) and before resize. The hint is the
    layout floor, not the widget minimumWidth, so a mutant that clamps
    the frame to 400 px cannot inflate the allowed width and pass.
    """
    return int(dialog.minimumSizeHint().width())


@pytest.mark.xdist_group('app_chrome')
def test_dialog_shrinks_to_220_and_280(qapp, tmp_path, monkeypatch):
    from PyQt6.QtGui import QFont, QFontDatabase, QFontInfo
    from PyQt6.QtWidgets import QComboBox
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    try:
        families = set(QFontDatabase.families())
    except TypeError:
        families = set(QFontDatabase().families())
    if 'DejaVu Sans' not in families:
        pytest.skip('DejaVu Sans is not installed')
    source = _src_body(
        tmp_path, INSERTS_BLOCK + LONG_GAP_BLOCK + CFG_BLOCK + LONG_OVERRIDE)
    window, _counts = _live_window(qapp, tmp_path, monkeypatch)
    previous_sheet = qapp.styleSheet()
    previous_theme = current_theme()
    dialog = None
    try:
        _patch_exec_show(monkeypatch)
        _load_assembly_source(window, qapp, source)
        dialog = _open_product_dialog(window, qapp)
        combo = dialog._combos[1]
        assert combo.minimumContentsLength() == 8
        assert combo.sizeAdjustPolicy() == (
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        full = combo.currentText()
        assert LONG_MATE in full
        specs = (('px', 13), ('pt', 12), ('pt', 14))
        for unit, size in specs:
            font = QFont('DejaVu Sans')
            if unit == 'px':
                font.setPixelSize(size)
            else:
                font.setPointSize(size)
            assert QFontInfo(font).family() == 'DejaVu Sans'
            dialog.setFont(font)
            for box in dialog._combos:
                box.setFont(font)
            _pump(qapp, 2)
            for width in (220, 280):
                dialog.setMinimumWidth(0)
                floor = _shrink_width_floor(dialog)
                dialog.resize(width, max(dialog.height(), 1))
                _pump(qapp, 4)
                allowed = max(int(width), floor)
                assert dialog.width() <= allowed + 1, (
                    unit, size, width, dialog.width(), floor)
                field = combo._edit_field_width()
                assert combo.fontMetrics().horizontalAdvance(full) > field > 0
                assert '…' in combo.displayed_text()
                assert combo.toolTip() == full
        shot = Path(shots_dir(tmp_path)) / 'clear-mate-override-shrink-220.png'
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        assert qapp.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog, window)
        set_current_theme(previous_theme, settings=None)
        qapp.setStyleSheet(previous_sheet)
        _dispose_live_window(window)
