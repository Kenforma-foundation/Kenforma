"""
tests/test_ui_l20_delete_mate.py
================================
Ctrl+K Delete Mate… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Always-append ``asm.delete_mate`` at end of script. Qt-free pins
run without a display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_delete_mate import (
    ASSEMBLY_ONLY,
    CTX,
    DUPLICATE_NAME,
    GROUP,
    KEY,
    KEYWORDS,
    MATE_OVERRIDDEN,
    NEED_NAMED_MATE,
    NO_MATES,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_delete_mate_to_window,
    bind_delete_mate,
    delete_mate_command_enabled,
    delete_mate_disabled_reason,
    emit_delete_mate_call,
    mate_row_label,
    mate_rows,
    note_fn,
    plan_delete_mate,
    preflight_delete_mate,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_54 = UI / 'product_commands' / 'cmd_54_delete_mate.py'
DELETE_MATE = UI / 'product_delete_mate.py'
RUNNER_SEAM_ERROR = 'Execution error: l20 mate boom'
GAP_CALL = "asm.delete_mate('gap')"
A_CALL = "a.delete_mate('gap')"
GAP_LABEL = 'gap — Distance (bracket ↔ plate)'
MATE_UNKNOWN = "No mate is named 'gap'."

PART_BLOCK = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""


def _write_parts(folder: Path) -> None:
    (folder / 'plate.kenforma').write_text(PART_BLOCK, encoding='utf-8')
    (folder / 'bracket.kenforma').write_text(PART_BLOCK, encoding='utf-8')


def _assembly_body(
    *,
    host='asm',
    fixed=True,
    coincident=True,
    gap=True,
    gap_alias='',
    unnamed=False,
    duplicate=False,
    override=False,
    solve=False,
    extra='',
):
    lines = [
        f"{host} = Assembly(",
        "    name='stack',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
        f"plate = {host}.insert('plate.kenforma', name='plate')",
    ]
    if fixed:
        lines.append("plate.fixed()")
    lines.extend([
        f"bracket = {host}.insert('bracket.kenforma', name='bracket')",
        "bracket.translate(0.0 * mm, 0.0 * mm, 13.0 * mm)",
    ])
    if coincident:
        lines.extend([
            f"{host}.mate_coincident(",
            "    bracket.face('+Y'),",
            "    plate.face('+Y'),",
            "    name='face_on',",
            ")",
        ])
    if unnamed:
        lines.extend([
            f"{host}.mate_coincident(",
            "    bracket.face('+X'),",
            "    plate.face('+X'),",
            ")",
        ])
    if gap:
        bound = f'{gap_alias} = ' if gap_alias else ''
        lines.extend([
            f"{bound}{host}.mate_distance(",
            "    bracket.face('-Z'),",
            "    plate.face('+Z'),",
            "    5.0 * mm,",
            "    name='gap',",
            ")",
        ])
    if duplicate:
        lines.extend([
            f"{host}.mate_coincident(",
            "    bracket.face('-Y'),",
            "    plate.face('-Y'),",
            "    name='gap',",
            ")",
        ])
    if override:
        lines.extend([
            f"{host}.add_configuration('Light')",
            f"{host}.set_mate_override('Light', 'gap', 'offset', 2 * mm)",
        ])
    if solve:
        lines.append(f"{host}.solve(backend='sparse')")
    body = '\n'.join(lines) + '\n'
    if extra:
        body += extra if extra.endswith('\n') else extra + '\n'
    return body


def _assembly_source(folder: Path, **kwargs) -> str:
    _write_parts(folder)
    return (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "\n"
        + _assembly_body(**kwargs)
    )


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


def _ok_result(*, assembly=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        assembly=assembly,
        errors=list(errors),
    )


def _status_text(window) -> str:
    bar = getattr(window, '_statusbar', None)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    raw = str(label.text() or '') if label is not None else ''
    if raw.startswith('✗ ') or raw.startswith('✓ '):
        return raw[2:]
    return raw


def _teardown(dialog) -> None:
    if dialog is None:
        return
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


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _click_combo_row(combo, index, qapp):
    """Select ``index`` with a real click on the combo popup view.

    Offscreen (no raise / no keyboard grab) sometimes never shows the
    popup view. Fall back to ``setCurrentIndex`` so choosing the row
    still updates the note and OK.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    combo.setFocus()
    _pump(qapp, 2)
    combo.showPopup()
    view = None
    for _ in range(48):
        qapp.processEvents()
        view = combo.view()
        if view is not None and view.isVisible():
            break
    if view is not None and view.isVisible():
        model_index = combo.model().index(index, combo.modelColumn())
        view.scrollTo(model_index)
        _pump(qapp, 2)
        rect = view.visualRect(model_index)
        QTest.mouseClick(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            rect.center(),
        )
        _pump(qapp, 6)
    else:
        combo.hidePopup()
        combo.setCurrentIndex(index)
        _pump(qapp, 6)
    assert combo.currentIndex() == index, (
        combo.currentIndex(), index, combo.currentText())


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _mate_names(assembly) -> list[str]:
    return [m.name for m in assembly.mates if getattr(m, 'name', '')]


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


class DeleteHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str, assembly, file_path=None):
        self._source = source
        self._assembly = assembly
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        messages, errors = [], []
        self._statusbar = SimpleNamespace(
            errors=errors,
            messages=messages,
            show_error=lambda m: errors.append(m),
            show_message=lambda m, **k: messages.append(m),
        )
        self._mate_result = SimpleNamespace(assembly=assembly)
        self._last_part = None
        self._dirty = False
        self._file_path = file_path

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        path = str(self._file_path) if self._file_path else '<unsaved>'
        result = KenformaRunner().run_source(self._source, path)
        if not result.success or result.assembly is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._assembly = result.assembly
        self._mate_result = result
        return result

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        path = str(self._file_path) if self._file_path else '<unsaved>'
        result = KenformaRunner().run_source(self._source, path)
        self._assembly = result.assembly
        self._mate_result = result
        return command


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def app_font_restored(qapp):
    """Put the application font back after a test that sets it.

    The 14 pt grey-row pins below call ``qapp.setFont``; without this the
    14 pt font leaked to every later test on the same xdist worker
    (``app_chrome`` group), e.g. the suggest_dims styled_fonts 14pt-200/320
    pins (hw quick flake, #4368/#4372 att1).
    """
    from PyQt6.QtGui import QFont
    before = QFont(qapp.font())
    yield
    qapp.setFont(before)
    qapp.processEvents()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l20.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        closing(built, destroy=True)


def _load_assembly_file(window, qapp, dest):
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(getattr(window, '_mate_result', None), 'assembly', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    return dest


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    source = _assembly_source(folder, **kwargs)
    dest = folder / 'stack.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'delete_mate'
        assert TITLE == 'Delete Mate…'
        assert KEYWORDS == ('delete mate', 'remove mate', 'unmate', 'mate')
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert OBJECT_NAME == 'deleteMateDialog'
        assert OK_TOOLTIP == 'Delete the selected mate and re-solve.'
        assert ASSEMBLY_ONLY == (
            'Delete Mate works on an assembly. Open an assembly document first.')
        assert NEED_NAMED_MATE == (
            'No mate in this assembly has a name. Give the mate a name= in '
            'the script, then reopen Delete Mate…')
        assert NO_MATES == (
            'This assembly has no mates. Add a named mate in the script, '
            'then reopen Delete Mate…')
        assert NO_MATES.endswith('then reopen Delete Mate…')
        assert DUPLICATE_NAME == (
            'Two mates are named {name!r}. Rename one in the script, then '
            'reopen Delete Mate…')
        assert MATE_OVERRIDDEN.replace('\u200b', '') == (
            'Configuration {config!r} overrides {name!r}. Delete its '
            'set_mate_override / set_mate_suppressed lines in the editor, '
            'then reopen Delete Mate…')
        assert 'set_mate_\u200boverride' in MATE_OVERRIDDEN
        assert 'set_mate_\u200bsuppressed' in MATE_OVERRIDDEN
        assert '/\u200b ' in MATE_OVERRIDDEN
        assert VERIFY_FAILED == (
            'Mate {name!r} is still in the assembly after {line!r} at line '
            '{lineno}. The edit was rolled back. Close this dialog, then reopen '
            'Delete Mate…')
        assert UNCHANGED == (
            'The mate was not deleted: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Delete Mate…')
        assert 'Rename one in the script' in DUPLICATE_NAME
        assert emit_delete_mate_call('gap') == GAP_CALL
        assert emit_delete_mate_call('gap', host='a') == A_CALL


class TestDiscovery:
    def test_exactly_one_delete_mate_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'delete_mate']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_54_delete_mate')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('remove mate', specs)[0].title == TITLE
        assert filter_commands('unmate', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'delete_recent', 'Delete Recent', ('delete recent',), group='File')
        ranked = [c.title for c in filter_commands('delete mate', (ours, recent))]
        assert ranked[0] == TITLE


