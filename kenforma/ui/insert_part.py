"""
kenforma.ui.insert_part
=======================
Insert part… source edits. No Qt.

The viewport is an editor for the file. OK writes N
``assembly.insert`` calls through
``KenformaEditor.replace_spans``. Esc writes nothing. One OK is
one undo step.

Insert new part… is G12 (matrix L111, Top-down + bottom-up).
Phase 1 (Insert part…) is on main. Phase 2 writes a blank child
``.kenforma`` and one ``assembly.insert(..., context=)`` through
``KenformaEditor.replace_spans``. Esc writes nothing.

Limits: one host per child; mates on followers refused; a named
planar face or a datum plane only. The child is not edited
inside the assembly. No edge or convert-entities references.

``context=`` / ``plane_from_face`` gives the child's first
sketch a plane in the host's posed part frame. The instance
transform follows the host. An unmarked ``set_pose`` opts out.

The child file is a disk write, not ``replace_spans``. Undo of
the assembly buffer does not delete it. A leftover blank
template is reused the next time (same ``Part`` stem), not
skipped to ``Part_2``.

Once OK succeeds the window saves the assembly and opens the
child. That ``setText`` wipes the undo stack. The insert is
committed and saved when the child opens; switching back to the
assembly and Ctrl+Z does not remove it. One OK is one undo step
only while the assembly buffer is still the current document.
"""

from __future__ import annotations

import ast
import keyword
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from kenforma.ui.picking import Refusal


NOT_AN_ASSEMBLY = 'Open an assembly first, then insert a part.'
UNSAVED_ASSEMBLY = 'Save the assembly first, then insert a part.'
NOT_A_NEW_ASSEMBLY = 'Open an assembly first, then insert a new part.'
UNSAVED_NEW_ASSEMBLY = 'Save the assembly first, then insert a new part.'
NEW_PART_NOT_BUILT = "Insert new part isn't in this build yet"
SELF_INSERT = 'That file is this assembly. Pick a part.'
PART_IS_ASSEMBLY = (
    'That file is an assembly. Use Assembly ▸ Insert Assembly… instead. '
    'Nothing was written.')
NO_ASSEMBLY = 'This file has no Assembly to add a part to.'
BAD_PATH = 'Pick an existing .kenforma part.'
NOT_RELATIVE = (
    'Pick a part next to the assembly, or in a folder under it.')
BAD_COUNT = 'Insert between 1 and 99 instances.'
SPAN_CHANGED = 'The code at that span changed. Nothing was written.'
EDGE_REFUSAL = (
    'Edges cannot be bound yet: every edge id is a list index.')
PICK_PROMPT = (
    'Click a named planar face or datum plane. '
    'Esc returns to Insert new part.')
EXISTS_OTHER = '{name} already exists. Pick another name.'

INSERT_LABEL = 'Insert part'
NEW_PART_LABEL = 'Insert new part'
INSERT_TITLE = 'Insert part…'
NEW_PART_TITLE = 'Insert new part…'
PALETTE_INSERT = 'insert_part'
PALETTE_NEW_PART = 'new_part_in_context'
ICON_INSERT = 'insert_part'
ICON_NEW_PART = 'insert_new_part'
ACTION_INSERT_PART = 'insert_part'
ACTION_NEW_PART = 'new_part_in_context'
KEYWORDS = (
    'insert', 'component', 'assembly', 'in context',
    'top-down', 'new component',
)
COUNT_MIN = 1
COUNT_MAX = 99

_PART_FILTER = 'Parts (*.kenforma)'
DIALOG_NOTE = (
    'Every new instance is identity (the origin). After OK the triad '
    'walks each new instance. Esc writes nothing.')


_EDGE_INDEX = re.compile(r'(^|\.)edge_\d+(\.|$)')
_OCC_INDEX = re.compile(r'(^|\.)occ_\d+(\.|$)')
_CANONICAL_FACES = frozenset({'+X', '-X', '+Y', '-Y', '+Z', '-Z'})
_DATUM_IDS = {
    'XY': 'XY_plane', 'XZ': 'XZ_plane', 'YZ': 'YZ_plane',
    'XY_plane': 'XY_plane', 'XZ_plane': 'XZ_plane', 'YZ_plane': 'YZ_plane',
}


@dataclass(frozen=True)
class InsertPlan:
    """What the dialog confirmed. The window writes this, or nothing."""

    path: str
    count: int = 1
    mate_after: bool = False


