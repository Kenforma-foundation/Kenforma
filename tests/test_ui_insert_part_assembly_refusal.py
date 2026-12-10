"""
tests/test_ui_insert_part_assembly_refusal.py
=============================================
Insert part… with an assembly file names the real problem and points
at Assembly ▸ Insert Assembly… — the mirror of #4523's CHILD_IS_PART
(#4523 UXC follow-up). Today the line is written and the kernel makes
an instance with no Part. Pure Python except the two window pins.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.insert_part import (  # noqa: E402
    INSERT_LABEL,
    PART_IS_ASSEMBLY,
    InsertPlan,
    assembly_variable,
    plan_insert,
    write_insert,
    _parse,
)
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.subassembly_emit import INSERT_TITLE as ASM_TITLE  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSEMBLY = (
    "from kenforma.assembly import Assembly\n"
    "assy = Assembly(name='stack')\n"
)
CHILD_ASSEMBLY = (
    "from kenforma.assembly import Assembly\n"
    "sub = Assembly(name='sub')\n"
)
PART = (
    "from kenforma.part import Part\n"
    "part = Part(name='bracket')\n"
)
MIXED = (
    "from kenforma.assembly import Assembly\n"
    "from kenforma.part import Part\n"
    "part = Part(name='bracket')\n"
    "sub = Assembly(name='sub')\n"
)
HELPER_PART = (
    "from kenforma.part import Part\n"
    "from kenforma.assembly import Assembly\n"
    "def mk():\n"
    "    return Part(name='bracket')\n"
    "part = mk()\n"
    "sub = Assembly(name='sub')\n"
)
ALIASED_PART = (
    "from kenforma.part import Part as P\n"
    "from kenforma.assembly import Assembly\n"
    "part = P(name='bracket')\n"
    "sub = Assembly(name='sub')\n"
)
ANNOTATED_PART = (
    "from kenforma.part import Part\n"
    "from kenforma.assembly import Assembly\n"
    "part: Part = Part(name='bracket')\n"
    "sub = Assembly(name='sub')\n"
)
ATTR_PART = (
    "import kenforma.part as kp\n"
    "from kenforma.assembly import Assembly\n"
    "part = kp.Part(name='bracket')\n"
    "sub = Assembly(name='sub')\n"
)
HELPER_ASM = (
    "from kenforma.assembly import Assembly\n"
    "def mk():\n"
    "    return Assembly(name='sub')\n"
    "sub = mk()\n"
)
ALIASED_ASM = (
    "from kenforma.assembly import Assembly as A\n"
    "sub = A(name='sub')\n"
)
ANNOTATED_ASM = (
    "from kenforma.assembly import Assembly\n"
    "sub: Assembly = Assembly(name='sub')\n"
)
ATTR_ASM = (
    "import kenforma.assembly as ka\n"
    "sub = ka.Assembly(name='sub')\n"
)
LATIN1_ASSEMBLY = (
    "from kenforma.assembly import Assembly\n"
    "sub = Assembly(name='caf\xe9')\n"
).encode('latin-1')
HOST_ANNOTATED = (
    "from kenforma.assembly import Assembly\n"
    "assy: Assembly = Assembly(name='stack')\n"
)
HOST_ALIASED = (
    "from kenforma.assembly import Assembly as A\n"
    "assy = A(name='stack')\n"
)
HOST_ATTR = (
    "import kenforma.assembly as ka\n"
    "assy = ka.Assembly(name='stack')\n"
)
SYS_EXIT = (
    "from kenforma.assembly import Assembly\n"
    "import os\n"
    "import sys\n"
    "sub = Assembly(name='sub')\n"
    "os.chdir('/')\n"
    "sys.path.append('/tmp/not-a-kenforma-insert-path')\n"
    "sys.exit(1)\n"
    "part = make_part()\n"
)
AMBIGUOUS_ALIASED_ASM = (
    "from kenforma.assembly import Assembly as A\n"
    "sub = A(name='sub')\n"
    "part = make_part()\n"
)
AMBIGUOUS_ANNOTATED_ASM = (
    "from kenforma.assembly import Assembly\n"
    "sub: Assembly = Assembly(name='sub')\n"
    "part = make_part()\n"
)
AMBIGUOUS_ATTR_ASM = (
    "import kenforma.assembly as ka\n"
    "sub = ka.Assembly(name='sub')\n"
    "part = make_part()\n"
)
SAFE_DOTTED_ASM = (
    "import kenforma.assembly as ka\n"
    "from kenforma.units import UnitSystem\n"
    "units = UnitSystem('mm', 'degree')\n"
    "sub = ka.Assembly(name='sub', units=units)\n"
)
FACTORY_PART = (
    "from pathlib import Path\n"
    "import sys\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
    "import nd\n"
    "from kenforma.assembly import Assembly\n"
    "part = nd.blank_part()\n"
    "sub = Assembly(name='sub')\n"
)
ALIASED_FACTORY_PART = (
    "from pathlib import Path\n"
    "import sys\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
    "import nd as factory\n"
    "from kenforma.assembly import Assembly\n"
    "part = factory.blank_part()\n"
    "sub = Assembly(name='sub')\n"
)
ND_MODULE = (
    "from kenforma.part import Part\n"
    "def blank_part():\n"
    "    return Part(name='bracket')\n"
)
NESTED_HELPER_PART = (
    "from kenforma.part import Part\n"
    "from kenforma.assembly import Assembly\n"
    "def _b():\n"
    "    return Part(name='bracket')\n"
    "def mk():\n"
    "    return _b()\n"
    "part = mk()\n"
    "sub = Assembly(name='sub')\n"
)
IF_BLOCK_PART = (
    "from kenforma.part import Part\n"
    "from kenforma.assembly import Assembly\n"
    "if True:\n"
    "    part = Part(name='bracket')\n"
    "sub = Assembly(name='sub')\n"
)
LISTCOMP_PART = (
    "from kenforma.part import Part\n"
    "from kenforma.assembly import Assembly\n"
    "part = [Part(name='bracket') for _ in range(1)][0]\n"
    "sub = Assembly(name='sub')\n"
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _setup(tmp_path, child, name='child.kenforma', host=ASSEMBLY):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(host, encoding='utf-8')
    path = tmp_path / name
    if isinstance(child, bytes):
        path.write_bytes(child)
    else:
        path.write_text(child, encoding='utf-8')
    return asm, path


def _write_factory_module(tmp_path):
    (tmp_path / 'nd.py').write_text(ND_MODULE, encoding='utf-8')


def _plan(asm, child, host=ASSEMBLY):
    return plan_insert(
        host, InsertPlan(path=str(child), count=1),
        assembly_path=str(asm))


def test_literal_is_pinned():
    assert PART_IS_ASSEMBLY == (
        'That file is an assembly. Use Assembly ▸ Insert Assembly… '
        'instead. Nothing was written.')
    assert PART_IS_ASSEMBLY == (
        f'That file is an assembly. Use Assembly ▸ {ASM_TITLE} instead. '
        'Nothing was written.')


@pytest.mark.parametrize('child', [
    CHILD_ASSEMBLY, HELPER_ASM, ALIASED_ASM, ANNOTATED_ASM, ATTR_ASM,
], ids=['plain', 'helper', 'aliased', 'annotated', 'attr'])
def test_assembly_file_refuses_with_one_sentence(tmp_path, child):
    asm, path = _setup(tmp_path, child)
    got = _plan(asm, path)
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_shipped_assembly_example_refuses(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child = tmp_path / 'bolt_stack.kenforma'
    shutil.copy(ROOT / 'examples' / 'bolt_stack.kenforma', child)
    got = _plan(asm, child)
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_refusal_writes_nothing(tmp_path):
    asm, path = _setup(tmp_path, CHILD_ASSEMBLY)
    calls = []
    got = write_insert(
        ASSEMBLY, InsertPlan(path=str(path), count=1),
        assembly_path=str(asm),
        replace_spans=lambda spans, label: calls.append(label))
    assert isinstance(got, Refusal)
    assert calls == []


@pytest.mark.parametrize('child', [
    PART,
    MIXED,
    HELPER_PART,
    ALIASED_PART,
    ANNOTATED_PART,
    ATTR_PART,
    "def broken(:\n",
    'part = "caf\xe9"\n'.encode('latin-1'),
    LATIN1_ASSEMBLY,
    b'',
], ids=[
    'part', 'mixed', 'helper', 'aliased', 'annotated', 'attr',
    'broken', 'latin1', 'latin1_assembly', 'empty',
])
def test_non_assembly_children_keep_todays_insert(tmp_path, child):
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert not isinstance(got, Refusal)
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in got.text
    assert got.summary == 'Inserted bracket_1.'


def test_mixed_child_writes_one_undo_entry(tmp_path):
    asm, path = _setup(tmp_path, MIXED, name='bracket.kenforma')
    calls = []
    got = write_insert(
        ASSEMBLY, InsertPlan(path=str(path), count=1),
        assembly_path=str(asm),
        replace_spans=lambda spans, label: calls.append(label))
    assert not isinstance(got, Refusal)
    assert got.summary == 'Inserted bracket_1.'
    assert calls == [INSERT_LABEL]


def test_unreadable_child_keeps_todays_insert(tmp_path, monkeypatch):
    asm, path = _setup(tmp_path, CHILD_ASSEMBLY, name='bracket.kenforma')
    real = Path.read_text

    def deny(self, *args, **kwargs):
        if self.resolve() == path.resolve():
            raise PermissionError('denied')
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', deny)
    got = _plan(asm, path)
    assert not isinstance(got, Refusal)
    assert got.summary == 'Inserted bracket_1.'


def test_sentence_quotes_live_assembly_menu(qapp):
    """The menu and action named in the sentence are the real ones."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    win = KenformaMainWindow()
    try:
        action = win._insert_assembly_action
        menus = [a.menu() for a in win.menuBar().actions() if a.menu()]
        holder = [m for m in menus if action in m.actions()]
        assert len(holder) == 1
        group = holder[0].title().replace('&', '')
        assert PART_IS_ASSEMBLY == (
            f'That file is an assembly. Use {group} ▸ {action.text()} '
            'instead. Nothing was written.')
    finally:
        closing(win, destroy=True)