def test_hidden_in_part_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY for row in drawing)
    part_window = SimpleNamespace(
        _mate_result=None,
        _last_part=object(),
        _file_path=None,
    )
    part = bind_catalog(part_window, context='part')
    rows = [row for row in part if row.spec.key == KEY]
    assert rows
    assert spec_should_grey(rows[0].spec, part_window) is True
    assert delete_mate_disabled_reason(part_window) == ASSEMBLY_ONLY


class TestGreyRows:
    def test_assembly_only_need_named_and_ready(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        ready_asm = _run(source, str(dest))
        unnamed_dest, unnamed_src = _write_stack(
            tmp_path / 'unnamed', fixed=False, coincident=False, gap=False,
            unnamed=True)
        unnamed_asm = _run(unnamed_src, str(unnamed_dest))
        empty_dest, empty_src = _write_stack(
            tmp_path / 'empty', fixed=False, coincident=False, gap=False)
        empty_asm = _run(empty_src, str(empty_dest))
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None,
        )
        missing = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=unnamed_asm),
            _last_part=None,
        )
        empty = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=empty_asm),
            _last_part=None,
        )
        part = SimpleNamespace(_last_part=object(), _mate_result=None)
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'))
        assert delete_mate_disabled_reason(None) == ASSEMBLY_ONLY
        assert delete_mate_disabled_reason(part) == ASSEMBLY_ONLY
        assert delete_mate_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert delete_mate_disabled_reason(missing) == NEED_NAMED_MATE
        assert delete_mate_disabled_reason(empty) == NO_MATES
        assert delete_mate_disabled_reason(assembly) == ''
        assert delete_mate_command_enabled(assembly) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, assembly) is False


