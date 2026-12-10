"""
kenforma.ui.mate_emit
=====================
Turn a :class:`~kenforma.ui.mate_controller.MateRequest` into a diff in
the ``.kenforma`` file.

No Qt import. This is the half of U1 item 1 that makes the gesture real:
**the viewport is an editor for the file, never a second model**, so a
mate the user picked in 3D ends as two insertions in the source text —
a named constant near the other constants, and the call beside the
other mates. Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
Andrew's answer was *beside the existing mates*, not at the end of the
file, so the call is placed after the last existing ``mate_*`` call on
the same assembly. A file with no mates yet gets its first one at the
end, which is the same rule with an empty list.

The constant goes after the last module-scope ``UPPER_CASE`` assignment,
or after the imports when the file has none. Distance and angle mates
never write a literal at the call site: the next edit is then a number
in one place, which is the whole point of the text being source.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse — there is nothing to place text *beside*;
- no ``Assembly`` in the file, or no variable holding the instance that
  was picked (the mate needs the author's own name for it, not the
  instance's);
- a constant whose value uses a name the file has not imported —
  ``90 * degree`` in a file that imports only ``inch`` would be written
  as a ``NameError``. The refusal names the import to add.

Every refusal names the fix, and nothing is written when one fires.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.mate_controller import (
    KIND_ANGLE, KIND_FIXED, KIND_TANGENT, MateRequest,
)
from kenforma.ui.picking import Refusal

#: Matches a module-scope constant name: the convention the shipped
#: examples use for the numbers an author edits.
_CONSTANT_NAME = re.compile(r'^[A-Z][A-Z0-9_]*$')

#: Keyword the parameterised mates take their value under. Both methods
#: also accept it positionally; the keyword is what gets written,
#: because a bare third argument reads as nothing at all.
_PARAMETER_KEYWORD = {KIND_ANGLE: 'angle', KIND_TANGENT: 'radius'}
_DEFAULT_PARAMETER_KEYWORD = 'distance'


@dataclass(frozen=True)
class SourceEdit:
    """The file as it will be, and where the new lines landed.

    ``constant_line`` is 0 when the mate takes no parameter. Both line
    numbers are 1-based, so the editor can put the cursor on the call it
    just wrote.
    """

    text:          str
    call_line:     int
    constant_line: int = 0
    summary:       str = ''

    @property
    def inserted(self) -> str:
        """Just the new lines, for a confirmation before writing."""
        lines = self.text.splitlines()
        out = []
        if self.constant_line:
            out.append(lines[self.constant_line - 1])
        out.extend(lines[self.call_line - 1:])
        return '\n'.join(out)


# ── Reading the file ──────────────────────────────────────────────────────────

def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'The mate cannot be placed in source that does not parse. '
            'Fix the error and run again (F5).')


def _module_bindings(tree) -> set[str]:
    """Every name bound at module scope: imports, assignments, defs.

    Used to check that a constant's value — ``0.25 * inch`` — refers to
    something the file actually has.
    """
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                names.add(a.asname or a.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                names.add(a.asname or a.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) \
                else [node.target]
            for t in targets:
                for sub in ast.walk(t):
                    if isinstance(sub, ast.Name):
                        names.add(sub.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.For, ast.With)):
            # `for i, (bx, by) in enumerate(...)` binds at module scope
            # too, and bolt_stack.kenforma really does that.
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    names.add(sub.id)
    return names


def _mate_calls(tree) -> list[tuple[str, ast.stmt]]:
    """``(receiver, statement)`` for every module-scope ``x.mate_*(...)``."""
    found = []
    for node in tree.body:
        call = node.value if isinstance(node, (ast.Expr, ast.Assign)) else None
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if (isinstance(func, ast.Attribute)
                and func.attr.startswith('mate_')
                and isinstance(func.value, ast.Name)):
            found.append((func.value.id, node))
    return found


def _assembly_name(tree) -> Optional[str]:
    """The variable holding the ``Assembly``, preferring what mates use."""
    mates = _mate_calls(tree)
    if mates:
        return mates[-1][0]
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if (isinstance(target, ast.Name) and isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == 'Assembly'):
            return target.id
    return None


def instance_variables(tree) -> dict[str, str]:
    """``{instance name: the variable holding it}``.

    An instance is named by ``assembly.insert(path, name='plate_top')``,
    and the mate has to be written with the *variable*, which the author
    chose and which need not match. Falls back to the variable's own
    name for an insert with no ``name=``, which is what the kernel does.
    """
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'insert'):
            continue
        named = next((kw.value for kw in value.keywords if kw.arg == 'name'),
                     None)
        if named is None:
            out.setdefault(target.id, target.id)
        elif isinstance(named, ast.Constant) and isinstance(named.value, str):
            out.setdefault(named.value, target.id)
        # A computed name — bolt_stack.kenforma's f'bolt_{i+1}' in a loop
        # — is deliberately not mapped: the variable is rebound on every
        # turn of the loop, so writing a mate against it would name
        # whichever instance the loop finished on.
    return out


def existing_mate_names(source: str) -> list[str]:
    """Every ``name=`` already used by a mate in ``source``.

    So a second mate between the same two instances is offered
    ``plate_bottom_plate_top_2`` rather than a name the solver would
    then report twice.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return []
    names = []
    for _, node in _mate_calls(tree):
        call = node.value
        for kw in call.keywords:
            if kw.arg == 'name' and isinstance(kw.value, ast.Constant) \
                    and isinstance(kw.value.value, str):
                names.append(kw.value.value)
    return names