@dataclass(frozen=True)
class HostSlot:
    """One optional ``context=`` bind. Names, not a copied B-rep."""

    instance: str
    stable_id: str
    kind: str
    slot: str = 'sketch_plane'

    def display(self) -> str:
        shown = self.stable_id
        if self.kind == 'plane' and shown.endswith('_plane'):
            shown = shown[:-6]
        return f'{self.instance} › {shown}'

    def as_context(self) -> dict:
        return {self.slot: (self.instance, self.stable_id, self.kind)}


@dataclass(frozen=True)
class NewPartPlan:
    """What the Insert new part… panel confirmed."""

    name: str
    path: str
    slot: Optional[HostSlot] = None
    instance: Optional[str] = None


@dataclass(frozen=True)
class SourceEdit:
    """The file as it will be, and the names just minted."""

    text: str
    call_line: int
    names: tuple[str, ...]
    summary: str
    label: str = INSERT_LABEL

    def span(self, before: str):
        """One ``replace_spans`` edit, or None when nothing changed."""
        return replacement_span(before, self.text)


# ── Reading the file ──────────────────────────────────────────────────────────

def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'The part cannot be placed in source that does not parse. '
            'Fix the error and run again (F5).')


def _bound_constructors(tree, name: str) -> set[str]:
    """Module-scope names that refer to ``name``, including aliases."""
    bound = {name}
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            if alias.name == name:
                bound.add(alias.asname or alias.name)
    return bound


def _is_construct_call(func, name: str, bound: set[str]) -> bool:
    if isinstance(func, ast.Name) and func.id in bound:
        return True
    if isinstance(func, ast.Attribute) and func.attr == name:
        return True
    return False


def _assignment_value(node):
    if isinstance(node, ast.Assign):
        return node.value
    if isinstance(node, ast.AnnAssign):
        return node.value
    return None


def _module_constructs(tree, name: str) -> bool:
    bound = _bound_constructors(tree, name)
    for node in tree.body:
        value = _assignment_value(node)
        if (isinstance(value, ast.Call)
                and _is_construct_call(value.func, name, bound)):
            return True
    return False


def is_assembly_source(source: str) -> bool:
    """True when module scope constructs ``Assembly(``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return False
    return _module_constructs(tree, 'Assembly')


def is_part_source(source: str) -> bool:
    """True when module scope constructs ``Part(`` and not ``Assembly(``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return False
    return (_module_constructs(tree, 'Part')
            and not _module_constructs(tree, 'Assembly'))


_SAFE_CTORS = frozenset({
    'Part', 'Assembly', 'UnitSystem', 'Material', 'ColorRegistry',
    'Palette', 'Sketch', 'SketchPlane', 'Path',
    'sum', 'min', 'max', 'len', 'range', 'abs', 'round', 'int',
    'float', 'str', 'list', 'tuple', 'dict', 'set', 'zip',
    'enumerate', 'sorted', 'reversed', 'map', 'filter', 'any',
    'all', 'isinstance', 'print',
})


def _local_functions(tree) -> dict:
    return {node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)}


def _function_constructs(fn: ast.FunctionDef, name: str,
                         bound: set[str]) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Call) and _is_construct_call(
                node.func, name, bound):
            return True
    return False


def _helper_yields(tree, name: str) -> bool:
    """True when a module-scope call is a local helper that builds ``name``."""
    bound = _bound_constructors(tree, name)
    funcs = _local_functions(tree)
    for node in tree.body:
        value = _assignment_value(node)
        if not isinstance(value, ast.Call):
            continue
        if not isinstance(value.func, ast.Name):
            continue
        fn = funcs.get(value.func.id)
        if fn is not None and _function_constructs(fn, name, bound):
            return True
    return False


def _imported_names(tree) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return names


def _attr_root_name(func):
    while isinstance(func, ast.Attribute):
        func = func.value
    if isinstance(func, ast.Name):
        return func.id
    return None