class TestEmit:
    def test_appended_line_and_assembly_variable(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        labels = [row[0] for row in mate_rows(assembly)]
        assert GAP_LABEL in labels
        named = [name for _label, name in mate_rows(assembly)]
        assert 'face_on' in named and 'gap' in named
        gap = next(m for m in assembly.mates if m.name == 'gap')
        assert mate_row_label(gap) == GAP_LABEL
        edit = plan_delete_mate(source, 'gap')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(GAP_CALL) == 1
        assert _last_stmt(edit.text) == GAP_CALL
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert [m.name for m in rebuilt.assembly.mates if m.name] == (
            [n for n in _mate_names(assembly) if n != 'gap'])
        with pytest.raises(ValueError) as raised:
            rebuilt.assembly.get_mate('gap')
        assert str(raised.value) == MATE_UNKNOWN

        a_dest, a_source = _write_stack(tmp_path / 'host_a', host='a')
        a_edit = plan_delete_mate(a_source, 'gap')
        assert isinstance(a_edit, SourceEdit), a_edit
        assert _last_stmt(a_edit.text) == A_CALL
        assert a_edit.text.count(A_CALL) == 1

    def test_unnamed_mates_are_not_listed(self, tmp_path):
        dest, source = _write_stack(tmp_path, unnamed=True)
        assembly = _run(source, str(dest))
        names = [name for _label, name in mate_rows(assembly)]
        assert '' not in names
        assert 'gap' in names and 'face_on' in names
        unnamed = [m for m in assembly.mates if not getattr(m, 'name', '')]
        assert unnamed
        labels = [row[0] for row in mate_rows(assembly)]
        assert all(label.split(' — ', 1)[0] for label in labels)

    def test_sparse_solve_before_end_still_drops_mate(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path, solve=True)
        assembly = _run(source, str(dest))
        prior = assembly.n_mates
        host = DeleteHost(source, assembly, file_path=dest)
        edit = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(host._source) == GAP_CALL
        assert 'solve(backend=' in host._source
        assert host._assembly.n_mates == prior - 1
        with pytest.raises(ValueError) as raised:
            host._assembly.get_mate('gap')
        assert str(raised.value) == MATE_UNKNOWN


class TestNotes:
    def test_duplicate_name_note(self, tmp_path):
        dest, source = _write_stack(tmp_path, duplicate=True)
        assembly = _run(source, str(dest))
        assert note_fn(('gap',), assembly=assembly) == DUPLICATE_NAME.format(
            name='gap')
        host = DeleteHost(source, assembly, file_path=dest)
        before = host._source.encode()
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(refused, Refusal)
        assert str(refused) == DUPLICATE_NAME.format(name='gap')
        assert host._source.encode() == before

    def test_mate_overridden_note(self, tmp_path):
        dest, source = _write_stack(tmp_path, override=True)
        assembly = _run(source, str(dest))
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert note_fn(('gap',), assembly=assembly) == want
        host = DeleteHost(source, assembly, file_path=dest)
        before = host._source.encode()
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert host._source.encode() == before


class TestSharedBaseAst:
    def test_no_local_dialog_helpers(self):
        forbidden = {
            '_refusal_ink', '_theme_colors', '_fit_note', 'ElidedComboBox',
        }
        for path in (DELETE_MATE, CMD_54):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & forbidden), (path.name, names & forbidden)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    bases = ' '.join(ast.unparse(base) for base in node.bases)
                    assert 'QDialog' not in bases
            top = [
                node.module for node in tree.body
                if isinstance(node, ast.ImportFrom)
            ]
            assert 'kenforma.ui.product_clear_dialog_base' not in top
            assert 'kenforma.runner' not in top
            assert not any(
                (node.module or '').startswith('kenforma.export')
                for node in tree.body if isinstance(node, ast.ImportFrom)
            )
        cmd_tree = ast.parse(CMD_54.read_text(encoding='utf-8'))
        found = False
        for node in ast.walk(cmd_tree):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if {'ComboClearDialog', 'ComboField', 'open_clear_dialog'} <= names:
                    found = True
        assert found is True