def existing_constants(source: str) -> list[str]:
    """Every module-scope name in ``source``, for collision avoidance.

    Everything, not only the UPPER_CASE ones: ``GAP`` must not collide
    with a lower-case ``gap`` the author is already using either, and
    the cost of being broad here is one suffix.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return []
    return sorted(_module_bindings(tree))


def _last_constant_line(tree) -> int:
    """End line of the last module-scope UPPER_CASE assignment, else 0."""
    line = 0
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and _CONSTANT_NAME.match(target.id):
            line = max(line, node.end_lineno or node.lineno)
    return line


def _last_import_line(tree) -> int:
    line = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            line = max(line, node.end_lineno or node.lineno)
    return line


# ── Writing the call ──────────────────────────────────────────────────────────

def file_length_unit(source: str, default: str = 'mm') -> str:
    """The assembly file's length unit, from what it actually imports.

    Tangent spells the cylinder's radius in this unit so writing the
    constant cannot introduce a ``NameError``. Prefer ``inch`` when
    both ``inch`` and ``mm`` are imported — that is the files we ship.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return default
    names = _module_bindings(tree)
    for candidate in ('inch', 'in', 'mm', 'cm', 'm'):
        if candidate in names:
            return candidate
    return default


def entity_expression(variable: str, request: MateRequest,
                      identifier: str, *, side: str = 'a') -> str:
    """``plate_top.face('Plate.bottom')`` — or ``.axis(...)``, or bare.

    Which one is not a preference: ``mate_coincident`` takes a
    ``FaceRef`` and ``mate_aligned`` an ``AxisRef``, and ``mate_fixed``
    takes the instance itself. Tangent writes a face then an axis.
    """
    entity = request.entity_kind(side)
    if entity == 'instance':
        return variable
    return f"{variable}.{entity}({identifier!r})"


def call_text(request: MateRequest, variables: dict[str, str],
              assembly: str) -> str:
    """The mate call, in the shipped examples' spelling."""
    a = entity_expression(variables[request.entity_a.instance_name],
                          request, request.entity_a.identifier, side='a')

    if request.entity_b is None:
        return f"{assembly}.{request.method}({a}, name={request.name!r})"

    b = entity_expression(variables[request.entity_b.instance_name],
                          request, request.entity_b.identifier, side='b')
    lines = [f'{assembly}.{request.method}(', f'    {a},', f'    {b},']
    if request.constant_name:
        keyword = _PARAMETER_KEYWORD.get(request.kind,
                                         _DEFAULT_PARAMETER_KEYWORD)
        lines.append(f'    {keyword}={request.constant_name},')
    lines.append(f'    name={request.name!r},')
    lines.append(')')
    return '\n'.join(lines)


