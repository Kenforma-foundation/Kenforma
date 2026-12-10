"""
kenforma.ui.feature_rename
==========================
Rename one feature by rewriting its call in the ``.kenforma``.

The feature tree collects the new name and refuses a duplicate
before it asks. This module is the write. It finds the call the
same way Edit Feature does — including a bare ``part.fillet(...)``
the kernel auto-named ``Fillet1``, and a bare ``part.extrude`` /
``part.cut_extrude`` the kernel auto-named ``Boss1`` / ``Cut1`` —
then rewrites that call, the selectors that refer to the old name,
the wizard siblings that name derives (``Old_counterbore``,
``Old_countersink.wall``) when the hole or SAE-port wizard of
that name actually created them, and the later bare calls on the
one counter that name belongs to when freeing it would change
their number. A user-named ``Pad_counterbore`` next to ``Pad``
is not a wizard sibling and is not rewritten. A sibling name
held in a variable is not rewritten. An f-string or ``+`` that
builds a wizard sibling is a dedicated refusal, not
``Kenforma can't tell which call makes``.

A rename to the name the feature already has returns the file
unchanged. A duplicate, a blank name, a computed ``name=``, or a
call this cannot find is a :class:`~kenforma.ui.picking.Refusal`
and the source is not rewritten. A rewrite that does not parse is
a Refusal too: broken code is never written. Nothing here touches
a Part or an undo stack.
"""

from __future__ import annotations

import ast
from collections import Counter
from typing import Optional, Sequence