class TestImportHygiene:
    def test_cmd_54_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_54_delete_mate\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    def test_bind_does_not_import_dialog(self, monkeypatch):
        monkeypatch.delitem(sys.modules, 'kenforma.ui.product_clear_dialog_base', raising=False)
        trigger = bind_delete_mate(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = _mate_names(assembly)
        assert preflight_delete_mate(assembly, 'gap') == ''
        assert _mate_names(assembly) == before
        tree = ast.parse(DELETE_MATE.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source
        planned = plan_delete_mate(source, 'gap')
        real_run = KenformaRunner.run_source
        real_delete = Assembly.delete_mate

        def run_with_noop(self, source_text, *a, **k):
            Assembly.delete_mate = lambda *x, **y: None
            try:
                return real_run(self, source_text, *a, **k)
            finally:
                Assembly.delete_mate = real_delete

        monkeypatch.setattr(KenformaRunner, 'run_source', run_with_noop)
        env_before = dict(os.environ)
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
            'KENFORMA_FEATURE_CHECKPOINTS')
        assert os.environ.get('KENFORMA_NO_CACHE') == env_before.get(
            'KENFORMA_NO_CACHE')
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(name='gap', line=GAP_CALL, lineno=planned.call_line)
        assert str(refused) == want
        assert host._source.encode() == before.encode()

    def test_failed_rebuild_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_delete_mate(source, 'gap')

        def boom():
            raise ValueError(RUNNER_SEAM_ERROR)

        host._run_now_after_edit = boom
        env_before = dict(os.environ)
        refused = apply_delete_mate_to_window(host, ('gap',))
        assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
            'KENFORMA_FEATURE_CHECKPOINTS')
        assert isinstance(refused, Refusal)
        assert str(refused) == UNCHANGED.format(
            error=RUNNER_SEAM_ERROR, lineno=planned.call_line)
        assert host._source.encode() == before

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run(source, str(dest)), file_path=dest)
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ
        edit = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(edit, SourceEdit), edit
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ
        assert 'KENFORMA_NO_CACHE' not in os.environ


class TestOverrideAndVerifyEnv:
    @pytest.mark.parametrize('kind', [
        'suppressed',
        'override_by_obj',
        'override_then_clear',
        'suppressed_other_config_order',
    ])
    def test_override_variants(self, tmp_path, monkeypatch, kind):
        extra = {
            'suppressed': (
                "asm.add_configuration('Light')\n"
                "asm.set_mate_suppressed('Light', 'gap', True)\n"
            ),
            'override_by_obj': (
                "asm.add_configuration('Light')\n"
                "asm.set_mate_override('Light', g, 'offset', 2 * mm)\n"
            ),
            'override_then_clear': (
                "asm.add_configuration('Light')\n"
                "asm.set_mate_override('Light', 'gap', 'offset', 2 * mm)\n"
                "asm.clear_mate_override('Light', 'gap', 'offset')\n"
            ),
            'suppressed_other_config_order': (
                "asm.add_configuration('Heavy')\n"
                "asm.add_configuration('Light')\n"
                "asm.set_mate_suppressed('Light', 'gap', True)\n"
            ),
        }[kind]
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(
            tmp_path, extra=extra,
            gap_alias='g' if kind == 'override_by_obj' else '')
        assembly = _run(source, str(dest))
        host = DeleteHost(source, assembly, file_path=dest)
        note = note_fn(('gap',), assembly=assembly)
        before = host._source
        refused = apply_delete_mate_to_window(host, ('gap',))
        if kind == 'override_then_clear':
            assert note == ''
            assert isinstance(refused, SourceEdit), refused
            rebuilt = host._assembly
            bags = {
                config: {
                    key: list(value)
                    for key, value in rebuilt.configuration_overrides(
                        config).items()
                    if key in ('mates', 'mate_suppress')
                }
                for config in rebuilt.configurations
            }
            assert all(
                not bag.get('mates') and not bag.get('mate_suppress')
                for bag in bags.values())
            return
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert note == want
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert host._source == before
        assert host.writes == []
        if 'suppress' in kind:
            assert "set_mate_suppressed('Light', 'gap'" in source

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = DeleteHost(source, _run(source, str(dest)), file_path=dest)
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
        monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
        seen = []
        real = KenformaRunner.run_source

        def spy(self, text, *a, **k):
            seen.append((
                os.environ.get('KENFORMA_FEATURE_CHECKPOINTS'),
                os.environ.get('KENFORMA_NO_CACHE'),
            ))
            return real(self, text, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run_source', spy)
        edit = apply_delete_mate_to_window(host, ('gap',))
        assert isinstance(edit, SourceEdit), edit
        assert seen
        assert seen[-1] == ('0', '1')
        assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == '1'
        assert 'KENFORMA_NO_CACHE' not in os.environ


def _grey_reason_fits(window, qapp, tmp_path, reason, query, shot_name):
    from PyQt6.QtGui import QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        pal._query.setText(query)
        _pump(qapp)
        item, _row = _row_item(pal, KEY)
        assert item.toolTip() == reason
        full = f'{TITLE}    {reason}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
        shot = Path(shots_dir(tmp_path)) / shot_name
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
        return str(shot)
    finally:
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_need_named_mate_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest, source = _write_stack(
        tmp_path, fixed=False, coincident=False, gap=False, unnamed=True)
    _load_assembly_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_NAMED_MATE, 'delete mate',
        f'delete-mate-need-named-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_assembly_only_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest = tmp_path / 'box.kenforma'
    dest.write_text(PART_BLOCK, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, ASSEMBLY_ONLY, 'delete mate',
        f'delete-mate-assembly-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_mate_label_elides_in_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    long_label = (
        'gap_with_a_very_long_instance_pair_name_that_cannot_fit — '
        'Distance (bracket_with_an_unreasonably_long_name ↔ plate)'
    )
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField('Mate', 'Mate', lambda _s: ((long_label, 'gap'),)),),
        note_fn=lambda _s: '',
        apply_fn=lambda _w, _s: None,
        ok_tooltip=OK_TOOLTIP,
    )
    try:
        if point_size is not None:
            font = QFont(dialog.font())
            font.setPointSize(point_size)
            dialog.setFont(font)
        dialog.show()
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._combos[0]
        full = combo.currentText()
        field = combo._edit_field_width()
        expected = combo.fontMetrics().elidedText(
            full, Qt.TextElideMode.ElideRight, field)
        assert combo.displayed_text() == expected
        assert combo.fontMetrics().horizontalAdvance(full) > field
        assert combo.displayed_text() != full
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


