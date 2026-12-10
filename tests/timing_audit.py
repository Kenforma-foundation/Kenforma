"""QA-owned audit: every test that asserts a measured time carries ``timing``.

Under ``KF_RUNNER_KIND=cloud-gpu`` (the Spot T4, shared vCPUs),
``tests/conftest.py`` skips ``timing`` tests with a reason. Anywhere
else they run. The gating is only as good as the marker, so this module
finds the tests that need it. The pin is
``tests/test_timing_marker_audit.py``.

A test *asserts a measured time* when an ``assert`` (or an
``if ...: raise AssertionError``/``pytest.fail``) compares a value that
comes from ``time.perf_counter``, ``time.process_time``,
``time.monotonic`` or ``time.time`` (or their ``_ns`` forms). That can
happen directly, through a local name, through a module or class
helper that returns such a value, or by calling a helper that makes
that assertion itself. A deadline poll (``while time.monotonic() <
deadline``) is not an assertion. A test that the scan flags but that is
not a bound (a patched clock, a timestamp) goes on
:data:`EXCLUDED_TIMING` with a reason.

The list is data: importing this module imports nothing but the
standard library.
"""

from __future__ import annotations

import ast
from pathlib import Path


TIMERS = frozenset({
    'perf_counter', 'perf_counter_ns', 'process_time', 'process_time_ns',
    'monotonic', 'monotonic_ns', 'time', 'time_ns',
})

#: ``node id -> reason``. A flagged test that asserts no bound.
EXCLUDED_TIMING: dict[str, str] = {
    'tests/test_shade_attribution.py::TestTheDrawTimerQuery::'
    'test_the_draw_query_is_created_and_read': (
        'perf_counter() is only the frame-start argument; the asserted '
        'milliseconds come from stubbed GL query values, not a clock'),
}


def _is_timer_call(node: ast.AST, from_time: frozenset[str]) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if (isinstance(func, ast.Attribute) and func.attr in TIMERS
            and isinstance(func.value, ast.Name) and func.value.id == 'time'):
        return True
    return isinstance(func, ast.Name) and func.id in from_time


def _called_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
            and func.value.id in ('self', 'cls')):
        return func.attr
    return None


class _Scope:
    """Taint analysis inside one function body."""

    def __init__(self, fn, from_time, timer_helpers, assert_helpers):
        self.fn = fn
        self.from_time = from_time
        self.timer_helpers = timer_helpers
        self.assert_helpers = assert_helpers
        self.tainted: set[str] = set()
        self._fixpoint()

    def _nodes(self):
        # Nested functions are their own scope; a local fake clock
        # (``def perf_counter(): ...``) is not the real one.
        stack = list(self.fn.body)
        while stack:
            node = stack.pop()
            yield node
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                      ast.Lambda, ast.ClassDef)):
                    continue
                stack.append(child)

    def expr_tainted(self, expr) -> bool:
        for node in ast.walk(expr):
            if _is_timer_call(node, self.from_time):
                return True
            if isinstance(node, ast.Name) and node.id in self.tainted:
                return True
            if (isinstance(node, ast.Call)
                    and _called_name(node) in self.timer_helpers):
                return True
        return False

    def _targets(self, target):
        # ``x``, ``a, b`` and ``x[i]`` bind a timed value to a local.
        # ``obj.attr = ...`` does not taint ``obj``: backdating a clock
        # on a pool (``pool._started = perf_counter() - 200``) asserts
        # nothing about time.
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                yield from self._targets(element)
        elif isinstance(target, ast.Starred):
            yield from self._targets(target.value)
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
            yield target.value.id

    def _fixpoint(self):
        changed = True
        while changed:
            changed = False
            for node in self._nodes():
                pairs = []
                if isinstance(node, ast.Assign):
                    pairs = [(t, node.value) for t in node.targets]
                elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                    if node.value is not None:
                        pairs = [(node.target, node.value)]
                elif isinstance(node, (ast.For, ast.comprehension)):
                    pairs = [(node.target, node.iter)]
                elif isinstance(node, ast.NamedExpr):
                    pairs = [(node.target, node.value)]
                elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                    # ``samples.append(<timed value>)`` taints ``samples``.
                    call = node.value
                    if (isinstance(call.func, ast.Attribute)
                            and isinstance(call.func.value, ast.Name)
                            and call.func.attr in ('append', 'extend', 'add')
                            and any(self.expr_tainted(a) for a in call.args)):
                        if call.func.value.id not in self.tainted:
                            self.tainted.add(call.func.value.id)
                            changed = True
                        continue
                for target, value in pairs:
                    if self.expr_tainted(value):
                        for name in self._targets(target):
                            if name not in self.tainted:
                                self.tainted.add(name)
                                changed = True

    def _compare_tainted(self, expr) -> bool:
        for node in ast.walk(expr):
            if isinstance(node, ast.Compare) and self.expr_tainted(node):
                return True
        return False

    def asserts_time(self) -> bool:
        for node in self._nodes():
            if isinstance(node, ast.Assert) and self._compare_tainted(node.test):
                return True
            if isinstance(node, ast.If) and self._compare_tainted(node.test):
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Raise) and inner.exc is not None:
                        text = ast.unparse(inner.exc)
                        if text.startswith('AssertionError'):
                            return True
                    if (isinstance(inner, ast.Call)
                            and ast.unparse(inner.func) == 'pytest.fail'):
                        return True
            if (isinstance(node, ast.Call)
                    and _called_name(node) in self.assert_helpers):
                return True
        return False

    def returns_time(self) -> bool:
        return any(isinstance(node, ast.Return) and node.value is not None
                   and self.expr_tainted(node.value) for node in self._nodes())


