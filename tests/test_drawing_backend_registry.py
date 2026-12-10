"""
tests/test_drawing_backend_registry.py
======================================
Every registered backend is swept.

The gap this closes
-------------------
Two files sweep drawings across backends, and both name the backends in
a hand-written literal:

  * ``tests/test_drawings_sweep.py::BACKENDS`` — QA's, the one that
    fails if any shipped ``.kendraw`` drops an annotation.
  * ``tests/test_drawing_export_skips.py::BACKENDS`` — QA's, the skip
    semantics parity suite.

Both read ``['svg', 'pdf']`` and both carry a comment saying TikZ joins
the list when it lands. A comment is not a gate. Register a third
backend in ``kenforma.drawing.backend._BACKENDS`` and forget to extend
those two literals, and the suite stays green while the new backend is
swept by nothing at all — which is precisely the silent-loss shape the
sweeps were written to catch, arriving one level up.

This is not hypothetical for the seat writing it: D5.7 registers
``'latex'``, and the drawings seat's own handoff note carries "add
'latex' to test_drawings_sweep.py::BACKENDS" as a to-do item in prose.
A to-do in a handoff note dies with the session. This file is that item
turned into a failing test, so the sweeps cannot be left behind.

Why the source is parsed rather than imported
---------------------------------------------
``test_drawings_sweep.py`` calls ``pytest.importorskip('OCC.Core')`` at
module level, so importing it from here would skip *this* module on any
machine without OpenCASCADE — which is every cloud runner, i.e. exactly
where this guard is most useful. Reading the ``BACKENDS`` assignment out
of the source with ``ast`` gets the literal without running the guard,
and fails loudly if the constant is renamed or stops being a literal.

**That literal is a contract, not an accident.** Reviewing this file,
the QA seat — which owns both swept modules — undertook to keep
``BACKENDS`` a module-level literal in each of them and to treat that
as part of their contract, coordinating rather than letting a computed
value be discovered here as a broken parse. Recorded in the file it
constrains rather than left in the pull request that agreed it, for the
same reason this file exists at all: a commitment in a thread dies with
the thread.

No marker: this needs neither OCC nor a display nor TeX. It is a
statement about two lists and a dict.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.drawing.backend import Backend, _BACKENDS, get_backend


TESTS_DIR = Path(__file__).parent

#: The sweep files whose ``BACKENDS`` literal must cover the registry,
#: and a one-line note on what each would stop watching if it fell
#: behind. Both belong to the QA seat; this guard is the drawings seat's
#: because the drawings seat is the one that registers backends.
SWEEP_FILES = {
    'test_drawings_sweep.py':
        'no shipped .kendraw would be checked for dropped annotations '
        'on the new backend',
    'test_drawing_export_skips.py':
        'the new backend would never be checked for skip-semantics '
        'parity with svg and pdf',
}


def _backends_literal(filename: str) -> list:
    """The ``BACKENDS = [...]`` literal from a test module's source.

    Parses rather than imports; see the module docstring. Raises rather
    than returning a default, because "the constant moved" and "the
    constant is short" must not look the same to this test.
    """
    path = TESTS_DIR / filename
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if 'BACKENDS' not in names:
            continue
        try:
            value = ast.literal_eval(node.value)
        except ValueError as exc:                       # pragma: no cover
            raise AssertionError(
                f'{filename}: BACKENDS is no longer a literal, so this '
                f'guard can no longer read it ({exc}). Either keep it a '
                f'literal list of backend names, or rewrite this test '
                f'against whatever replaced it.'
            ) from exc
        return list(value)
    raise AssertionError(
        f'{filename}: no module-level `BACKENDS = [...]` assignment. It '
        f'was renamed or removed; this guard needs updating with it, '
        f'rather than being deleted — see this module\'s docstring.'
    )


# ── The registry is the source of truth ───────────────────────────────────────

@pytest.mark.parametrize('filename', sorted(SWEEP_FILES))
def test_the_sweep_covers_every_registered_backend(filename):
    listed = _backends_literal(filename)
    missing = sorted(set(_BACKENDS) - set(listed))
    assert not missing, (
        f'{filename} sweeps {listed} but kenforma.drawing.backend '
        f'registers {sorted(_BACKENDS)}. Missing: {missing}. '
        f'Until it is added, {SWEEP_FILES[filename]}. Add the name to '
        f'that file\'s BACKENDS list in the same commit that registers '
        f'the backend.'
    )


@pytest.mark.parametrize('filename', sorted(SWEEP_FILES))
def test_the_sweep_lists_nothing_that_is_not_registered(filename):
    listed = _backends_literal(filename)
    unknown = sorted(set(listed) - set(_BACKENDS))
    assert not unknown, (
        f'{filename} sweeps {unknown}, which get_backend() does not '
        f'know about. A sweep entry with no backend behind it is a '
        f'test that cannot run: either register the backend or drop '
        f'the name.'
    )


# ── The registry itself ───────────────────────────────────────────────────────

def test_every_registered_name_builds_a_backend():
    for name in sorted(_BACKENDS):
        instance = get_backend(name)
        assert isinstance(instance, Backend), (
            f'get_backend({name!r}) returned a {type(instance).__name__}, '
            f'which is not a Backend. Backend.render is what gives every '
            f'backend the same per-annotation skip guard; a class outside '
            f'the hierarchy silently opts out of it.'
        )


def test_each_name_maps_to_a_distinct_class():
    classes = {name: type(get_backend(name)) for name in _BACKENDS}
    duplicates = {
        cls.__name__ for cls in classes.values()
        if list(classes.values()).count(cls) > 1
    }
    assert not duplicates, (
        f'Two backend names build the same class: {sorted(duplicates)} '
        f'({classes}). An alias is fine if it is deliberate — delete '
        f'this test and say why — but an accidental one means a sweep '
        f'that looks like it covers two formats and covers one.'
    )


def test_get_backend_rejects_an_unregistered_name():
    # The error message is a user's first encounter with the available
    # set, so it names it.
    #
    # The stand-in used to be 'dxf', which D6 registered — so the test
    # stopped testing anything and said so by failing, which is what a
    # guard like this is for. 'plotter' is not on any roadmap.
    with pytest.raises(ValueError) as exc:
        get_backend('plotter')
    message = str(exc.value)
    for name in _BACKENDS:
        assert name in message, (
            f'get_backend\'s error lists the available backends and left '
            f'out {name!r}: {message}'
        )