def _combo_dialog(host, assembly):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    return ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField('Mate', 'Mate', lambda _s: mate_rows(assembly)),),
        note_fn=lambda sel: note_fn(sel, assembly=assembly),
        apply_fn=apply_delete_mate_to_window,
        ok_tooltip=OK_TOOLTIP,
    )


@pytest.mark.xdist_group('app_chrome')
def test_overridden_dialog_disables_ok(qapp, tmp_path):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog

    dest, source = _write_stack(tmp_path, override=True)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    before = host._source.encode()
    dialog = _combo_dialog(host, assembly)
    try:
        assert isinstance(dialog, ComboClearDialog)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        qapp.processEvents()
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert dialog._note.text() == want
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
        assert host.writes == []
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_duplicate_dialog_disables_ok(qapp, tmp_path):
    dest, source = _write_stack(tmp_path, duplicate=True)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    before = host._source.encode()
    dialog = _combo_dialog(host, assembly)
    try:
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        qapp.processEvents()
        assert dialog._note.text() == DUPLICATE_NAME.format(name='gap')
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
        assert host.writes == []
    finally:
        _teardown(dialog)


def _wrapped_note_lines(text, font, width):
    from PyQt6.QtGui import QTextLayout, QTextOption

    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WordWrap)
    layout = QTextLayout(text, font)
    layout.setTextOption(option)
    layout.beginLayout()
    lines = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1, int(width)))
        chunk = text[line.textStart():line.textStart() + line.textLength()]
        lines.append(chunk)
    layout.endLayout()
    return lines


def _dejavu_sans_or_skip():
    from PyQt6.QtGui import QFont, QFontDatabase, QFontInfo

    try:
        families = set(QFontDatabase.families())
    except TypeError:
        families = set(QFontDatabase().families())
    if 'DejaVu Sans' not in families:
        pytest.skip('DejaVu Sans is not installed')
    font = QFont('DejaVu Sans')
    font.setPointSize(14)
    if QFontInfo(font).family() != 'DejaVu Sans':
        pytest.skip('DejaVu Sans is not installed')
    return font


