"""Write ``insert_assembly`` and toggle ``flexible=True``. No Qt."""

from __future__ import annotations

import ast
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from kenforma.ui.insert_part import (
    assembly_variable,
    existing_instance_names,
    mint_instance_name,
    replacement_span,
    _buffer_text,
    _insert_after,
    _parse,
    is_part_source,
)
from kenforma.ui._source_rewrite import char_offset
from kenforma.ui.picking import Refusal

_LOG = logging.getLogger('kenforma.ui.subassembly_emit')


MISSING_FILE = 'That assembly file is missing. Nothing was written.'
NOT_AN_ASSEMBLY = 'Open an assembly first, then insert an assembly.'
UNSAVED_ASSEMBLY = 'Save the assembly first, then insert an assembly.'
NO_ASSEMBLY = 'This file has no Assembly to add a subassembly to.'
BAD_PATH = 'Pick an existing .kenforma assembly.'
NOT_RELATIVE = (
    'Pick an assembly next to this file, or in a folder under it.')
NO_INSERT = 'Kenforma cannot find that insert_assembly call.'
SPAN_CHANGED = 'The code at that span changed. Nothing was written.'
SELF_INSERT = 'That file is this assembly. Pick another assembly.'
SELECT_SUBASSEMBLY = 'Select a subassembly in the tree first.'
CHILD_BROKEN = (
    'That assembly file is not valid Python. Nothing was written.')
CHILD_UNREADABLE = (
    'That assembly file could not be read. Nothing was written.')
CHILD_LOAD = (
    'That assembly file could not be loaded. Nothing was written.')
CHILD_IS_PART = (
    'That file is a part. Use File ▸ Insert part… instead. Nothing was written.')

INSERT_LABEL = 'Insert assembly'
INSERT_TITLE = 'Insert Assembly…'
FLEXIBLE_LABEL = 'Flexible'


@dataclass(frozen=True)
class SourceEdit:
    text: str
    call_line: int
    name: str
    summary: str
    label: str = INSERT_LABEL

    def span(self, before: str):
        return replacement_span(before, self.text)


def _insert_assembly_calls(tree) -> list[tuple[str, ast.AST, ast.Call]]:
    found = []
    for node in tree.body:
        call = None
        if isinstance(node, ast.Assign):
            call = node.value
        elif isinstance(node, ast.Expr):
            call = node.value
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if (isinstance(func, ast.Attribute)
                and func.attr == 'insert_assembly'
                and isinstance(func.value, ast.Name)):
            found.append((func.value.id, node, call))
    return found


def assembly_receiver(tree) -> Optional[str]:
    calls = _insert_assembly_calls(tree)
    if calls:
        return calls[-1][0]
    return assembly_variable(tree)


def _call_name(node, call: ast.Call) -> Optional[str]:
    named = next((kw.value for kw in call.keywords if kw.arg == 'name'), None)
    if isinstance(named, ast.Constant) and isinstance(named.value, str):
        return named.value
    if isinstance(node, ast.Assign) and node.targets:
        target = node.targets[0]
        if isinstance(target, ast.Name):
            return target.id
    return None


def existing_subassembly_names(source: str) -> set[str]:
    names = set(existing_instance_names(source))
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return names
    for _recv, node, call in _insert_assembly_calls(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        named = _call_name(node, call)
        if named:
            names.add(named)
    return names


def insert_assembly_assign(assembly: str, rel_path: str, name: str) -> str:
    return f"{name} = {assembly}.insert_assembly({rel_path!r}, name={name!r})"


def insert_assembly_gate(*, is_assembly: bool, file_path,
                         is_drawing: bool = False) -> tuple[bool, str]:
    if is_drawing:
        return False, ''
    if not is_assembly:
        return False, NOT_AN_ASSEMBLY
    if file_path is None:
        return False, UNSAVED_ASSEMBLY
    return True, ''


def apply_insert_assembly(
    source: str,
    *,
    rel_path: str,
    name: str,
    taken: Optional[Iterable[str]] = None,
) -> SourceEdit | Refusal:
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    assembly = assembly_receiver(tree)
    if assembly is None:
        return Refusal(
            NO_ASSEMBLY,
            'Insert belongs in the assembly file — the one with '
            'assembly = Assembly(...) — not in a part.')
    minted = str(name or '')
    if not minted:
        return Refusal(BAD_PATH, 'Choose a name for the insert.')
    bound = existing_subassembly_names(source)
    if taken:
        bound |= {str(n) for n in taken if n}
    if minted in bound:
        return Refusal(
            f'{minted} is already used in this file.',
            'The writer mints the next free {stem}_{n}.')
    inserts = [(recv, node) for recv, node, _call in _insert_assembly_calls(tree)
               if recv == assembly]
    if not inserts:
        from kenforma.ui.insert_part import _insert_calls
        inserts = [
            (recv, node) for recv, node, _call in _insert_calls(tree)
            if recv == assembly
        ]
    lines = source.split('\n')
    if inserts:
        after = inserts[-1][1].end_lineno or inserts[-1][1].lineno
        blank_before = False
    else:
        after = 0
        for node in tree.body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == assembly):
                after = node.end_lineno or node.lineno
                break
        if after == 0:
            after = len(lines)
            while after > 0 and not lines[after - 1].strip():
                after -= 1
        blank_before = True
    block = insert_assembly_assign(assembly, rel_path, minted)
    lines, call_line = _insert_after(lines, after, block, blank_before)
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        name=minted,
        summary=f'Inserted assembly {minted}.',
        label=INSERT_LABEL,
    )