def _has_ambiguous_helper(tree) -> bool:
    """True when a module-scope call could still yield a Part.

    A Part built anywhere off the module-scope assignment path
    (if/for/with/try blocks, comprehensions, nested helpers,
    lambdas) is only visible to the runner. A Name call to an
    unknown helper is ambiguous. A dotted call whose root is an
    imported module (``nd.blank_part()``, ``factory.blank_part()``)
    is too, unless the attr is a known Kenforma constructor
    already in the safe set. Methods on a local Assembly or
    insert instance (``.insert``, ``.solve``) are not.
    """
    part_bound = _bound_constructors(tree, 'Part')
    asm_bound = _bound_constructors(tree, 'Assembly')
    safe = _SAFE_CTORS | part_bound | asm_bound
    funcs = _local_functions(tree)
    imported = _imported_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_construct_call(
                node.func, 'Part', part_bound):
            return True
    for node in tree.body:
        value = _assignment_value(node)
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if isinstance(func, ast.Attribute):
            if (_is_construct_call(func, 'Part', part_bound)
                    or _is_construct_call(func, 'Assembly', asm_bound)
                    or func.attr in safe):
                continue
            root = _attr_root_name(func)
            if root is not None and root in imported:
                return True
            continue
        if not isinstance(func, ast.Name):
            continue
        callee = func.id
        if callee in safe:
            continue
        fn = funcs.get(callee)
        if fn is None:
            return True
        if (_function_constructs(fn, 'Part', part_bound)
                or _function_constructs(fn, 'Assembly', asm_bound)):
            continue
    return False


def _ast_has_part(tree) -> bool:
    return (_module_constructs(tree, 'Part')
            or _helper_yields(tree, 'Part'))


def _ast_has_assembly(tree) -> bool:
    return (_module_constructs(tree, 'Assembly')
            or _helper_yields(tree, 'Assembly'))


def _push_wait_cursor():
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return None
    app = QApplication.instance()
    if app is None:
        return None
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    app.processEvents()
    return QApplication.restoreOverrideCursor


def _try_run_child_namespace(path: Path, text: str) -> Optional[dict]:
    """Execute the child the way the runner does. ``None`` on failure.

    Catches ``BaseException`` so ``sys.exit`` in the child cannot
    take down the UI. Restores cwd and ``sys.path`` after any run.
    """
    cwd = os.getcwd()
    path_copy = list(sys.path)
    restore_cursor = _push_wait_cursor()
    try:
        try:
            from kenforma.runner import KenformaRunner
            result = KenformaRunner().run(str(path), source=text)
        except BaseException:
            return None
        ns = getattr(result, 'namespace', None)
        if not ns:
            return None
        return ns
    finally:
        try:
            os.chdir(cwd)
        except OSError:
            pass
        sys.path[:] = path_copy
        if restore_cursor is not None:
            restore_cursor()


def _child_is_assembly_only(path: Path, text: str) -> bool:
    """True when the child yields an Assembly and no Part.

    AST fast path: a module-scope Part construct inserts without
    running; an Assembly-only file with no Part-ish helper inserts
    refused without running. The runner runs only when the AST is
    ambiguous. Exec failures fall back to the widened construct
    check. Read errors never reach here.
    """
    tree = _parse(text)
    if isinstance(tree, Refusal):
        return False
    if _ast_has_part(tree):
        return False
    has_asm = _ast_has_assembly(tree)
    ambiguous = _has_ambiguous_helper(tree)
    if has_asm and not ambiguous:
        return True
    if not has_asm and not ambiguous:
        return False
    ns = _try_run_child_namespace(path, text)
    if ns is not None:
        from kenforma.assembly import Assembly
        from kenforma.part import Part
        has_part = any(isinstance(v, Part) for v in ns.values())
        has_asm_rt = any(isinstance(v, Assembly) for v in ns.values())
        return has_asm_rt and not has_part
    return (_module_constructs(tree, 'Assembly')
            and not _module_constructs(tree, 'Part'))


def assembly_variable(tree) -> Optional[str]:
    """The variable holding the ``Assembly``, preferring what inserts use."""
    inserts = _insert_calls(tree)
    if inserts:
        return inserts[-1][0]
    bound = _bound_constructors(tree, 'Assembly')
    for node in tree.body:
        value = _assignment_value(node)
        if not isinstance(value, ast.Call):
            continue
        if not _is_construct_call(value.func, 'Assembly', bound):
            continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                return target.id
        elif (isinstance(node, ast.AnnAssign)
              and isinstance(node.target, ast.Name)):
            return node.target.id
    return None


def _insert_calls(tree) -> list[tuple[str, ast.AST, ast.Call]]:
    """Module-scope ``x = y.insert(...)`` and bare ``y.insert(...)``."""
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
        if (isinstance(func, ast.Attribute) and func.attr == 'insert'
                and isinstance(func.value, ast.Name)):
            found.append((func.value.id, node, call))
    return found