def _apply_dejavu_qss(qapp, palette_name, *, kind, size):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, PALETTE_B, current_theme, set_current_theme

    theme = PALETTE_A if palette_name == 'futuristic_blue' else PALETTE_B
    previous = (
        qapp.styleSheet(),
        QFont(qapp.font()),
        QPalette(qapp.palette()),
        current_theme(),
    )
    font = QFont(_dejavu_sans_or_skip())
    if kind == 'px':
        font.setPixelSize(size)
        css = f'font-size: {size}px;'
    else:
        font.setPointSize(size)
        css = f'font-size: {size}pt;'
    set_current_theme(theme, settings=None)
    qapp.setPalette(qapp.style().standardPalette())
    qapp.setFont(font)
    qapp.setStyleSheet(
        application_stylesheet(theme)
        + f'\nQWidget {{ font-family: "DejaVu Sans"; {css} }}'
    )
    qapp.processEvents()
    return previous, font, theme


def _restore_dejavu_qss(qapp, previous):
    from kenforma.ui.theme import current_theme, set_current_theme

    sheet, font, palette, theme = previous
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.setPalette(palette)
    qapp.processEvents()
    assert qapp.styleSheet() == sheet
    assert current_theme() is theme


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('palette_name', ['futuristic_blue', 'ubuntu_purple'])
@pytest.mark.parametrize('kind,size', [('pt', 14), ('px', 13), ('pt', 12)])
def test_overridden_note_fits_at_220(
        qapp, tmp_path, palette_name, kind, size):
    from PyQt6.QtGui import QFontInfo, QFontMetrics
    from kenforma.ui.theme import current_theme

    dest, source = _write_stack(tmp_path, override=True)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    previous, font, _theme = _apply_dejavu_qss(
        qapp, palette_name, kind=kind, size=size)
    dialog = None
    try:
        dialog = _combo_dialog(host, assembly)
        dialog.setFont(font)
        dialog.show()
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        note = dialog._note
        info = QFontInfo(note.font())
        assert info.family() == 'DejaVu Sans'
        shown = note.text()
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert shown == want
        assert shown.replace('\u200b', '') == want.replace('\u200b', '')
        assert 'set_mate_\u200bsuppressed' in shown
        assert 'set_mate_suppressed' in shown.replace('\u200b', '')
        assert 'set_mate_override' in shown.replace('\u200b', '')
        # Command name ends with U+2026; the note itself must not be cropped.
        assert shown.endswith('Delete Mate…')
        assert '...' not in shown
        assert shown.count('…') == 1
        width = max(1, int(note.width()))
        metrics = QFontMetrics(note.font())
        if kind == 'pt' and size == 14:
            assert metrics.horizontalAdvance('set_mate_suppressed') > width
        lines = _wrapped_note_lines(shown, note.font(), width)
        assert lines
        for line in lines:
            visible = line.replace('\n', '').replace('\u200b', '')
            if not visible.strip():
                continue
            advance = metrics.horizontalAdvance(visible.rstrip())
            assert advance <= width, (
                palette_name, kind, size, visible.rstrip(),
                advance, width)
        assert dialog._ok.isEnabled() is False
        assert current_theme().name == palette_name
    finally:
        _teardown(dialog)
        _restore_dejavu_qss(qapp, previous)


@pytest.mark.xdist_group('app_chrome')
def test_no_mates_reopen_then_ok(qapp, tmp_path):
    dest, source = _write_stack(
        tmp_path, fixed=False, coincident=False, gap=False)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    assert delete_mate_disabled_reason(host) == NO_MATES
    empty = _combo_dialog(host, assembly)
    try:
        empty.show()
        _pump(qapp)
        assert empty._ok.isEnabled() is False
    finally:
        _teardown(empty)
    named_dest, named_src = _write_stack(
        tmp_path / 'named', fixed=False, coincident=False, gap=True)
    named_asm = _run(named_src, str(named_dest))
    named_host = DeleteHost(named_src, named_asm, file_path=named_dest)
    assert delete_mate_disabled_reason(named_host) == ''
    dialog = _combo_dialog(named_host, named_asm)
    try:
        dialog.show()
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        assert dialog._note.text() == ''
        assert [combo.itemData(i) for combo in (dialog._combos[0],)
                for i in range(combo.count())] == ['gap']
    finally:
        _teardown(dialog)


