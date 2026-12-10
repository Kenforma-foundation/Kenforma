"""
kenforma.ui.product_freeze
==========================
Feature-local freeze/unfreeze source adapter. No Qt.

Ctrl+K Freeze Features… reads the evaluated Part and authors one
top-level ``host.freeze(after='Name')`` or ``host.unfreeze()`` through
the existing ``_replace_feature_source`` / ``_run_now_after_edit``
seams. Preview never calls ``Part.freeze`` or ``Part.unfreeze``.
The grammar is conservative: one unambiguous top-level Part binding,
no rebinding, and at most one owned module-scope freeze/unfreeze.
Ambiguous source is refused rather than guessed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit


KEY_FREEZE_FEATURES = 'freeze_features'
TITLE_FREEZE_FEATURES = 'Freeze Features…'
FREEZE_KEYWORDS = (
    'freeze', 'unfreeze', 'features', 'bar', 'rebuild',
)

NEED_PART = 'Freeze Features… needs an evaluated Part.'
NEED_PART_FIX = 'Open a part file and Run (F5) so the feature tree exists.'
NEED_HOST = (
    'Freeze Features… needs the window source-undo and rebuild seams.'
)
NEED_HOST_FIX = 'This command is available in the Kenforma part window.'
NEED_SELECTION = 'Select a feature, then freeze through that name.'
NEED_SELECTION_FIX = (
    'The freeze bar sits on a named feature in the tree, inclusive.'
)
ASSEMBLY_REFUSAL = (
    'Freeze Features… is a part command. It does not freeze an assembly.'
)
SKETCH_MODE = (
    'Freeze Features… is a part command. Finish or exit the sketch first.'
)
NO_PART = 'This file has no single top-level Part binding.'
NO_PART_FIX = (
    'Give the Part its own variable at module scope, then freeze from Ctrl+K.'
)
MULTI_PART = 'This file has more than one top-level Part constructor.'
MULTI_PART_FIX = (
    'Freeze Features… will not guess which Part owns the freeze bar.'
)
REBOUND_PART = 'Line {line}: the Part variable is rebound.'
REBOUND_PART_FIX = (
    'Freeze Features… will not rewrite a file that reassigns the Part.'
)
NESTED_FREEZE = 'Line {line}: freeze/unfreeze is not a top-level statement.'
NESTED_FREEZE_FIX = (
    'Move the call to module scope. Freeze Features… will not rewrite a '
    'conditional or nested definition.'
)
DYNAMIC_FREEZE = 'Line {line}: that freeze/unfreeze call is not owned.'
DYNAMIC_FREEZE_FIX = (
    'Use a plain name on the Part variable. Freeze Features… will not '
    'guess a dynamic or computed receiver.'
)
MULTI_FREEZE = (
    'This file has more than one top-level freeze or unfreeze call.'
)
MULTI_FREEZE_FIX = (
    'Keep a single module-scope freeze(after=...) or unfreeze(), then retry.'
)
UNSUPPORTED_FREEZE = 'Line {line}: {snippet}'
UNSUPPORTED_FREEZE_FIX = (
    'Author part.freeze(after=\'Name\') or part.unfreeze() at module scope. '
    'freeze(None) does not unfreeze.'
)
STALE_DOCUMENT = (
    'The document changed while Freeze Features… was open.'
)
STALE_DOCUMENT_FIX = 'Cancel, then open Freeze Features… on this document.'
STALE_MODEL = (
    'The evaluated Part changed while Freeze Features… was open.'
)
STALE_MODEL_FIX = 'Cancel, then open Freeze Features… again.'
STALE_SOURCE = 'The file changed while Freeze Features… was open.'
STALE_SOURCE_FIX = 'Cancel, then open Freeze Features… again.'
REPLACE_FAILED = 'Could not write the freeze boundary into the file.'
REPLACE_FAILED_FIX = 'The feature tree is unchanged.'
REBUILD_FAILED = 'The freeze boundary was written, but rebuild did not run.'
REBUILD_FAILED_FIX = 'Run (F5) to rebuild. Undo restores the authored source.'
REBUILD_ROLLED_BACK = (
    'The part did not rebuild, so the freeze boundary was not changed.'
)
UNCHANGED = 'The freeze boundary is unchanged.'
EXPLAIN_FREEZE = (
    'Freeze parks a bar on a named feature. Features through that name '
    'skip rebuild and refuse edits. Freeze is not suppression (which turns '
    'a feature off in the tree) and not rollback (which restores an earlier '
    'model). The kernel still enforces those freeze rules; this manager does '
    'not lock the Python editor or disable other feature-edit commands.'
)
PREVIEW_CAPTION = (
    'Read-only freeze-bar preview. Live geometry is not mutated.'
)

_NESTED = (
    ast.FunctionDef, ast.AsyncFunctionDef,
    ast.For, ast.AsyncFor, ast.While, ast.If,
    ast.With, ast.AsyncWith, ast.Try, ast.Match,
)
if hasattr(ast, 'TryStar'):
    _NESTED = _NESTED + (ast.TryStar,)


@dataclass(frozen=True)
class FreezeSession:
    """Document, evaluated Part, and exact source captured at open."""

    document_id: object
    part_id: Optional[int]
    source: str


@dataclass(frozen=True)
class FreezeRow:
    """One feature-tree row the manager can freeze through."""

    name: str
    kind: str
    index: int
    frozen: bool
    broken: bool


@dataclass(frozen=True)
class FreezePreview:
    """Inclusive prefix the manager would author. Read-only."""

    current_after: Optional[str]
    proposed_after: Optional[str]
    prefix: tuple[str, ...]
    affected: int
    note: str


@dataclass(frozen=True)
class _OwnedFreeze:
    host: str
    action: str
    after: Optional[str]
    call: Optional[ast.Call]
    stmt: Optional[ast.stmt]


def window_is_assembly(window) -> bool:
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


def freeze_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_HOST
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    viewport = getattr(window, '_viewport', None)
    if viewport is not None and bool(
            getattr(viewport, 'sketch_draw_mode', False)):
        return SKETCH_MODE
    if getattr(window, '_last_part', None) is None:
        return NEED_PART
    if not callable(getattr(window, '_replace_feature_source', None)):
        return NEED_HOST
    if not callable(getattr(window, '_run_now_after_edit', None)):
        return NEED_HOST
    return ''


def freeze_command_enabled(window) -> bool:
    return not freeze_disabled_reason(window)


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def document_identity(window):
    if window is None:
        return None
    for attr in ('_warm_document_id', '_document_id'):
        value = getattr(window, attr, None)
        if value is not None:
            return value
    return id(window)


def capture_session(window) -> FreezeSession:
    part = getattr(window, '_last_part', None) if window is not None else None
    return FreezeSession(
        document_id=document_identity(window),
        part_id=id(part) if part is not None else None,
        source=current_source(window),
    )


def check_session(captured: FreezeSession, live: FreezeSession
                  ) -> Optional[Refusal]:
    if captured.document_id != live.document_id:
        return Refusal(STALE_DOCUMENT, STALE_DOCUMENT_FIX)
    if captured.part_id != live.part_id:
        return Refusal(STALE_MODEL, STALE_MODEL_FIX)
    if captured.source != live.source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    return None


def feature_history(part) -> tuple[FreezeRow, ...]:
    """Feature tree in order, with the current inclusive freeze prefix."""
    if part is None:
        return ()
    features = list(getattr(part, 'features', ()) or ())
    through = _freeze_through_index(part)
    from kenforma.part import FeatureStatus
    rows = []
    for index, node in enumerate(features):
        name = str(getattr(node, 'name', '') or '')
        kind = str(getattr(node, 'kind', '') or '')
        broken = getattr(node, 'status', None) == FeatureStatus.ERROR
        frozen = through is not None and index <= through
        rows.append(FreezeRow(
            name=name, kind=kind, index=index, frozen=frozen, broken=broken,
        ))
    return tuple(rows)


def preview_boundary(part, selected: Optional[str]) -> FreezePreview:
    """Inclusive prefix for ``selected``. Does not mutate the Part."""
    rows = feature_history(part)
    current = getattr(part, 'freeze_after', None) if part is not None else None
    if not selected:
        return FreezePreview(
            current_after=current,
            proposed_after=None,
            prefix=(),
            affected=0,
            note=_boundary_note(current, None, 0),
        )
    prefix: list[str] = []
    found = False
    for row in rows:
        if row.name:
            prefix.append(row.name)
        if row.name == selected:
            found = True
            break
    if not found:
        return FreezePreview(
            current_after=current,
            proposed_after=selected,
            prefix=(),
            affected=0,
            note=_boundary_note(current, selected, 0),
        )
    return FreezePreview(
        current_after=current,
        proposed_after=selected,
        prefix=tuple(prefix),
        affected=len(prefix),
        note=_boundary_note(current, selected, len(prefix)),
    )


def _boundary_note(current, proposed, affected: int) -> str:
    current_s = current if current else 'none'
    if proposed is None:
        return (
            f'Current freeze boundary: {current_s}. '
            'Unfreeze clears the bar so the next rebuild ticks frozen features.'
        )
    return (
        f'Current freeze boundary: {current_s}. '
        f'Proposed: freeze through {proposed} '
        f'({affected} feature{"s" if affected != 1 else ""}, inclusive).'
    )


def validate_freeze_target(part, after: Optional[str]) -> Optional[Refusal]:
    """Name and broken-prefix checks. Never freezes or unfreezes ``part``."""
    if after is None:
        return None
    if part is None:
        return Refusal(NEED_PART, NEED_PART_FIX)
    name = str(after)
    resolver = getattr(part, '_resolve_freeze_feature', None)
    if not callable(resolver):
        return Refusal(NEED_PART, NEED_PART_FIX)
    try:
        node = resolver(name)
    except Exception as exc:
        return Refusal(str(exc), NEED_SELECTION_FIX)
    through = None
    for index, item in enumerate(list(getattr(part, 'features', ()) or ())):
        if item is node:
            through = index
            break
    broken_fn = getattr(part, '_broken_feature_before', None)
    if callable(broken_fn) and through is not None:
        broken = broken_fn(through)
        if broken is not None:
            from kenforma.part._freeze import FREEZE_BROKEN
            return Refusal(
                FREEZE_BROKEN.format(
                    name=getattr(node, 'name', name),
                    broken=getattr(broken, 'name', broken),
                ),
                NEED_SELECTION_FIX,
            )
    return None


def apply_freeze_boundary(
    source: str,
    after: Optional[str],
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Validate and author source. Does not write the editor or rebuild."""
    if part is None:
        return Refusal(NEED_PART, NEED_PART_FIX)
    refused = validate_freeze_target(part, after)
    if refused is not None:
        return refused
    owned = inspect_freeze_source(source)
    if isinstance(owned, Refusal):
        return owned
    if after is None:
        if owned.action in ('none', 'unfreeze'):
            return SourceEdit(
                text=source, call_line=1, summary=UNCHANGED, base=source,
            )
        text = _replace_call(
            source, owned.call, f'{owned.host}.unfreeze()')
        return _edit(source, text, owned, f'Unfreeze {owned.after or ""}'.strip())
    if owned.action == 'freeze' and owned.after == after:
        return SourceEdit(
            text=source, call_line=1, summary=UNCHANGED, base=source,
        )
    call_text = f'{owned.host}.freeze(after={after!r})'
    if owned.call is None:
        text = _append_call(source, call_text)
    else:
        text = _replace_call(source, owned.call, call_text)
    return _edit(source, text, owned, f'Freeze through {after}')


