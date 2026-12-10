"""
kenforma.sketch._unresolved
===========================
#3493 option 2: while a sketch runs, a name that will not resolve
and is used only as a constrain / relation operand becomes an
unresolved placeholder. The relation is registered, marked
unresolved, listed under Dangling, and the rest of the sketch
still solves. Any other NameError raises exactly as today.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from pathlib import Path

from kenforma.color import EntityType
from kenforma.sketch._base import SketchEntity
from kenforma.units import matching_executed_source


#: Sketch methods that build a ``ConstraintExpr``. A bare name that
#: is only an argument of one of these (``sk.parallel(L1, L3)`` or
#: ``parallel(L1, L3)``) is a relation operand. ``constrain`` itself
#: is not: its argument is the expression, not an entity.
_NESTED_SCOPES = (
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
    ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp,
    ast.GeneratorExp,
)
RELATION_FACTORIES = frozenset({
    'above',
    'angle',
    'centered',
    'coincident',
    'collinear',
    'concentric',
    'distance',
    'equal',
    'equal_angle',
    'equal_point_line_distance',
    'fixed_point',
    'horizontal',
    'horizontally_symmetric',
    'inside',
    'left_of',
    'length',
    'length_difference',
    'length_ratio',
    'merge',
    'equal_curve_length',
    'curvature',
    'midpoint',
    'on_curve',
    'parallel',
    'pierce',
    'path_length',
    'perpendicular',
    'radius',
    'arc_length',
    'symmetric',
    'taller',
    'tangent',
    'vertical',
    'vertically_symmetric',
})


class UnresolvedOperand(SketchEntity):
    """A name that did not resolve; registered only as a relation operand.

    Not added to the sketch stores. The Dangling detector treats it
    as a missing entity. The solver skips the whole relation
    (``_constraint_residuals`` and the DOF / diagnose path), so the
    rest of the sketch still solves.
    """

    def __init__(self, name: str):
        self._name = str(name)
        self._registry = None
        self._units = None
        self._pinned = False
        self._constraints = []
        self._id = f'unresolved:{self._name}'

    @property
    def entity_type(self) -> EntityType:
        return EntityType.UNKNOWN

    def to_dict(self) -> dict:
        return {'type': 'unresolved', 'name': self.name}

    def __repr__(self) -> str:
        return f"UnresolvedOperand({self.name!r})"


def is_unresolved_operand(value) -> bool:
    """True when ``value`` is a #3493 unresolved relation operand."""
    return isinstance(value, UnresolvedOperand)


def dangling_operand_warning(name: str) -> str:
    """Run / solver warning for a leftover or mistyped relation operand."""
    return (
        f'constrain operand {name!r} is not defined; relation is dangling'
    )


def _operand_values(value):
    """Flatten list/tuple operands (``sk.path_length([e1, e2])``)."""
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            yield from _operand_values(item)
        return
    yield value


def unresolved_operand_names(expr) -> tuple[str, ...]:
    """Names of ``UnresolvedOperand`` values on ``lhs`` / ``rhs`` / params."""
    values = [getattr(expr, 'lhs', None), getattr(expr, 'rhs', None)]
    params = getattr(expr, 'params', None) or {}
    if isinstance(params, dict):
        values.extend(params.values())
    names: list[str] = []
    seen: set[str] = set()
    for raw in _operand_values(values):
        entity = raw
        while getattr(entity, 'underlying', None) is not None:
            nxt = entity.underlying
            if nxt is entity:
                break
            entity = nxt
        if not isinstance(entity, UnresolvedOperand):
            continue
        name = entity.name
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return tuple(names)


def constraint_has_unresolved_operand(expr) -> bool:
    """True when any relation operand is an ``UnresolvedOperand``."""
    return bool(unresolved_operand_names(expr))


def placeholder_for_unresolved_name(name: str) -> UnresolvedOperand:
    """The object bound for a missing relation-operand name."""
    return UnresolvedOperand(name)


