"""
tests/test_ui_l21_inside_mate.py
================================
Ctrl+K Inside Mate… and the mate-palette Inside row.

Always-append ``asm.mate_hinge`` at end of script. Qt-free pins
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

from kenforma.runner import KenformaRunner
from kenforma.ui.mate_controller import KIND_HINGE, PALETTE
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
from kenforma.ui.product_inside_mate import (
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    CLEARANCE_NEGATIVE,
    CLEARANCE_NUMBER,
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    NEED_TWO_PARTS,
    NEED_UNIT,
    NO_CACHE_ENV,
    NOT_SETTLED,
    NOT_WRITTEN,
    OBJECT_NAME,
    SAME_PART,
    TITLE,
    UNCHANGED,
    apply_inside_mate_to_window,
    bind_inside_mate,
    echo_clearance,
    emit_inside_mate_call,
    inside_mate_command_enabled,
    inside_mate_disabled_reason,
    next_inside_name,
    parse_clearance,
    plan_inside_mate,
    preflight_inside_mate,
    strip_zwsp,
    validate_inside_mate,
    wrap_note_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_55 = UI / 'product_commands' / 'cmd_55_inside_mate.py'
ADAPTER = UI / 'product_inside_mate.py'
DIALOG = UI / 'product_inside_mate_dialog.py'
RUNNER_SEAM_ERROR = 'Execution error: l21 mate boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l21 mate boom'
CLEARANCE_CALL = (
    "asm.mate_hinge(box_a.face('+Z'), box_b.face('-Z'), "
    "name='inside', clearance=2.0 * mm)"
)
FLUSH_CALL = "asm.mate_hinge(box_a.face('+Z'), box_b.face('-Z'), name='inside')"
FIRST_TEN = (
    'coincident', 'distance', 'angle', 'aligned', 'concentric', 'fixed',
    'parallel', 'perpendicular', 'tangent', 'midplane',
)
LONG_INSTANCE = 'comp_' + ('x' * 35)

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


def _write_parts(folder: Path) -> None:
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')


def _assembly_body(
    *,
    host='asm',
    units_import='from kenforma.units import UnitSystem, mm',
    second=True,
    translate=True,
    extra='',
    inch=False,
):
    unit = 'inch' if inch else 'mm'
    z = '3.0' if inch else '80.0'
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        f"    units=UnitSystem('{unit}', 'degree'),",
        ")",
        f"box_a = {host}.insert('box.kenforma', name='box_a')",
        "box_a.fixed()",
    ]
    if second:
        lines.append(f"box_b = {host}.insert('box.kenforma', name='box_b')")
        if translate:
            lines.append(
                f"box_b.translate(0.0 * {unit}, 0.0 * {unit}, {z} * {unit})")
    body = '\n'.join(lines) + '\n'
    if extra:
        body += extra if extra.endswith('\n') else extra + '\n'
    header = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        f"{units_import}\n"
        "\n"
    )
    return header + body


def _assembly_source(folder: Path, **kwargs) -> str:
    _write_parts(folder)
    return _assembly_body(**kwargs)


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    source = _assembly_source(folder, **kwargs)
    dest = folder / 'two_box.kenforma'
    dest.write_text(source, encoding='utf-8')
    return dest, source


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.assembly is not None, list(result.errors or [])
    return result.assembly


def _status_text(window) -> str:
    bar = getattr(window, '_statusbar', None)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    raw = str(label.text() or '') if label is not None else ''
    if raw.startswith('✗ ') or raw.startswith('✓ '):
        return raw[2:]
    return raw


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _face_z(assembly, instance: str, face: str) -> float:
    inst = assembly.get_instance(instance)
    return float(inst.face(face).point_world[2])


def _solve_residuals(assembly):
    solve = getattr(assembly, '_last_solve', None)
    return getattr(solve, 'residuals', None) or {}


class InsideHost:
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
    and plain-header pins (hw quick flake, #4379 FU).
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
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l21.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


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


def _open_dialog(window):
    import importlib
    import kenforma.ui.product_clear_dialog_base as base_mod
    import kenforma.ui.product_inside_mate_dialog as dlg_mod

    # Sibling import-hygiene tests pop product_clear_dialog_base from
    # sys.modules without reloading this dialog module, so the cached
    # subclass can point at a previous ClearDialogBase object.
    if dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase:
        dlg_mod = importlib.reload(dlg_mod)
    dialog = dlg_mod.InsideMateDialog(None, window=window)
    window._inside_mate_dialog = dialog
    assert isinstance(dialog, base_mod.ClearDialogBase)
    return dialog


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'inside_mate'
        assert TITLE == 'Inside Mate…'
        assert KEYWORDS == (
            'inside mate', 'inside', 'hinge', 'mate hinge',
        )
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert OBJECT_NAME == 'insideMateDialog'
        assert ASSEMBLY_ONLY == (
            'Inside Mate works on an assembly. Open an assembly document first.')
        assert NEED_TWO_PARTS == (
            'Inside Mate needs two components that each have their own '
            'variable in the script. Insert a second part with name= and its '
            'own variable, then reopen Inside Mate…')
        assert SAME_PART == (
            'Pick two different components. Choose another Moving component.')
        assert CLEARANCE_NUMBER == (
            'Clearance must be a number of {unit}. Type 2 for 2 {unit} inside, '
            'or leave it empty for a flush nest.')
        assert CLEARANCE_NEGATIVE == (
            'Clearance must be 0 or more. Type a depth such as 2, or leave it '
            'empty for a flush nest.')
        assert NEED_UNIT == (
            'This script imports no length unit to write the clearance in. '
            'Add mm to its from kenforma.units import line, then reopen '
            'Inside Mate…')
        assert NOT_SETTLED == (
            'The assembly did not settle with {line!r} at line {lineno}. The '
            'edit was rolled back. Choose faces that face each other, such as '
            '+Z on the Fixed component and -Z on the Moving one.')
        assert UNCHANGED == (
            'The mate was not added: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Inside Mate…')
        assert NOT_WRITTEN == (
            'The mate was not added: {error}. Nothing was written. '
            'Close this dialog, then reopen Inside Mate…')

    def test_reopen_wording(self):
        assert NEED_TWO_PARTS.endswith('then reopen Inside Mate…')
        assert NEED_UNIT.endswith('then reopen Inside Mate…')
        assert UNCHANGED.endswith('then reopen Inside Mate…')
        assert NOT_WRITTEN.endswith('then reopen Inside Mate…')
        blob = ' '.join((
            ASSEMBLY_ONLY, NEED_TWO_PARTS, SAME_PART, CLEARANCE_NUMBER,
            CLEARANCE_NEGATIVE, NEED_UNIT, NOT_SETTLED, UNCHANGED,
            NOT_WRITTEN,
        ))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob
        assert 'read the error in the editor' not in blob
        assert '(line {lineno})' not in UNCHANGED
        assert '(line {lineno})' not in NOT_WRITTEN
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED
        assert 'Top' not in NOT_SETTLED and 'Bottom' not in NOT_SETTLED
        assert '+Z' in NOT_SETTLED and '-Z' in NOT_SETTLED

    def test_palette_inside_row(self):
        assert len(PALETTE) == 11
        assert PALETTE[10].key == 'hinge'
        assert PALETTE[10].label == 'Inside'
        assert PALETTE[10].method == 'mate_hinge'
        assert [k.key for k in PALETTE[:10]] == list(FIRST_TEN)
        assert KIND_HINGE == 'hinge'


class TestDiscovery:
    def test_exactly_one_inside_mate_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'inside_mate']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_55_inside_mate')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('hinge', specs)[0].title == TITLE
        # 'nest' and 'clearance' are not keywords: they stole Rib… / Interference on main.
        assert filter_commands('inside', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'inside_recent', 'Inside Recent', ('inside recent',), group='File')
        ranked = [c.title for c in filter_commands('inside mate', (ours, recent))]
        assert ranked[0] == TITLE

    def test_inside_mate_keywords_do_not_steal_existing_top_rows(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)

        def top(query):
            rows = filter_commands(query, specs)
            return rows[0].title if rows else None

        assert 'clearance' not in KEYWORDS
        assert 'nest' not in KEYWORDS
        assert 'hinge' in KEYWORDS
        assert top('cl') == 'Clear Datum…'
        assert top('clear') == 'Clear Tolerance…'
        assert top('cleara') == 'Interference'
        assert top('clearan') == 'Interference'
        assert top('clearanc') == 'Interference'
        assert top('clearance') == 'Interference'
        assert top('nes') == 'Rib…'
        assert top('nest') != TITLE
        assert top('in') == 'Infinite Line'
        assert top('ins') == 'Insert all'
        assert top('hi') == 'Name this face…'
        assert top('mate') == 'Mate Two Faces'
        assert top('inside') == TITLE
        assert top('inside mate') == TITLE
        assert top('hinge') == TITLE
        from kenforma.ui.command_palette import bind_catalog
        part_window = SimpleNamespace(
            _mate_result=None,
            _last_part=object(),
            _file_path=None,
        )
        part_specs = [
            row.spec for row in bind_catalog(part_window, context='part')]
        part_rows = filter_commands('hin', part_specs)
        assert part_rows[0].title == 'Cut with End Conditions'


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
    assert inside_mate_disabled_reason(part_window) == ASSEMBLY_ONLY


class TestGreyRows:
    def test_assembly_only_need_two_parts_and_ready(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        ready_asm = _run(source, str(dest))
        one_dest, one_src = _write_stack(tmp_path / 'one', second=False)
        one_asm = _run(one_src, str(one_dest))
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: source),
        )
        missing = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=one_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: one_src),
        )
        part = SimpleNamespace(
            _last_part=object(), _mate_result=None,
            _editor=SimpleNamespace(text=lambda: PART_BLOCK),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'),
            _editor=SimpleNamespace(text=lambda: ''),
        )
        assert inside_mate_disabled_reason(None) == ASSEMBLY_ONLY
        assert inside_mate_disabled_reason(part) == ASSEMBLY_ONLY
        assert inside_mate_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert inside_mate_disabled_reason(missing) == NEED_TWO_PARTS
        assert inside_mate_disabled_reason(assembly) == ''
        assert inside_mate_command_enabled(assembly) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, assembly) is False


class TestClearanceField:
    def test_qt_free_validator(self):
        unit = 'mm'
        number = CLEARANCE_NUMBER.format(unit=unit)
        value, error = parse_clearance('10²', unit=unit)
        assert value is None and error == number
        value, error = parse_clearance('1_0', unit=unit)
        assert value is None and error == number
        value, error = parse_clearance('٢', unit=unit)
        assert value == 2.0 and error == ''
        value, error = parse_clearance('2,5', unit=unit)
        assert value is None and error == 'Use a point for decimals: 2.5, not 2,5.'
        assert echo_clearance(' 2 ') == '2'
        value, error = parse_clearance(' 2 ', unit=unit)
        assert value == 2.0 and error == ''
        value, error = parse_clearance('-1', unit=unit)
        assert value is None and error == CLEARANCE_NEGATIVE
        value, error = parse_clearance('', unit=unit)
        assert value is None and error == ''
        value, error = parse_clearance('-0', unit=unit)
        assert value == 0.0 and error == ''
        assert repr(value) == '0.0'


class TestEmit:
    def test_appended_line_and_second_name(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        edit = plan_inside_mate(
            source, 'box_a', '+Z', 'box_b', '-Z', clearance=2.0, unit='mm')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(CLEARANCE_CALL) == 1
        assert _last_stmt(edit.text) == CLEARANCE_CALL
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        assert rebuilt.assembly.get_mate('inside') is not None

        again = plan_inside_mate(
            edit.text, 'box_a', '+Z', 'box_b', '-Z', clearance=2.0, unit='mm')
        assert "name='inside_2'" in _last_stmt(again.text)
        assert next_inside_name(edit.text) == 'inside_2'

        flush = plan_inside_mate(source, 'box_a', '+Z', 'box_b', '-Z')
        assert _last_stmt(flush.text) == FLUSH_CALL
        assert 'clearance=' not in _last_stmt(flush.text)

        zero = plan_inside_mate(
            source, 'box_a', '+Z', 'box_b', '-Z', clearance=0.0, unit='mm')
        assert "clearance=0.0 * mm" in _last_stmt(zero.text)

    def test_inch_file_writes_inch(self, tmp_path):
        dest, source = _write_stack(
            tmp_path,
            units_import='from kenforma.units import UnitSystem, inch',
            inch=True)
        edit = plan_inside_mate(
            source, 'box_a', '+Z', 'box_b', '-Z', clearance=2.0, unit='inch')
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(edit.text).endswith("clearance=2.0 * inch)")
        assert emit_inside_mate_call(
            'box_a', '+Z', 'box_b', '-Z', 'inside',
            clearance=2.0, unit='inch').endswith("clearance=2.0 * inch)")


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1
        bases = [ast.unparse(base) for base in classes[0].bases]
        assert bases == ['ClearDialogBase']
        for path in (ADAPTER, DIALOG, CMD_55):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & forbidden), (path.name, names & forbidden)
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        top = [
            node.module for node in adapter.body
            if isinstance(node, ast.ImportFrom)
        ]
        assert 'kenforma.ui.product_clear_dialog_base' not in top
        assert 'kenforma.runner' not in top
        assert not any(
            (node.module or '').startswith('kenforma.export')
            for node in adapter.body if isinstance(node, ast.ImportFrom)
        )

    def test_window_fixture_uses_dispose_window(self):
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        fixture = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == 'window')
        calls = [
            getattr(child.func, 'id', '')
            for child in ast.walk(fixture)
            if isinstance(child, ast.Call)
        ]
        assert 'dispose_window' in calls
        assert 'closing' not in calls


class TestImportHygiene:
    def test_cmd_55_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_55_inside_mate\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.ui.product_inside_mate_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    def test_bind_does_not_import_dialog(self):
        base_key = 'kenforma.ui.product_clear_dialog_base'
        dialog_key = 'kenforma.ui.product_inside_mate_dialog'
        saved = {
            key: sys.modules[key]
            for key in (base_key, dialog_key)
            if key in sys.modules
        }
        sys.modules.pop(base_key, None)
        sys.modules.pop(dialog_key, None)
        try:
            trigger = bind_inside_mate(SimpleNamespace())
            assert callable(trigger)
            assert base_key not in sys.modules
            assert dialog_key not in sys.modules
        finally:
            sys.modules.update(saved)


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = [inst.name for inst in assembly.instances]
        assert preflight_inside_mate(
            assembly, 'box_a', '+Z', 'box_b', '-Z', 'inside',
            clearance=2.0, unit='mm') == ''
        assert [inst.name for inst in assembly.instances] == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_not_settled_rolls_back(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_inside_mate(
            source, 'box_a', '+Z', 'box_b', '-Z', clearance=2.0, unit='mm')
        monkeypatch.setattr(
            'kenforma.ui.product_inside_mate.inside_residual',
            lambda *_a, **_k: 1.0)
        env_before = dict(os.environ)
        refused = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_SETTLED.format(
            line=CLEARANCE_CALL, lineno=planned.call_line)
        assert host._source.encode() == before

    def test_post_write_raise_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_inside_mate._verify_edited_source', boom)
        env_before = dict(os.environ)
        refused = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert 'read the error in the editor' not in want
        assert '(line ' not in want
        assert host._source.encode() == before

    def test_preflight_raise_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_inside_mate.preflight_inside_mate', boom)
        env_before = dict(os.environ)
        refused = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2'))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'The edit was rolled back' not in want
        assert 'Nothing was written' in want
        assert 'read the error in the editor' not in want
        assert '(line ' not in want
        assert host._source.encode() == before
        assert host.writes == []

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2'))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        monkeypatch.setenv(CHECKPOINT_ENV, '1')
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        seen = []
        real = KenformaRunner.run_source

        def spy(self, text, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real(self, text, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run_source', spy)
        real_run = KenformaRunner.run

        def spy_run(self, path, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real_run(self, path, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run', spy_run)
        edit = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '-Z', '2'))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ

    def test_wrap_note_breaks_strip_for_copy(self):
        note = NOT_SETTLED.format(line=CLEARANCE_CALL, lineno=13)
        wrapped = wrap_note_breaks(note)
        assert '\u200b' in wrapped
        assert ', ' in note
        assert ',\u200b ' in wrapped
        assert strip_zwsp(wrapped) == note
        assert '\u200b' not in strip_zwsp(wrapped)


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
def test_need_two_parts_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest, _source = _write_stack(tmp_path, second=False)
    _load_assembly_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_TWO_PARTS, 'inside mate',
        f'inside-mate-need-two-520-{point_size or "app"}.png')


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
        window, qapp, tmp_path, ASSEMBLY_ONLY, 'inside mate',
        f'inside-mate-assembly-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_instance_elides_in_every_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_inside_mate_dialog import InsideMateDialog
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = InsideMateDialog(None, window=host)
    try:
        if point_size is not None:
            font = QFont(dialog.font())
            font.setPointSize(point_size)
            dialog.setFont(font)
        dialog.show()
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        for combo in (dialog._fixed, dialog._moving):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(LONG_INSTANCE, LONG_INSTANCE)
            combo.blockSignals(False)
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        for combo in dialog._combos:
            full = combo.currentText()
            field = combo._edit_field_width()
            expected = combo.fontMetrics().elidedText(
                full, Qt.TextElideMode.ElideRight, field)
            assert combo.displayed_text() == expected
            if combo in (dialog._fixed, dialog._moving):
                assert combo.fontMetrics().horizontalAdvance(full) > field
                assert combo.displayed_text() != full
                assert len(full) == 40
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


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_clearance_pins(qapp, tmp_path):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        assert isinstance(dialog, ClearDialogBase)
        assert dialog._fixed.currentData() == 'box_a'
        assert dialog._fixed_face.currentData() == '+Z'
        assert dialog._moving.currentData() == 'box_b'
        assert dialog._moving_face.currentData() == '-Z'
        assert dialog._clearance.text() == ''
        assert dialog._ok.isEnabled() is True
        number = CLEARANCE_NUMBER.format(unit='mm')
        dialog._clearance.setText('10²')
        _pump(qapp)
        assert dialog._note.text() == number
        assert dialog._ok.isEnabled() is False
        dialog._clearance.setText('1_0')
        _pump(qapp)
        assert dialog._note.text() == number
        dialog._clearance.setText('٢')
        _pump(qapp)
        value, error = parse_clearance(dialog._clearance.text(), unit='mm')
        assert value == 2.0 and error == ''
        assert dialog._ok.isEnabled() is True
        dialog._clearance.setText('2,5')
        _pump(qapp)
        assert dialog._note.text() == 'Use a point for decimals: 2.5, not 2,5.'
        dialog._clearance.setText(' 2 ')
        _pump(qapp)
        assert dialog._clearance.text() == '2'
        dialog._clearance.setText('-1')
        _pump(qapp)
        assert dialog._note.text() == CLEARANCE_NEGATIVE
        dialog._clearance.setText('')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        dialog._clearance.setText('-0')
        _pump(qapp)
        value, error = parse_clearance(dialog._clearance.text(), unit='mm')
        assert value == 0.0 and error == ''
        dialog._moving.setCurrentIndex(dialog._fixed.currentIndex())
        _pump(qapp)
        assert dialog._note.text() == SAME_PART
        assert dialog._ok.isEnabled() is False
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ['13px', '12pt', '14pt'])
def test_not_settled_note_fits_minimum_width(qapp, tmp_path, font_spec):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = _open_dialog(host)
    try:
        font = QFont(dialog.font())
        if font_spec.endswith('px'):
            font.setPixelSize(int(font_spec[:-2]))
        else:
            font.setPointSize(int(font_spec[:-2]))
        dialog.setFont(font)
        dialog.show()
        _pump(qapp)
        note_text = NOT_SETTLED.format(line=CLEARANCE_CALL, lineno=13)
        dialog.set_status(note_text)
        _pump(qapp)
        dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
        _pump(qapp)
        note = dialog._note
        span = max(int(note.width()), 1)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
        bounds = QFontMetrics(note.font()).boundingRect(
            0, 0, span, 10000, flags, note.text())
        assert bounds.width() <= note.width()
        assert '\u200b' in note.text()
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._error
        assert '\u200b' not in note.toolTip()
        assert strip_zwsp(note.text()) == note_text
        assert dialog.last_error == note_text
        assert note.toolTip() == note_text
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


@pytest.mark.xdist_group('app_chrome')
def test_need_unit_live_dialog(qapp, tmp_path):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem',
        translate=False)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        dialog._clearance.setText('2')
        _pump(qapp)
        assert dialog._note.text() == NEED_UNIT
        assert dialog._ok.isEnabled() is False
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            clearance_text='2', unit='mm', source=source) == NEED_UNIT
    finally:
        _teardown(dialog)


def _drive_inside_mate(window, qapp, monkeypatch, *, clearance='', pick=None):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from kenforma.ui.product_inside_mate_dialog import InsideMateDialog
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
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'inside mate')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_inside_mate_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, InsideMateDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['is_base'] = isinstance(dlg, ClearDialogBase)
        if dlg is None:
            return
        seen['seeds'] = (
            dlg._fixed.currentData(), dlg._fixed_face.currentData(),
            dlg._moving.currentData(), dlg._moving_face.currentData(),
            dlg._clearance.text(),
        )
        if pick is not None:
            dlg._fixed.setCurrentIndex(pick[0])
            dlg._fixed_face.setCurrentIndex(pick[1])
            dlg._moving.setCurrentIndex(pick[2])
            dlg._moving_face.setCurrentIndex(pick[3])
        if clearance:
            dlg._clearance.setFocus()
            QTest.keyClicks(dlg._clearance, clearance)
        _pump(qapp, 4)
        seen['note'] = dlg._note.text()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        if dlg._ok.isEnabled():
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        else:
            dlg.reject()
        seen['committed'] = getattr(dlg, 'committed', None)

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
    before = window._editor.text()
    before_asm = window._mate_result.assembly
    before_names = [
        m.name for m in before_asm.mates if getattr(m, 'name', '')]
    n_before = before_asm.n_mates
    za0 = _face_z(before_asm, 'box_a', '+Z')
    zb0 = _face_z(before_asm, 'box_b', '-Z')
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_inside_mate(
        window, qapp, monkeypatch, clearance='2')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert seen.get('seeds')[:4] == ('box_a', '+Z', 'box_b', '-Z')
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert CLEARANCE_CALL in text and _last_stmt(text) == CLEARANCE_CALL
    rebuilt = window._mate_result.assembly
    za = _face_z(rebuilt, 'box_a', '+Z')
    zb = _face_z(rebuilt, 'box_b', '-Z')
    assert abs(zb - (za - 0.002)) <= 1e-9
    residuals = _solve_residuals(rebuilt)
    if not residuals:
        solve = getattr(window._mate_result, 'assembly_solve_result', None)
        residuals = getattr(solve, 'residuals', None) or {}
    assert abs(float(residuals['inside'])) <= 1e-12
    call_line = len(text.splitlines())
    assert _status_text(window) == f"Added {CLEARANCE_CALL} at line {call_line}."
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    shot = Path(shots_dir(tmp_path)) / f'inside-mate-dialog-{cache}.png'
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
    names = [m.name for m in restored.mates if getattr(m, 'name', '')]
    assert 'inside' not in names
    assert names == before_names
    assert restored.n_mates == n_before
    assert abs(_face_z(restored, 'box_a', '+Z') - za0) <= 1e-9
    assert abs(_face_z(restored, 'box_b', '-Z') - zb0) <= 1e-9
    assert (len(runs), len(loads)) == (2, 2)


@pytest.mark.xdist_group('app_chrome')
def test_success_e2e_empty_clearance(window, qapp, tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    seen, runs, writes, _loads = _drive_inside_mate(
        window, qapp, monkeypatch, clearance='')
    assert seen.get('committed') is True
    assert len(writes) == 1 and len(runs) == 1
    text = window._editor.text()
    assert _last_stmt(text) == FLUSH_CALL
    assert 'clearance=' not in _last_stmt(text)
    rebuilt = window._mate_result.assembly
    za = _face_z(rebuilt, 'box_a', '+Z')
    zb = _face_z(rebuilt, 'box_b', '-Z')
    assert abs(zb - za) <= 1e-9
    call_line = len(text.splitlines())
    assert _status_text(window) == f"Added {FLUSH_CALL} at line {call_line}."


@pytest.mark.xdist_group('app_chrome')
def test_palette_pose_pin(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMenu
    from kenforma.ui.picking import FacePick as WindowFacePick

    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)

    def fake_exec(menu, *a, **k):
        for action in getattr(menu, '_mate_choices', {}):
            if action.text() == 'Inside':
                return action
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    window._refresh_overlay_lines = lambda: None
    window._toggle_mate_mode()
    window._on_face_selected(WindowFacePick('box_a', 'Box.top'))
    window._on_face_selected(WindowFacePick('box_b', 'Box.bottom'))
    _pump(qapp)
    window._open_mate_palette()
    _pump(qapp)
    text = window._editor.text()
    assert text.count('asm.mate_hinge(') == 1
    assert 'clearance=' not in text[text.rfind('asm.mate_hinge('):]
    rebuilt = window._mate_result.assembly
    za = _face_z(rebuilt, 'box_a', 'Box.top')
    zb = _face_z(rebuilt, 'box_b', 'Box.bottom')
    assert abs(zb - za) <= 1e-9


@pytest.mark.xdist_group('app_chrome')
def test_need_two_parts_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, second=False)
    _load_assembly_file(window, qapp, dest)
    assert inside_mate_disabled_reason(window) == NEED_TWO_PARTS
    added = (
        source.rstrip() + "\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        "box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)\n"
    )
    window._replace_feature_source(added, label='insert second part')
    window._run_now_after_edit()
    _pump(qapp)
    assert inside_mate_disabled_reason(window) == ''
    seen, runs, writes, _loads = _drive_inside_mate(
        window, qapp, monkeypatch, clearance='')
    assert seen.get('first') == TITLE
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == FLUSH_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_need_unit_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(
        tmp_path,
        units_import='from kenforma.units import UnitSystem',
        translate=False)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_inside_mate(
        window, qapp, monkeypatch, clearance='2')
    assert seen.get('note') == NEED_UNIT
    assert seen.get('ok_enabled') is False
    assert writes == []
    fixed = source.replace(
        'from kenforma.units import UnitSystem',
        'from kenforma.units import UnitSystem, mm')
    window._replace_feature_source(fixed, label='import mm')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_inside_mate(
        window, qapp, monkeypatch, clearance='2')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert 'clearance=2.0 * mm' in _last_stmt(window._editor.text())
    assert len(runs) == 1