def inspect_freeze_source(source: str) -> '_OwnedFreeze | Refusal':
    """Conservative grammar for one owned freeze/unfreeze call."""
    tree = _parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    host, host_stmt = _unique_part_host(tree, source)
    if isinstance(host, Refusal):
        return host
    nested = _nested_freeze_stmt(tree)
    if nested is not None:
        return Refusal(
            NESTED_FREEZE.format(line=nested.lineno),
            NESTED_FREEZE_FIX,
        )
    owned = []
    dynamic = []
    for stmt in tree.body:
        call = _expr_call(stmt)
        if call is None or not _is_freeze_attr(call):
            continue
        receiver = _receiver_name(call)
        parsed = _parse_freeze_call(call)
        if receiver != host:
            dynamic.append(stmt)
            continue
        if isinstance(parsed, Refusal):
            return parsed
        owned.append((stmt, call, parsed))
    if dynamic:
        stmt = dynamic[0]
        return Refusal(
            DYNAMIC_FREEZE.format(line=stmt.lineno),
            DYNAMIC_FREEZE_FIX,
        )
    if len(owned) > 1:
        return Refusal(MULTI_FREEZE, MULTI_FREEZE_FIX)
    if not owned:
        return _OwnedFreeze(
            host=host, action='none', after=None, call=None, stmt=None,
        )
    stmt, call, parsed = owned[0]
    return _OwnedFreeze(
        host=host,
        action=parsed[0],
        after=parsed[1],
        call=call,
        stmt=stmt,
    )


