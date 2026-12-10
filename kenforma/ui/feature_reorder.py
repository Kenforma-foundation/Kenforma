"""
kenforma.ui.feature_reorder
===========================
Move one existing feature one slot earlier or later in the ``.kenforma``.

Not a redo of #719 (rollback-bar census / step / drag) and not a redo
of #726 (the FreeCAD-style history-player strip). Those park a
playhead. This rewrites **build order**: the statement that made the
feature swaps with its neighbour in the file, ``editor.setText``
writes it, the document re-runs. Nothing is held in memory for the
file to catch up with.

Which features this slice can move
----------------------------------
A module-scope ``part.<kind>(...)`` call, named by ``name=`` or by
the variable it was bound to — the same naming rule as
:mod:`kenforma.ui.feature_edit` and :mod:`kenforma.ui.feature_drag`.
A ``@part.sketch(...)`` function at module scope is a feature too;
its name is the decorator ``name=`` or the function name.

A call inside a loop or a function is refused, saying so. Two calls
with the same name are refused rather than guessed.

What it refuses
---------------
* the first feature cannot move earlier, the last cannot move later;
* a neighbour (or a name defined between the two statements) that
  the moving feature would then use before it is defined — the
  usual case is an extrude climbing above its sketch, or a pattern
  climbing above the seed it instances;
* source that does not parse.

Face selectors that name the neighbour (``'Boss1.top'``,
``HolePattern.instance_1.Cut1.wall``) count as a use. A computed
keyword is not a problem here: the call moves as a block.

The write is an editor-buffer mutation (same path as Edit Feature).
It must not push ``Part._undo_stack`` or
:class:`~kenforma.ui.undo_scope.ChromeUndoStack`.
"""

from __future__ import annotations

import ast
from typing import Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse


#: ``part.<attr>(...)`` calls that become a FeatureNode. offset_plane
#: is a reference plane, not a tree row, so it is not in this set —
#: it stays put when two features around it swap.
FEATURE_ATTRS = frozenset({
    'extrude', 'cut_extrude',
    'revolve', 'cut_revolve',
    'fillet', 'chamfer', 'hole', 'thread_hole',
    'loft', 'sweep', 'shell', 'draft',
    'thicken', 'offset_face', 'delete_face', 'move_face',
    'rotate_face',
    'rib',
    'pattern_linear', 'pattern_circular',
    'mirror',
    'union', 'difference', 'intersection', 'smooth_union',
    'import_step',
    'import_iges',
})