def constant_text(request: MateRequest) -> str:
    """``GAP = 0.25 * inch``, or '' for a mate with no parameter."""
    if not request.constant_name:
        return ''
    return f'{request.constant_name} = {request.constant_value}'


# ── Putting it in the file ────────────────────────────────────────────────────

def _insert(lines: list[str], after: int, block: str,
            blank_before: bool) -> tuple[list[str], int]:
    """Insert ``block`` after 1-based line ``after``. Returns its line."""
    new = block.split('\n')
    if blank_before and after > 0 and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    return out, after + len(new) - len(block.split('\n')) + 1


def apply_request(source: str, request: MateRequest) -> SourceEdit | Refusal:
    """Write ``request`` into ``source``, or say why it cannot be written.

    The returned :class:`SourceEdit` carries the whole new file; nothing
    is written to disk here, so a caller can show it before committing
    to it.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    assembly = _assembly_name(tree)
    if assembly is None:
        return Refusal(
            'This file has no Assembly to add a mate to.',
            'Mates belong in the assembly file — the one with '
            "assembly = Assembly(...) — not in a part.")

    variables = instance_variables(tree)
    for selection in (request.entity_a, request.entity_b):
        if selection is None:
            continue
        if selection.instance_name not in variables:
            return Refusal(
                f'No variable in this file holds the instance '
                f'{selection.instance_name}.',
                'A mate is written with the name the file uses, and this '
                'instance has none — it was made in a loop, or inserted '
                'straight into a list. Give it its own variable first.')

    if request.constant_name:
        bound = _module_bindings(tree)
        try:
            value_names = {n.id for n in ast.walk(
                ast.parse(request.constant_value, mode='eval'))
                if isinstance(n, ast.Name)}
        except SyntaxError:
            return Refusal(
                f'{request.constant_value!r} is not a value.',
                'Type something like 0.25 * inch.')
        missing = sorted(value_names - bound)
        if missing:
            names = ', '.join(missing)
            return Refusal(
                f'This file does not import {names}.',
                f'Add {names} to the "from kenforma.units import ..." line '
                f'first — writing the mate now would write a NameError.')
        if request.constant_name in bound:
            return Refusal(
                f'{request.constant_name} is already used in this file.',
                'Choose another name for the constant.')

    lines = source.split('\n')
    constant_line = 0
    shift = 0

    if request.constant_name:
        after = _last_constant_line(tree) or _last_import_line(tree)
        before = len(lines)
        lines, constant_line = _insert(
            lines, after, constant_text(request),
            blank_before=not _last_constant_line(tree))
        # One line, or two when a blank was needed to keep the constant
        # off the imports. Every line number the tree gave us that sits
        # below the insertion moves by exactly that much — getting this
        # wrong writes the mate call *inside* the last existing one.
        shift = len(lines) - before

    mates = _mate_calls(tree)
    same = [node for receiver, node in mates if receiver == assembly]
    if same:
        after = (same[-1].end_lineno or same[-1].lineno)
        if constant_line and after >= constant_line - shift:
            after += shift
        blank_before = False
    else:
        after = len(lines)
        while after > 0 and not lines[after - 1].strip():
            after -= 1
        blank_before = True

    lines, call_line = _insert(lines, after, call_text(request, variables,
                                                       assembly),
                               blank_before=blank_before)

    where = 'beside the existing mates' if same else 'at the end of the file'
    summary = f'Wrote {request.name} {where}'
    if request.constant_name:
        summary += f', with {request.constant_name} = {request.constant_value}'

    return SourceEdit(text='\n'.join(lines), call_line=call_line,
                      constant_line=constant_line, summary=summary + '.')