def apply_freeze_to_window(
    window, after: Optional[str], *, session: FreezeSession,
) -> 'SourceEdit | Refusal':
    """One source-undo write, then one no-save rebuild. No-op writes nothing."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, NEED_PART_FIX)
        _show_window_error(window, refused)
        return refused
    live = capture_session(window)
    stale = check_session(session, live)
    if stale is not None:
        _show_window_error(window, stale)
        return stale
    part = getattr(window, '_last_part', None)
    edit = apply_freeze_boundary(live.source, after, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    if edit.text == live.source:
        return edit
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn):
        refused = Refusal(NEED_HOST, NEED_HOST_FIX)
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    try:
        ok = replace_fn(edit.text, label=edit.summary)
    except Exception as exc:
        refused = Refusal(
            str(exc) or REPLACE_FAILED, REPLACE_FAILED_FIX)
        _show_window_error(window, refused)
        return refused
    if not ok:
        message = getattr(window, '_last_source_replace_error', None) or (
            REPLACE_FAILED)
        refused = Refusal(str(message), REPLACE_FAILED_FIX)
        _show_window_error(window, refused)
        return refused
    run = getattr(window, '_run_now_after_edit', None)
    if not callable(run):
        refused = Refusal(REBUILD_FAILED, REBUILD_FAILED_FIX)
        _show_window_error(window, refused)
        return refused
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        restored = try_roll_back_edit(
            window, live.source, edit.text,
            prior_dirty=prior_dirty, rebuild=True)
        if not restored:
            refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
            show_kept_edit(window, refused)
            return refused
        refused = Refusal(REBUILD_ROLLED_BACK, outcome.message)
        _show_window_error(window, refused)
        return refused
    return edit


def bind_freeze_features(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_freeze_dialog import open_freeze_dialog
        open_freeze_dialog(window)
    return _run


def _parse_source(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'Freeze Features… will not rewrite source that does not parse.',
        )


def _is_part_ctor(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == 'Part':
        return True
    return isinstance(func, ast.Attribute) and func.attr == 'Part'


def _unique_part_host(tree, source: str):
    bindings = []
    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target, value = stmt.targets[0], stmt.value
        if _is_part_ctor(value) and isinstance(target, ast.Name):
            bindings.append((target.id, stmt))
    extra = False
    bound_values = {id(stmt.value) for _name, stmt in bindings}
    for stmt in tree.body:
        if isinstance(stmt, _NESTED):
            continue
        for node in ast.walk(stmt):
            if _is_part_ctor(node) and id(node) not in bound_values:
                extra = True
                break
        if extra:
            break
    if extra or len(bindings) > 1:
        return Refusal(MULTI_PART, MULTI_PART_FIX), None
    if not bindings:
        return Refusal(NO_PART, NO_PART_FIX), None
    host, host_stmt = bindings[0]
    rebound = _host_rebound(tree, host, host_stmt)
    if rebound is not None:
        return Refusal(
            REBOUND_PART.format(line=rebound.lineno),
            REBOUND_PART_FIX,
        ), None
    return host, host_stmt


_DYNAMIC_NS = frozenset(('globals', 'locals', 'vars'))
_NESTED_SCOPE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _node_pos(node, *, end: bool = False) -> tuple[int, int]:
    if end:
        line = getattr(node, 'end_lineno', None) or getattr(node, 'lineno', 0) or 0
        col = getattr(node, 'end_col_offset', None)
        if col is None:
            col = getattr(node, 'col_offset', 0) or 0
        return (line, col)
    return (
        getattr(node, 'lineno', 0) or 0,
        getattr(node, 'col_offset', 0) or 0,
    )


def _is_dynamic_ns_call(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return isinstance(func, ast.Name) and func.id in _DYNAMIC_NS


def _enclosing_scope_nodes(node):
    """Expressions of a nested def/lambda/class that run in the enclosing scope."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        args = node.args
        yield from args.defaults
        yield from (default for default in args.kw_defaults if default is not None)
        if isinstance(node, ast.Lambda):
            return
        yield from node.decorator_list
        if node.returns is not None:
            yield node.returns
        for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs):
            if arg.annotation is not None:
                yield arg.annotation
        if args.vararg is not None and args.vararg.annotation is not None:
            yield args.vararg.annotation
        if args.kwarg is not None and args.kwarg.annotation is not None:
            yield args.kwarg.annotation
        yield from getattr(node, 'type_params', ()) or ()
        return
    if isinstance(node, ast.ClassDef):
        yield from node.decorator_list
        yield from node.bases
        yield from (keyword.value for keyword in node.keywords)
        yield from getattr(node, 'type_params', ()) or ()