from kenforma.ui.feature_edit import (
    _Span,
    _apply,
    _const_str,
    _module_scope_calls,
)
from kenforma.part.feature_names import (
    DERIVED_FEATURE_SUFFIXES,
    _next_free, derived_companion_names, predict_auto_names,
)
from kenforma.ui.feature_name import (
    _LIBRARY_METHODS,
    _METHOD_PREFIX,
    feature_name_message,
    hole_counter_prefix,
)
from kenforma.ui.feature_reorder import (
    _Used,
    _as_feature,
    _keyword_value,
    _uses,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse


def apply_rename(
    source: str,
    old: str,
    new: str,
    *,
    occurrence: int = 0,
    taken_names: Sequence[str] = (),
) -> 'SourceEdit | Refusal':
    """Rewrite the ``occurrence``-th ``old`` feature to ``new``.

    ``occurrence`` counts features that already share ``old``,
    starting at 0. With a part (``taken_names`` entries carry a
    kind) that count is tree order, the order the feature tree
    shows. Without one it is source order. A file with one
    ``Rib1`` renames that row at 0. A file that already has two
    renames the first at 0 and the second at 1, so each can take
    its own new name.

    ``taken_names`` is the part's feature list. Pass
    :func:`kenforma.ui.feature_name.features_in_use` (``(name,
    kind)`` pairs) so a sketch is not matched as a feature on this
    counter. A sequence of bare names still works, and is what a
    caller that has not learned kinds sends. The source's own
    feature names are checked as well, so a dirty buffer cannot
    write a duplicate the last run has not caught up with.
    """
    old = '' if old is None else str(old)
    new = '' if new is None else str(new)
    if new == old:
        return SourceEdit(text=source, call_line=1, summary='')

    blank = feature_name_message((), new)
    if blank:
        return Refusal(blank, 'Type a feature name that is not blank.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    targets = _rename_targets(tree, taken_names)
    if isinstance(targets, Refusal):
        # A computed name= is reported as itself. "Run the file
        # first" is only the answer when there is no part.
        expr = _expression_refusal(tree, old, occurrence)
        if expr is not None:
            return expr
        return targets
    matches = [item for item in targets if item.name == old]
    if not matches:
        if _live_is_typed(taken_names) and _unmapped_name(
                tree, taken_names, old):
            return _cannot_tell(old)
        return Refusal(
            f'No call in this file makes {old}.',
            'A rename rewrites the part call that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and rename again.')
    if occurrence < 0 or occurrence >= len(matches):
        return Refusal(
            f'This file has no feature named {old!r} at position '
            f'{occurrence + 1}.',
            'Rename the row that is actually in the file.')

    target = matches[occurrence]
    others = [item.name for item in targets if item is not target]
    others.extend(_taken_name_strings(taken_names))
    clash = feature_name_message(others, new, current=old)
    if clash:
        return Refusal(
            clash, 'Pick a name no other feature in this part uses.')

    call = target.call
    named = _keyword_value(call, 'name') if call is not None else None
    if named is not None and not _is_str_const(named):
        return Refusal(
            f'{old} is named by an expression, not a literal.',
            "Give it name='...' as a string, then rename it.")
    # No part, and a name= this file cannot simulate (a variable,
    # a helper the walk cannot see). Refuse rather than pin a
    # guessed counter. A part's own feature list is read instead.
    if (not _live_is_typed(taken_names)
            and not _analysis(tree).claimed):
        return _run_first()

    companions = _live_has_companion(old, taken_names)
    if companions:
        suffix = _unsafe_companion_suffix(tree, old)
        if suffix:
            return _dynamic_sibling_refusal(old, suffix)

    spans = _reference_spans(tree, old, new, companions=companions)
    if target.name_node is not None:
        # The feature's own name= (or a positional sketch name) is
        # not a selector. Rewrite that one literal here so a second
        # feature still named ``old`` keeps its name=.
        literal = target.name_node.value
        if _uses(_Used(set(), {literal}), old):
            spans.append(_Span.over(
                target.name_node, repr(_rewritten(literal, old, new))))
    else:
        if call is None:
            return Refusal(
                f'No call in this file makes {old}.',
                'A rename rewrites the statement that made the feature.')
        spans.extend(_name_insert_spans(source, call, new))
    # Freeing ``old`` can renumber later bare calls on the one
    # counter whose ``{prefix}{n}`` matches that name. Pin only the
    # calls whose name would actually change. A counter that does
    # not line up refuses this rename; other counters are not rewritten.
    if call is not None:
        pins = _later_auto_pins(tree, call, taken_names, old, new)
        if isinstance(pins, Refusal):
            return pins
        for sibling, auto in pins:
            spans.extend(_name_insert_spans(source, sibling, auto))

    if not spans:
        return SourceEdit(text=source, call_line=target.line, summary='')

    text = _apply(source, spans)
    return _parsed_edit(
        source, text, target.line, f'Renamed {old} to {new}')


def _parsed_edit(source: str, text: str, call_line: int,
                 summary: str) -> 'SourceEdit | Refusal':
    """A SourceEdit, or a Refusal when ``text`` does not parse.

    The caller must not write a Refusal. A rename that cannot be
    parsed leaves the file as it was.
    """
    # A CRLF file stays CRLF. Both endings finish with a newline
    # character, so the one appended here is the file's own.
    ending = _newline(source)
    if text and source.endswith(('\n', '\r')) and not text.endswith(('\n', '\r')):
        text += ending
    try:
        ast.parse(text)
    except SyntaxError as exc:
        return Refusal(
            'Renaming this feature would make the file invalid.',
            f'The rewrite did not parse ({exc.msg}). The file was not changed.')
    return SourceEdit(text=text, call_line=call_line, summary=summary)


class _Target:
    """One module-scope feature a rename can see."""

    __slots__ = ('name', 'call', 'line', 'name_node')

    def __init__(self, name: str, call, line: int, name_node):
        self.name = name
        self.call = call
        self.line = line
        self.name_node = name_node


def _taken_name_strings(taken) -> list:
    """Names out of a taken list of strings or ``(name, kind)`` pairs."""
    names = []
    for item in taken or ():
        if isinstance(item, tuple):
            if item and isinstance(item[0], str):
                names.append(item[0])
        elif isinstance(item, str):
            names.append(item)
    return names


def _rename_targets(tree, live=()):
    """Rows a rename can see, or a Refusal to run the file first.

    With a part, the names and the order are the kernel's: each
    counter group is zipped to the live features of that prefix,
    and ``occurrence`` counts in that tree order. Without a part,
    the names are the source-order simulation and the rows are in
    registration order (a sketch at its first use, not its
    ``def``), so a variable binding (``boss = part.extrude``) is
    still renamed as ``boss``.
    """
    if _live_is_typed(live):
        return _targets_from_live(tree, live)
    if not _analysis(tree).claimed:
        return _run_first()
    return _source_targets(tree, live)


def _source_targets(tree, live=()) -> list[_Target]:
    """Features in registration order, named by the no-part simulation.

    A ``name=`` literal or a bound variable is that name. A bare
    call uses the simulated auto-name. A sketch is the row at its
    first use. ``live`` is not consulted: a list of bare names is
    not a part, and predicting from it is what disagreed with the
    kernel.
    """
    del live
    return list(_analysis(tree).rows)


def _sketch_target(node) -> Optional[_Target]:
    """A ``@part.sketch`` / ``@sketch`` function, or None."""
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
        keyword = _keyword_value(dec, 'name')
        if _is_str_const(keyword):
            return _Target(keyword.value, dec, dec.lineno, keyword)
        for arg in dec.args:
            if _is_str_const(arg):
                return _Target(arg.value, dec, dec.lineno, arg)
        return _Target(node.name, dec, dec.lineno, None)
    return None


def _statement_call(node):
    """The ``part.*(...)`` of an assignment or expression statement."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        value = node.value
    elif isinstance(node, ast.Expr):
        value = node.value
    else:
        return None
    if isinstance(value, ast.Call):
        return value
    return None


#: Keyword arguments that carry a feature name or a face selector.
#: ``name=`` is not one of them: ``Part(name='Old')`` is the part,
#: and another feature's ``name=`` must stay when only one row moves.
_REFERENCE_KEYWORDS = frozenset({
    'up_to', 'openings', 'neutral', 'face', 'faces',
    'feature', 'selector', 'spine', 'guides', 'path_feature',
})

#: Positional slots with the same job. ``shell``'s first argument is
#: the thickness; the openings are the second. ``rename_face``'s
#: alias (the second argument) is a new name, not a reference.
_POSITIONAL_REFERENCES = {
    'fillet': frozenset({0}),
    'chamfer': frozenset({0}),
    'draft': frozenset({0}),
    'thicken': frozenset({0}),
    'offset_face': frozenset({0}),
    'delete_face': frozenset({0}),
    'shell': frozenset({1}),
    'named_face': frozenset({0}),
    'named_edge': frozenset({0}),
    'plane_from_face': frozenset({0}),
    'rename_face': frozenset({0}),
    'pattern_linear': frozenset({0}),
    'pattern_circular': frozenset({0}),
    'pattern_curve': frozenset({0}),
    'pattern_sketch': frozenset({0}),
    'pattern_fill': frozenset({0}),
    'mirror': frozenset({0, 1}),
    'get_feature': frozenset({0}),
}


def _reference_spans(tree, old: str, new: str, *, companions: bool = False) -> list:
    """Rewrite selectors and feature references that name ``old``.

    ``'Old.top'`` on a fillet, chamfer, draft, or ``plane_from_face``,
    and ``up_to=`` / ``openings=`` / ``neutral=`` (including a list of
    those), become ``'New.top'``. A wizard sibling
    (``'Old_counterbore'``, ``'Old_countersink.wall'``) follows the
    same literal rule, including ``get_feature('Old_counterbore')``,
    only when ``companions`` is true (the hole or SAE-port wizard
    of ``old`` registered that sibling). A user-named feature that
    merely ends in ``_counterbore`` is not rewritten.
    ``Part(name='Old')``, an export path such as ``'Old.step'``, and
    any other literal are left alone. A name load, or a sibling
    name held in a variable, is not rewritten: the Store that binds
    it would stay, and the file would then mention a name nothing
    defines.
    """
    if not old:
        return []
    spans = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        attr = _called(node)
        positions = _POSITIONAL_REFERENCES.get(attr, frozenset())
        chosen = []
        for index, arg in enumerate(node.args):
            if index in positions:
                chosen.extend(_selector_strings(arg))
        for keyword in node.keywords:
            if keyword.arg in _REFERENCE_KEYWORDS and keyword.value is not None:
                chosen.extend(_selector_strings(keyword.value))
            elif attr == 'get_feature' and keyword.arg == 'name':
                chosen.extend(_selector_strings(keyword.value))
        for const in chosen:
            text = const.value
            if not _refers_to_renamed(text, old, companions=companions):
                continue
            spans.append(_Span.over(
                const, repr(_rewritten(text, old, new, companions=companions))))
    return spans


def _called(node) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ''


def _selector_strings(node) -> list:
    """String constants in ``node``, including a list or tuple of them."""
    if _is_str_const(node):
        return [node]
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        found = []
        for elt in node.elts:
            found.extend(_selector_strings(elt))
        return found
    return []


def _rewritten(text: str, old: str, new: str, *, companions: bool = False) -> str:
    if text == old:
        return new
    if old and text.startswith(old + '.'):
        return new + text[len(old):]
    if companions and old:
        for suffix in _derived_suffixes():
            stem = old + suffix
            if text == stem:
                return new + suffix
            if text.startswith(stem + '.'):
                return new + suffix + text[len(stem):]
    return text


def _derived_suffixes() -> tuple[str, ...]:
    """Longest first, so a longer sibling wins over a prefix of it."""
    return tuple(sorted(DERIVED_FEATURE_SUFFIXES, key=len, reverse=True))


def _live_has_companion(old: str, taken_names) -> bool:
    """True when the hole or SAE-port wizard of ``old`` created a sibling.

    A live name that merely equals ``old`` plus a derived suffix is
    not enough: a user-authored ``Pad_counterbore`` next to ``Pad``
    is not a wizard companion. Only rows
    :func:`kenforma.ui.feature_name.rename_taken_names` marked with
    the parent (4th field) count.
    """
    if not old:
        return False
    wanted = set(derived_companion_names(old))
    for item in taken_names or ():
        if not isinstance(item, tuple) or len(item) < 4:
            continue
        name, parent = item[0], item[3]
        if (
            isinstance(name, str)
            and parent == old
            and name in wanted
        ):
            return True
    return False


def _refers_to_renamed(text: str, old: str, *, companions: bool = False) -> bool:
    if not old:
        return False
    if text == old or text.startswith(old + '.'):
        return True
    return companions and _is_companion_text(text, old)


def _is_companion_text(text: str, old: str) -> bool:
    if not old or not text:
        return False
    for suffix in _derived_suffixes():
        stem = old + suffix
        if text == stem or text.startswith(stem + '.'):
            return True
    return False


def _dynamic_sibling_refusal(old: str, suffix: str) -> Refusal:
    """The call is known; a built-up sibling name cannot be rewritten."""
    return Refusal(
        f"Kenforma found the call that makes {old} but can't rewrite "
        f"a sibling name built by an f-string or + ({suffix}).",
        "Write the sibling name as a plain string "
        f"({(old + suffix)!r}), then rename again.",
    )


def _unsafe_companion_suffix(tree, old: str):
    """The sibling suffix an f-string or ``+`` builds for ``old``, or None."""
    if not old:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        attr = _called(node)
        positions = _POSITIONAL_REFERENCES.get(attr, frozenset())
        chosen = []
        for index, arg in enumerate(node.args):
            if index in positions:
                chosen.append(arg)
        for keyword in node.keywords:
            if keyword.arg in _REFERENCE_KEYWORDS and keyword.value is not None:
                chosen.append(keyword.value)
            elif attr == 'get_feature' and keyword.arg == 'name':
                chosen.append(keyword.value)
        for expr in chosen:
            suffix = _opaque_companion_suffix(expr, old)
            if suffix:
                return suffix
    return None


def _opaque_companion_suffix(node, old: str):
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for elt in node.elts:
            suffix = _opaque_companion_suffix(elt, old)
            if suffix:
                return suffix
        return None
    if _is_str_const(node):
        return None
    return _expression_companion_suffix(node, old)


def _expression_companion_suffix(node, old: str):
    if node is None or not old:
        return None
    if _is_str_const(node):
        return None
    if isinstance(node, ast.JoinedStr):
        return _parts_companion_suffix(_joined_parts(node), old)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _parts_companion_suffix(_add_string_parts(node), old)
    return None


def _joined_parts(node) -> list:
    parts = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            parts.append(value.value)
        elif (isinstance(value, ast.FormattedValue)
              and _is_str_const(value.value)):
            parts.append(value.value.value)
        else:
            parts.append(None)
    return parts


def _parts_show_a_suffix(parts) -> bool:
    for suffix in DERIVED_FEATURE_SUFFIXES:
        if any(isinstance(part, str) and suffix in part for part in parts):
            return True
    return False


def _parts_companion_suffix(parts, old: str):
    """The suffix if ``parts`` can produce ``old``'s sibling, else None.

    A wholly dynamic name (a variable, ``f'{h}'``) is not a sibling
    construction. A suffix in the fixed text is not enough when the
    built-up name cannot be ``old``'s sibling.
    """
    if not old or not parts:
        return None
    if all(isinstance(part, str) for part in parts):
        text = ''.join(parts)
        for suffix in _derived_suffixes():
            stem = old + suffix
            if text == stem or text.startswith(stem + '.'):
                return suffix
        return None
    if not _parts_show_a_suffix(parts):
        return None
    for suffix in _derived_suffixes():
        stem = old + suffix
        if _parts_can_equal(parts, stem) or _parts_can_start_with(
                parts, stem + '.'):
            return suffix
    return None


def _parts_can_equal(parts, target: str) -> bool:
    def rec(index: int, pos: int) -> bool:
        if index == len(parts):
            return pos == len(target)
        piece = parts[index]
        if piece is None:
            if index + 1 == len(parts):
                return True
            for nxt in range(pos, len(target) + 1):
                if rec(index + 1, nxt):
                    return True
            return False
        end = pos + len(piece)
        if target[pos:end] != piece:
            return False
        return rec(index + 1, end)

    return rec(0, 0)


def _parts_can_start_with(parts, prefix: str) -> bool:
    def rec(index: int, pos: int) -> bool:
        if pos >= len(prefix):
            return True
        if index == len(parts):
            return False
        piece = parts[index]
        if piece is None:
            if rec(index + 1, len(prefix)):
                return True
            remaining = len(prefix) - pos
            for take in range(remaining):
                if rec(index + 1, pos + take):
                    return True
            return True
        rest = prefix[pos:]
        if piece.startswith(rest):
            return True
        if rest.startswith(piece):
            return rec(index + 1, pos + len(piece))
        return False

    return rec(0, 0)


def _add_string_parts(node) -> list:
    parts = []

    def walk(item) -> None:
        if isinstance(item, ast.BinOp) and isinstance(item.op, ast.Add):
            walk(item.left)
            walk(item.right)
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            parts.append(item.value)
        else:
            parts.append(None)

    walk(node)
    return parts



def _cannot_tell(name: str) -> Refusal:
    """A run happened, and this call still cannot be lined up."""
    return Refusal(
        f"Kenforma can't tell which call makes {name}",
        'It is made in a loop, an if, or a helper. Rename it in the source.')


def _run_first() -> Refusal:
    """There is no part, so the file is not simulated."""
    return Refusal(
        'Run the file first.',
        'The feature tree and this file do not name the same calls. '
        'Run the file, then rename or edit.')


def _live_rows(live):
    """``(name, kind, counter)`` from a feature list.

    A ``(name, kind)`` pair from an older caller derives the counter
    from the kind. A bare string has neither.
    """
    from kenforma.ui.feature_name import auto_prefix
    rows = []
    for item in live or ():
        if isinstance(item, tuple) and item and isinstance(item[0], str):
            name = item[0]
            kind = item[1] if len(item) > 1 else None
            if len(item) > 2:
                counter = item[2]
            elif kind == 'sketch':
                counter = 'sketch'
            elif kind:
                counter = auto_prefix(kind)
            else:
                counter = None
        else:
            name, kind, counter = item, None, None
        if isinstance(name, str) and name:
            rows.append((name, kind, counter))
    return rows


def _live_is_typed(live) -> bool:
    """True when ``live`` carries kinds, not bare names."""
    return any(row[1] is not None for row in _live_rows(live))


def _expression_refusal(tree, old: str, occurrence: int):
    """The computed-name Refusal, when ``old`` is one of those calls.

    Checked against the source walk, not the kernel zip, so a file
    the zip refuses still says the name is an expression.
    """
    targets = _source_targets(tree)
    if isinstance(targets, Refusal):
        return None
    matches = [item for item in targets if item.name == old]
    if occurrence < 0 or occurrence >= len(matches):
        return None
    call = matches[occurrence].call
    named = _keyword_value(call, 'name') if call is not None else None
    if named is not None and not _is_str_const(named):
        return Refusal(
            f'{old} is named by an expression, not a literal.',
            "Give it name='...' as a string, then rename it.")
    return None


def _call_spec(call):
    """False for a bare call, the literal, or True for a non-literal name."""
    explicit = _keyword_value(call, 'name')
    if explicit is None:
        return False
    if _is_str_const(explicit):
        return explicit.value
    return True


def _arg_or_keyword(call, keyword: str, index: int):
    """The keyword node, else the positional at ``index``, else None."""
    node = _keyword_value(call, keyword)
    if node is None and len(call.args) > index:
        return call.args[index]
    return node


def _literal_or_default(call, keyword: str, index: int, default: str):
    """A string argument, the kernel default when it is absent, or None.

    None means the argument is present and is not a string constant.
    The counter is then unknown: do not guess ``Hole_M8``.
    """
    node = _arg_or_keyword(call, keyword, index)
    if node is None:
        return default
    return _const_str(node)


_SOURCE_ATTRS = frozenset(_METHOD_PREFIX) | _LIBRARY_METHODS | frozenset({
    'hole', 'thread_hole',
})

_OPAQUE_STMTS = (
    ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.AsyncWith, ast.Try,
)


def _thread_name_token(spec: str) -> str:
    """The suffix ``Part.thread_hole`` passes to ``_auto_name``.

    ``thread_spec`` drops a coarse pitch (``M8x1.25`` → ``M8``) and
    the kernel only rewrites ``/``. An unknown spec is ``''`` so the
    call stays loose instead of joining the wrong counter.
    """
    from kenforma.thread import thread_spec
    try:
        name = thread_spec(spec).name
    except (TypeError, ValueError):
        return ''
    return str(name).replace('/', '_')


def _call_counter(call, attr: str) -> str:
    """The counter this source call consumes, or ``''`` when it is not literal."""
    if attr == 'hole':
        # ``hole(plane, center, kind, size)``. Absent is the kernel
        # default. A variable is opaque.
        kind = _literal_or_default(call, 'kind', 2, 'simple')
        size = _literal_or_default(call, 'size', 3, 'M8')
        if not kind or not size:
            return ''
        return hole_counter_prefix(kind, size)
    if attr == 'thread_hole':
        # ``thread_hole(plane, center, spec)``. Absent is ``M8x1.25``.
        spec = _literal_or_default(call, 'spec', 2, 'M8x1.25')
        if not spec:
            return ''
        # Coarse ``M8x1.25`` is canonical ``M8``, the same counter a
        # ``hole(kind='tapped', size='M8')`` already consumed.
        token = _thread_name_token(spec)
        if not token:
            return ''
        return 'Tap_' + token
    if attr in _LIBRARY_METHODS:
        return ''
    return _METHOD_PREFIX.get(attr, '')


def _source_call_groups(tree):
    """``(counter → [calls], loose calls)`` in source order.

    A loose call is a hole whose size or kind is not a literal, or a
    library method (flange, bolt, port, groove) that registers more
    than one node. It does not join another counter.
    """
    groups = {}
    loose = []
    for _variable, attr, call in _module_scope_calls(tree, _SOURCE_ATTRS):
        counter = _call_counter(call, attr)
        if not counter:
            loose.append(call)
            continue
        groups.setdefault(counter, []).append(call)
    return groups, loose


class _Align:
    """One part lined up with the file, counter by counter."""

    def __init__(self):
        self.names = {}
        self.unaligned = set()
        self.loose = set()
        self.loose_calls = []
        self.sketch_ok = True
        self.groups = {}


def _align(tree, live) -> _Align:
    """Zip each counter on its own.

    A counter whose call count or literal names disagree with the
    live features is unaligned. That blocks only those calls, and a
    rename that would pin one of them. Other counters stay usable.
    """
    result = _Align()
    groups, loose = _source_call_groups(tree)
    result.groups = groups
    result.loose_calls = loose
    result.loose = {id(call) for call in loose}
    by_counter = {}
    for name, _kind, counter in _live_rows(live):
        if not counter or counter == 'sketch':
            continue
        by_counter.setdefault(counter, []).append(name)
    # A literal inside a loop or a helper accounts for that live
    # row. The module-scope calls then zip to what is left, so an
    # ``if`` that names ``W`` does not hide the bare ``Boss1``
    # after it. A loop that runs the same literal more than once
    # still leaves the extras, and that counter stays unaligned.
    opaque = Counter(_opaque_only(tree))
    for counter, live_names in list(by_counter.items()):
        by_counter[counter] = _without_opaque(live_names, opaque)
    for counter in set(groups) | set(by_counter):
        calls = groups.get(counter, [])
        live_names = by_counter.get(counter, [])
        if len(calls) != len(live_names):
            result.unaligned.add(counter)
            continue
        if any(
            isinstance(_call_spec(call), str) and literal != live_name
            for call, literal, live_name in (
                (call, _call_spec(call), live_name)
                for call, live_name in zip(calls, live_names)
            )
        ):
            result.unaligned.add(counter)
            continue
        for call, live_name in zip(calls, live_names):
            result.names[id(call)] = live_name
    events = _analysis(tree).sketch_events
    live_sketches = _without_opaque([
        name for name, _kind, counter in _live_rows(live)
        if counter == 'sketch'
    ], opaque)
    if len(events) != len(live_sketches) or any(
            event.name != live_name
            for event, live_name in zip(events, live_sketches)):
        result.sketch_ok = False
    return result


def _name_map(tree, live=()):
    """``id(call) → name`` for the calls that line up, or a Refusal.

    A typed ``live`` reads the kernel, one counter at a time. An
    empty ``live`` is the source-order simulation, which refuses
    the whole file when it would be guessing.
    """
    if _live_is_typed(live):
        return _align(tree, live).names
    analysis = _analysis(tree)
    if not analysis.claimed:
        return _run_first()
    return analysis.names


def _counter_unaligned(tree, live, prefix: str) -> bool:
    if not _live_is_typed(live):
        return False
    return prefix in _align(tree, live).unaligned


def _targets_from_live(tree, live):
    """Rename rows in tree order, for the counters that line up.

    A sketch consumes the next first-use event when those events
    match. A feature consumes the next source call of its counter.
    A counter that does not line up contributes no row: renaming
    that name says the call cannot be told apart.
    """
    aligned = _align(tree, live)
    events = list(_analysis(tree).sketch_events)
    cursors = {counter: 0 for counter in aligned.groups}
    event_at = 0
    opaque_left = Counter(_opaque_only(tree))
    targets = []
    for name, _kind, counter in _live_rows(live):
        if opaque_left[name] > 0:
            # This row is the loop or the helper, not a module call.
            opaque_left[name] -= 1
            continue
        if counter == 'sketch':
            if aligned.sketch_ok:
                if event_at >= len(events) or events[event_at].name != name:
                    continue
                targets.append(events[event_at])
                event_at += 1
                continue
            matches = [event for event in events if event.name == name]
            if len(matches) == 1:
                targets.append(matches[0])
            continue
        if not counter or counter in aligned.unaligned:
            # A loop on this counter blocks the bare calls. One
            # module-scope ``name='F'`` is still that call: main
            # rewrites the literal without a zip, and so do we.
            # ``counter == ''`` is a library method (flange, groove,
            # port). Its ``name=`` is on the loose call, not a group.
            pool = (aligned.loose_calls if not counter
                    else aligned.groups.get(counter, []))
            literal = _unique_literal(pool, name)
            if literal is None:
                continue
            named = _keyword_value(literal, 'name')
            targets.append(_Target(name, literal, literal.lineno, named))
            continue
        calls = aligned.groups.get(counter, [])
        index = cursors.get(counter, 0)
        if index >= len(calls):
            continue
        call = calls[index]
        cursors[counter] = index + 1
        named = _keyword_value(call, 'name')
        name_node = named if _is_str_const(named) else None
        targets.append(_Target(name, call, call.lineno, name_node))
    return targets


def _unmapped_name(tree, live, name: str) -> bool:
    """True when ``name`` is on the part and no aligned call makes it."""
    if not any(row[0] == name for row in _live_rows(live)):
        return False
    targets = _targets_from_live(tree, live)
    return not any(item.name == name for item in targets)


def _pos(node) -> tuple:
    return (getattr(node, 'lineno', 0) or 0, getattr(node, 'col_offset', 0) or 0)


def _prefix_matching(name: str, prefixes) -> Optional[str]:
    """The longest counter such that ``name`` is ``{prefix}{n}``."""
    best = None
    for prefix in prefixes:
        if not prefix or not name.startswith(prefix):
            continue
        rest = name[len(prefix):]
        if rest.isdigit() and (best is None or len(prefix) > len(best)):
            best = prefix
    return best


def _later_auto_pins(tree, call, live=(), old=None, new=None) -> list:
    """Later bare calls on ``old``'s counter whose name would change.

    Only the counter whose ``{prefix}{n}`` matches ``old``. A bare
    ``Boss1`` does not pin the fillets after it. An extrude named
    ``Fillet1`` pins the later bare fillets, and only when freeing
    that name actually moves them. An unaligned pin is a Refusal.

    A library call (flange, groove, port, bolt) is loose. A unique
    literal ``name=`` that is not itself ``{counter}{n}`` is rewritten
    and pins nothing. A bare library call, a name that matches a
    counter, or a hole whose size or kind is not a literal, refuses
    when a part is loaded.
    """
    current = _name_map(tree, live)
    if isinstance(current, Refusal):
        current = _analysis(tree).names if _analysis(tree).claimed else {}
    if old is None:
        spec = _call_spec(call)
        old = spec if isinstance(spec, str) else current.get(id(call), '')
    if not old:
        return []
    groups, loose = _source_call_groups(tree)
    if any(other is call for other in loose):
        spec = _call_spec(call)
        func = call.func
        attr = func.attr if isinstance(func, ast.Attribute) else ''
        # A hole whose size or kind is not a literal is opaque.
        # Do not guess Hole_M8, and do not rewrite that call.
        if attr in ('hole', 'thread_hole'):
            return _cannot_tell(old) if _live_is_typed(live) else _run_first()
        # ``name='Flange'`` does not match Boss / Fillet / Hole_M8.
        # ``name='Boss1'`` on a flange does, and so does a bare call.
        if (isinstance(spec, str)
                and _prefix_matching(spec, groups) is None):
            return []
        return _cannot_tell(old) if _live_is_typed(live) else []
    prefix = _prefix_matching(old, groups)
    # ``base = part.extrude(...)`` is Boss1 in the kernel and ``base``
    # in the file. Freeing it shifts later bare calls on its own
    # counter. An explicit name (``name='Lid'``) does not.
    if prefix is None and _call_spec(call) is False:
        for key, grouped in groups.items():
            if any(other is call for other in grouped):
                prefix = key
                break
    if prefix is None:
        return []
    calls = groups.get(prefix, [])
    if _live_is_typed(live):
        all_names = [row[0] for row in _live_rows(live)]
    else:
        all_names = [item.name for item in _analysis(tree).rows if item.name]
    produced = {current.get(id(other)) for other in calls}
    produced.discard(None)
    taken = {name for name in all_names if name not in produced}
    taken.discard(old)
    if new and new not in produced:
        taken.add(new)
    specs = []
    for other in calls:
        if other is call:
            specs.append(new if new else '__renamed__')
        else:
            specs.append(_call_spec(other))
    after_calls = [
        other for other, spec in zip(calls, specs) if spec is False
    ]
    after_names = predict_auto_names(prefix, specs, taken)
    after = dict(zip((id(other) for other in after_calls), after_names))
    call_pos = _pos(call)
    pins = []
    for other in calls:
        if _pos(other) <= call_pos:
            continue
        if _call_spec(other) is not False:
            continue
        if _keyword_value(other, 'name') is not None:
            continue
        now = current.get(id(other))
        if now and after.get(id(other)) != now:
            pins.append((other, now))
    # Pinning a bare call on a counter that did not line up would
    # guess. A literal whose name does not move any later bare call
    # is still rewritten: that is the call main already found.
    if (pins and _live_is_typed(live)
            and prefix in _align(tree, live).unaligned):
        return _cannot_tell(old)
    return pins


def _opaque_only(tree) -> list:
    """Opaque literals that are not also a module-scope ``name=``.

    A module-scope ``Loop`` and a loop that also writes ``Loop``
    stay on the unaligned path. A loop-only ``Loop`` is removed
    from the zip so the bare call after the loop still lines up.
    """
    groups, _loose = _source_call_groups(tree)
    module = set()
    for calls in groups.values():
        for call in calls:
            spec = _call_spec(call)
            if isinstance(spec, str):
                module.add(spec)
    for event in _analysis(tree).sketch_events:
        if event.name:
            module.add(event.name)
    return [name for name in _opaque_name_literals(tree) if name not in module]


def _opaque_name_literals(tree) -> list:
    """``name=`` literals on feature calls the module walk skips.

    A ``for`` / ``if`` / helper explains the live row of that
    literal. The call itself is not a rename target.
    """
    names = []

    def collect(node) -> None:
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call):
                continue
            func = sub.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr not in _SOURCE_ATTRS and func.attr != 'sketch':
                continue
            named = _keyword_value(sub, 'name')
            if _is_str_const(named):
                names.append(named.value)

    for stmt in tree.body:
        if isinstance(stmt, _OPAQUE_STMTS):
            if _contains_feature_call(stmt):
                collect(stmt)
            continue
        if not isinstance(stmt, ast.FunctionDef):
            continue
        if _sketch_target(stmt) is not None or _is_sketch_helper(stmt):
            continue
        if _contains_feature_call(stmt):
            collect(stmt)
    return names


def _without_opaque(names: list, opaque: Counter) -> list:
    kept = []
    for name in names:
        if opaque[name] > 0:
            opaque[name] -= 1
            continue
        kept.append(name)
    return kept


def _unique_literal(calls, name: str):
    """The one call in ``calls`` whose ``name=`` is ``name``, or None."""
    found = [call for call in calls if _call_spec(call) == name]
    if len(found) == 1:
        return found[0]
    return None


class _Analysis:
    """Source-order simulation of one module.

    ``names`` maps ``id(call)`` to the name the kernel would give
    that call. ``sketch_events`` is each sketch at its first use.
    ``claimed`` is false when a call sits in a loop, an if, a
    helper, or a bare hole's size or kind is not a literal: the
    no-part path then refuses instead of guessing. A named hole
    with a non-literal size stays claimed and the rename refuses
    that call. A computed ``name=``
    does not consume a counter, so the rest of the file stays
    claimed and that one call is the expression refusal. ``rows``
    is registration order.
    """

    def __init__(self, names, sketch_events, claimed, rows):
        self.names = names
        self.sketch_events = sketch_events
        self.claimed = claimed
        self.rows = rows


def _is_sketch_helper(func) -> bool:
    """True when ``func`` defines a ``@part.sketch``, and is not one."""
    if not isinstance(func, ast.FunctionDef):
        return False
    if _sketch_target(func) is not None:
        return False
    for node in ast.walk(func):
        if node is func or not isinstance(node, ast.FunctionDef):
            continue
        if _sketch_target(node) is not None:
            return True
    return False


def _contains_feature_call(node) -> bool:
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        func = sub.func
        if isinstance(func, ast.Attribute) and func.attr in _SOURCE_ATTRS:
            return True
    return False


def _helper_literal(call, helpers: set):
    """``(name, node)`` when ``call`` is a sketch helper, or None.

    ``(None, None)`` when it is a helper and the name is not a literal.
    The inner call of ``helper(...)()`` is what carries the argument.
    """
    inner = call.func if isinstance(call.func, ast.Call) else call
    func = inner.func
    ident = None
    if isinstance(func, ast.Name):
        ident = func.id
    elif isinstance(func, ast.Attribute):
        ident = func.attr
    if ident not in helpers:
        return None
    keyword = _keyword_value(inner, 'sketch_name')
    if keyword is None:
        keyword = _keyword_value(inner, 'name')
    if _is_str_const(keyword):
        return keyword.value, keyword
    for arg in inner.args:
        if _is_str_const(arg):
            return arg.value, arg
    return None, None


def _analysis(tree) -> _Analysis:
    """Simulate the kernel, holding a name only once it is registered.

    At each call the taken set is earlier ``name=`` literals of any
    kind, earlier auto-names, and a sketch's name from its first
    use. A sketch function's ``def`` does not register it. Any
    function that contains ``@part.sketch`` is a sketch helper, not
    only one named ``make_sketch``. A call inside ``for`` / ``while``
    / ``if`` / ``with`` / ``try`` / ``def`` is not simulated: the
    file is unclaimed and the no-part path refuses.
    """
    sketch_funcs = {}
    helpers = set()
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        sketch = _sketch_target(node)
        if sketch is not None:
            sketch_funcs[node.name] = sketch
        elif _is_sketch_helper(node):
            helpers.add(node.name)

    registered = set()
    counters = {}
    names = {}
    events = []
    rows = []
    seen_funcs = set()
    claimed = True

    def emit_func(func_name: str) -> None:
        if func_name not in sketch_funcs or func_name in seen_funcs:
            return
        seen_funcs.add(func_name)
        target = sketch_funcs[func_name]
        events.append(target)
        rows.append(target)
        if target.name:
            registered.add(target.name)

    def emit_helper(literal, const, call) -> None:
        target = _Target(literal, call, call.lineno, const)
        events.append(target)
        rows.append(target)
        registered.add(literal)

    def note_helper(call, *, invoked: bool) -> bool:
        nonlocal claimed
        found = _helper_literal(call, helpers)
        if found is None:
            return False
        invoked = invoked or isinstance(call.func, ast.Call)
        if not invoked:
            return False
        literal, const = found
        if literal is None:
            claimed = False
            return True
        emit_helper(literal, const, call)
        return True

    def walk(node, *, invoked_helper: bool = False) -> None:
        if node is None:
            return
        if isinstance(node, ast.Name):
            emit_func(node.id)
            return
        if isinstance(node, ast.Call):
            if note_helper(node, invoked=invoked_helper):
                return
            func = node.func
            if isinstance(func, ast.Name):
                emit_func(func.id)
            attr = func.attr if isinstance(func, ast.Attribute) else ''
            invokes = attr in _SOURCE_ATTRS
            for arg in node.args:
                walk(arg, invoked_helper=invokes)
            for keyword in node.keywords:
                if keyword.arg != 'name':
                    walk(keyword.value, invoked_helper=invokes)
            return
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            for elt in node.elts:
                walk(elt)
            return
        for child in ast.iter_child_nodes(node):
            walk(child)

    def allocate(prefix: str) -> str:
        number, name = _next_free(
            prefix, counters.get(prefix, 0), registered)
        counters[prefix] = number
        registered.add(name)
        return name

    def remember(stmt, call, sim_name) -> None:
        if sim_name:
            names[id(call)] = sim_name
        target = _feature_target(stmt, call, sim_name)
        if target is not None:
            rows.append(target)

    for stmt in tree.body:
        if isinstance(stmt, _OPAQUE_STMTS):
            if _contains_feature_call(stmt):
                claimed = False
            continue
        if isinstance(stmt, ast.FunctionDef):
            if _is_sketch_helper(stmt):
                continue
            if _sketch_target(stmt) is not None:
                if _contains_feature_call(stmt):
                    claimed = False
                continue
            if _contains_feature_call(stmt):
                claimed = False
            continue
        call = _statement_call(stmt)
        if call is None:
            walk(stmt)
            continue
        func = call.func
        attr = func.attr if isinstance(func, ast.Attribute) else ''
        for arg in call.args:
            walk(arg, invoked_helper=attr in _SOURCE_ATTRS)
        for keyword in call.keywords:
            if keyword.arg != 'name':
                walk(keyword.value, invoked_helper=attr in _SOURCE_ATTRS)
        if attr in ('hole', 'thread_hole'):
            spec = _call_spec(call)
            counter = _call_counter(call, attr)
            if isinstance(spec, str):
                # The literal name is this row. A non-literal size
                # or kind leaves ``counter`` empty, so the call is
                # not grouped as Hole_M8. The file stays claimed:
                # Edit Feature still finds the call.
                registered.add(spec)
                remember(stmt, call, spec)
            elif spec is True:
                # A computed name= does not consume the counter.
                # Renaming that call is the expression refusal; the
                # other calls in the file still line up.
                remember(stmt, call, '')
            elif not counter:
                claimed = False
            else:
                remember(stmt, call, allocate(counter))
            continue
        if attr in _LIBRARY_METHODS:
            spec = _call_spec(call)
            if isinstance(spec, str):
                registered.add(spec)
                remember(stmt, call, spec)
            else:
                claimed = False
            continue
        prefix = _METHOD_PREFIX.get(attr)
        if prefix is None:
            # ``sketch = Boss1()`` registers the sketch. The callee
            # is not an argument, so the arg walk above misses it.
            if isinstance(func, ast.Name):
                emit_func(func.id)
            note_helper(call, invoked=False)
            continue
        spec = _call_spec(call)
        if isinstance(spec, str):
            registered.add(spec)
            remember(stmt, call, spec)
        elif spec is True:
            remember(stmt, call, '')
        else:
            remember(stmt, call, allocate(prefix))
    for func_name, target in sketch_funcs.items():
        if func_name not in seen_funcs:
            rows.append(target)
    return _Analysis(names, events, claimed, rows)


def _feature_target(stmt, call, sim_name):
    """The rename row for one feature call.

    A literal ``name=`` is that literal, including on ``cut_sweep``,
    which is not in the reorder attribute set. Rewriting the existing
    keyword avoids a second ``name=``. A bound variable keeps that
    spelling. A bare call takes the simulated auto-name.
    """
    named = _keyword_value(call, 'name')
    item = _as_feature(stmt)
    if _is_str_const(named):
        line = item.span[0] if item is not None else call.lineno
        return _Target(named.value, call, line, named)
    if item is not None:
        return _Target(item.name, call, item.span[0], None)
    if named is not None:
        return None
    if sim_name:
        return _Target(sim_name, call, call.lineno, None)
    return None


def _is_bound(tree, call) -> bool:
    """True when a module-scope assignment binds ``call``.

    ``base = part.extrude(...)`` consumes the auto-name counter,
    the same as a bare call. The tree row is the variable, so the
    bare rename list does not publish the call.
    """
    for node in tree.body:
        if (isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.value is call):
            return True
    return False


def _name_insert_spans(source: str, call, feature_name: str) -> list:
    """Spans that insert ``name='...'`` before ``call``'s ``)``.

    A multi-line call whose last argument has no trailing comma
    gains one. A call with no arguments does not gain a leading
    comma. Either form parses.
    """
    if _keyword_value(call, 'name') is not None:
        return []
    literal = f'name={feature_name!r}'
    newline = _newline(source)
    close_line = call.end_lineno or call.lineno
    close_col = max((call.end_col_offset or 1) - 1, 0)
    lines = source.splitlines()
    line = lines[close_line - 1] if close_line <= len(lines) else ''
    prefix = line[:close_col]
    has_args = bool(call.args) or bool(call.keywords)
    spans = []
    if prefix.strip() == '':
        if has_args and _needs_comma(source, call, close_line, close_col):
            last = _last_arg(call)
            spans.append(_Span.at(last.end_lineno, last.end_col_offset, ','))
        spans.append(_Span.at(close_line, 0, f'    {literal},{newline}'))
        return spans
    if not has_args:
        spans.append(_Span.at(close_line, close_col, literal))
        return spans
    if prefix.rstrip().endswith(','):
        piece = literal if prefix[-1:] in ' \t' else ' ' + literal
    else:
        piece = ', ' + literal
    spans.append(_Span.at(close_line, close_col, piece))
    return spans


def _needs_comma(source: str, call, close_line: int, close_col: int) -> bool:
    last = _last_arg(call)
    if last is None or last.end_lineno is None:
        return False
    return ',' not in _between(
        source, last.end_lineno, last.end_col_offset, close_line, close_col)


def _last_arg(call):
    nodes = list(call.args) + [kw.value for kw in call.keywords if kw.value is not None]
    if not nodes:
        return None
    return max(nodes, key=lambda n: (n.end_lineno or 0, n.end_col_offset or 0))


def _between(source: str, start_line: int, start_col: int,
             end_line: int, end_col: int) -> str:
    lines = source.splitlines()
    if start_line == end_line:
        return lines[start_line - 1][start_col:end_col]
    parts = [lines[start_line - 1][start_col:]]
    for index in range(start_line, end_line - 1):
        parts.append(lines[index])
    parts.append(lines[end_line - 1][:end_col])
    return '\n'.join(parts)


def _newline(source: str) -> str:
    """The line ending already in ``source``. A CRLF file stays CRLF."""
    if '\r\n' in source:
        return '\r\n'
    return '\n'


def _is_str_const(node) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)