def _insert_assigns(tree) -> list[tuple[str, ast.Assign]]:
    """``(receiver, assignment)`` for module-scope ``x = y.insert(...)``."""
    return [
        (receiver, node)
        for receiver, node, _call in _insert_calls(tree)
        if isinstance(node, ast.Assign)
    ]


def existing_instance_names(source: str) -> set[str]:
    """Names already bound by insert (assign or bare) or any module Assign."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return set()
    names: set[str] = set()
    for _receiver, node, call in _insert_calls(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        named = next((kw.value for kw in call.keywords
                      if kw.arg == 'name'), None)
        if isinstance(named, ast.Constant) and isinstance(named.value, str):
            names.add(named.value)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif (isinstance(node, ast.AnnAssign)
              and isinstance(node.target, ast.Name)):
            names.add(node.target.id)
    return names


# ── Paths, names, recents ─────────────────────────────────────────────────────

def recent_parts(
    paths: Iterable[str],
    *,
    assembly_path: Optional[str] = None,
    limit: int = 10,
) -> list[str]:
    """``recentFiles`` rows that are local parts, not this assembly."""
    skip = ''
    if assembly_path:
        try:
            skip = str(Path(assembly_path).resolve())
        except (OSError, ValueError):
            skip = str(assembly_path)
    out: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        if raw is None:
            continue
        text = str(raw)
        if text.startswith(('https://', 'http://', 'ssh://', 'git@')):
            continue
        try:
            path = Path(text)
        except (OSError, ValueError, TypeError):
            continue
        if path.suffix.lower() != '.kenforma':
            continue
        try:
            resolved = str(path.resolve())
        except (OSError, ValueError):
            continue
        if resolved == skip or resolved in seen:
            continue
        if not path.is_file():
            continue
        try:
            source = path.read_text(encoding='utf-8')
        except OSError:
            continue
        if not is_part_source(source):
            continue
        seen.add(resolved)
        out.append(resolved)
        if len(out) >= limit:
            break
    return out


def sanitize_instance_stem(stem: str) -> str:
    """File stem → a valid Python identifier, then ``{stem}_{n}`` applies.

    ``re.sub(r'\\W', '_', stem)``. Prefix ``part_`` when the result is
    empty, starts with a digit, or is a keyword, so ``my-bracket``,
    ``2x4``, and ``class`` all parse.
    """
    cleaned = re.sub(r'\W', '_', str(stem or ''))
    if not cleaned:
        return 'part'
    if cleaned[0].isdigit() or keyword.iskeyword(cleaned):
        return f'part_{cleaned}'
    return cleaned


def mint_instance_name(stem: str, taken: Iterable[str]) -> str:
    """``{stem}_{n}`` among matching stems, skipping names already bound."""
    stem = sanitize_instance_stem(stem)
    used = set(taken)
    n = 1
    while True:
        name = f'{stem}_{n}'
        if name not in used:
            return name
        n += 1


def mint_instance_names(stem: str, count: int, taken: Iterable[str]
                        ) -> list[str]:
    used = set(taken)
    names = []
    for _ in range(count):
        name = mint_instance_name(stem, used)
        names.append(name)
        used.add(name)
    return names


def planned_instance_name(
    stem: str,
    source: str,
    taken: Optional[Iterable[str]] = None,
) -> str:
    """Mint ``{stem}_n`` once from the assembly buffer and live names."""
    bound = existing_instance_names(source)
    if taken:
        bound |= {str(n) for n in taken if n}
    return mint_instance_name(stem, bound)


def relative_insert_path(part_path, assembly_dir) -> str | Refusal:
    """POSIX path relative to the assembly file's directory."""
    try:
        part = Path(part_path).resolve()
        base = Path(assembly_dir).resolve()
    except (OSError, ValueError, TypeError):
        return Refusal(BAD_PATH, 'Browse to a .kenforma part.')
    if not part.is_file() or part.suffix.lower() != '.kenforma':
        return Refusal(BAD_PATH, 'Browse to a .kenforma part.')
    try:
        rel = part.relative_to(base)
    except ValueError:
        return Refusal(
            NOT_RELATIVE,
            'The insert path is stored relative to the assembly.')
    return rel.as_posix()


# ── Status copy ───────────────────────────────────────────────────────────────

def join_names(names: Iterable[str]) -> str:
    """``bracket_1``, ``bracket_1 and bracket_2``, or the comma list."""
    items = [str(n) for n in names if n]
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f'{items[0]} and {items[1]}'
    return ', '.join(items[:-1]) + f', and {items[-1]}'


