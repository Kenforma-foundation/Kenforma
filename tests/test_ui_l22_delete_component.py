"""
tests/test_ui_l22_delete_component.py
====================================
Ctrl+K Delete Component… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Always-append ``asm.delete_instance`` at end of script. Qt-free pins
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
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_delete_component import (
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    CONFIG_OVERRIDES,
    CTX,
    GROUP,
    HAS_MATES,
    HAS_UNNAMED_MATES,
    IN_PATTERN,
    KEY,
    KEYWORDS,
    NEED_COMPONENT,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_delete_component_to_window,
    attach_note_wrap,
    bind_delete_component,
    delete_component_command_enabled,
    delete_component_disabled_reason,
    emit_delete_component_call,
    instance_rows,
    note_fn,
    plan_delete_component,
    preflight_delete_component,
    strip_zwsp,
    wrap_identifier_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_56 = UI / 'product_commands' / 'cmd_56_delete_component.py'
ADAPTER = UI / 'product_delete_component.py'
RUNNER_SEAM_ERROR = 'Execution error: l22 component boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l22 component boom'
BOX_B_CALL = "asm.delete_instance('box_b')"
A_CALL = "a.delete_instance('box_b')"
PUSH_ROD_CALL = "asm.delete_instance('push_rod')"
BOX_B_LABEL = 'box_b — box.kenforma'
LONG_INSTANCE = 'comp_' + ('x' * 35)
FORBIDDEN_REMEDY = ('try again', 'press OK again', 'Fix that line')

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

PART_THIN = PART_BLOCK + """\
part.add_configuration('Thin')
part.configure('Thin', overrides={'Box': {'depth': 4.0 * mm}})
"""

REFUSAL_CONSTANTS = (
    ASSEMBLY_ONLY, NEED_COMPONENT, HAS_MATES, HAS_UNNAMED_MATES, IN_PATTERN,
    CONFIG_OVERRIDES, VERIFY_FAILED, NOT_WRITTEN, UNCHANGED,
)
UNNAMED_BOX_B = (
    "'box_b' is used by an unnamed coincident mate between box_a and box_b. "
    "Add name= to that mate line in the editor, or delete that mate line in "
    "the editor, then reopen Delete Component…"
)


def _write_parts(folder: Path, *, thin=False) -> None:
    text = PART_THIN if thin else PART_BLOCK
    (folder / 'box.kenforma').write_text(text, encoding='utf-8')


def _assembly_body(
    *,
    host='asm',
    third=True,
    translate=True,
    extra='',
    rod=False,
    inserts=True,
    assign=True,
):
    lines = [
        f"{host} = Assembly(",
        "    name='three_box',",
        "    units=UnitSystem('mm', 'degree'),",
        ")",
    ]
    if inserts:
        bind_a = 'box_a = ' if assign else ''
        lines.append(f"{bind_a}{host}.insert('box.kenforma', name='box_a')")
        if assign:
            lines.append('box_a.fixed()')
        else:
            lines.append(f"{host}.instances[0].fixed()")
        if rod:
            lines.append(
                f"rod = {host}.insert('box.kenforma', name='push_rod')")
            if translate:
                lines.append(
                    'rod.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)')
        else:
            bind_b = 'box_b = ' if assign else ''
            lines.append(
                f"{bind_b}{host}.insert('box.kenforma', name='box_b')")
            if translate:
                if assign:
                    lines.append(
                        'box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)')
                else:
                    lines.append(
                        f"{host}.instances[1].translate("
                        '0.0 * mm, 0.0 * mm, 80.0 * mm)')
        if third:
            lines.append(f"box_c = {host}.insert('box.kenforma', name='box_c')")
            if translate:
                lines.append(
                    'box_c.translate(80.0 * mm, 0.0 * mm, 0.0 * mm)')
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
    _write_parts(folder, thin=bool(kwargs.pop('thin', False)))
    return _assembly_body(**kwargs)


def _write_stack(tmp_path, **kwargs) -> tuple[Path, str]:
    folder = tmp_path / 'asm'
    folder.mkdir(parents=True, exist_ok=True)
    source = _assembly_source(folder, **kwargs)
    dest = folder / 'three_box.kenforma'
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


_COMBO_POPUP_TRIES = 6


def _combo_popup_visible(combo) -> bool:
    view = combo.view()
    return view is not None and view.isVisible()


def _click_combo_row(combo, index, qapp):
    """Select ``index`` with a real click on the combo popup view.

    Offscreen / xvfb can delay the popup. Retry ``showPopup`` a bounded
    number of times and fail loudly if it never opens. Never
    ``setCurrentIndex`` as a silent fallback — that would satisfy
    ``currentIndex == index`` without a click.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    combo.setFocus()
    _pump(qapp, 2)
    for _attempt in range(_COMBO_POPUP_TRIES):
        combo.showPopup()
        for _ in range(12):
            qapp.processEvents()
            if _combo_popup_visible(combo):
                break
            QTest.qWait(16)
        if _combo_popup_visible(combo):
            break
        combo.hidePopup()
        _pump(qapp, 2)
    else:
        pytest.fail(
            f'combo popup did not open after {_COMBO_POPUP_TRIES} tries')

    view = combo.view()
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