def _iter_scope(body):
    """Yield AST nodes in this lexical scope.

    Nested def/lambda/class bodies are a new scope, but their defaults,
    decorators, annotations, and class bases/keywords execute here.
    """
    stack = list(reversed(list(body)))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _NESTED_SCOPE):
            stack.extend(reversed(list(_enclosing_scope_nodes(node))))
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def _declared_globals(func) -> set:
    names: set[str] = set()
    for node in _iter_scope(func.body):
        if isinstance(node, ast.Global):
            names.update(node.names)
    return names


def _scope_binds(func, host: str) -> bool:
    """True when this function's own body binds ``host`` (not nested defs)."""
    for node in _iter_scope(func.body):
        if isinstance(node, ast.Name) and node.id == host and isinstance(
                node.ctx, (ast.Store, ast.Del)):
            return True
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name == host
        ):
            return True
        if isinstance(node, ast.ExceptHandler) and node.name == host:
            return True
        if isinstance(node, ast.MatchAs) and node.name == host:
            return True
        if isinstance(node, ast.MatchStar) and node.name == host:
            return True
        if isinstance(node, ast.MatchMapping) and node.rest == host:
            return True
        if isinstance(node, ast.arg) and node.arg == host:
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if isinstance(node, ast.Import):
                    bound = alias.asname or (
                        alias.name.split('.')[0] if alias.name else '')
                else:
                    bound = alias.asname or alias.name
                if bound == host:
                    return True
    return False