def insert_status(names: Iterable[str]) -> str:
    joined = join_names(names)
    if not joined:
        return ''
    return f'Inserted {joined}.'


def placed_status(placed: int, remaining: Iterable[str], *, total: int) -> str:
    """``Placed 1 of 3. bracket_2 and bracket_3 are at the origin.``"""
    rest = [str(n) for n in remaining if n]
    leftover = join_names(rest)
    if not leftover:
        return f'Placed {placed} of {total}.'
    verb = 'is' if len(rest) == 1 else 'are'
    return (
        f'Placed {placed} of {total}. {leftover} {verb} at the origin.')


# ── Writing the call ──────────────────────────────────────────────────────────

def insert_line(assembly: str, rel_path: str, name: str) -> str:
    return f"{assembly}.insert({rel_path!r}, name={name!r})"


def insert_assign(assembly: str, rel_path: str, name: str) -> str:
    return f'{name} = {insert_line(assembly, rel_path, name)}'


def replacement_span(before: str, after: str):
    """One ``replace_spans`` edit from a full-buffer rewrite, or None."""
    if before == after:
        return None
    limit = min(len(before), len(after))
    start = 0
    while start < limit and before[start] == after[start]:
        start += 1
    end_before = len(before)
    end_after = len(after)
    while (end_before > start and end_after > start
           and before[end_before - 1] == after[end_after - 1]):
        end_before -= 1
        end_after -= 1
    return (start, end_before, before[start:end_before], after[start:end_after])


def _insert_after(lines: list[str], after: int, block: str,
                  blank_before: bool) -> tuple[list[str], int]:
    new = block.split('\n')
    if blank_before and after > 0 and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    first = after + 1 + (1 if new and new[0] == '' else 0)
    return out, first