def _instance_names(assembly) -> list[str]:
    return [i.name for i in assembly.instances]


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


class ComponentHost:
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
            str(tmp_path / 'l22_delete_component.ini'), QSettings.Format.IniFormat))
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
        apply_fn=apply_delete_component_to_window,
        ok_tooltip=OK_TOOLTIP,
    )
    attach_note_wrap(dialog)
    return dialog


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'delete_component'
        assert TITLE == 'Delete Component…'
        assert KEYWORDS == (
            'delete component', 'remove component', 'delete instance',
            'remove part', 'component',
        )
        assert GROUP == 'Assembly' and CTX == 'assembly'
        assert OBJECT_NAME == 'deleteComponentDialog'
        assert OK_TOOLTIP == 'Delete the selected component and re-solve.'
        assert ASSEMBLY_ONLY == (
            'Delete Component works on an assembly. Open an assembly document first.')
        assert NEED_COMPONENT == (
            'This assembly has no components with their own variable. Insert a '
            'part with name= and its own variable in the script, then reopen '
            'Delete Component…')
        assert HAS_MATES == (
            '{name!r} is used by mates {mates}. Delete those mates first with '
            'Ctrl+K Delete Mate…, then reopen Delete Component…')
        assert HAS_UNNAMED_MATES == (
            '{name!r} is used by {mates}. Add name= to that mate line in the '
            'editor, or delete that mate line in the editor, then reopen '
            'Delete Component…')
        assert IN_PATTERN == (
            '{name!r} is part of component pattern {pattern!r}. Delete that '
            'pattern line in the editor, then reopen Delete Component…')
        assert CONFIG_OVERRIDES == (
            'Configuration {config!r} sets {name!r}. Delete its '
            '{apis} lines in the editor, then reopen Delete Component…')
        assert VERIFY_FAILED == (
            '{name!r} is still in the assembly after {line!r} at line '
            '{lineno}. The edit was rolled back. Close this dialog, then reopen '
            'Delete Component…')
        assert 'delete the insert line by hand' not in VERIFY_FAILED
        assert NOT_WRITTEN == (
            'The component was not deleted: {error}. Nothing was written. '
            'Close this dialog, then reopen Delete Component…')
        assert UNCHANGED == (
            'The component was not deleted: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Delete Component…')
        assert emit_delete_component_call('box_b') == BOX_B_CALL
        assert emit_delete_component_call('box_b', host='a') == A_CALL

    def test_reopen_wording(self):
        assert NEED_COMPONENT.endswith('then reopen Delete Component…')
        assert HAS_MATES.endswith('then reopen Delete Component…')
        assert HAS_UNNAMED_MATES.endswith('then reopen Delete Component…')
        assert IN_PATTERN.endswith('then reopen Delete Component…')
        assert CONFIG_OVERRIDES.endswith('then reopen Delete Component…')
        assert VERIFY_FAILED.endswith('then reopen Delete Component…')
        assert NOT_WRITTEN.endswith('then reopen Delete Component…')
        assert UNCHANGED.endswith('then reopen Delete Component…')
        blob = ' '.join(REFUSAL_CONSTANTS)
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob
        assert '\u200b' not in blob
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED


class TestDiscovery:
    def test_exactly_one_delete_component_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'delete_component']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Assembly'
        assert cmd.spec.contexts == frozenset(('assembly',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_56_delete_component')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('remove component', specs)[0].title == TITLE
        assert filter_commands('delete component', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'delete_recent', 'Delete Recent', ('delete recent',), group='File')
        ranked = [c.title for c in filter_commands('delete component', (ours, recent))]
        assert ranked[0] == TITLE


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
    assert delete_component_disabled_reason(part_window) == ASSEMBLY_ONLY


class TestGreyRows:
    def test_assembly_only_need_component_and_ready(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        ready_asm = _run(source, str(dest))
        empty_dest, empty_src = _write_stack(tmp_path / 'empty', inserts=False)
        empty_asm = _run(empty_src, str(empty_dest))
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
        part = SimpleNamespace(
            _last_part=object(), _mate_result=None,
            _editor=SimpleNamespace(text=lambda: PART_BLOCK),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'),
            _editor=SimpleNamespace(text=lambda: ''),
        )
        assert delete_component_disabled_reason(None) == ASSEMBLY_ONLY
        assert delete_component_disabled_reason(part) == ASSEMBLY_ONLY
        assert delete_component_disabled_reason(drawing) == ASSEMBLY_ONLY
        assert delete_component_disabled_reason(missing) == NEED_COMPONENT
        assert delete_component_disabled_reason(assembly) == ''
        assert delete_component_command_enabled(assembly) is True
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
        labels = [row[0] for row in instance_rows(ComponentHost(source, assembly))]
        assert BOX_B_LABEL in labels
        names = [name for _label, name in instance_rows(
            ComponentHost(source, assembly))]
        assert names == ['box_a', 'box_b', 'box_c']
        edit = plan_delete_component(source, 'box_b')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(BOX_B_CALL) == 1
        assert _last_stmt(edit.text) == BOX_B_CALL
        rebuilt = KenformaRunner().run_source(edit.text, str(dest))
        assert _instance_names(rebuilt.assembly) == ['box_a', 'box_c']

        a_dest, a_source = _write_stack(tmp_path / 'host_a', host='a')
        a_edit = plan_delete_component(a_source, 'box_b')
        assert isinstance(a_edit, SourceEdit), a_edit
        assert _last_stmt(a_edit.text) == A_CALL
        assert a_edit.text.count(A_CALL) == 1

        rod_dest, rod_source = _write_stack(
            tmp_path / 'rod', rod=True, third=False)
        rod_edit = plan_delete_component(rod_source, 'push_rod')
        assert isinstance(rod_edit, SourceEdit), rod_edit
        assert _last_stmt(rod_edit.text) == PUSH_ROD_CALL
        assert 'delete_instance(\'rod\')' not in rod_edit.text
        assert rod_edit.text.count(PUSH_ROD_CALL) == 1


class TestNotes:
    def test_has_mates_in_pattern_and_config(self, tmp_path):
        extra = (
            "asm.mate_distance(\n"
            "    box_b.face('-Z'),\n"
            "    box_a.face('+Z'),\n"
            "    5.0 * mm,\n"
            "    name='gap',\n"
            ")\n"
        )
        dest, source = _write_stack(tmp_path, extra=extra)
        assembly = _run(source, str(dest))
        want = HAS_MATES.format(name='box_b', mates="'gap'")
        assert note_fn(('box_b',), assembly=assembly) == want
        host = ComponentHost(source, assembly, file_path=dest)
        before = host._source.encode()
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert host._source.encode() == before

        unnamed_extra = (
            "asm.mate_coincident(\n"
            "    box_b.face('+Y'),\n"
            "    box_a.face('+Y'),\n"
            ")\n"
        )
        u_dest, u_source = _write_stack(tmp_path / 'unnamed', extra=unnamed_extra)
        u_asm = _run(u_source, str(u_dest))
        unnamed = note_fn(('box_b',), assembly=u_asm)
        assert unnamed == UNNAMED_BOX_B
        assert unnamed == HAS_UNNAMED_MATES.format(
            name='box_b',
            mates='an unnamed coincident mate between box_a and box_b')

        pat_extra = (
            "asm.pattern_linear(\n"
            "    box_b, direction='+X', spacing=50.0 * mm, count=2, name='Row',\n"
            ")\n"
        )
        p_dest, p_source = _write_stack(tmp_path / 'pat', extra=pat_extra)
        p_asm = _run(p_source, str(p_dest))
        seed_note = IN_PATTERN.format(name='box_b', pattern='Row')
        member_note = IN_PATTERN.format(name='Row.instance_1', pattern='Row')
        assert note_fn(('box_b',), assembly=p_asm) == seed_note
        assert note_fn(('Row.instance_1',), assembly=p_asm) == member_note
        p_host = ComponentHost(p_source, p_asm, file_path=p_dest)
        p_before = p_host._source.encode()
        refused = apply_delete_component_to_window(p_host, ('box_b',))
        assert isinstance(refused, Refusal)
        assert str(refused) == seed_note
        assert p_host._source.encode() == p_before

        cfg_extra = (
            "asm.add_configuration('Collapsed')\n"
            "asm.set_component_configuration('Collapsed', 'box_b', 'Thin')\n"
        )
        c_dest, c_source = _write_stack(
            tmp_path / 'cfg', extra=cfg_extra, thin=True)
        c_asm = _run(c_source, str(c_dest))
        cfg_want = CONFIG_OVERRIDES.format(
            config='Collapsed', name='box_b',
            apis='set_component_configuration')
        assert note_fn(('box_b',), assembly=c_asm) == cfg_want
        assert 'set_configuration_suppressed' not in cfg_want
        c_host = ComponentHost(c_source, c_asm, file_path=c_dest)
        c_before = c_host._source.encode()
        refused = apply_delete_component_to_window(c_host, ('box_b',))
        assert isinstance(refused, Refusal)
        assert str(refused) == cfg_want
        assert c_host._source.encode() == c_before

        supp_extra = (
            "asm.add_configuration('Collapsed')\n"
            "asm.set_configuration_suppressed('Collapsed', 'box_b', True)\n"
        )
        s_dest, s_source = _write_stack(tmp_path / 'supp', extra=supp_extra)
        s_asm = _run(s_source, str(s_dest))
        supp_want = CONFIG_OVERRIDES.format(
            config='Collapsed', name='box_b',
            apis='set_configuration_suppressed')
        assert note_fn(('box_b',), assembly=s_asm) == supp_want
        assert 'set_component_configuration' not in supp_want


class TestWrapBreaks:
    def test_identifier_dot_and_underscore_not_numeric_dot(self):
        call = "asm.delete_instance('box_b')"
        wrapped = wrap_identifier_breaks(call)
        assert wrapped == "asm.\u200bdelete_\u200binstance('box_\u200bb')"
        assert strip_zwsp(wrapped) == call
        api = wrap_identifier_breaks(
            'set_component_configuration / set_configuration_suppressed')
        assert 'set_\u200bcomponent_\u200bconfiguration' in api
        assert 'set_\u200bconfiguration_\u200bsuppressed' in api
        numeric = wrap_identifier_breaks('spacing=50.0 * mm, count=2')
        assert numeric == 'spacing=50.0 * mm, count=2'
        assert '\u200b' not in numeric


class TestSharedBaseAst:
    def test_uses_combo_clear_dialog_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        for path in (ADAPTER, CMD_56):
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
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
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
                if {'ClearDialogBase', 'ComboClearDialog', 'ComboField',
                    'open_clear_dialog'} <= names:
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
    def test_cmd_56_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_56_delete_component\n'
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
        trigger = bind_delete_component(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        before = _instance_names(assembly)
        assert preflight_delete_component(assembly, 'box_b') == ''
        assert _instance_names(assembly) == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.assembly import Assembly
        import kenforma.ui.product_delete_component as pdc

        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source
        planned = plan_delete_component(source, 'box_b')
        real_verify = pdc._verify_edited_source
        real_delete = Assembly.delete_instance

        def verify_with_noop(text, **kwargs):
            Assembly.delete_instance = lambda *x, **y: None
            try:
                return real_verify(text, **kwargs)
            finally:
                Assembly.delete_instance = real_delete

        monkeypatch.setattr(pdc, '_verify_edited_source', verify_with_noop)
        env_before = dict(os.environ)
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(
            name='box_b', line=BOX_B_CALL, lineno=planned.call_line)
        assert str(refused) == want
        assert host._source.encode() == before.encode()

    def test_post_write_raise_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_delete_component._verify_edited_source', boom)
        env_before = dict(os.environ)
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert host._source.encode() == before

    def test_preflight_raise_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_delete_component.preflight_delete_component',
            boom)
        env_before = dict(os.environ)
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error=RUNNER_TYPED)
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
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_delete_component_to_window(host, ('box_b',))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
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
        edit = apply_delete_component_to_window(host, ('box_b',))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ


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
def test_need_component_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest, _source = _write_stack(tmp_path, inserts=False)
    _load_assembly_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_COMPONENT, 'delete component',
        f'delete-component-need-520-{point_size or "app"}.png')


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
        window, qapp, tmp_path, ASSEMBLY_ONLY, 'delete component',
        f'delete-component-assembly-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_instance_elides_in_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField
    from kenforma.ui.theme import current_theme, set_current_theme

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = ComponentHost(source, assembly, file_path=dest)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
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
def test_has_mates_dialog_disables_ok(qapp, tmp_path):
    extra = (
        "asm.mate_distance(\n"
        "    box_b.face('-Z'),\n"
        "    box_a.face('+Z'),\n"
        "    5.0 * mm,\n"
        "    name='gap',\n"
        ")\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra)
    assembly = _run(source, str(dest))
    host = ComponentHost(source, assembly, file_path=dest)
    before = host._source.encode()
    dialog = _combo_dialog(host)
    try:
        from kenforma.ui.product_clear_dialog_base import ComboClearDialog
        assert isinstance(dialog, ComboClearDialog)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'box_b':
                combo.setCurrentIndex(index)
                break
        qapp.processEvents()
        want = HAS_MATES.format(name='box_b', mates="'gap'")
        assert strip_zwsp(dialog._note.text()) == want
        assert '\u200b' in wrap_identifier_breaks(want)
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
        assert host.writes == []
        assert dialog.last_error == want
        assert dialog._note.toolTip() == want
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._note.toolTip()
    finally:
        _teardown(dialog)


def _drive_delete_component(window, qapp, monkeypatch, pick_name):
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
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'delete component')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_delete_component_dialog', None)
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
        idx = seen['data'].index(pick_name)
        seen['start_index'] = combo.currentIndex()
        _click_combo_row(combo, idx, qapp)
        seen['label'] = combo.currentText()
        seen['note'] = strip_zwsp(dlg._note.text())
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


def _drive_delete_mate(window, qapp, monkeypatch, pick_data):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._ui_window import focus_for_keys, present_active

    present_active(window)
    focus_for_keys(window, window._editor)
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'delete mate')
    _pump(qapp)
    seen = {'first': pal.visible_titles()[0] if pal.visible_titles() else None}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                widget.reject()

    def drive():
        dlg = getattr(window, '_delete_mate_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, ComboClearDialog) and widget.isVisible():
                    dlg = widget
                    break
        if dlg is None:
            return
        combo = dlg._combos[0]
        data = [combo.itemData(i) for i in range(combo.count())]
        idx = data.index(pick_data)
        _click_combo_row(combo, idx, qapp)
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
    return seen


def _bare_combo(qapp, items=('alpha', 'bravo', 'charlie')):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication, QComboBox

    for widget in list(QApplication.topLevelWidgets()):
        try:
            if widget.windowFlags() & Qt.WindowType.Popup:
                widget.hide()
        except RuntimeError:
            pass
    combo = QComboBox()
    combo.addItems(list(items))
    combo.show()
    _pump(qapp, 4)
    return combo


def _dispose_combo(combo, qapp) -> None:
    combo.hidePopup()
    combo.hide()
    combo.deleteLater()
    _pump(qapp, 4)


def test_click_combo_row_uses_the_popup_view(qapp):
    """Fail if ``_click_combo_row`` never clicks the visible popup view."""
    combo = _bare_combo(qapp)
    try:
        _click_combo_row(combo, 1, qapp)
        assert combo.currentIndex() == 1
        assert combo.currentText() == 'bravo'
    finally:
        _dispose_combo(combo, qapp)


def test_click_combo_row_fails_when_popup_never_opens(qapp, monkeypatch):
    """Mutant: a never-open popup must fail loudly, not setCurrentIndex."""
    combo = _bare_combo(qapp)
    try:
        monkeypatch.setattr(
            sys.modules[__name__], '_combo_popup_visible', lambda _c: False)

        def _no_index(*_a, **_k):
            raise AssertionError(
                'setCurrentIndex must not be used as fallback')

        monkeypatch.setattr(combo, 'setCurrentIndex', _no_index)
        with pytest.raises(
                pytest.fail.Exception,
                match=rf'^combo popup did not open after {_COMBO_POPUP_TRIES} tries$'):
            _click_combo_row(combo, 1, qapp)
        assert combo.currentIndex() == 0
    finally:
        _dispose_combo(combo, qapp)


def test_click_combo_row_fails_when_click_does_nothing(qapp, monkeypatch):
    """Mutant: a no-op click must not satisfy currentIndex == index."""
    from PyQt6.QtTest import QTest

    combo = _bare_combo(qapp)
    try:
        monkeypatch.setattr(
            sys.modules[__name__], '_combo_popup_visible', lambda _c: True)
        monkeypatch.setattr(QTest, 'mouseClick', lambda *_a, **_k: None)
        with pytest.raises(AssertionError, match=r'0 == 1'):
            _click_combo_row(combo, 1, qapp)
        assert combo.currentIndex() == 0
    finally:
        _dispose_combo(combo, qapp)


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
    assert _instance_names(assembly) == ['box_a', 'box_b', 'box_c']
    box_c_before = np.array(assembly.get_instance('box_c').transform)
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert BOX_B_LABEL in seen.get('rows', ())
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert BOX_B_CALL in text and _last_stmt(text) == BOX_B_CALL
    rebuilt = window._mate_result.assembly
    assert _instance_names(rebuilt) == ['box_a', 'box_c']
    assert np.array_equal(rebuilt.get_instance('box_c').transform, box_c_before)
    call_line = len(text.splitlines())
    assert _status_text(window) == (
        f"Added {BOX_B_CALL} at line {call_line}.")
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    window._run_now()
    _pump(qapp, 12)
    assert _instance_names(window._mate_result.assembly) == ['box_a', 'box_c']
    assert len(runs) == 2
    shot = Path(shots_dir(tmp_path)) / f'delete-component-dialog-{cache}.png'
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
    assert _instance_names(restored) == ['box_a', 'box_b', 'box_c']
    assert (len(runs), len(loads)) == (3, 3)


@pytest.mark.xdist_group('app_chrome')
def test_need_component_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest, source = _write_stack(tmp_path, inserts=False)
    _load_assembly_file(window, qapp, dest)
    assert delete_component_disabled_reason(window) == NEED_COMPONENT
    added = (
        source.rstrip() + "\n"
        "box_a = asm.insert('box.kenforma', name='box_a')\n"
        "box_a.fixed()\n"
        "box_b = asm.insert('box.kenforma', name='box_b')\n"
        "box_b.translate(0.0 * mm, 0.0 * mm, 80.0 * mm)\n"
    )
    window._replace_feature_source(added, label='insert parts')
    window._run_now_after_edit()
    _pump(qapp)
    assert delete_component_disabled_reason(window) == ''
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('first') == TITLE
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_in_pattern_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    extra = (
        "asm.pattern_linear(\n"
        "    box_b, direction='+X', spacing=50.0 * mm, count=2, name='Row',\n"
        ")\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    want = IN_PATTERN.format(name='box_b', pattern='Row')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    cleaned = source.replace(extra, '')
    window._replace_feature_source(cleaned, label='drop pattern')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_config_overrides_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    extra = (
        "asm.add_configuration('Collapsed')\n"
        "asm.set_component_configuration('Collapsed', 'box_b', 'Thin')\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra, thin=True)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    want = CONFIG_OVERRIDES.format(
        config='Collapsed', name='box_b', apis='set_component_configuration')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    cleaned = source.replace(extra, '')
    window._replace_feature_source(cleaned, label='drop config')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_has_mates_delete_mate_then_ok(window, qapp, tmp_path, monkeypatch):
    extra = (
        "asm.mate_distance(\n"
        "    box_b.face('-Z'),\n"
        "    box_a.face('+Z'),\n"
        "    5.0 * mm,\n"
        "    name='gap',\n"
        ")\n"
    )
    dest, _source = _write_stack(tmp_path, extra=extra)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    want = HAS_MATES.format(name='box_b', mates="'gap'")
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    mate_seen = _drive_delete_mate(window, qapp, monkeypatch, 'gap')
    assert mate_seen.get('committed') is True
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1
    assert strip_zwsp(want) == want


@pytest.mark.xdist_group('app_chrome')
def test_has_unnamed_mates_delete_line_then_ok(
        window, qapp, tmp_path, monkeypatch):
    extra = (
        "asm.mate_coincident(\n"
        "    box_b.face('+Y'),\n"
        "    box_a.face('+Y'),\n"
        ")\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    lineno = next(
        i for i, line in enumerate(source.splitlines(), 1)
        if 'asm.mate_coincident(' in line)
    assert seen.get('note') == HAS_UNNAMED_MATES.format(
        name='box_b',
        mates=f'an unnamed coincident mate between box_a and box_b at line {lineno}')
    assert seen.get('ok_enabled') is False
    assert writes == []
    cleaned = source.replace(extra, '')
    window._replace_feature_source(cleaned, label='drop unnamed mate')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == BOX_B_CALL
    assert len(runs) == 1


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


def _apply_dejavu_qss(qapp, *, kind, size):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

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
    set_current_theme(PALETTE_A, settings=None)
    qapp.setPalette(qapp.style().standardPalette())
    qapp.setFont(font)
    qapp.setStyleSheet(
        application_stylesheet(PALETTE_A)
        + f'\nQWidget {{ font-family: "DejaVu Sans"; {css} }}'
    )
    qapp.processEvents()
    return previous, font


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


def _assert_wrapped_lines_complete(shown, font, width):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics

    metrics = QFontMetrics(font)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    bounds = metrics.boundingRect(0, 0, width, 10000, flags, shown)
    lines = _wrapped_note_lines(shown, font, width)
    assert lines
    line_ok = True
    for line in lines:
        visible = line.replace('\n', '').replace('\u200b', '')
        if not visible.strip():
            continue
        if metrics.horizontalAdvance(visible.rstrip()) > width:
            line_ok = False
            break
    zwsp_breaks = True
    for index, line in enumerate(lines[:-1]):
        if '\u200b' not in line and not line.endswith(('\u200b', ' ', '-')):
            nxt = lines[index + 1][:1]
            if nxt and nxt not in ' \u200b':
                zwsp_breaks = False
                break
    assert bounds.width() <= width or zwsp_breaks
    assert line_ok or zwsp_breaks
    return lines, metrics


def _assert_mutant_without_zwsp_fails(shown, font, width, token):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics

    bare = strip_zwsp(shown)
    assert '\u200b' not in bare
    metrics = QFontMetrics(font)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    bounds = metrics.boundingRect(0, 0, width, 10000, flags, bare)
    lines = _wrapped_note_lines(bare, font, width)
    overflow = bounds.width() > width
    for line in lines:
        visible = line.replace('\n', '')
        if visible.strip() and metrics.horizontalAdvance(visible.rstrip()) > width:
            overflow = True
    if token:
        overflow = overflow or metrics.horizontalAdvance(token) > width
    assert overflow, (token, width, bounds.width(), lines)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 12), ('pt', 14)])