def feature_order(source: str) -> 'tuple[str, ...] | Refusal':
    """Module-scope feature names in source order, or a Refusal."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    return tuple(item.name for item in _feature_stmts(tree) if item.name)


def can_reorder(source: str, name: str, delta: int) -> bool:
    """True when :func:`apply_reorder` would rewrite the file."""
    return not isinstance(apply_reorder(source, name, delta), Refusal)


def apply_reorder(source: str, name: str, delta: int,
                  *, label: str = '') -> 'SourceEdit | Refusal':
    """Move ``name`` one feature earlier (``delta=-1``) or later (``+1``).

    ``label`` is what to call the feature in a message; it defaults
    to its name, which is what an author reads in the feature tree.
    """
    label = label or name or 'that feature'
    if delta not in (-1, 1):
        return Refusal(
            f'A reorder steps one feature, not {delta}.',
            'Move up is -1 and move down is +1. Pick one.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    items = _feature_stmts(tree)
    matches = [item for item in items if item.name == name]
    if not matches:
        return Refusal(
            f'No call in this file makes {label}.',
            'A reorder swaps the statement that made the feature, and '
            f'this file has none named {name!r} at module scope — it '
            'was made in a loop, or in a function. Give it its own '
            'call first.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {label} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and move again.')

    here = items.index(matches[0])
    dest = here + delta
    if dest < 0:
        return Refusal(
            f'{label} is already first.',
            'Move a later feature up, or move this one down.')
    if dest >= len(items):
        return Refusal(
            f'{label} is already last.',
            'Move an earlier feature down, or move this one up.')

    earlier, later = (items[dest], items[here]) if delta < 0 \
        else (items[here], items[dest])
    blocked = _blocked_by(tree, earlier, later)
    if blocked is not None:
        reason, fix = blocked
        return Refusal(reason, fix)

    text = _swap_spans(source, earlier.span, later.span)
    moved = later if delta < 0 else earlier
    neighbour = earlier if delta < 0 else later
    # Climbing lands on the neighbour's old start. Dropping lands
    # after the neighbour's block and the (unchanged) gap.
    if delta < 0:
        new_line = earlier.span[0]
    else:
        gap = later.span[0] - earlier.span[1] - 1
        new_line = earlier.span[0] + _span_lines(later.span) + gap

    direction = 'earlier' if delta < 0 else 'later'
    relation = 'before' if delta < 0 else 'after'
    return SourceEdit(
        text=text,
        call_line=new_line,
        summary=f'Moved {moved.name} {direction} ({relation} {neighbour.name})',
    )


# ── Finding feature statements ────────────────────────────────────────────────


class _FeatureStmt:
    """One module-scope feature, located in the parsed tree."""

    __slots__ = ('name', 'kind', 'node', 'span', 'defined')

    def __init__(self, name: str, kind: str, node, span: tuple[int, int],
                 defined: frozenset[str]):
        self.name = name
        self.kind = kind
        self.node = node
        self.span = span
        self.defined = defined


def _feature_stmts(tree) -> list[_FeatureStmt]:
    found = []
    for node in tree.body:
        item = _as_feature(node)
        if item is not None:
            found.append(item)
    return found


def _as_feature(node) -> Optional[_FeatureStmt]:
    sketch = _as_sketch(node)
    if sketch is not None:
        return sketch
    variable = None
    value = None
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name):
        variable, value = node.targets[0].id, node.value
    elif isinstance(node, ast.Expr):
        value = node.value
    if not isinstance(value, ast.Call):
        return None
    func = value.func
    if not (isinstance(func, ast.Attribute) and func.attr in FEATURE_ATTRS):
        return None
    named = _const_str(_keyword_value(value, 'name'))
    name = named or variable
    if not name:
        return None
    defined = {name}
    if variable:
        defined.add(variable)
    if named:
        defined.add(named)
    return _FeatureStmt(
        name=name,
        kind=func.attr,
        node=node,
        span=_stmt_span(node),
        defined=frozenset(defined),
    )


def _as_sketch(node) -> Optional[_FeatureStmt]:
    if not isinstance(node, ast.FunctionDef):
        return None
    for dec in node.decorator_list:
        if not isinstance(dec, ast.Call):
            continue
        func = dec.func
        is_sketch = (
            (isinstance(func, ast.Attribute) and func.attr == 'sketch')
            or (isinstance(func, ast.Name) and func.id == 'sketch')
        )
        if not is_sketch:
            continue
        named = _const_str(_keyword_value(dec, 'name'))
        name = named or node.name
        defined = {name, node.name}
        if named:
            defined.add(named)
        return _FeatureStmt(
            name=name,
            kind='sketch',
            node=node,
            span=_stmt_span(node),
            defined=frozenset(defined),
        )
    return None


def _stmt_span(node) -> tuple[int, int]:
    """1-based inclusive ``(start, end)`` covering decorators."""
    start = node.lineno
    if isinstance(node, ast.FunctionDef) and node.decorator_list:
        start = min(dec.lineno for dec in node.decorator_list)
    end = node.end_lineno or node.lineno
    return start, end


def _span_lines(span: tuple[int, int]) -> int:
    return span[1] - span[0] + 1


# ── Dependency ────────────────────────────────────────────────────────────────


def _blocked_by(tree, earlier: _FeatureStmt,
                later: _FeatureStmt) -> Optional[tuple[str, str]]:
    """Why ``later`` cannot climb above ``earlier``, or None.

    After the swap, ``later`` sits where ``earlier`` was, so it must
    not use a name ``earlier`` defines or a name defined in the
    statements strictly between them.
    """
    mid = _names_between(tree, earlier.node, later.node)
    banned = set(earlier.defined) | mid
    used = _used_by(later.node)
    hit = sorted(name for name in banned if _uses(used, name))
    if not hit:
        return None
    shown = ', '.join(hit)
    return (
        f'{later.name} uses {shown}, which would then be defined after it.',
        'Move the dependency first, or leave this feature where it is.',
    )


def _names_between(tree, earlier, later) -> set[str]:
    names: set[str] = set()
    seen_earlier = False
    for node in tree.body:
        if node is earlier:
            seen_earlier = True
            continue
        if node is later:
            break
        if not seen_earlier:
            continue
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.FunctionDef):
            names.add(node.name)
            item = _as_feature(node)
            if item is not None:
                names.update(item.defined)
        else:
            item = _as_feature(node)
            if item is not None:
                names.update(item.defined)
    return names


class _Used:
    """Names loaded and string constants inside one statement."""

    def __init__(self, names: set[str], strings: set[str]):
        self.names = names
        self.strings = strings


def _used_by(node) -> _Used:
    names: set[str] = set()
    strings: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
            names.add(child.id)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            strings.add(child.value)
    return _Used(names, strings)


def _uses(used: _Used, name: str) -> bool:
    if name in used.names:
        return True
    for text in used.strings:
        if text == name or text.startswith(name + '.'):
            return True
    return False


# ── Source surgery ────────────────────────────────────────────────────────────


def _swap_spans(source: str, earlier: tuple[int, int],
                later: tuple[int, int]) -> str:
    """Swap two 1-based inclusive line spans; keep the text between."""
    lines = source.splitlines(keepends=True)
    if source and not source.endswith(('\n', '\r')):
        # splitlines dropped a missing terminator; keep the last line
        # as-is so a file without a trailing newline still round-trips.
        pass
    a0, a1 = earlier
    b0, b1 = later
    head = ''.join(lines[:a0 - 1])
    block_a = ''.join(lines[a0 - 1:a1])
    mid = ''.join(lines[a1:b0 - 1])
    block_b = ''.join(lines[b0 - 1:b1])
    tail = ''.join(lines[b1:])
    return head + block_b + mid + block_a + tail


def _keyword_value(call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _const_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None
