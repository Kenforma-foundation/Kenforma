"""Keyboard and focus display tests share one xdist group.

On a real display, xdist workers steal window activation from each
other between ``present_active`` and the key events. ``--dist
loadgroup`` keeps every test marked ``real_display_focus`` on one
worker. A new focus test without that marker fails
``tests/test_real_display_focus_group.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path

GROUP = 'real_display_focus'

#: Calls that need the window manager's focus, or that send a key
#: through Qt rather than by calling ``keyPressEvent`` directly.
_FOCUS_CALLS = frozenset({
    'present_active',
    'focus_for_keys',
    'activateWindow',
    'qWaitForWindowActive',
    'setActiveWindow',
    'assert_active_for_keys',
})
_KEY_METHODS = frozenset({
    'keyClick',
    'keyPress',
    'keyClicks',
})

_TESTS = Path(__file__).resolve().parent


def focus_test_ids(root: Path | None = None) -> list[str]:
    """Node ids of display tests that depend on keyboard or focus."""
    base = _TESTS if root is None else Path(root)
    found: list[str] = []
    for path in sorted(base.glob('test_*.py')):
        found.extend(_file_ids(path))
    return found


def missing_group_ids(root: Path | None = None) -> list[str]:
    """Focus tests whose source does not carry the group marker."""
    base = _TESTS if root is None else Path(root)
    missing: list[str] = []
    for path in sorted(base.glob('test_*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        module_groups = _group_names(_pytestmark_nodes(tree.body))
        wanted = set(_file_ids(path, tree))
        for nodeid, groups in _marked_tests(path, tree):
            if nodeid not in wanted:
                continue
            names = set(module_groups)
            names.update(groups)
            if GROUP not in names:
                missing.append(nodeid)
    return missing


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(_TESTS.parent).as_posix()
    except ValueError:
        return 'tests/' + path.name


def _file_ids(path: Path, tree: ast.AST | None = None) -> list[str]:
    if tree is None:
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    assert isinstance(tree, ast.Module)
    display_module = _has_display(_pytestmark_nodes(tree.body))
    functions = _functions(tree)
    focus = _focus_names(functions)
    fixtures = {
        fn.name for fn in functions
        if fn.name in focus and _is_fixture(fn)
    }
    ids: list[str] = []
    rel = _rel(path)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            class_display = display_module or _has_display(
                list(node.decorator_list) + _pytestmark_nodes(node.body))
            for item in node.body:
                if not isinstance(item, ast.FunctionDef) or not item.name.startswith('test_'):
                    continue
                if not (class_display or _has_display(item.decorator_list)):
                    continue
                if _test_is_focus(item, focus, fixtures):
                    ids.append(f'{rel}::{node.name}::{item.name}')
        elif isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
            if not (display_module or _has_display(node.decorator_list)):
                continue
            if _test_is_focus(node, focus, fixtures):
                ids.append(f'{rel}::{node.name}')
    return ids


def _marked_tests(path: Path, tree: ast.Module) -> list[tuple[str, set[str]]]:
    rel = _rel(path)
    rows: list[tuple[str, set[str]]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            class_groups = _group_names(
                list(node.decorator_list) + _pytestmark_nodes(node.body))
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith('test_'):
                    groups = set(class_groups)
                    groups.update(_group_names(item.decorator_list))
                    rows.append((f'{rel}::{node.name}::{item.name}', groups))
        elif isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
            rows.append((
                f'{rel}::{node.name}',
                _group_names(node.decorator_list),
            ))
    return rows


def _functions(tree: ast.Module) -> list[ast.FunctionDef]:
    found: list[ast.FunctionDef] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found.append(node)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    found.append(item)
    return found


def _focus_names(functions: list[ast.FunctionDef]) -> set[str]:
    direct = {
        fn.name for fn in functions
        if _calls(fn) & (_FOCUS_CALLS | _KEY_METHODS)
    }
    changed = True
    while changed:
        changed = False
        for fn in functions:
            if fn.name in direct:
                continue
            if _calls(fn) & direct:
                direct.add(fn.name)
                changed = True
    return direct


def _test_is_focus(
    fn: ast.FunctionDef,
    focus: set[str],
    fixtures: set[str],
) -> bool:
    if fn.name in focus:
        return True
    return any(arg.arg in fixtures for arg in fn.args.args)


def _calls(fn: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(fn):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Name):
            names.add(func.id)
        elif isinstance(func, ast.Attribute):
            names.add(func.attr)
    return names


def _pytestmark_nodes(body: list[ast.stmt]) -> list[ast.AST]:
    nodes: list[ast.AST] = []
    for stmt in body:
        if not isinstance(stmt, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == 'pytestmark' for t in stmt.targets):
            continue
        nodes.append(stmt.value)
    return nodes


def _has_display(nodes: list[ast.AST]) -> bool:
    for node in nodes:
        if _mark_is(node, 'display'):
            return True
    return False


def _group_names(nodes: list[ast.AST]) -> set[str]:
    found: set[str] = set()
    for node in nodes:
        found.update(_groups_in(node))
    return found


def _groups_in(node: ast.AST) -> set[str]:
    found: set[str] = set()
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            found.update(_groups_in(elt))
        return found
    if isinstance(node, ast.Call) and _mark_is(node, 'xdist_group'):
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            found.add(node.args[0].value)
        for kw in node.keywords:
            if kw.arg == 'name' and isinstance(kw.value, ast.Constant):
                if isinstance(kw.value.value, str):
                    found.add(kw.value.value)
    return found


def _mark_is(node: ast.AST, name: str) -> bool:
    if isinstance(node, ast.Attribute) and node.attr == name:
        return _is_pytest_mark(node.value)
    if isinstance(node, ast.Call):
        return _mark_is(node.func, name)
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_mark_is(elt, name) for elt in node.elts)
    return False


def _is_pytest_mark(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == 'mark'
        and isinstance(node.value, ast.Name)
        and node.value.id == 'pytest'
    )


def _is_fixture(fn: ast.FunctionDef) -> bool:
    for dec in fn.decorator_list:
        if isinstance(dec, ast.Attribute) and dec.attr == 'fixture':
            return True
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
            if dec.func.attr == 'fixture':
                return True
    return False
