"""
tests/test_ui_subassembly_part_refusal.py
=========================================
Insert Assembly… with a part file names the real problem and points
at File ▸ Insert part… (#3736, #3721 UXC MED; #4523 round 1). Pure
Python, no Qt.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from kenforma.ui.insert_part import INSERT_TITLE, PALETTE_INSERT
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import command_by_key
from kenforma.ui.subassembly_emit import (
    CHILD_IS_PART,
    CHILD_LOAD,
    CHILD_UNREADABLE,
    probe_insert_assembly,
)

ROOT = Path(__file__).resolve().parents[1]
ASSEMBLY = (
    "from kenforma.assembly import Assembly\n"
    "assy = Assembly(name='stack')\n"
)
PART = (
    "from kenforma.part import Part\n"
    "part = Part(name='bracket')\n"
)


def test_literal_is_pinned():
    assert CHILD_IS_PART == (
        'That file is a part. Use File ▸ Insert part… instead. '
        'Nothing was written.')
    assert CHILD_LOAD == (
        'That assembly file could not be loaded. Nothing was written.')
    assert CHILD_UNREADABLE == (
        'That assembly file could not be read. Nothing was written.')


def test_part_sentence_quotes_live_insert_part_action():
    """The note uses the File-menu QAction label, not a made-up title.

    The window constructs that QAction from ``INSERT_TITLE``; the
    command registry is the same row (``_insert_part_action``). Building
    the offered path from the live spec fails if either drifts.
    """
    spec = command_by_key(PALETTE_INSERT)
    assert spec is not None
    assert spec.title == INSERT_TITLE
    assert spec.group == 'File'
    assert spec.action_attr == '_insert_part_action'
    assert CHILD_IS_PART == (
        f'That file is a part. Use {spec.group} ▸ {spec.title} instead. '
        'Nothing was written.')


def _setup(tmp_path, child_text):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child = tmp_path / 'bracket.kenforma'
    child.write_text(child_text, encoding='utf-8')
    return asm, child


def test_part_file_refuses_with_part_sentence(tmp_path, monkeypatch):
    asm, child = _setup(tmp_path, PART)
    calls = []

    def spy(self, *a, **k):
        calls.append(a)
        raise AssertionError('kernel must not run for a part file')

    monkeypatch.setattr(
        'kenforma.assembly.Assembly.insert_assembly', spy)
    refused = probe_insert_assembly(str(asm), str(child), 'bracket_1')
    assert isinstance(refused, Refusal)
    assert refused.message == CHILD_IS_PART
    assert calls == []
    assert asm.read_text(encoding='utf-8') == ASSEMBLY


def test_shipped_part_example_refuses_with_part_sentence(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child = tmp_path / 'bolt.kenforma'
    shutil.copy(ROOT / 'examples' / 'bolt.kenforma', child)
    refused = probe_insert_assembly(str(asm), str(child), 'bolt_1')
    assert isinstance(refused, Refusal)
    assert refused.message == CHILD_IS_PART


@pytest.mark.parametrize('text', [
    "from kenforma.assembly import Assembly\n"
    "assembly = Assembly(name='child')\n",
    "from kenforma.assembly import Assembly\n"
    "from kenforma.part import Part\n"
    "part = Part(name='p')\n"
    "assembly = Assembly(name='child')\n",
])
def test_assembly_sources_still_reach_the_kernel(tmp_path, monkeypatch,
                                                 text):
    asm, child = _setup(tmp_path, text)
    calls = []

    def spy(self, rel, *, name, **k):
        calls.append((rel, name))
        return None

    monkeypatch.setattr(
        'kenforma.assembly.Assembly.insert_assembly', spy)
    assert probe_insert_assembly(str(asm), str(child), 'child_1') is None
    assert calls == [('bracket.kenforma', 'child_1')]


def test_broken_python_still_gets_broken_sentence(tmp_path):
    asm, child = _setup(tmp_path, 'this is not python {\n')
    refused = probe_insert_assembly(str(asm), str(child), 'b_1')
    assert isinstance(refused, Refusal)
    assert refused.message == (
        'That assembly file is not valid Python. Nothing was written.')


@pytest.mark.parametrize('payload', [
    # Latin-1 part source: utf-8 must refuse; latin-1 would look like a part.
    b"from kenforma.part import Part\npart = Part(name='caf\xe9')\n",
    b'\xff\xfe\x00not-utf8',
])
def test_non_utf8_child_is_unreadable(tmp_path, monkeypatch, payload):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    child = tmp_path / 'bracket.kenforma'
    child.write_bytes(payload)
    calls = []

    def spy(self, *a, **k):
        calls.append(a)
        return None

    monkeypatch.setattr(
        'kenforma.assembly.Assembly.insert_assembly', spy)
    refused = probe_insert_assembly(str(asm), str(child), 'bracket_1')
    assert isinstance(refused, Refusal)
    assert refused.message == CHILD_UNREADABLE
    assert calls == []
    assert asm.read_text(encoding='utf-8') == ASSEMBLY


def test_permission_error_on_read_is_unreadable(tmp_path, monkeypatch):
    asm, child = _setup(tmp_path, PART)
    target = child.resolve()
    real_read = Path.read_text
    calls = []

    def boom(self, *args, **kwargs):
        if Path(self).resolve() == target:
            raise PermissionError(13, 'Permission denied', str(self))
        return real_read(self, *args, **kwargs)

    def spy(self, *a, **k):
        calls.append(a)
        return None

    monkeypatch.setattr(Path, 'read_text', boom)
    monkeypatch.setattr(
        'kenforma.assembly.Assembly.insert_assembly', spy)
    refused = probe_insert_assembly(str(asm), str(child), 'bracket_1')
    assert isinstance(refused, Refusal)
    assert refused.message == CHILD_UNREADABLE
    assert calls == []
    assert asm.read_text(encoding='utf-8') == ASSEMBLY
