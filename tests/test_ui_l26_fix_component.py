"""
tests/test_ui_l26_fix_component.py
=================================
Ctrl+K Fix Component… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Always-append ``asm.mate_fixed`` at end of script. Qt-free pins
run without a display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    _RANK_TITLE,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_fix_component import (
    ADDED_LINE,
    ALREADY_FIXED,
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    MOVES_TO_ORIGIN,
    NAME_TAKEN,
    NEED_COMPONENT,
    NO_CACHE_ENV,
    NOT_SETTLED,
    NOT_WRITTEN,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_fix_component_to_window,
    attach_note_wrap,
    bind_fix_component,
    emit_fix_component_call,
    fix_component_command_enabled,
    fix_component_disabled_reason,
    instance_rows,
    note_fn,
    plan_fix_component,
    preflight_fix_component,
    strip_zwsp,
    wrap_identifier_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_61 = UI / 'product_commands' / 'cmd_61_fix_component.py'
ADAPTER = UI / 'product_fix_component.py'
BOX_B_CALL = 'asm.mate_fixed(box_b)'
A_CALL = 'a.mate_fixed(box_b)'
BOX_B_LABEL = 'box_b — box.kenforma'
LONG_INSTANCE = 'comp_' + ('x' * 35)
FORBIDDEN_REMEDY = ('try again', 'press OK again', 'Fix that line')
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}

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

REFUSAL_CONSTANTS = (
    ASSEMBLY_ONLY, NEED_COMPONENT, ALREADY_FIXED, NAME_TAKEN, NOT_SETTLED,
    VERIFY_FAILED, NOT_WRITTEN, UNCHANGED,
)
DISTANCE_NAMED_BOX_B = (
    "asm.mate_distance(\n"
    "    box_b.face('-Z'),\n"
    "    box_a.face('+Z'),\n"
    "    40.0 * mm,\n"
    "    name='box_b',\n"
    ")\n"
)
DISTANCE_NAMED_GAP = (
    "asm.mate_distance(\n"
    "    box_b.face('-Z'),\n"
    "    box_a.face('+Z'),\n"
    "    40.0 * mm,\n"
    "    name='gap',\n"
    ")\n"
)


def _write_parts(folder: Path) -> None:
    (folder / 'box.kenforma').write_text(PART_BLOCK, encoding='utf-8')


def _assembly_body(
    *,
    host='asm',
    second=True,
    translate=True,
    extra='',
    inserts=True,
    assign=True,
    fixed_a=True,
    translate_a=False,
    z='40.0',
):
    lines = [
        f"{host} = Assembly(",
        "    name='two_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
    ]
    if inserts:
        bind_a = 'box_a = ' if assign else ''
        lines.append(f"{bind_a}{host}.insert('box.kenforma', name='box_a')")
        if assign:
            if translate_a:
                lines.append(
                    'box_a.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)')
            if fixed_a:
                lines.append('box_a.fixed()')
        else:
            lines.append(f"{host}.instances[0].fixed()")
        if second:
            bind_b = 'box_b = ' if assign else ''
            lines.append(
                f"{bind_b}{host}.insert('box.kenforma', name='box_b')")
            if translate:
                if assign:
                    lines.append(
                        f'box_b.translate(0.0 * mm, 0.0 * mm, {z} * mm)')
                else:
                    lines.append(
                        f"{host}.instances[1].translate("
                        f'0.0 * mm, 0.0 * mm, {z} * mm)')
    body = '\n'.join(lines) + '\n'
    if extra:
        body += extra if extra.endswith('\n') else extra + '\n'
    header = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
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


def _select_data(combo, data) -> None:
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _fixed_mates(assembly):
    out = []
    for mate in getattr(assembly, 'mates', ()) or ():
        kind = getattr(mate, 'kind', None)
        raw = getattr(kind, 'name', None) or str(kind or '')
        if str(raw).rsplit('.', 1)[-1].upper() == 'FIXED':
            out.append(mate)
    return out


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _snapshot_app(app):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme

    app.setPalette(app.style().standardPalette())
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _restore_app(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.setFont(font)


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import current_theme

    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


class FixHost:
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
            str(tmp_path / 'l26_fix_component.ini'), QSettings.Format.IniFormat))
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


def _combo_dialog(host):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField(
            'Component', 'Component', lambda _s: instance_rows(host)),),
        note_fn=lambda sel: note_fn(
            sel, assembly=getattr(host._mate_result, 'assembly', None)),
        apply_fn=apply_fix_component_to_window,
        ok_tooltip=OK_TOOLTIP,
    )
    attach_note_wrap(dialog)
    return dialog


def _string_constants(tree) -> list[str]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
    return out


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'fix_component'
        assert TITLE == 'Fix Component…'
        assert KEYWORDS == (
            'fix component', 'ground component', 'anchor component', 'fixed',
        )
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert OBJECT_NAME == 'fixComponentDialog'
        assert OK_TOOLTIP == 'Fix the selected component and re-solve.'
        assert ASSEMBLY_ONLY == (
            'Fix Component works on an assembly. Open an assembly document first.')
        assert NEED_COMPONENT == (
            'This assembly has no components with their own variable. Insert a '
            'part with name= and its own variable in the script, then reopen '
            'Fix Component…')
        assert ALREADY_FIXED == (
            '{name!r} is already fixed by mate {mate!r}. Choose another component.')
        assert NAME_TAKEN == (
            'A mate is already named {name!r}, and the fixed mate would take '
            'that name. Rename that mate in the script, then reopen Fix Component…')
        assert NOT_SETTLED == (
            'The assembly did not settle with {line!r} at line {lineno}. The '
            'edit was rolled back. Delete or change the mates that place '
            '{name!r} in the editor, then reopen Fix Component…')
        assert VERIFY_FAILED == (
            '{name!r} is not fixed after {line!r} at line {lineno}. The edit '
            'was rolled back. Close this dialog, then reopen Fix Component…')
        assert UNCHANGED == (
            'The component was not fixed: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Fix Component…')
        assert NOT_WRITTEN == (
            'The component was not fixed: {error}. Nothing was written. '
            'Close this dialog, then reopen Fix Component…')
        assert MOVES_TO_ORIGIN == (
            'Fixing {name!r} anchors it at the assembly origin, as '
            'Assembly.mate_fixed does.')
        assert ADDED_LINE == 'Added {call} at line {lineno}.'
        assert emit_fix_component_call('box_b') == BOX_B_CALL
        assert emit_fix_component_call('box_b', host='a') == A_CALL
        assert "name='box_b'" not in emit_fix_component_call('box_b')

    def test_reopen_wording(self):
        assert NEED_COMPONENT.endswith('then reopen Fix Component…')
        assert NAME_TAKEN.endswith('then reopen Fix Component…')
        assert NOT_SETTLED.endswith('then reopen Fix Component…')
        assert VERIFY_FAILED.endswith('then reopen Fix Component…')
        assert UNCHANGED.endswith('then reopen Fix Component…')
        assert NOT_WRITTEN.endswith('then reopen Fix Component…')
        blob = ' '.join(REFUSAL_CONSTANTS)
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob
        assert '\u200b' not in blob
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED

    def test_adapter_ast_forbids_stale_remedies(self):
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        blob = ' '.join(_string_constants(tree))
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob


class TestDiscovery:
    def test_exactly_one_fix_component_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'fix_component']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_61_fix_component')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('fix component', specs)[0].title == TITLE
        assert filter_commands('ground component', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'fix_recent', 'Fix Recent', ('fix recent',), group='File')
        ranked = [c.title for c in filter_commands('fix component', (ours, recent))]
        assert ranked[0] == TITLE

    def test_existing_top_rows_unchanged(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)

        def top(query, catalog=specs):
            rows = filter_commands(query, catalog)
            return rows[0].title if rows else None

        assert top('fix') == 'Repair Sketch…'
        assert top('fix component') == TITLE
        assert top('fix c') == TITLE
        assert top('fixed') == TITLE
        assert top('ground') == TITLE
        rank = _RANK_TITLE[KEY]
        assert not rank.casefold().startswith('fix')
        assert rank != 'zexte host links…'
        assert top('round') == 'Fillet…'
        assert top('roun') == 'Fillet…'
        assert top('ground component') == TITLE
        assert top('delete component') == 'Delete Component…'
        assert top('inside mate') == 'Inside Mate…'
        assert top('delete mate') == 'Delete Mate…'

        main_specs = [spec for spec in specs if spec.key != KEY]
        stolen = []
        folded = rank.casefold()
        for start in range(len(folded)):
            for stop in range(start + 3, len(folded) + 1):
                query = folded[start:stop]
                main_first = top(query, main_specs)
                if main_first is None:
                    continue
                got = top(query, specs)
                if got != main_first:
                    stolen.append((query, got, main_first))
        assert stolen == [], stolen

        from kenforma.ui.command_palette import bind_catalog
        dummy = SimpleNamespace(trigger=lambda: None)
        for context, sketch in (
            ('part', False),
            ('part', True),
            ('assembly', False),
        ):
            window = SimpleNamespace(
                _mate_result=(
                    SimpleNamespace(assembly=object())
                    if context == 'assembly' else None),
                _last_part=object() if context != 'assembly' else None,
                _file_path=None,
                _repair_sketch_action=dummy,
                _viewport=SimpleNamespace(sketch_draw_mode=sketch),
            )
            live = bind_catalog(window, context=context)
            live_specs = [row.spec for row in live]
            bound = {spec.key for spec in live_specs}
            live_specs = live_specs + [
                spec for spec in COMMAND_REGISTRY if spec.key not in bound]
            assert top('fix', live_specs) == 'Repair Sketch…', (
                context, sketch)
            assert top('fix component', live_specs) == TITLE, (
                context, sketch)

    def test_rank_title_mutant_steals_fix(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)

        def top(query):
            rows = filter_commands(query, specs)
            return rows[0].title if rows else None

        rank = _RANK_TITLE.pop(KEY)
        try:
            try:
                assert top('fix') == 'Repair Sketch…'
            except AssertionError:
                return
            raise AssertionError(
                'mutant removing the rank key must fail the pin')
        finally:
            _RANK_TITLE[KEY] = rank

    def test_rank_title_mutant_steals_round(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)

        def top(query):
            rows = filter_commands(query, specs)
            return rows[0].title if rows else None

        previous = _RANK_TITLE[KEY]
        _RANK_TITLE[KEY] = 'zexte ground body…'
        try:
            try:
                assert top('round') == 'Fillet…'
            except AssertionError:
                return
            raise AssertionError(
                "mutant restoring 'zexte ground body…' must fail the round pin")
        finally:
            _RANK_TITLE[KEY] = previous


def test_hidden_in_part_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY for row in drawing)
    part_window = SimpleNamespace(
        _mate_result=None,
        _last_part=object(),
        _file_path=None,
        _editor=SimpleNamespace(text=lambda: PART_BLOCK),
    )
    part = bind_catalog(part_window, context='part')
    rows = [row for row in part if row.spec.key == KEY]
    assert rows
    assert spec_should_grey(rows[0].spec, part_window) is True
    assert fix_component_disabled_reason(part_window) == ASSEMBLY_ONLY


class TestGreyRows:
    def test_assembly_only_need_component_and_ready(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        ready_asm = _run(source, str(dest))
        empty_dest, empty_src = _write_stack(tmp_path / 'empty', inserts=False)
        empty_asm = _run(empty_src, str(empty_dest))
        no_var_dest, no_var_src = _write_stack(
            tmp_path / 'novar', assign=False, second=False)
        no_var_asm = _run(no_var_src, str(no_var_dest))
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=ready_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: source),
        )
        missing = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=empty_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: empty_src),
        )
        no_var = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=no_var_asm),
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: no_var_src),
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
        assert fix_component_disabled_reason(None) == ASSEMBLY_ONLY
        assert fix_component_disabled_reason(part) == ASSEMBLY_ONLY
        assert fix_component_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert fix_component_disabled_reason(missing) == NEED_COMPONENT
        assert fix_component_disabled_reason(no_var) == NEED_COMPONENT
        assert fix_component_disabled_reason(assembly) == ''
        assert fix_component_command_enabled(assembly) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY)
        assert spec_should_grey(cmd.spec, part) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, assembly) is False


class TestEmit:
    def test_appended_line_host_and_variable_name(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        labels = [row[0] for row in instance_rows(FixHost(source, assembly))]
        assert BOX_B_LABEL in labels
        names = [name for _label, name in instance_rows(
            FixHost(source, assembly))]
        assert names == ['box_a', 'box_b']
        edit = plan_fix_component(source, 'box_b')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(BOX_B_CALL) == 1
        assert _last_stmt(edit.text) == BOX_B_CALL
        assert "name='box_b'" not in _last_stmt(edit.text)
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert rebuilt.success
        mates = _fixed_mates(rebuilt.assembly)
        assert len(mates) == 1
        assert mates[0].name == 'box_b'
        # Issue #89: mate_fixed preserves box_b's current pose by default
        assert np.allclose(
            rebuilt.assembly.get_instance('box_b').transform,
            assembly.get_instance('box_b').transform)

        a_dest, a_source = _write_stack(tmp_path / 'host_a', host='a')
        a_edit = plan_fix_component(a_source, 'box_b')
        assert isinstance(a_edit, SourceEdit), a_edit
        assert _last_stmt(a_edit.text) == A_CALL
        assert a_edit.text.count(A_CALL) == 1


class TestNotes:
    def test_already_fixed_name_taken_and_moves(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        want_a = (MOVES_TO_ORIGIN.format(name='box_a'), True)
        want_b = (MOVES_TO_ORIGIN.format(name='box_b'), True)
        assert note_fn(('box_a',), assembly) == want_a
        assert note_fn(('box_b',), assembly) == want_b

        taken_dest, taken_src = _write_stack(
            tmp_path / 'taken', extra=DISTANCE_NAMED_BOX_B)
        taken_asm = _run(taken_src, str(taken_dest))
        assert note_fn(('box_b',), taken_asm) == NAME_TAKEN.format(name='box_b')
        assert note_fn(('box_a',), taken_asm) == want_a

        fixed_src = source.rstrip() + '\n' + BOX_B_CALL + '\n'
        fixed_asm = _run(fixed_src, str(dest))
        assert note_fn(('box_b',), fixed_asm) == ALREADY_FIXED.format(
            name='box_b', mate='box_b')
        assert note_fn(('box_a',), fixed_asm) == want_a


class TestSharedBaseAst:
    def test_uses_combo_clear_dialog_and_no_local_helpers(self):
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [
            node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
        cmd_tree = ast.parse(CMD_61.read_text(encoding='utf-8'))
        for path, tree in ((ADAPTER, adapter), (CMD_61, cmd_tree)):
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (path.name, names & FORBIDDEN_HELPERS)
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
        found = False
        for node in ast.walk(adapter):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if {'ComboClearDialog', 'ComboField', 'open_clear_dialog'} <= names:
                    found = True
        assert found is True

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
    def test_cmd_61_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_61_fix_component\n'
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
        trigger = bind_fix_component(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = _fixed_mates(assembly)
        assert preflight_fix_component(assembly, 'box_b') == ''
        assert _fixed_mates(assembly) == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_not_settled_rolls_back(self, tmp_path, monkeypatch):
        import kenforma.ui.product_fix_component as pfc

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(
            tmp_path, fixed_a=False, translate_a=True, extra=DISTANCE_NAMED_GAP)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_fix_component(source, 'box_b')
        real_verify = pfc._verify_edited_source
        recorded = {'converged': None}

        def verify_maybe_unsettled(text, **kwargs):
            result = real_verify(text, **kwargs)
            solve = getattr(result, 'assembly_solve_result', None)
            if solve is None:
                solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
            recorded['converged'] = bool(getattr(solve, 'converged', False))
            if recorded['converged']:
                return SimpleNamespace(
                    success=True,
                    assembly=result.assembly,
                    assembly_solve_result=SimpleNamespace(
                        converged=False,
                        residuals=getattr(solve, 'residuals', None) or {},
                    ),
                    errors=(),
                )
            return result

        monkeypatch.setattr(pfc, '_verify_edited_source', verify_maybe_unsettled)
        env_before = dict(os.environ)
        refused = apply_fix_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_SETTLED.format(
            line=BOX_B_CALL, lineno=planned.call_line, name='box_b')
        assert str(refused) == want
        assert host._source.encode() == before
        if recorded['converged']:
            recorded['used_monkeypatch'] = True

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        import kenforma.ui.product_fix_component as pfc

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        planned = plan_fix_component(source, 'box_b')
        real_verify = pfc._verify_edited_source

        def verify_without_fixed(text, **kwargs):
            result = real_verify(text, **kwargs)
            assembly = result.assembly
            stripped = tuple(
                mate for mate in getattr(assembly, 'mates', ()) or ()
                if str(getattr(getattr(mate, 'kind', None), 'name', '')).upper()
                != 'FIXED')
            fake = SimpleNamespace(
                mates=stripped,
                instances=getattr(assembly, 'instances', ()),
                get_instance=assembly.get_instance,
                _last_solve=getattr(assembly, '_last_solve', None),
            )
            return SimpleNamespace(
                success=True,
                assembly=fake,
                assembly_solve_result=getattr(result, 'assembly_solve_result', None),
                errors=(),
            )

        monkeypatch.setattr(pfc, '_verify_edited_source', verify_without_fixed)
        env_before = dict(os.environ)
        refused = apply_fix_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(
            name='box_b', line=BOX_B_CALL, lineno=planned.call_line)
        assert str(refused) == want
        assert host._source.encode() == before

    def test_post_write_raise_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError('boom')

        monkeypatch.setattr(
            'kenforma.ui.product_fix_component._verify_edited_source', boom)
        env_before = dict(os.environ)
        refused = apply_fix_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error='boom')
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert host._source.encode() == before

    def test_preflight_raise_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError('boom')

        monkeypatch.setattr(
            'kenforma.ui.product_fix_component.preflight_fix_component',
            boom)
        env_before = dict(os.environ)
        refused = apply_fix_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error='boom')
        assert str(refused) == want
        assert 'The edit was rolled back' not in want
        assert 'Nothing was written' in want
        assert host._source.encode() == before
        assert host.writes == []

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest, source = _write_stack(tmp_path)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_fix_component_to_window(host, ('box_b',))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = FixHost(source, _run(source, str(dest)), file_path=dest)
        monkeypatch.setenv(CHECKPOINT_ENV, '1')
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        seen = []
        real_run = KenformaRunner.run

        def spy_run(self, path, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real_run(self, path, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run', spy_run)
        edit = apply_fix_component_to_window(host, ('box_b',))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ


def _grey_reason_fits(window, qapp, tmp_path, reason, query, shot_name):
    from PyQt6.QtGui import QFontMetrics
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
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
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
        return str(shot)
    finally:
        if pal is not None:
            pal.hide()
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_need_component_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest, _source = _write_stack(tmp_path, assign=False, second=False)
    _load_assembly_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_COMPONENT, 'fix component',
        f'fix-component-need-520-{point_size or "app"}.png')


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
        window, qapp, tmp_path, ASSEMBLY_ONLY, 'fix component',
        f'fix-component-assembly-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_instance_elides_in_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = FixHost(source, assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField(
            'Component', 'Component',
            lambda _s: ((LONG_INSTANCE, LONG_INSTANCE),)),),
        note_fn=lambda _s: '',
        apply_fn=lambda _w, _s: None,
        ok_tooltip=OK_TOOLTIP,
    )
    try:
        if point_size is not None:
            probe = QFont(dialog.font())
            probe.setPointSize(point_size)
            dialog.setFont(probe)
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
        assert len(full) == 40
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_name_taken_dialog_disables_ok(qapp, tmp_path):
    dest, source = _write_stack(tmp_path, extra=DISTANCE_NAMED_BOX_B)
    assembly = _run(source, str(dest))
    host = FixHost(source, assembly, file_path=dest)
    before = host._source.encode()
    dialog = _combo_dialog(host)
    try:
        from kenforma.ui.product_clear_dialog_base import ComboClearDialog
        assert isinstance(dialog, ComboClearDialog)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        _select_data(combo, 'box_b')
        qapp.processEvents()
        want = NAME_TAKEN.format(name='box_b')
        assert strip_zwsp(dialog._note.text()) == want
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
        assert host.writes == []
        assert dialog.last_error == want
        assert dialog._note.toolTip() == want
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._note.toolTip()
        _select_data(combo, 'box_a')
        qapp.processEvents()
        assert strip_zwsp(dialog._note.text()) == MOVES_TO_ORIGIN.format(
            name='box_a')
        assert dialog._ok.isEnabled() is True
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', ['13px', '14pt'])
def test_name_taken_and_not_settled_notes_fit(qapp, tmp_path, font_spec):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics
    from ._qt import shots_dir

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = FixHost(source, assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    dialog = _combo_dialog(host)
    try:
        probe = QFont(dialog.font())
        if font_spec.endswith('px'):
            probe.setPixelSize(int(font_spec[:-2]))
        else:
            probe.setPointSize(int(font_spec[:-2]))
        dialog.setFont(probe)
        dialog._note.setFont(probe)
        dialog.show()
        _pump(qapp)
        long_name = LONG_INSTANCE
        assert len(long_name) == 40
        notes = (
            NAME_TAKEN.format(name=long_name),
            NOT_SETTLED.format(
                line=f'asm.mate_fixed({long_name})', lineno=13,
                name=long_name),
        )
        for note_text in notes:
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
            hfw = note.heightForWidth(span)
            assert note.height() >= max(int(hfw or 0), int(bounds.height()))
            assert '\u200b' in note.text()
            assert '\u200b' not in dialog.last_error
            assert '\u200b' not in dialog._error
            assert '\u200b' not in note.toolTip()
            assert strip_zwsp(note.text()) == note_text
            assert wrap_identifier_breaks(note_text) == note.text()
        shot = Path(shots_dir(tmp_path)) / f'fix-component-note-{font_spec}.png'
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


def _drive_fix_component(window, qapp, monkeypatch, pick_name, *, click_ok=True):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import (
        ClearDialogBase, ComboClearDialog,
    )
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
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'fix component')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_fix_component_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, ComboClearDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['is_base'] = isinstance(dlg, ClearDialogBase)
        if dlg is None:
            return
        combo = dlg._combos[0]
        seen['rows'] = [combo.itemText(i) for i in range(combo.count())]
        seen['data'] = [combo.itemData(i) for i in range(combo.count())]
        _select_data(combo, pick_name)
        _pump(qapp, 4)
        seen['label'] = combo.currentText()
        seen['note'] = strip_zwsp(dlg._note.text())
        seen['ok_enabled'] = dlg._ok.isEnabled()
        if click_ok and dlg._ok.isEnabled():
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
@pytest.mark.parametrize('cache', ['off', 'on'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    before_asm = window._mate_result.assembly
    assert note_fn(('box_a',), before_asm) == (
        MOVES_TO_ORIGIN.format(name='box_a'), True)
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert BOX_B_LABEL in seen.get('rows', ())
    assert seen.get('note') == MOVES_TO_ORIGIN.format(name='box_b')
    assert seen.get('ok_enabled') is True
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert BOX_B_CALL in text and _last_stmt(text) == BOX_B_CALL
    rebuilt = window._mate_result.assembly
    mates = _fixed_mates(rebuilt)
    assert len(mates) == 1
    assert mates[0].name == 'box_b'
    # Issue #89: mate_fixed preserves box_b's posed translation [0, 0, 0.04] m
    box_b_tf = rebuilt.get_instance('box_b').transform
    assert np.allclose(box_b_tf[:3, :3], np.eye(3))
    assert np.allclose(box_b_tf[:3, 3], [0.0, 0.0, 0.04])
    solve = getattr(window._mate_result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(rebuilt, '_last_solve', None)
    assert getattr(solve, 'converged', False) is True
    call_line = len(text.splitlines())
    assert _status_text(window) == ADDED_LINE.format(
        call=BOX_B_CALL, lineno=call_line)
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    shot = Path(shots_dir(tmp_path)) / f'fix-component-dialog-{cache}.png'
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
    assert _fixed_mates(restored) == []
    assert (len(runs), len(loads)) == (2, 2)


@pytest.mark.xdist_group('app_chrome')
def test_name_taken_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, extra=DISTANCE_NAMED_BOX_B)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_b')
    want = NAME_TAKEN.format(name='box_b')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    cleaned = source.replace(DISTANCE_NAMED_BOX_B, DISTANCE_NAMED_GAP)
    window._replace_feature_source(cleaned, label='rename mate')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('note') == MOVES_TO_ORIGIN.format(name='box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_need_component_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, assign=False, second=False)
    _load_assembly_file(window, qapp, dest)
    assert fix_component_disabled_reason(window) == NEED_COMPONENT
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    pal._query.setText('fix component')
    _pump(qapp)
    item, _row = _row_item(pal, KEY)
    assert item.toolTip() == NEED_COMPONENT
    pal.hide()
    assigned = source.replace(
        "asm.insert('box.kenforma', name='box_a')\n"
        "asm.instances[0].fixed()\n",
        "box_a = asm.insert('box.kenforma', name='box_a')\n"
        "box_a.fixed()\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        "box_b.translate(0.0 * mm, 0.0 * mm, 40.0 * mm)\n",
    )
    assert assigned != source
    window._replace_feature_source(assigned, label='give it a variable')
    window._run_now_after_edit()
    _pump(qapp)
    assert fix_component_disabled_reason(window) == ''
    seen, runs, writes, _loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('first') == TITLE
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_already_fixed_choose_other_enables_ok(
        window, qapp, tmp_path, monkeypatch):
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('committed') is True
    assert len(writes) == 1
    seen, _runs, writes, _loads = _drive_fix_component(
        window, qapp, monkeypatch, 'box_a', click_ok=False)
    assert seen.get('note') == MOVES_TO_ORIGIN.format(name='box_a')
    assert seen.get('ok_enabled') is True
    rebuilt = window._mate_result.assembly
    assert note_fn(('box_b',), rebuilt) == ALREADY_FIXED.format(
        name='box_b', mate='box_b')
    assert note_fn(('box_a',), rebuilt) == (
        MOVES_TO_ORIGIN.format(name='box_a'), True)