def test_note_tokens_fit_at_min_width(qapp, tmp_path, kind, size):
    extra = (
        "asm.add_configuration('Collapsed')\n"
        "asm.set_component_configuration('Collapsed', 'box_b', 'Thin')\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra, thin=True)
    assembly = _run(source, str(dest))
    host = ComponentHost(source, assembly, file_path=dest)
    previous, font = _apply_dejavu_qss(qapp, kind=kind, size=size)
    dialog = None
    try:
        dialog = _combo_dialog(host)
        dialog.setFont(font)
        dialog.setMinimumWidth(0)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'box_b':
                combo.setCurrentIndex(index)
                break
        hint = int(dialog.minimumSizeHint().width() or 0)
        pin_width = hint if hint > 0 else 220
        for width in dict.fromkeys((pin_width, 220)):
            dialog.resize(int(width), max(dialog.height(), 1))
            _pump(qapp)
            dialog._fit_note()
            _pump(qapp)
            note = dialog._note
            shown = note.text()
            want = CONFIG_OVERRIDES.format(
                config='Collapsed', name='box_b',
                apis='set_component_configuration')
            assert strip_zwsp(shown) == want
            assert 'set_\u200bcomponent_\u200bconfiguration' in shown
            assert 'set_configuration_suppressed' not in strip_zwsp(shown)
            assert dialog.last_error == want
            assert dialog._note.toolTip() == want
            assert '\u200b' not in dialog.last_error
            inner = max(1, int(note.width()))
            _assert_wrapped_lines_complete(shown, note.font(), inner)
            _assert_mutant_without_zwsp_fails(
                shown, note.font(), inner, 'set_component_configuration')
        failed = VERIFY_FAILED.format(
            name='box_b', line=BOX_B_CALL, lineno=12)
        dialog.set_status(failed)
        _pump(qapp)
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        shown = dialog._note.text()
        assert strip_zwsp(shown) == failed
        assert "asm.\u200bdelete_\u200binstance" in shown
        assert dialog.last_error == failed
        assert dialog._note.toolTip() == failed
        inner = max(1, int(dialog._note.width()))
        _assert_wrapped_lines_complete(shown, dialog._note.font(), inner)
        _assert_mutant_without_zwsp_fails(
            shown, dialog._note.font(), inner, "asm.delete_instance('box_b')")
    finally:
        _teardown(dialog)
        _restore_dejavu_qss(qapp, previous)