def relation_operand_only_names(func) -> frozenset[str]:
    """Load names whose every use is a constrain / relation operand.

    A Load inside a nested scope (lambda, comprehension, nested
    def or class) is a non-operand use, so mixed use still raises
    NameError. Module-level helpers that read a sketch name are
    not scanned: if a placeholder is injected, they see it while
    the body runs.

    Empty when the function source cannot be read: that path must
    not swallow a NameError.
    """
    node = _function_def(func)
    if node is None:
        return frozenset()
    params = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args)}
    if node.args.vararg is not None:
        params.add(node.args.vararg.arg)
    if node.args.kwarg is not None:
        params.add(node.args.kwarg.arg)
    params.update(arg.arg for arg in node.args.kwonlyargs)
    params.add('sk')
    uses: dict[str, list[bool]] = {}

    locals_ = set(_function_locals(func))
    locals_ |= params

    def walk(item, parents: tuple, *, nested: bool = False,
             nested_bound: frozenset[str] = frozenset()) -> None:
        if item is not node and isinstance(item, _NESTED_SCOPES):
            bound = nested_bound | _scope_bound_names(item)
            for child in ast.iter_child_nodes(item):
                walk(child, parents + (item,), nested=True,
                     nested_bound=bound)
            return
        if isinstance(item, ast.Name):
            if isinstance(item.ctx, ast.Store):
                if not nested:
                    locals_.add(item.id)
                return
            if not isinstance(item.ctx, ast.Load):
                return
            if item.id in locals_ or (nested and item.id in nested_bound):
                return
            uses.setdefault(item.id, []).append(
                False if nested else _name_is_relation_operand(item, parents)
            )
            return
        for child in ast.iter_child_nodes(item):
            walk(child, parents + (item,), nested=nested,
                 nested_bound=nested_bound)

    walk(node, ())
    return frozenset(
        name for name, flags in uses.items() if flags and all(flags)
    )


def unresolved_placeholders(func) -> dict:
    """Missing relation-operand names mapped to unresolved placeholders."""
    extras: dict = {}
    for name in relation_operand_only_names(func):
        if _name_already_resolves(func, name):
            continue
        extras[name] = placeholder_for_unresolved_name(name)
    return extras


def invoke_sketch_function(func, sketch, *args, **kwargs):
    """Run a sketch body, binding unresolved relation-operand names.

    When no placeholder is needed the original function is called, so
    a NameError outside a relation operand is the interpreter's own
    and ``global`` writes stay on the real module dict. A module-level
    helper that reads a sketch name is not part of this scan.
    """
    extras = unresolved_placeholders(func)
    if not extras:
        return func(sketch, *args, **kwargs)
    globals_ns = func.__globals__
    added: list[str] = []
    try:
        for name, value in extras.items():
            if name in globals_ns:
                continue
            globals_ns[name] = value
            added.append(name)
        return func(sketch, *args, **kwargs)
    finally:
        for name in added:
            globals_ns.pop(name, None)


