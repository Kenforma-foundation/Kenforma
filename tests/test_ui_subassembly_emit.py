"""Pure emit: insert, unique names, flexible on/off, refusals."""

from __future__ import annotations

from kenforma.ui.insert_part import mint_instance_name
from kenforma.ui.picking import Refusal
from kenforma.ui.subassembly_emit import (
    BAD_PATH,
    CHILD_BROKEN,
    CHILD_LOAD,
    CHILD_UNREADABLE,
    FLEXIBLE_LABEL,
    INSERT_LABEL,
    INSERT_TITLE,
    MISSING_FILE,
    NO_ASSEMBLY,
    NO_INSERT,
    NOT_AN_ASSEMBLY,
    NOT_RELATIVE,
    SELECT_SUBASSEMBLY,
    SELF_INSERT,
    SPAN_CHANGED,
    UNSAVED_ASSEMBLY,
    apply_insert_assembly,
    apply_set_flexible,
    existing_subassembly_names,
    insert_relpath,
    plan_insert_assembly,
    probe_insert_assembly,
    source_is_flexible,
    write_insert_assembly,
)

ASSEMBLY = (
    "from kenforma.assembly import Assembly\n"
    "assy = Assembly(name='stack')\n"
    "housing_1 = assy.insert('housing.kenforma', name='housing_1')\n"
)
CHILD = (
    "from kenforma.assembly import Assembly\n"
    "assembly = Assembly(name='child')\n"
)
LINE = "child_1 = assy.insert_assembly('child.kenforma', name='child_1')"


class Buffer:
    def __init__(self, text: str):
        self._text = text
        self.replace_calls = 0

    def text(self) -> str:
        return self._text

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls += 1
        before = self._text
        for start, end, expected, replacement in edits:
            if before[start:end] != expected:
                return 'The code at that span changed. Nothing was written.'
            before = before[:start] + replacement + before[end:]
        self._text = before
        return None


def test_decision_5_literals():
    assert MISSING_FILE == (
        'That assembly file is missing. Nothing was written.')
    assert NOT_AN_ASSEMBLY == (
        'Open an assembly first, then insert an assembly.')
    assert UNSAVED_ASSEMBLY == (
        'Save the assembly first, then insert an assembly.')
    assert NO_ASSEMBLY == (
        'This file has no Assembly to add a subassembly to.')
    assert BAD_PATH == 'Pick an existing .kenforma assembly.'
    assert NOT_RELATIVE == (
        'Pick an assembly next to this file, or in a folder under it.')
    assert NO_INSERT == 'Kenforma cannot find that insert_assembly call.'
    assert SPAN_CHANGED == 'The code at that span changed. Nothing was written.'
    assert SELF_INSERT == 'That file is this assembly. Pick another assembly.'
    assert INSERT_LABEL == 'Insert assembly'
    assert INSERT_TITLE == 'Insert Assembly…'
    assert FLEXIBLE_LABEL == 'Flexible'
    assert SELECT_SUBASSEMBLY == 'Select a subassembly in the tree first.'
    assert CHILD_BROKEN == (
        'That assembly file is not valid Python. Nothing was written.')
    assert CHILD_UNREADABLE == (
        'That assembly file could not be read. Nothing was written.')
    assert CHILD_LOAD == (
        'That assembly file could not be loaded. Nothing was written.')


def test_insert_writes_one_assign():
    got = apply_insert_assembly(
        ASSEMBLY, rel_path='child.kenforma', name='child_1')
    assert not isinstance(got, Refusal)
    assert got.text == (
        ASSEMBLY.rstrip()
        + "\nchild_1 = assy.insert_assembly('child.kenforma', name='child_1')\n"
    )


def test_unique_names_skip_insert_and_insert_assembly():
    source = ASSEMBLY + LINE + '\n'
    taken = existing_subassembly_names(source)
    assert taken >= {'housing_1', 'child_1'}
    assert mint_instance_name('child', taken) == 'child_2'
    assert mint_instance_name('housing', taken) == 'housing_2'
    collide = apply_insert_assembly(
        source, rel_path='child.kenforma', name='child_1')
    assert isinstance(collide, Refusal)