def insert_relpath(assembly_path, child_path):
    """Resolved ``(assembly_dir, posix_rel, child)``. Plan and probe share this."""
    try:
        assembly_resolved = Path(assembly_path).resolve()
        child = Path(child_path).resolve()
    except (OSError, ValueError, TypeError):
        return Refusal(MISSING_FILE, BAD_PATH)
    if not child.is_file() or child.suffix.lower() != '.kenforma':
        return Refusal(MISSING_FILE, BAD_PATH)
    if child == assembly_resolved:
        return Refusal(SELF_INSERT, 'An assembly cannot insert itself.')
    try:
        rel = child.relative_to(assembly_resolved.parent).as_posix()
    except ValueError:
        return Refusal(
            NOT_RELATIVE,
            'The insert path is stored relative to the assembly.')
    return assembly_resolved.parent, rel, child


def _probe_refusal(exc: BaseException) -> Refusal:
    cause = exc.__cause__
    text = str(exc).lower()
    if (isinstance(exc, SyntaxError) or isinstance(cause, SyntaxError)
            or 'syntax error' in text):
        return Refusal(CHILD_BROKEN)
    if (isinstance(exc, OSError) or isinstance(cause, OSError)
            or 'cannot read file' in text):
        return Refusal(CHILD_UNREADABLE)
    return Refusal(CHILD_LOAD)


def probe_insert_assembly(assembly_path, child_path, name: str):
    """Load the child through the kernel. Returns a Refusal, or None.

    A part file is refused up front with ``CHILD_IS_PART`` (#3736,
    #3721 MED). SyntaxError and OSError (raw or wrapped by
    SubassemblyLoadError) become a specific refusal. The exception is logged. Nothing is
    written here — the slot must leave the buffer unchanged.
    """
    resolved = insert_relpath(assembly_path, child_path)
    if isinstance(resolved, Refusal):
        return resolved
    base, rel, child = resolved
    try:
        child_text = child.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        _LOG.exception('insert_assembly probe: child could not be read')
        return Refusal(CHILD_UNREADABLE)
    if is_part_source(child_text):
        return Refusal(CHILD_IS_PART)
    from kenforma.assembly import Assembly
    from kenforma.assembly.subassembly import SubassemblyLoadError
    try:
        Assembly(name='probe', base_path=base).insert_assembly(rel, name=name)
    except SubassemblyLoadError as exc:
        _LOG.exception('insert_assembly probe refused')
        return _probe_refusal(exc)
    except SyntaxError:
        _LOG.exception('insert_assembly probe: child is not valid Python')
        return Refusal(CHILD_BROKEN)
    except OSError:
        _LOG.exception('insert_assembly probe: child could not be read')
        return Refusal(CHILD_UNREADABLE)
    except Exception:
        _LOG.exception('insert_assembly probe failed')
        return Refusal(CHILD_LOAD)
    return None


def plan_insert_assembly(
    source: str,
    path,
    *,
    assembly_path: Optional[str] = None,
    taken: Optional[Iterable[str]] = None,
    name: Optional[str] = None,
) -> SourceEdit | Refusal:
    if not assembly_path:
        return Refusal(UNSAVED_ASSEMBLY, 'Save, then insert.')
    resolved = insert_relpath(assembly_path, path)
    if isinstance(resolved, Refusal):
        return resolved
    _base, rel, child = resolved
    bound = existing_subassembly_names(source)
    if taken:
        bound |= {str(n) for n in taken if n}
    minted = name or mint_instance_name(child.stem, bound)
    return apply_insert_assembly(
        source, rel_path=rel, name=minted, taken=bound)