def _arg_names(args: ast.arguments) -> frozenset[str]:
    names = {arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    return frozenset(names)


def _scope_bound_names(item) -> frozenset[str]:
    """Names this nested scope binds, so they are not outer free Loads."""
    bound: set[str] = set()
    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
        bound.update(_arg_names(item.args))
    elif isinstance(item, ast.Lambda):
        return _arg_names(item.args)
    elif isinstance(item, (ast.ListComp, ast.SetComp, ast.DictComp,
                           ast.GeneratorExp)):
        for gen in item.generators:
            for node in ast.walk(gen.target):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    bound.add(node.id)
        return frozenset(bound)

    def collect(node) -> None:
        if node is not item and isinstance(node, _NESTED_SCOPES):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        for child in ast.iter_child_nodes(node):
            collect(child)

    collect(item)
    return frozenset(bound)


def _function_locals(func) -> frozenset[str]:
    """Assigned locals, cells, and free vars — never placeholder names."""
    code = getattr(func, '__code__', None)
    if code is None:
        return frozenset()
    return (
        frozenset(code.co_varnames)
        | frozenset(code.co_cellvars)
        | frozenset(code.co_freevars)
    )


def _name_already_resolves(func, name: str) -> bool:
    globals_ns = getattr(func, '__globals__', None) or {}
    if name in globals_ns:
        return True
    builtins_ns = globals_ns.get('__builtins__', {})
    if isinstance(builtins_ns, dict):
        return name in builtins_ns
    return hasattr(builtins_ns, name)


def _is_relation_factory_call(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    target = node.func
    if isinstance(target, ast.Attribute):
        return target.attr in RELATION_FACTORIES
    if isinstance(target, ast.Name):
        return target.id in RELATION_FACTORIES
    return False


def _name_in_arg(arg, node: ast.Name) -> bool:
    """True when ``node`` is ``arg`` or an element of a list/tuple arg."""
    if arg is node:
        return True
    if isinstance(arg, (ast.List, ast.Tuple)):
        return any(_name_in_arg(elt, node) for elt in arg.elts)
    return False


def _name_is_relation_operand(node: ast.Name, parents: tuple) -> bool:
    """True when ``node`` is the whole argument of a relation factory."""
    for parent in reversed(parents):
        if isinstance(parent, (ast.Attribute, ast.Subscript)):
            return False
        if isinstance(parent, ast.Call):
            if not _is_relation_factory_call(parent):
                return False
            if any(_name_in_arg(arg, node) for arg in parent.args):
                return True
            return any(_name_in_arg(kw.value, node) for kw in parent.keywords)
    return False


def _function_def(func):
    source, whole_file = _function_source(func)
    if source is None:
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    wanted = getattr(func, '__name__', '') or ''
    lineno = int(getattr(getattr(func, '__code__', None), 'co_firstlineno', 0) or 0)
    defs = [
        item for item in ast.walk(tree)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (not wanted or item.name == wanted)
    ]
    if not defs:
        return None
    if whole_file and lineno:
        for item in defs:
            if item.lineno == lineno:
                return item
            decos = item.decorator_list
            if decos and int(getattr(decos[0], 'lineno', 0) or 0) == lineno:
                return item
        return None
    return defs[0]


def _function_source(func) -> tuple[str | None, bool]:
    code = getattr(func, '__code__', None)
    filename = getattr(code, 'co_filename', '') or ''
    executed = matching_executed_source(filename) if filename else None
    if executed is not None:
        snippet = _slice_function(executed, func)
        return (snippet, False) if snippet else (executed, True)
    if filename and filename not in ('<kenforma>', '<unsaved>', '<string>'):
        path = Path(filename)
        if path.is_file():
            try:
                snippet = _slice_function(
                    path.read_text(encoding='utf-8'), func,
                )
                if snippet:
                    return snippet, False
            except OSError:
                pass
    try:
        return textwrap.dedent(inspect.getsource(func)), False
    except (OSError, TypeError, SyntaxError):
        return None, False


def _slice_function(source: str, func) -> str | None:
    """The def (and its decorators), not the whole compiled file.

    ``TestOriginCost`` counts ``ast.parse`` on the executed file. A
    second parse of that text would fail the pin. The function slice
    is enough to see which loads are relation operands.
    """
    lineno = int(getattr(getattr(func, '__code__', None), 'co_firstlineno', 0) or 0)
    lines = source.splitlines(keepends=True)
    if lineno < 1 or lineno > len(lines):
        return None
    # 3.12 ``co_firstlineno`` is the first decorator when one is
    # present; the ``def`` is on a later line.
    wanted = f'def {getattr(func, "__name__", "")}'
    async_wanted = f'async {wanted}'
    def_idx = lineno - 1
    while def_idx < len(lines):
        stripped = lines[def_idx].lstrip()
        if stripped.startswith(wanted) or stripped.startswith(async_wanted):
            break
        def_idx += 1
    else:
        return None
    start = min(lineno - 1, def_idx)
    cursor = start
    while cursor > 0 and not lines[cursor - 1].strip():
        cursor -= 1
    while cursor > 0 and lines[cursor - 1].lstrip().startswith('@'):
        cursor -= 1
        start = cursor
        while cursor > 0 and not lines[cursor - 1].strip():
            cursor -= 1
    def_line = lines[def_idx]
    indent = len(def_line) - len(def_line.lstrip())
    end = def_idx + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and (len(line) - len(line.lstrip())) <= indent:
            break
        end += 1
    snippet = ''.join(lines[start:end])
    return textwrap.dedent(snippet) if snippet.strip() else None