def _from_time_names(tree) -> frozenset[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == 'time':
            for alias in node.names:
                if alias.name in TIMERS:
                    names.add(alias.asname or alias.name)
    return frozenset(names)


def _marks(decorators) -> set[str]:
    found = set()
    for dec in decorators:
        target = dec.func if isinstance(dec, ast.Call) else dec
        text = ast.unparse(target)
        if text.startswith('pytest.mark.'):
            found.add(text.split('.')[2])
    return found


def _module_marks(tree) -> set[str]:
    found = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == 'pytestmark'
                for t in node.targets):
            values = (node.value.elts if isinstance(node.value, (ast.List, ast.Tuple))
                      else [node.value])
            found |= _marks(values)
    return found


def _helpers(functions, from_time):
    """Names of helpers that return a timed value / assert a timed bound."""
    timer_helpers: set[str] = set()
    assert_helpers: set[str] = set()
    changed = True
    while changed:
        changed = False
        for fn in functions:
            scope = _Scope(fn, from_time, timer_helpers, assert_helpers)
            if fn.name not in timer_helpers and scope.returns_time():
                timer_helpers.add(fn.name)
                changed = True
            if fn.name not in assert_helpers and scope.asserts_time():
                assert_helpers.add(fn.name)
                changed = True
    return timer_helpers, assert_helpers


#: A file that mentions none of these cannot call a timer; skip parsing.
_TIMER_TEXT = ('perf_counter', 'process_time', 'monotonic', 'time.time',
               'from time import')


def file_findings(rel: str, source: str) -> list[tuple[str, bool]]:
    """``(node id, carries timing)`` for each test that asserts a time."""
    if not any(text in source for text in _TIMER_TEXT):
        return []
    tree = ast.parse(source)
    from_time = _from_time_names(tree)
    module_marks = _module_marks(tree)
    module_fns = [n for n in tree.body
                  if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and not n.name.startswith('test')]
    found: list[tuple[str, bool]] = []

    def visit(body, prefix, marks, inherited_fns):
        helpers = None
        for node in body:
            if isinstance(node, ast.ClassDef):
                methods = [n for n in node.body
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                           and not n.name.startswith('test')]
                visit(node.body, f'{prefix}{node.name}::',
                      marks | _marks(node.decorator_list),
                      inherited_fns + methods)
            elif (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name.startswith('test')):
                if helpers is None:
                    helpers = _helpers(inherited_fns, from_time)
                timer_helpers, assert_helpers = helpers
                scope = _Scope(node, from_time, timer_helpers, assert_helpers)
                if scope.asserts_time():
                    carried = 'timing' in (marks | _marks(node.decorator_list))
                    found.append((f'{rel}::{prefix}{node.name}', carried))

    visit(tree.body, '', module_marks, module_fns)
    return found


def timing_findings(repo: Path) -> list[tuple[str, bool]]:
    """Every flagged test under ``tests/test_*.py``, sorted by node id."""
    found: list[tuple[str, bool]] = []
    for path in sorted((repo / 'tests').glob('test_*.py')):
        rel = f'tests/{path.name}'
        found.extend(file_findings(rel, path.read_text(encoding='utf-8')))
    return found


def timing_audit(repo: Path, findings=None, excluded=None) -> list[str]:
    """Problems with the timing marks. Empty means the pin holds.

    ``findings`` and ``excluded`` default to the live scan and
    :data:`EXCLUDED_TIMING`; a test passes a mutated copy to show the
    pin fails.
    """
    rows = timing_findings(repo) if findings is None else findings
    excluded_map = EXCLUDED_TIMING if excluded is None else excluded
    problems: list[str] = []
    flagged = {node for node, _ in rows}
    for node, reason in excluded_map.items():
        if not str(reason).strip():
            problems.append(f'{node} is excluded with an empty reason')
        if node not in flagged:
            problems.append(f'{node} is excluded but the scan does not flag it')
    for node, carried in rows:
        if carried and node in excluded_map:
            problems.append(f'{node} is both marked timing and excluded')
        if not carried and node not in excluded_map:
            problems.append(
                f'{node} asserts a measured time; mark it '
                '@pytest.mark.timing or exclude it with a reason')
    return problems