def _commit(buffer, edit, replace_spans=None):
    if isinstance(edit, Refusal):
        return edit
    before = _buffer_text(buffer)
    span = edit.span(before)
    if span is None:
        return edit
    writer = replace_spans or getattr(buffer, 'replace_spans', None)
    if writer is None:
        if hasattr(buffer, 'text'):
            buffer.text = edit.text
        return edit
    message = writer([span], label=edit.label)
    return Refusal(message, SPAN_CHANGED) if message else edit


def write_insert_assembly(
    buffer, path,
    *,
    assembly_path: Optional[str] = None,
    taken: Optional[Iterable[str]] = None,
    name: Optional[str] = None,
    replace_spans=None,
) -> SourceEdit | Refusal:
    return _commit(
        buffer,
        plan_insert_assembly(
            _buffer_text(buffer), path,
            assembly_path=assembly_path, taken=taken, name=name),
        replace_spans)


def _find_insert_call(tree, name: str):
    for _recv, node, call in _insert_assembly_calls(tree):
        if _call_name(node, call) == name:
            return node, call
    return None


def _abs_offset(source: str, lineno: int, col: int) -> int:
    if lineno < 1:
        return len(source)
    # ast columns are UTF-8 byte offsets; a non-ASCII name earlier on
    # the line must not shift the splice (char_offset decodes them).
    offset = char_offset(source, lineno, col)
    return len(source) if offset is None else offset


def _flexible_keyword(call: ast.Call):
    return next((kw for kw in call.keywords if kw.arg == 'flexible'), None)


def _flexible_const(kw) -> Optional[bool]:
    value = getattr(kw, 'value', None)
    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
        return bool(value.value)
    return None


def _add_flexible_true(source: str, call: ast.Call) -> str:
    end = _abs_offset(source, call.end_lineno, call.end_col_offset)
    close = source.rfind(')', 0, end)
    if close < 0:
        return source
    return source[:close] + ', flexible=True' + source[close:]


def _drop_flexible_true(source: str, call: ast.Call) -> str:
    kw = _flexible_keyword(call)
    if kw is None:
        return source
    start = _abs_offset(source, kw.lineno, kw.col_offset)
    end = _abs_offset(source, kw.end_lineno, kw.end_col_offset)
    lead = start
    while lead > 0 and source[lead - 1] in ' \t':
        lead -= 1
    if lead > 0 and source[lead - 1] == ',':
        lead -= 1
        while lead > 0 and source[lead - 1] in ' \t':
            lead -= 1
    return source[:lead] + source[end:]


def apply_set_flexible(
    source: str, name: str, value: bool,
) -> SourceEdit | Refusal:
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_insert_call(tree, name)
    if found is None:
        return Refusal(
            NO_INSERT,
            f'Add assembly.insert_assembly(..., name={name!r}) first.')
    _node, call = found
    kw = _flexible_keyword(call)
    current = _flexible_const(kw) if kw is not None else False
    want = bool(value)
    if want == current and (kw is None or current is not None):
        return SourceEdit(
            text=source, call_line=call.lineno, name=name,
            summary=f'{name} is now {"flexible" if want else "rigid"}.',
            label=FLEXIBLE_LABEL)
    if want and kw is not None and current is False:
        val = kw.value
        start = _abs_offset(source, val.lineno, val.col_offset)
        end = _abs_offset(source, val.end_lineno, val.end_col_offset)
        text = source[:start] + 'True' + source[end:]
    elif want:
        text = _add_flexible_true(source, call) if kw is None else source
    else:
        text = source if current is False else _drop_flexible_true(source, call)
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(NO_INSERT, 'The insert_assembly call could not be rewritten.')
    return SourceEdit(
        text=text, call_line=call.lineno, name=name,
        summary=f'{name} is now {"flexible" if want else "rigid"}.',
        label=FLEXIBLE_LABEL)


def write_set_flexible(
    buffer, name: str, value: bool, *, replace_spans=None,
) -> SourceEdit | Refusal:
    return _commit(
        buffer, apply_set_flexible(_buffer_text(buffer), name, value),
        replace_spans)


def source_is_flexible(source: str, name: str) -> bool:
    """True when that insert_assembly call writes ``flexible=True``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return False
    found = _find_insert_call(tree, name)
    if found is None:
        return False
    return _flexible_const(_flexible_keyword(found[1])) is True