def test_window_shows_sentence_and_keeps_buffer(qapp, tmp_path):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm, path = _setup(tmp_path, CHILD_ASSEMBLY)
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        shown = []
        win._statusbar.show_error = lambda msg, *a, **k: shown.append(msg)
        win._ask_insert_part_plan = lambda recent: InsertPlan(
            path=str(path), count=1)
        win._run_now = lambda: None
        win._insert_part()
        assert shown == [PART_IS_ASSEMBLY]
        assert win._editor.text() == ASSEMBLY
    finally:
        closing(win, destroy=True)


@pytest.mark.parametrize('host', [
    HOST_ANNOTATED, HOST_ALIASED, HOST_ATTR,
], ids=['annotated', 'aliased', 'attr'])
def test_host_assembly_variable_widening_inserts(tmp_path, host):
    tree = _parse(host)
    assert assembly_variable(tree) == 'assy'
    asm, path = _setup(tmp_path, PART, name='bracket.kenforma', host=host)
    got = _plan(asm, path, host=host)
    assert not isinstance(got, Refusal)
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in got.text
    assert got.summary == 'Inserted bracket_1.'


def test_fast_path_does_not_run_plain_children(tmp_path, monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise AssertionError('runner must not run on the AST fast path')

    monkeypatch.setattr(
        'kenforma.ui.insert_part._try_run_child_namespace', boom)
    for child, refuse in (
            (CHILD_ASSEMBLY, True),
            (ALIASED_ASM, True),
            (ANNOTATED_ASM, True),
            (ATTR_ASM, True),
            (SAFE_DOTTED_ASM, True),
            (HELPER_ASM, True),
            (PART, False),
            (MIXED, False),
            (ALIASED_PART, False),
            (ANNOTATED_PART, False),
            (ATTR_PART, False),
            (HELPER_PART, False),
    ):
        calls.clear()
        asm, path = _setup(
            tmp_path, child, name='bracket.kenforma')
        got = _plan(asm, path)
        assert calls == []
        assert isinstance(got, Refusal) is refuse


@pytest.mark.parametrize('child', [
    AMBIGUOUS_ALIASED_ASM,
    AMBIGUOUS_ANNOTATED_ASM,
    AMBIGUOUS_ATTR_ASM,
], ids=['aliased', 'annotated', 'attr'])
def test_exec_failure_fallback_uses_widened_constructs(
        tmp_path, child, monkeypatch):
    import kenforma.runner as runner_mod

    calls = []

    def boom(self, *a, **k):
        calls.append(1)
        raise RuntimeError('probe failed')

    monkeypatch.setattr(runner_mod.KenformaRunner, 'run', boom)
    asm, path = _setup(tmp_path, child)
    got = _plan(asm, path)
    assert calls == [1]
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_sys_exit_child_refuses_and_restores(tmp_path):
    cwd = os.getcwd()
    path_before = list(sys.path)
    asm, path = _setup(tmp_path, SYS_EXIT)
    got = _plan(asm, path)
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY
    assert os.getcwd() == cwd
    assert sys.path == path_before


def test_ambiguous_child_shows_wait_cursor(qapp, tmp_path, monkeypatch):
    seen = []
    restored = []
    real_set = QApplication.setOverrideCursor
    real_restore = QApplication.restoreOverrideCursor

    def spy_set(cursor):
        seen.append(cursor)
        return real_set(cursor)

    def spy_restore():
        restored.append(True)
        return real_restore()

    monkeypatch.setattr(QApplication, 'setOverrideCursor', spy_set)
    monkeypatch.setattr(QApplication, 'restoreOverrideCursor', spy_restore)
    asm, path = _setup(tmp_path, SYS_EXIT)
    _plan(asm, path)
    assert Qt.CursorShape.WaitCursor in seen
    assert restored == [True]


@pytest.mark.parametrize('child', [FACTORY_PART, ALIASED_FACTORY_PART],
                         ids=['attr', 'aliased_module'])
def test_attribute_factory_part_inserts(tmp_path, child):
    _write_factory_module(tmp_path)
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert not isinstance(got, Refusal)
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in got.text
    assert got.summary == 'Inserted bracket_1.'


@pytest.mark.parametrize('child,needs_nd', [
    (FACTORY_PART, True),
    (NESTED_HELPER_PART, False),
    (IF_BLOCK_PART, False),
    (LISTCOMP_PART, False),
], ids=['attr_factory', 'nested_helper', 'if_block', 'listcomp'])
def test_indirect_part_construct_inserts(tmp_path, child, needs_nd):
    if needs_nd:
        _write_factory_module(tmp_path)
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert not isinstance(got, Refusal)
    assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in got.text
    assert got.summary == 'Inserted bracket_1.'


def test_safe_dotted_assembly_refuses_on_fast_path(tmp_path, monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise AssertionError('runner must not run for safe dotted Assembly')

    monkeypatch.setattr(
        'kenforma.ui.insert_part._try_run_child_namespace', boom)
    asm, path = _setup(tmp_path, SAFE_DOTTED_ASM)
    got = _plan(asm, path)
    assert calls == []
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_starfighter_classifies_with_no_run(tmp_path, monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise AssertionError('starfighter must stay on the AST fast path')

    monkeypatch.setattr(
        'kenforma.ui.insert_part._try_run_child_namespace', boom)
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child = tmp_path / 'starfighter.kenforma'
    shutil.copy(ROOT / 'examples' / 'starfighter.kenforma', child)
    got = _plan(asm, child)
    assert calls == []
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_ambiguous_attribute_factory_routes_to_runner(
        tmp_path, monkeypatch):
    import kenforma.runner as runner_mod

    calls = []

    def boom(self, *a, **k):
        calls.append(1)
        raise RuntimeError('probe failed')

    monkeypatch.setattr(runner_mod.KenformaRunner, 'run', boom)
    _write_factory_module(tmp_path)
    asm, path = _setup(tmp_path, FACTORY_PART, name='bracket.kenforma')
    got = _plan(asm, path)
    assert calls == [1]
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


# #4545 QA2 N1 (speed only): the no-Assembly fast return and the safe
# set. Both mutants answer the same, only slower (the runner runs).
NO_ASSEMBLY_CHILDREN = (
    b'',
    '# notes only\n',
    'r = 2\nn = len("ab")\n',
    'from kenforma.units import UnitSystem\nunits = UnitSystem("mm", "degree")\n',
)

SAFE_CALL_NAMES = (
    'UnitSystem', 'Material', 'ColorRegistry', 'Palette', 'Sketch',
    'SketchPlane', 'Path', 'sum', 'min', 'max', 'len', 'range', 'abs',
    'round', 'int', 'float', 'str', 'list', 'tuple', 'dict', 'set',
    'zip', 'enumerate', 'sorted', 'reversed', 'map', 'filter', 'any',
    'all', 'isinstance', 'print',
)


def _no_runner(monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise AssertionError('runner must not run on the AST fast path')

    monkeypatch.setattr(
        'kenforma.ui.insert_part._try_run_child_namespace', boom)
    return calls


@pytest.mark.parametrize('child', NO_ASSEMBLY_CHILDREN,
                         ids=['empty', 'comment', 'builtins', 'units'])
def test_no_assembly_child_inserts_without_the_runner(
        tmp_path, monkeypatch, child):
    calls = _no_runner(monkeypatch)
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert calls == []
    assert not isinstance(got, Refusal)
    assert got.summary == 'Inserted bracket_1.'


@pytest.mark.parametrize('name', SAFE_CALL_NAMES)
def test_safe_set_call_keeps_the_assembly_refusal_on_the_fast_path(
        tmp_path, monkeypatch, name):
    calls = _no_runner(monkeypatch)
    child = CHILD_ASSEMBLY + f'v = {name}()\n'
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert calls == []
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY


def test_safe_set_is_pinned():
    from kenforma.ui.insert_part import _SAFE_CTORS
    assert _SAFE_CTORS == frozenset(SAFE_CALL_NAMES) | {'Part', 'Assembly'}


def test_unknown_call_still_routes_to_the_runner(tmp_path, monkeypatch):
    """The safe set is a list, not a pass: an unlisted name is ambiguous."""
    calls = []
    monkeypatch.setattr(
        'kenforma.ui.insert_part._try_run_child_namespace',
        lambda *a, **k: calls.append(1))
    child = CHILD_ASSEMBLY + 'v = make_thing()\n'
    asm, path = _setup(tmp_path, child, name='bracket.kenforma')
    got = _plan(asm, path)
    assert calls == [1]
    assert isinstance(got, Refusal)
    assert str(got) == PART_IS_ASSEMBLY
