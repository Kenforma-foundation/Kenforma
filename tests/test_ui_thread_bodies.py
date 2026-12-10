"""
Every ``QThread`` in ``kenforma/ui/`` catches, or the process aborts.

Cloud tier, and no Qt import: this reads the package's source and parses
it. That is deliberate — the property is about what the code *says*, it
has to hold on a machine with no display, and a test that had to build a
thread to check the rule could only ever check the threads it thought to
build.

Why this file exists
--------------------
An exception escaping a ``QThread``'s ``run()`` does not fail the run and
does not kill just the thread. **PyQt calls ``qFatal`` and the whole
process aborts** — measured at exit code 134, SIGABRT, on a one-line stub
that raises. Under ``pytest`` that is a dead worker with no failing test
to explain it, which is how it reached ``docs/flake-register.md`` as a
timing flake and stayed there for a while.

``_AutodimWorker`` had no guard at all (#309). ``_DrawingRenderWorker``
had one, but its comment said an escaping exception "kills the thread
silently" — the wrong reason for the right code, and the sort of comment
that gets a guard deleted as redundant. Both are fixed; this is what
stops the third one shipping without.

The rule
--------
The first statement of a ``run()`` body, after any docstring, is a
``try`` with at least one handler that names what it catches. First,
because a line of setup above it is outside it, and one line is all it
takes to abort.

A statement *after* the try is allowed, and both shipped workers have
one: a queued ``emit`` of the result. Emitting a queued signal does not
run any receiver on this thread, so it is not where a pipeline's
exception comes from — and requiring it inside the ``try`` would invite
the worse shape, an emit in both the body and the handler, which
double-reports whenever the first one fails partway.

``except Exception`` satisfies this rule and ``except BaseException`` is
better, because a ``SystemExit`` raised down in a pipeline still aborts
through the narrower one. This asserts the necessary property across the
package and does not force the stricter one. Both workers in this
seat's files use ``BaseException``. The embedded AI panel's worker was
removed before the public release (2026-09-26).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

UI = Path(__file__).parent.parent / 'kenforma' / 'ui'


def _is_qthread_subclass(node: ast.ClassDef) -> bool:
    """Whether ``node`` names ``QThread`` among its bases.

    By name, because that is all the source says, and it holds for the
    conditional form the package uses for a Qt-less import —
    ``class _Worker(QThread if _QT else object)``.
    """
    for base in node.bases:
        for sub in ast.walk(base):
            if isinstance(sub, ast.Name) and sub.id == 'QThread':
                return True
            if isinstance(sub, ast.Attribute) and sub.attr == 'QThread':
                return True
    return False


def _run_method(node: ast.ClassDef):
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and item.name == 'run':
            return item
    return None


def _body_after_docstring(fn) -> list:
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) \
            and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return body


def thread_bodies() -> list:
    """``(module, class, run)`` for every ``QThread`` in ``kenforma/ui``."""
    found = []
    for path in sorted(UI.rglob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and _is_qthread_subclass(node):
                found.append((path.name, node.name, _run_method(node)))
    return found


WORKERS = thread_bodies()
IDS = [f'{module}:{cls}' for module, cls, _ in WORKERS]


def test_the_package_has_thread_bodies_to_check():
    """A rule that matched nothing would pass for ever and guard
    nothing. Two workers ship today. The API-panel worker left with
    the embedded AI panel."""
    assert len(WORKERS) >= 2, [i for i in IDS]


@pytest.mark.parametrize('module,cls,run', WORKERS, ids=IDS)
def test_every_thread_body_defines_run(module, cls, run):
    assert run is not None, (
        f'{module}:{cls} subclasses QThread without a run() — Qt would '
        f'start it and do nothing')


@pytest.mark.parametrize('module,cls,run', WORKERS, ids=IDS)
def test_every_thread_body_is_wrapped(module, cls, run):
    """The whole point. An unguarded body aborts the process."""
    body = _body_after_docstring(run)
    assert body, f'{module}:{cls}.run() is empty'
    first = body[0]
    assert isinstance(first, ast.Try), (
        f'{module}:{cls}.run() starts with {type(first).__name__}, not a '
        f'try. An exception escaping a QThread run() aborts the process '
        f'(qFatal, exit 134) rather than failing the run — wrap the body '
        f'and turn the error into whatever result this worker emits.')
    assert first.handlers, (
        f'{module}:{cls}.run() has a try with no except, which catches '
        f'nothing')


@pytest.mark.parametrize('module,cls,run', WORKERS, ids=IDS)
def test_the_handler_names_what_it_catches(module, cls, run):
    """A bare ``except:`` catches the same things and says nothing about
    intent; every handler here should name a type."""
    body = _body_after_docstring(run)
    if not body or not isinstance(body[0], ast.Try):
        pytest.skip('covered by test_every_thread_body_is_wrapped')
    for handler in body[0].handlers:
        assert handler.type is not None, (
            f'{module}:{cls}.run() has a bare except')


def test_this_seats_own_workers_catch_baseexception():
    """The stricter form, for the two files this seat owns.

    ``except Exception`` still aborts on a ``SystemExit`` raised down in
    a pipeline. The rule above is what this file asserts of the package.
    """
    mine = {'suggest_dimensions_panel.py', 'drawing_preview.py'}
    checked = 0
    for module, cls, run in WORKERS:
        if module not in mine or run is None:
            continue
        body = _body_after_docstring(run)
        assert isinstance(body[0], ast.Try), f'{module}:{cls}'
        names = {n.id for h in body[0].handlers if h.type is not None
                 for n in ast.walk(h.type) if isinstance(n, ast.Name)}
        assert 'BaseException' in names, (
            f'{module}:{cls}.run() catches {sorted(names)}; a SystemExit '
            f'raised in the pipeline still aborts through that')
        checked += 1
    assert checked == len(mine), (
        f'expected a worker in each of {sorted(mine)}, checked {checked}')