def apply_insert(
    source: str,
    *,
    rel_path: str,
    names: Iterable[str],
    taken: Optional[Iterable[str]] = None,
) -> SourceEdit | Refusal:
    """Write the insert lines, or say why nothing can be written."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    assembly = assembly_variable(tree)
    if assembly is None:
        return Refusal(
            NO_ASSEMBLY,
            'Insert belongs in the assembly file — the one with '
            'assembly = Assembly(...) — not in a part.')

    minted = tuple(str(n) for n in names if n)
    if not minted:
        return Refusal(BAD_COUNT, 'Choose how many instances to insert.')

    bound = existing_instance_names(source)
    if taken:
        bound |= {str(n) for n in taken}
    clash = [name for name in minted if name in bound]
    if clash:
        return Refusal(
            f'{clash[0]} is already used in this file.',
            'The writer mints the next free {stem}_{n}.')

    inserts = [(recv, node) for recv, node, _call in _insert_calls(tree)
               if recv == assembly]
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

    block = '\n'.join(insert_assign(assembly, rel_path, name)
                      for name in minted)
    lines, call_line = _insert_after(lines, after, block, blank_before)
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        names=minted,
        summary=insert_status(minted),
        label=INSERT_LABEL,
    )


def plan_insert(
    source: str,
    plan: Optional[InsertPlan],
    *,
    assembly_path: Optional[str] = None,
    taken: Optional[Iterable[str]] = None,
) -> SourceEdit | Refusal | None:
    """Turn a dialog result into an edit. ``None`` plan is Esc: write nothing."""
    if plan is None:
        return None
    if plan.count < COUNT_MIN or plan.count > COUNT_MAX:
        return Refusal(BAD_COUNT, 'Choose how many instances to insert.')
    if not assembly_path:
        return Refusal(UNSAVED_ASSEMBLY, 'Save, then insert.')
    assembly = Path(assembly_path)
    try:
        assembly_resolved = assembly.resolve()
        part = Path(plan.path).resolve()
    except (OSError, ValueError, TypeError):
        return Refusal(BAD_PATH, 'Browse to a .kenforma part.')
    if part == assembly_resolved:
        return Refusal(SELF_INSERT, 'An assembly cannot insert itself.')
    rel = relative_insert_path(part, assembly.parent)
    if isinstance(rel, Refusal):
        return rel
    # Refuse a child that really builds an Assembly and no Part
    # (#4545). AST fast path; runner only when ambiguous.
    # Read errors keep today's path.
    try:
        part_text = part.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        part_text = None
    if part_text is not None and _child_is_assembly_only(part, part_text):
        return Refusal(PART_IS_ASSEMBLY)
    stem = part.stem
    bound = existing_instance_names(source)
    if taken:
        bound |= {str(n) for n in taken}
    names = mint_instance_names(stem, plan.count, bound)
    return apply_insert(source, rel_path=rel, names=names, taken=bound)


def write_insert(buffer, plan: Optional[InsertPlan], *,
                 assembly_path: Optional[str] = None,
                 taken: Optional[Iterable[str]] = None,
                 replace_spans=None) -> SourceEdit | Refusal | None:
    """Apply ``plan`` through ``replace_spans``, or leave ``buffer`` alone.

    ``plan is None`` is Esc. The buffer stays byte-identical. One
    successful write is one ``replace_spans`` call with label
    ``Insert part``.
    """
    edit = plan_insert(
        _buffer_text(buffer), plan,
        assembly_path=assembly_path, taken=taken)
    if edit is None or isinstance(edit, Refusal):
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
    if message:
        return Refusal(message, SPAN_CHANGED)
    return edit


def _buffer_text(buffer) -> str:
    if isinstance(buffer, str):
        return buffer
    text = getattr(buffer, 'text', None)
    if callable(text):
        return text()
    if text is not None:
        return str(text)
    return ''


def insert_gate(*, is_assembly: bool, file_path, is_drawing: bool = False
                ) -> tuple[bool, str]:
    """Enabled flag and the reason when the row is disabled."""
    if is_drawing:
        return False, ''
    if not is_assembly:
        return False, NOT_AN_ASSEMBLY
    if file_path is None:
        return False, UNSAVED_ASSEMBLY
    return True, ''


def new_part_gate(*, is_assembly: bool, file_path, is_drawing: bool = False,
                  built: bool = False) -> tuple[bool, str]:
    if is_drawing:
        return False, ''
    if not built:
        return False, NEW_PART_NOT_BUILT
    if not is_assembly:
        return False, NOT_A_NEW_ASSEMBLY
    if file_path is None:
        return False, UNSAVED_NEW_ASSEMBLY
    return True, ''


def canonical_refusal(token: str) -> str:
    return (
        f'{token} is the bounding-box face. Bind a named face '
        f'(Boss1.top), not a canonical direction.')


def occ_refusal(token: str) -> str:
    return (
        f'{token} is an occurrence index. It renumbers when the '
        f'host changes. Bind a named face, not occ_N.')


def classify_bind_id(stable_id: str, kind: str = ''
                     ) -> tuple[str, str] | Refusal:
    """Map a pick id to ``(stable_id, kind)`` or a K3 / N3 refusal."""
    sid = str(stable_id or '')
    hinted = str(kind or '').lower()
    if hinted == 'edge' or _EDGE_INDEX.search(sid):
        return Refusal(
            EDGE_REFUSAL,
            'Bind a named planar face or a datum plane.')
    if sid in _CANONICAL_FACES:
        return Refusal(
            canonical_refusal(sid),
            'Bind a named face (Boss1.top), not a canonical direction.')
    if _OCC_INDEX.search(sid):
        return Refusal(
            occ_refusal(sid),
            'Bind a named face, not occ_N.')
    if sid in _DATUM_IDS or hinted == 'plane':
        plane = _DATUM_IDS.get(sid)
        if plane is None and sid.endswith('_plane'):
            plane = sid
        elif plane is None and hinted == 'plane':
            plane = sid if sid.endswith('_plane') else f'{sid}_plane'
        if plane in _DATUM_IDS.values():
            return plane, 'plane'
    if not sid:
        return Refusal(
            PICK_PROMPT,
            'Click a named planar face or datum plane.')
    return sid, 'face'


def bind_host_slot(
    *,
    child_name: str,
    host_name: str,
    stable_id: str,
    kind: str = '',
    assembly=None,
    dirty: bool = False,
) -> HostSlot | Refusal:
    """Validate one host bind. Exact refusal sentences; write nothing."""
    classified = classify_bind_id(stable_id, kind)
    if isinstance(classified, Refusal):
        return classified
    sid, bound_kind = classified
    if not host_name:
        return Refusal(
            PICK_PROMPT,
            'Pick a named planar face or datum on a local instance.')
    if host_name == child_name:
        return Refusal(
            f'{child_name} cannot bind itself. '
            f'The host insert must precede the child.',
            'The host insert must precede the child.')
    if assembly is None:
        if dirty:
            return Refusal(
                f'Run the assembly first, then insert a new part '
                f'on {host_name}.',
                'Run the assembly (F5), then insert.')
        return HostSlot(
            instance=str(host_name), stable_id=sid, kind=bound_kind)
    names = [
        getattr(inst, 'name', '')
        for inst in getattr(assembly, 'instances', ()) or ()
    ]
    host = next(
        (inst for inst in (getattr(assembly, 'instances', ()) or ())
         if getattr(inst, 'name', None) == host_name),
        None,
    )
    if host is None or host_name not in names:
        return Refusal(
            f'{child_name} cannot bind {host_name}: {host_name} is '
            f'not inserted above {child_name}. The host insert must '
            f'precede the child.',
            'The host insert must precede the child.')
    if getattr(host, 'remote', None) is not None:
        return Refusal(
            f'{child_name} cannot bind {host_name}: '
            f'{host_name} is a remote part.',
            'Bind a local instance.')
    if dirty:
        return Refusal(
            f'Run the assembly first, then insert a new part '
            f'on {host_name}.',
            'Run the assembly (F5), then insert.')
    try:
        from kenforma.assembly import host_solved_placement
        host_solved_placement(assembly, host_name, dirty=False)
    except ValueError as exc:
        return Refusal(str(exc), 'Fix the mates, then insert.')
    try:
        from kenforma.assembly import _refuse_context_id
        _refuse_context_id(child_name, host, sid, bound_kind)
    except Exception as exc:
        return Refusal(str(exc), 'Bind a named planar face or datum.')
    return HostSlot(instance=str(host_name), stable_id=sid, kind=bound_kind)


def _stem_is_taken(path: Path) -> bool:
    """True when *path* exists and is not a leftover blank template."""
    if not path.exists():
        return False
    try:
        source = path.read_text(encoding='utf-8')
    except OSError:
        return True
    return not is_template_part_source(source)


def mint_part_stem(assembly_dir, base: str = 'Part') -> str:
    """``Part``, then ``Part_2`` if that stem is a non-template file.

    A leftover blank template (insert, undo, file stays) is reused.
    """
    directory = Path(assembly_dir)
    stem = str(base or 'Part')
    if not _stem_is_taken(directory / f'{stem}.kenforma'):
        return stem
    n = 2
    while _stem_is_taken(directory / f'{stem}_{n}.kenforma'):
        n += 1
    return f'{stem}_{n}'


def is_template_part_source(source: str) -> bool:
    """True when *source* is still the blank Part template (any name)."""
    from kenforma.ui.new_document import is_blank_part_source
    if is_blank_part_source(source):
        return True
    text = source or ''
    return (
        'part = Part(' in text
        and "UnitSystem('mm', 'degree')" in text
        and 'Material.default()' in text
        and 'part.extrude' not in text
        and 'first_hour' not in text
        and '# Classification: UNCONTROLLED' in text
    )


def dest_exists_refusal(path) -> Optional[Refusal]:
    dest = Path(path)
    if not dest.exists():
        return None
    try:
        source = dest.read_text(encoding='utf-8')
    except OSError:
        return Refusal(
            EXISTS_OTHER.format(name=dest.name),
            'Pick another name.')
    if is_template_part_source(source):
        return None
    return Refusal(
        EXISTS_OTHER.format(name=dest.name),
        'Pick another name.')


def relative_new_part_path(part_path, assembly_path) -> str | Refusal:
    """POSIX path relative to the assembly file's directory.

    The child file may not exist yet.
    """
    try:
        dest = Path(part_path)
        base = Path(assembly_path).resolve().parent
        if not dest.is_absolute():
            dest = base / dest
        parent = dest.parent.resolve()
        rel = (parent / dest.name).relative_to(base)
    except (OSError, ValueError, TypeError):
        return Refusal(
            NOT_RELATIVE,
            'The insert path is stored relative to the assembly.')
    return rel.as_posix()


def new_part_status(name: str, slot: Optional[HostSlot] = None) -> str:
    if slot is None:
        return f'Inserted {name}.'
    return f'Inserted {name} on {slot.display()}.'


def new_part_empty_status(name: str, slot: Optional[HostSlot] = None) -> str:
    if slot is not None and slot.kind == 'face':
        return (
            f'{name} is empty. Sketch on {slot.stable_id} '
            f'to give it a shape.')
    where = 'XY'
    if slot is not None and slot.kind == 'plane':
        where = slot.stable_id[:-6] if slot.stable_id.endswith('_plane') \
            else slot.stable_id
    return f'{name} is empty. Sketch on {where} to give it a shape.'


def first_sketch_plane_expr(part: str, slot: Optional[HostSlot] = None) -> str:
    """The ``@part.sketch(...)`` argument for the child's first sketch."""
    if slot is None or slot.kind == 'plane':
        plane = 'XY_plane'
        if slot is not None:
            plane = slot.stable_id if slot.stable_id.endswith('_plane') \
                else f'{slot.stable_id}_plane'
        return f"{part}.{plane}, name='sketch_plane'"
    key = slot.slot
    return f'{part}.plane_from_face(context[{key!r}], name={key!r})'