def test_toggle_on_then_off_is_byte_identical():
    original = ASSEMBLY + LINE + '\n'
    on = apply_set_flexible(original, 'child_1', True)
    assert not isinstance(on, Refusal)
    assert (
        "assy.insert_assembly('child.kenforma', name='child_1', flexible=True)"
    ) in on.text
    off = apply_set_flexible(on.text, 'child_1', False)
    assert not isinstance(off, Refusal)
    assert off.text == original


def test_flexible_follows_source():
    source = ASSEMBLY + LINE + '\n'
    assert source_is_flexible(source, 'child_1') is False
    on = apply_set_flexible(source, 'child_1', True)
    assert not isinstance(on, Refusal)
    assert source_is_flexible(on.text, 'child_1') is True
    assert source_is_flexible(source, 'missing') is False


def test_missing_file_refuses_and_writes_nothing(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    missing = tmp_path / 'gone.kenforma'
    planned = plan_insert_assembly(
        ASSEMBLY, missing, assembly_path=str(asm))
    assert isinstance(planned, Refusal)
    assert planned.message == (
        'That assembly file is missing. Nothing was written.')
    got = write_insert_assembly(buf, missing, assembly_path=str(asm))
    assert isinstance(got, Refusal)
    assert got.message == (
        'That assembly file is missing. Nothing was written.')
    assert buf.text() == ASSEMBLY
    assert buf.replace_calls == 0


def test_plan_relpath_uses_resolved_base(tmp_path):
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'nested').mkdir()
    (real / 'stack.kenforma').write_text(ASSEMBLY, encoding='utf-8')
    (real / 'child.kenforma').write_text(CHILD, encoding='utf-8')
    assembly = real / 'nested' / '..' / 'stack.kenforma'
    child = real / 'nested' / '..' / 'child.kenforma'
    planned = plan_insert_assembly(
        ASSEMBLY, child, assembly_path=str(assembly))
    assert not isinstance(planned, Refusal)
    assert "insert_assembly('child.kenforma'" in planned.text
    resolved = insert_relpath(str(assembly), child)
    assert not isinstance(resolved, Refusal)
    _base, rel, _child = resolved
    assert rel == 'child.kenforma'
    link = tmp_path / 'via'
    link.symlink_to(real)
    via_plan = plan_insert_assembly(
        ASSEMBLY, link / 'nested' / '..' / 'child.kenforma',
        assembly_path=str(link / 'stack.kenforma'))
    assert not isinstance(via_plan, Refusal)
    assert "insert_assembly('child.kenforma'" in via_plan.text


def test_probe_syntax_error_refuses_and_writes_nothing(tmp_path, caplog):
    asm = tmp_path / 'stack.kenforma'
    broken = tmp_path / 'broken.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    broken.write_text('this is not python {\n', encoding='utf-8')
    buf = Buffer(ASSEMBLY)
    with caplog.at_level('ERROR', logger='kenforma.ui.subassembly_emit'):
        refused = probe_insert_assembly(str(asm), str(broken), 'broken_1')
    assert isinstance(refused, Refusal)
    assert refused.message == (
        'That assembly file is not valid Python. Nothing was written.')
    assert 'insert_assembly probe' in caplog.text
    assert buf.text() == ASSEMBLY
    assert buf.replace_calls == 0


def test_probe_oserror_refuses_and_writes_nothing(
        tmp_path, monkeypatch, caplog):
    asm = tmp_path / 'stack.kenforma'
    child = tmp_path / 'child.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child.write_text(CHILD, encoding='utf-8')
    buf = Buffer(ASSEMBLY)

    def boom(self, path):
        raise OSError(13, 'Permission denied', path)

    monkeypatch.setattr('kenforma.runner.KenformaRunner.run', boom)
    with caplog.at_level('ERROR', logger='kenforma.ui.subassembly_emit'):
        refused = probe_insert_assembly(str(asm), str(child), 'child_1')
    assert isinstance(refused, Refusal)
    assert refused.message == (
        'That assembly file could not be read. Nothing was written.')
    assert 'insert_assembly probe' in caplog.text
    assert buf.text() == ASSEMBLY
    assert buf.replace_calls == 0