def _function_global_bind(func, host: str) -> bool:
    return host in _declared_globals(func) and _scope_binds(func, host)


def _any_receiver_named_expr(tree, host: str):
    """Walrus targeting ``host`` outside function and lambda bodies.

    PEP 572: a NamedExpr in a FunctionDef / AsyncFunctionDef / Lambda
    body — including a comprehension nested in that body — binds the
    function's locals. Those cases are left to ``_ReceiverBindFinder``
    and ``_function_global_bind`` (a ``global`` plus a walrus still
    refuses). Module-level and class-body walruses, defaults,
    decorators, class bases/keywords, and comprehensions at
    module/class level still refuse.
    """
    found = None

    def consider(node) -> None:
        nonlocal found
        if found is not None:
            return
        if not isinstance(node, ast.NamedExpr):
            return
        target = node.target
        if isinstance(target, ast.Name) and target.id == host:
            found = node

    def walk_body(body) -> None:
        for node in _iter_scope(body):
            if found is not None:
                return
            consider(node)
            if isinstance(node, ast.ClassDef):
                walk_body(node.body)

    walk_body(getattr(tree, 'body', ()))
    return found


def _any_class_global(tree, host: str):
    """``global <host>`` in a class body (including under compound statements)."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in _iter_scope(node.body):
            if isinstance(item, ast.Global) and host in item.names:
                return node
    return None


def _host_rebound(tree, host: str, host_stmt: ast.stmt):
    """Fail-closed, scope-aware: later module bindings of ``host`` refuse."""
    found = _any_receiver_named_expr(tree, host)
    if found is not None:
        return found
    found = _any_class_global(tree, host)
    if found is not None:
        return found
    finder = _ReceiverBindFinder(host, _node_pos(host_stmt, end=True))
    finder.visit(tree)
    return finder.found


class _ReceiverBindFinder(ast.NodeVisitor):
    """Module-scope receiver mutations after the Part assignment.

    Nested functions are not walked for ordinary local stores. A function
    at any position that both declares ``global <host>`` and binds that
    name is a rebind. Any ``globals()`` / ``locals()`` / ``vars()`` call
    in the file is refused.
    """

    def __init__(self, host: str, after_pos: tuple[int, int]) -> None:
        self.host = host
        self.after_pos = after_pos
        self.found = None
        self._func_depth = 0
        self._class_depth = 0
        self._comp_depth = 0

    def _hit(self, node) -> None:
        if self.found is None:
            self.found = node

    def _after_ctor(self, node) -> bool:
        return _node_pos(node) > self.after_pos

    def _scan_dynamic_ns(self, root) -> None:
        if self.found is not None:
            return
        for node in ast.walk(root):
            if _is_dynamic_ns_call(node):
                self._hit(node)
                return

    def visit_Call(self, node) -> None:
        if _is_dynamic_ns_call(node):
            self._hit(node)
            return
        self.generic_visit(node)

    def visit_FunctionDef(self, node) -> None:
        if self.found is not None:
            return
        if (
            self._func_depth == 0
            and self._class_depth == 0
            and node.name == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        if _function_global_bind(node, self.host):
            self._hit(node)
            return
        self._scan_dynamic_ns(node)
        if self.found is not None:
            return
        self._func_depth += 1
        try:
            for child in ast.walk(node):
                if child is node:
                    continue
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if _function_global_bind(child, self.host):
                        self._hit(child)
                        return
        finally:
            self._func_depth -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node) -> None:
        if self.found is not None:
            return
        if (
            self._func_depth == 0
            and self._class_depth == 0
            and node.name == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self._scan_dynamic_ns(node)
        if self.found is not None:
            return
        self._class_depth += 1
        try:
            for child in _iter_scope(node.body):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.visit(child)
                elif isinstance(child, ast.ClassDef):
                    self.visit(child)
        finally:
            self._class_depth -= 1

    def visit_Lambda(self, node) -> None:
        self._scan_dynamic_ns(node)

    def visit_ListComp(self, node) -> None:
        self._comp_depth += 1
        try:
            self.generic_visit(node)
        finally:
            self._comp_depth -= 1

    visit_SetComp = visit_ListComp
    visit_DictComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_Name(self, node) -> None:
        if (
            self._func_depth == 0
            and self._comp_depth == 0
            and node.id == self.host
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self.generic_visit(node)

    def visit_NamedExpr(self, node) -> None:
        target = node.target
        if isinstance(target, ast.Name) and target.id == self.host:
            self._hit(target)
            return
        self.generic_visit(node)

    def visit_Import(self, node) -> None:
        if self._func_depth == 0:
            for alias in node.names:
                bound = alias.asname or (
                    alias.name.split('.')[0] if alias.name else '')
                if bound == self.host and self._after_ctor(
                        alias if getattr(alias, 'lineno', None) else node):
                    self._hit(alias if getattr(alias, 'lineno', None) else node)
                    return
        self.generic_visit(node)

    def visit_ImportFrom(self, node) -> None:
        if self._func_depth == 0:
            for alias in node.names:
                bound = alias.asname or alias.name
                if bound == self.host and self._after_ctor(
                        alias if getattr(alias, 'lineno', None) else node):
                    self._hit(alias if getattr(alias, 'lineno', None) else node)
                    return
        self.generic_visit(node)

    def visit_ExceptHandler(self, node) -> None:
        if (
            self._func_depth == 0
            and node.name == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self.generic_visit(node)

    def visit_MatchAs(self, node) -> None:
        if (
            self._func_depth == 0
            and node.name == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self.generic_visit(node)

    def visit_MatchStar(self, node) -> None:
        if (
            self._func_depth == 0
            and node.name == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self.generic_visit(node)

    def visit_MatchMapping(self, node) -> None:
        if (
            self._func_depth == 0
            and node.rest == self.host
            and self._after_ctor(node)
        ):
            self._hit(node)
            return
        self.generic_visit(node)


def _expr_call(stmt):
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        return stmt.value
    return None


def _is_freeze_attr(call) -> bool:
    func = call.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr in ('freeze', 'unfreeze')
    )


def _receiver_name(call):
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id
    return None


def _parse_freeze_call(call) -> 'tuple[str, Optional[str]] | Refusal':
    attr = call.func.attr
    line = getattr(call, 'lineno', 1) or 1
    snippet = _snippet(call)
    if attr == 'unfreeze':
        if call.args or call.keywords:
            return Refusal(
                UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
                UNSUPPORTED_FREEZE_FIX,
            )
        return ('unfreeze', None)
    if any(isinstance(arg, ast.Starred) for arg in call.args):
        return Refusal(
            UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
            UNSUPPORTED_FREEZE_FIX,
        )
    if any(kw.arg is None for kw in call.keywords):
        return Refusal(
            UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
            UNSUPPORTED_FREEZE_FIX,
        )
    after = None
    if call.args and call.keywords:
        return Refusal(
            UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
            UNSUPPORTED_FREEZE_FIX,
        )
    if len(call.args) == 1 and not call.keywords:
        after = _string_const(call.args[0])
    elif not call.args and len(call.keywords) == 1:
        kw = call.keywords[0]
        if kw.arg != 'after':
            return Refusal(
                UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
                UNSUPPORTED_FREEZE_FIX,
            )
        after = _string_const(kw.value)
    else:
        return Refusal(
            UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
            UNSUPPORTED_FREEZE_FIX,
        )
    if after is None:
        return Refusal(
            UNSUPPORTED_FREEZE.format(line=line, snippet=snippet),
            UNSUPPORTED_FREEZE_FIX,
        )
    return ('freeze', after)


def _string_const(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _nested_freeze_stmt(tree):
    for stmt in tree.body:
        for node in ast.walk(stmt):
            if not isinstance(node, _NESTED):
                continue
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and _is_freeze_attr(inner):
                    return inner
    return None


def _snippet(node) -> str:
    line = getattr(node, 'lineno', 0) or 0
    return f'freeze/unfreeze on line {line}'


def _newline(source: str) -> str:
    if '\r\n' in source:
        return '\r\n'
    return '\n'


def _byte_col_to_chars(line_body: str, byte_col: int) -> int:
    """Convert an AST UTF-8 byte column to a Python-string index."""
    if byte_col <= 0:
        return 0
    raw = line_body.encode('utf-8')
    if byte_col >= len(raw):
        return len(line_body)
    try:
        return len(raw[:byte_col].decode('utf-8'))
    except UnicodeDecodeError:
        return min(byte_col, len(line_body))


def _offset(source: str, line: int, col: int) -> int:
    lines = source.splitlines(keepends=True)
    index = max(line - 1, 0)
    prefix = sum(len(lines[i]) for i in range(index))
    if index >= len(lines):
        return prefix
    text = lines[index]
    if text.endswith('\r\n'):
        body = text[:-2]
    elif text.endswith('\n') or text.endswith('\r'):
        body = text[:-1]
    else:
        body = text
    return prefix + _byte_col_to_chars(body, col)


def _replace_call(source: str, call: ast.Call, new_text: str) -> str:
    start = _offset(source, call.lineno, call.col_offset)
    end_line = call.end_lineno or call.lineno
    end_col = call.end_col_offset if call.end_col_offset is not None else (
        call.col_offset + 1)
    end = _offset(source, end_line, end_col)
    return source[:start] + new_text + source[end:]


def _append_call(source: str, call_text: str) -> str:
    nl = _newline(source)
    if source.endswith(('\r\n', '\n')):
        return source + call_text + nl
    if not source:
        return call_text + nl
    return source + nl + call_text + nl


def _edit(source: str, text: str, owned: _OwnedFreeze, summary: str) -> SourceEdit:
    line = 1
    if owned.call is not None:
        line = owned.call.lineno
    elif text != source:
        line = text.count('\n') + (0 if text.endswith('\n') else 1)
    return SourceEdit(
        text=text,
        call_line=line,
        summary=summary.strip(),
        base=source,
    )


def _freeze_through_index(part) -> Optional[int]:
    getter = getattr(part, '_freeze_through_index', None)
    if callable(getter):
        try:
            return getter()
        except Exception:
            return None
    after = getattr(part, 'freeze_after', None)
    if not after:
        return None
    last = None
    for index, node in enumerate(list(getattr(part, 'features', ()) or ())):
        if getattr(node, 'name', None) == after:
            last = index
    return last


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'EXPLAIN_FREEZE',
    'SKETCH_MODE',
    'FREEZE_KEYWORDS',
    'FreezePreview',
    'FreezeRow',
    'FreezeSession',
    'KEY_FREEZE_FEATURES',
    'NEED_HOST',
    'NEED_PART',
    'PREVIEW_CAPTION',
    'REBUILD_ROLLED_BACK',
    'REPLACE_FAILED',
    'REPLACE_FAILED_FIX',
    'STALE_DOCUMENT',
    'STALE_MODEL',
    'STALE_SOURCE',
    'TITLE_FREEZE_FEATURES',
    'UNCHANGED',
    'apply_freeze_boundary',
    'apply_freeze_to_window',
    'bind_freeze_features',
    'capture_session',
    'check_session',
    'current_source',
    'document_identity',
    'feature_history',
    'freeze_command_enabled',
    'freeze_disabled_reason',
    'inspect_freeze_source',
    'preview_boundary',
    'validate_freeze_target',
)