def _drive_delete_mate(window, qapp, monkeypatch, pick_label):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._ui_window import focus_for_keys, present_active

    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_assembly
    window._viewport.load_assembly = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    present_active(window)
    focus_for_keys(window, window._editor)
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    pal = getattr(window, '_command_palette', None)
    for _ in range(40):
        _pump(qapp, 2)
        pal = getattr(window, '_command_palette', None)
        if pal is not None and pal.isVisible():
            break
    if pal is None or not pal.isVisible():
        opener = getattr(window, '_open_command_palette', None)
        if callable(opener):
            opener()
        for _ in range(20):
            _pump(qapp, 2)
            pal = getattr(window, '_command_palette', None)
            if pal is not None and pal.isVisible():
                break
    seen = {'pal_visible': bool(pal is not None and pal.isVisible())}
    QTest.keyClicks(pal._query, 'delete mate')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        try:
            dlg = getattr(window, '_delete_mate_dialog', None)
            if dlg is None:
                for widget in QApplication.topLevelWidgets():
                    if isinstance(widget, ComboClearDialog) and widget.isVisible():
                        dlg = widget
                        break
            seen['is_combo'] = isinstance(dlg, ComboClearDialog)
            if dlg is None:
                return
            combo = dlg._combos[0]
            seen['rows'] = [combo.itemText(i) for i in range(combo.count())]
            idx = seen['rows'].index(pick_label)
            seen['start_index'] = combo.currentIndex()
            _click_combo_row(combo, idx, qapp)
            seen['label'] = combo.currentText()
            seen['note'] = dlg._note.text()
            seen['ok_enabled'] = dlg._ok.isEnabled()
            if dlg._ok.isEnabled():
                QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
            else:
                dlg.reject()
            seen['committed'] = getattr(dlg, 'committed', None)
        except Exception as exc:
            seen['drive_error'] = repr(exc)

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    return seen, runs, writes, loads


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    assembly = window._mate_result.assembly
    assert 'face_on' in _mate_names(assembly)
    assert 'gap' in _mate_names(assembly)
    n_before = assembly.n_mates
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_combo') is True and 'failsafe' not in seen
    assert GAP_LABEL in seen.get('rows', ())
    assert seen['start_index'] != seen['rows'].index(GAP_LABEL)
    assert seen['label'] == GAP_LABEL
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert GAP_CALL in text and _last_stmt(text) == GAP_CALL
    rebuilt = window._mate_result.assembly
    assert [m.name for m in rebuilt.mates if m.name in ('face_on', 'gap')] == [
        'face_on']
    assert rebuilt.n_mates == n_before - 1
    with pytest.raises(ValueError) as raised:
        rebuilt.get_mate('gap')
    assert str(raised.value) == MATE_UNKNOWN
    call_line = len(text.splitlines())
    assert _status_text(window) == (
        f"Added {GAP_CALL} at line {call_line}.")
    assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
        'KENFORMA_FEATURE_CHECKPOINTS')
    assert os.environ.get('KENFORMA_NO_CACHE') == env_before.get(
        'KENFORMA_NO_CACHE')
    shot = Path(shots_dir(tmp_path)) / f'delete-mate-dialog-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    restored = window._mate_result.assembly
    names = [m.name for m in restored.mates if m.name in ('face_on', 'gap')]
    assert names == ['face_on', 'gap']
    assert restored.n_mates == n_before
    assert (len(runs), len(loads)) == (2, 2)


@pytest.mark.xdist_group('app_chrome')
def test_real_window_overridden_refuses(window, qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    dest, _src = _write_stack(tmp_path, override=True)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    seen, _runs, writes, _loads = _drive_delete_mate(
        window, qapp, monkeypatch, GAP_LABEL)
    want = MATE_OVERRIDDEN.format(config='Light', name='gap')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    assert window._editor.text() == before
