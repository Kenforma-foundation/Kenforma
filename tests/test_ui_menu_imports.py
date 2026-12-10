"""
tests/test_ui_menu_imports.py
=============================
Every kernel import the UI makes from inside a function must resolve.

Twice in two rounds a function-local import named something the target
package did not export, and both failures were invisible until a user
clicked:

- ``from kenforma.export import ExportUnavailableError`` -- Export ->
  STEP raised ImportError on every click from the root commit until
  round four.
- ``from kenforma.drawing import draw_kendraw_file`` -- caught before
  it shipped, but only by hand.

Module-level imports are exercised by importing the module. A
function-local one is not: it runs the first time that menu action
fires, on the user's machine, in a Qt slot. So this file finds them in
the source and executes them.

Two sweeps, because they fail differently:

1. **Every menu action's own imports.** Round seven's ask -- the slots
   reachable from the menu bar and toolbar, and the signal handlers
   connected alongside them.
2. **Every module under ``kenforma/ui/``.** The wider net, which is
   where both historical cases actually lived: one in a slot, one in
   the controller a slot calls.

No Qt here. The UI sources are parsed as text, so the cloud python
jobs run this and a broken re-export is caught before hardware sees it.
``kenforma/ui/gl/`` is excluded: it belongs to the GPU seat.

What is deliberately not checked: imports inside a ``try`` that catches
ImportError. Those are optional-dependency guards -- the code is
written to survive them failing, which is the opposite of this bug.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

UI_DIR = Path(__file__).parent.parent / 'kenforma' / 'ui'
MAINWINDOW = UI_DIR / 'mainwindow.py'


# ── Finding the imports ───────────────────────────────────────────────────────

def _guarded_imports(fn: ast.AST) -> set:
    """Import nodes sitting under a ``try`` that catches ImportError.

    A bare ``except:`` or ``except Exception`` counts too -- both
    swallow an ImportError, so the caller has already accepted that the
    import may fail.
    """
    guarded = set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.Try):
            continue
        tolerant = any(
            h.type is None or 'ImportError' in ast.dump(h.type)
            or 'Exception' in ast.dump(h.type)
            for h in node.handlers
        )
        if not tolerant:
            continue
        for stmt in node.body:
            for sub in ast.walk(stmt):
                if isinstance(sub, (ast.Import, ast.ImportFrom)):
                    guarded.add(sub)
    return guarded


def _kernel_imports(fn: ast.AST) -> list:
    """Unguarded ``from kenforma.<not ui> import ...`` inside ``fn``."""
    guarded = _guarded_imports(fn)
    found = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.ImportFrom) or node in guarded:
            continue
        module = node.module or ''
        if module.startswith('kenforma.') and not module.startswith(
                'kenforma.ui'):
            found.append(node)
    return found


def _menu_slots(cls: ast.ClassDef) -> dict:
    """The methods the menus, the toolbar and the signal wiring point at.

    Two shapes, because the window uses both: a bare ``self._x``
    mentioned while a menu or toolbar is built, and ``self._x`` handed
    to ``connect``/``act``/``addAction`` anywhere in the class.
    """
    methods = {n.name: n for n in cls.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def self_methods(node):
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Attribute)
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id == 'self'
                    and sub.attr in methods):
                yield sub.attr

    slots = {}
    for name, fn in methods.items():
        if 'menu' in name.lower() or 'toolbar' in name.lower():
            for attr in self_methods(fn):
                slots[attr] = methods[attr]
    for node in ast.walk(cls):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        fname = func.attr if isinstance(func, ast.Attribute) else getattr(
            func, 'id', '')
        if fname not in ('connect', 'act', 'addAction'):
            continue
        for arg in node.args:
            if (isinstance(arg, ast.Attribute)
                    and isinstance(arg.value, ast.Name)
                    and arg.value.id == 'self'
                    and arg.attr in methods):
                slots[arg.attr] = methods[arg.attr]
    return slots


def _run_import(node: ast.ImportFrom) -> None:
    """Execute one import statement, exactly as written."""
    exec(compile(ast.Module(body=[node], type_ignores=[]),
                 '<menu-import>', 'exec'), {})


def _ui_modules() -> list:
    return sorted(p for p in UI_DIR.rglob('*.py')
                  if 'gl' not in p.relative_to(UI_DIR).parts)


# ── Collected up front so the ids name the import ─────────────────────────────

def _collect_slot_imports():
    cls = next(n for n in ast.parse(MAINWINDOW.read_text(encoding='utf-8')).body
               if isinstance(n, ast.ClassDef))
    out = []
    for slot, fn in sorted(_menu_slots(cls).items()):
        for node in _kernel_imports(fn):
            out.append(pytest.param(node, id=f'{slot}:{node.lineno}'))
    return out


def _collect_module_imports():
    out = []
    for path in _ui_modules():
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in _kernel_imports(fn):
                out.append(pytest.param(
                    node, id=f'{path.name}:{node.lineno}'))
    return out


SLOT_IMPORTS = _collect_slot_imports()
MODULE_IMPORTS = _collect_module_imports()


# ── The sweeps ────────────────────────────────────────────────────────────────

class TestEveryMenuActionImportResolves:

    @pytest.mark.parametrize('node', SLOT_IMPORTS)
    def test_it_imports(self, node):
        _run_import(node)

    def test_the_sweep_found_the_export_action(self):
        """Guards the finder, not the code. If the menu wiring is
        rewritten in a shape ``_menu_slots`` does not recognise, this
        file would pass by testing nothing -- so pin the one import
        that was actually broken in production."""
        ids = [p.id for p in SLOT_IMPORTS]
        assert any(i.startswith('_export_step:') for i in ids), ids


class TestEveryUiModuleImportResolves:

    @pytest.mark.parametrize('node', MODULE_IMPORTS)
    def test_it_imports(self, node):
        _run_import(node)

    def test_the_sweep_reaches_the_drawing_controller(self):
        """Same guard, for the wider sweep: the drawing preview's
        runner import is the second case this file exists for."""
        ids = [p.id for p in MODULE_IMPORTS]
        assert any(i.startswith('drawing_preview_controller.py:')
                   for i in ids), ids


class TestTheFinderItself:
    """A finder that quietly matches nothing is worse than no test."""

    def test_it_finds_a_useful_number_of_slots(self):
        cls = next(n for n in ast.parse(MAINWINDOW.read_text(encoding='utf-8')).body
                   if isinstance(n, ast.ClassDef))
        assert len(_menu_slots(cls)) >= 20

    def test_it_skips_an_import_error_guarded_import(self):
        fn = ast.parse(
            'def f():\n'
            '    try:\n'
            '        from kenforma.nope import missing\n'
            '    except ImportError:\n'
            '        pass\n'
        ).body[0]
        assert _kernel_imports(fn) == []

    def test_it_keeps_an_unguarded_import(self):
        fn = ast.parse(
            'def f():\n'
            '    from kenforma.export import export_step\n'
        ).body[0]
        assert len(_kernel_imports(fn)) == 1

    def test_it_ignores_ui_internal_imports(self):
        """Those are covered by the widget tests, and importing them
        would drag Qt into a cloud-tier file."""
        fn = ast.parse(
            'def f():\n'
            '    from kenforma.ui.feature_tree import FeatureTreePanel\n'
        ).body[0]
        assert _kernel_imports(fn) == []

    def test_a_broken_import_would_fail(self):
        fn = ast.parse(
            'def f():\n'
            '    from kenforma.export import NoSuchErrorType\n'
        ).body[0]
        with pytest.raises(ImportError):
            _run_import(_kernel_imports(fn)[0])