def new_part_assign(
    assembly: str,
    rel_path: str,
    name: str,
    context: Optional[dict] = None,
) -> str:
    if not context:
        return insert_assign(assembly, rel_path, name)
    slot, triple = next(iter(context.items()))
    inst, sid, kind = triple
    return (
        f'{name} = {assembly}.insert(\n'
        f'    {rel_path!r},\n'
        f'    name={name!r},\n'
        f'    context={{{slot!r}: ({inst!r}, {sid!r}, {kind!r})}},\n'
        f')'
    )


def apply_new_part(
    source: str,
    *,
    rel_path: str,
    name: str,
    context: Optional[dict] = None,
    pose_line: Optional[str] = None,
) -> SourceEdit | Refusal:
    """Write the new-part insert. Follow owns placement; no ``set_pose``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    assembly = assembly_variable(tree)
    if assembly is None:
        return Refusal(
            NO_ASSEMBLY,
            'Insert belongs in the assembly file — the one with '
            'assembly = Assembly(...) — not in a part.')
    minted = str(name or '')
    if not minted:
        return Refusal(
            'Pick a part name.',
            'The new file and the insert share that stem.')
    bound = existing_instance_names(source)
    if minted in bound:
        return Refusal(
            f'{minted} is already used in this file.',
            'The writer mints the next free {stem}_{n}.')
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
    block = new_part_assign(assembly, rel_path, minted, context)
    if pose_line:
        block = f'{block}\n{pose_line}'
    lines, call_line = _insert_after(lines, after, block, blank_before)
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    slot = None
    if context:
        key, triple = next(iter(context.items()))
        slot = HostSlot(
            instance=triple[0], stable_id=triple[1],
            kind=triple[2], slot=key)
    return SourceEdit(
        text=text,
        call_line=call_line,
        names=(minted,),
        summary=new_part_status(minted, slot),
        label=NEW_PART_LABEL,
    )


def write_new_part(
    buffer,
    plan: Optional[NewPartPlan],
    *,
    assembly_path: Optional[str] = None,
    assembly=None,
    dirty: bool = False,
    taken: Optional[Iterable[str]] = None,
    replace_spans=None,
) -> SourceEdit | Refusal | None:
    """Write the child file and one ``replace_spans`` on the assembly.

    ``context=`` gives the child's first sketch a plane in the
    host's posed part frame. Placement follows the host; this
    writer does not emit ``set_pose``.
    """
    if plan is None:
        return None
    if not assembly_path:
        return Refusal(UNSAVED_NEW_ASSEMBLY, 'Save, then insert.')
    dest = Path(plan.path)
    clash = dest_exists_refusal(dest)
    if clash is not None:
        return clash
    rel = relative_new_part_path(dest, assembly_path)
    if isinstance(rel, Refusal):
        return rel
    bound = existing_instance_names(_buffer_text(buffer))
    if taken:
        bound |= {str(n) for n in taken}
    inst_name = plan.instance or mint_instance_name(dest.stem, bound)
    context = None
    if plan.slot is not None:
        bound_slot = bind_host_slot(
            child_name=inst_name,
            host_name=plan.slot.instance,
            stable_id=plan.slot.stable_id,
            kind=plan.slot.kind,
            assembly=assembly,
            dirty=dirty,
        )
        if isinstance(bound_slot, Refusal):
            return bound_slot
        context = bound_slot.as_context()
    edit = apply_new_part(
        _buffer_text(buffer),
        rel_path=rel,
        name=inst_name,
        context=context,
        pose_line=None,
    )
    if isinstance(edit, Refusal):
        return edit
    from kenforma.ui.new_document import blank_part_source
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(blank_part_source(plan.name), encoding='utf-8')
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
    if message:
        return Refusal(message, SPAN_CHANGED)
    return edit
