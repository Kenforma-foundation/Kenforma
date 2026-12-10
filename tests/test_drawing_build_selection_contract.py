"""
tests/test_drawing_build_selection_contract.py
==============================================
Direct contracts for ``kenforma.drawing.commands.build``.

``build`` is the drawing-verb execution gate: it compiles source as
``'<kendraw>'``, execs it in a fresh ``{'__name__': '__main__'}``
namespace, and selects a ``Drawing``. Preferred names are
``__drawing__``, then ``d``, then ``drawing``. Otherwise exactly one
fallback ``Drawing`` value is accepted. Missing or ambiguous fallback
raises ``LookupError('the .kendraw did not build a Drawing')``.

This is not a sandbox. A source that calls ``export`` or ``release``
would run those too; the fixtures here do not.

Existing coverage is adjacent, not this gateway:

* ``tests/test_drawing_commands.py`` runs happy emitted sources through
  ``build``. Its fixture loader at the bottom of that file duplicates a
  similar lookup and is not these edge cases.
* ``tests/test_drawing_loader.py`` pins ``_locate_drawing``.
* ``tests/test_runner_drawing.py`` pins runner delegation and ambiguity.

Those are different entry points. This module calls the production
``build`` with small source strings that construct real ``Drawing``
objects. No fake Drawing, monkeypatched selector, test-local
reimplementation, or helper imported from another test module.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.commands import build


# Independent oracle — not imported from kenforma.drawing.commands.
NO_DRAWING = 'the .kendraw did not build a Drawing'

_IMPORTS = (
    'from kenforma.drawing import Drawing, Sheet, DrawingMetadata\n'
    '\n'
)

A4_MM = (Sheet.A4().width_mm, Sheet.A4().height_mm)
B_MM = (Sheet.B().width_mm, Sheet.B().height_mm)
C_MM = (Sheet.C().width_mm, Sheet.C().height_mm)

MARK_DUNDER = 'preferred-dunder'
MARK_D = 'preferred-d'
MARK_DRAWING = 'preferred-drawing'
MARK_FALLBACK = 'sole-fallback'
MARK_FIRST_CALL = 'previous-call'
MARK_FRESH_MAIN = 'fresh-main'
MARK_STALE = 'stale-or-not-main'


def _bind(name: str, *, factory: str, mark: str) -> str:
    """Source that constructs a real Drawing and stamps an identity mark."""
    return (
        f'{name} = Drawing(\n'
        f'    sheet=Sheet.{factory}(),\n'
        f'    metadata=DrawingMetadata(title={mark!r}),\n'
        f')\n'
        f'{name}.selection_mark = {mark!r}\n'
    )


def _assert_selected(drawing, *, mark: str, size_mm: tuple[float, float]) -> None:
    assert type(drawing) is Drawing
    assert drawing.selection_mark == mark
    assert drawing.metadata.title == mark
    assert (drawing.sheet.width_mm, drawing.sheet.height_mm) == size_mm


def _assert_unchanged_source(source: str, call):
    original = source
    original_bytes = source.encode('utf-8')
    try:
        return call(source)
    finally:
        assert source == original
        assert source.encode('utf-8') == original_bytes


def _lookup_error(source: str):
    original = source
    original_bytes = source.encode('utf-8')
    with pytest.raises(LookupError) as caught:
        build(source)
    assert source == original
    assert source.encode('utf-8') == original_bytes
    assert type(caught.value) is LookupError
    assert caught.value.args == (NO_DRAWING,)
    return caught.value


# ── Preferred-name fallthrough ───────────────────────────────────────────────

WRONG_TYPED_DUNDER_VALID_D = (
    _IMPORTS
    + "__drawing__ = 'not-a-drawing'\n"
    + _bind('d', factory='B', mark=MARK_D)
)

WRONG_TYPED_DUNDER_AND_D_VALID_DRAWING = (
    _IMPORTS
    + "__drawing__ = ('still', 'not', 'a', 'Drawing')\n"
    + 'd = 7\n'
    + _bind('drawing', factory='A4', mark=MARK_DRAWING)
)


def test_build_wrong_typed_priority_falls_through():
    """Wrong-typed preferred names do not mask a later actual Drawing."""
    from_d = _assert_unchanged_source(WRONG_TYPED_DUNDER_VALID_D, build)
    _assert_selected(from_d, mark=MARK_D, size_mm=B_MM)

    from_drawing = _assert_unchanged_source(
        WRONG_TYPED_DUNDER_AND_D_VALID_DRAWING, build,
    )
    _assert_selected(from_drawing, mark=MARK_DRAWING, size_mm=A4_MM)


# ── Competing preferred names ────────────────────────────────────────────────

COMPETING_ALL_THREE = (
    _IMPORTS
    + _bind('__drawing__', factory='A4', mark=MARK_DUNDER)
    + _bind('d', factory='B', mark=MARK_D)
    + _bind('drawing', factory='C', mark=MARK_DRAWING)
)

COMPETING_D_BEATS_DRAWING = (
    _IMPORTS
    + _bind('d', factory='B', mark=MARK_D)
    + _bind('drawing', factory='C', mark=MARK_DRAWING)
)


def test_build_competing_preferred_drawings():
    """Actual ``__drawing__`` beats ``d``/``drawing``; ``d`` beats ``drawing``."""
    dunder_wins = _assert_unchanged_source(COMPETING_ALL_THREE, build)
    _assert_selected(dunder_wins, mark=MARK_DUNDER, size_mm=A4_MM)

    d_wins = _assert_unchanged_source(COMPETING_D_BEATS_DRAWING, build)
    _assert_selected(d_wins, mark=MARK_D, size_mm=B_MM)


# ── Single ordinary-name fallback ────────────────────────────────────────────

SINGLE_FALLBACK = (
    _IMPORTS
    + "label = 'not-a-drawing'\n"
    + _bind('named_sheet', factory='A4', mark=MARK_FALLBACK)
)


def test_build_single_fallback():
    """A sole Drawing bound under an ordinary other name is the fallback."""
    found = _assert_unchanged_source(SINGLE_FALLBACK, build)
    _assert_selected(found, mark=MARK_FALLBACK, size_mm=A4_MM)


# ── Absent / distinct-ambiguous LookupError ──────────────────────────────────

ABSENT_SOURCE = (
    "x = 1\n"
    "y = 'hello'\n"
)

TWO_DISTINCT_FALLBACKS = (
    _IMPORTS
    + _bind('first', factory='A4', mark='fallback-first')
    + _bind('second', factory='B', mark='fallback-second')
)

WRONG_TYPED_PREFERRED_ONLY = (
    _IMPORTS
    + "__drawing__ = 'not-a-drawing'\n"
    + 'd = 3\n'
    + "drawing = ('still', 'wrong')\n"
    + 'sheet = Sheet.A4()\n'
)


def test_build_absent_and_distinct_ambiguous_exact_lookup_error():
    """No Drawing, two distinct fallbacks, and wrong-typed preferred names."""
    _lookup_error(ABSENT_SOURCE)
    _lookup_error(TWO_DISTINCT_FALLBACKS)
    _lookup_error(WRONG_TYPED_PREFERRED_ONLY)


# ── Fresh namespace / __name__ == '__main__' ─────────────────────────────────

FIRST_CALL_SOURCE = (
    _IMPORTS
    + "marker = 'from-first-call'\n"
    + _bind('previous', factory='B', mark=MARK_FIRST_CALL)
    + 'd = previous\n'
)

SECOND_CALL_SOURCE = f'''\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata
assert __name__ == '__main__'
if __name__ == '__main__' and 'previous' not in globals() and 'marker' not in globals():
    d = Drawing(
        sheet=Sheet.A4(),
        metadata=DrawingMetadata(title={MARK_FRESH_MAIN!r}),
    )
    d.selection_mark = {MARK_FRESH_MAIN!r}
else:
    d = Drawing(
        sheet=Sheet.B(),
        metadata=DrawingMetadata(title={MARK_STALE!r}),
    )
    d.selection_mark = {MARK_STALE!r}
'''


def test_build_namespace_is_fresh_and_main():
    """Consecutive builds do not share a namespace; ``__name__`` is ``__main__``."""
    first = _assert_unchanged_source(FIRST_CALL_SOURCE, build)
    _assert_selected(first, mark=MARK_FIRST_CALL, size_mm=B_MM)

    second = _assert_unchanged_source(SECOND_CALL_SOURCE, build)
    _assert_selected(second, mark=MARK_FRESH_MAIN, size_mm=A4_MM)
    assert second is not first
    assert first.selection_mark == MARK_FIRST_CALL


# ── Compile / runtime errors stay unwrapped ──────────────────────────────────

MALFORMED_SOURCE = 'def broke(:\n'
RUNTIME_SOURCE = "raise RuntimeError('build sentinel')\n"


def test_build_compile_and_runtime_errors_propagate():
    """SyntaxError and RuntimeError are not rewritten as 'no Drawing'."""
    original = MALFORMED_SOURCE
    original_bytes = MALFORMED_SOURCE.encode('utf-8')
    try:
        build(MALFORMED_SOURCE)
    except LookupError:
        pytest.fail('malformed source was misreported as no Drawing')
    except SyntaxError as exc:
        assert type(exc) is SyntaxError
        assert exc.filename == '<kendraw>'
    else:
        pytest.fail('malformed source did not raise SyntaxError')
    assert MALFORMED_SOURCE == original
    assert MALFORMED_SOURCE.encode('utf-8') == original_bytes

    original = RUNTIME_SOURCE
    original_bytes = RUNTIME_SOURCE.encode('utf-8')
    try:
        build(RUNTIME_SOURCE)
    except LookupError:
        pytest.fail('runtime error was misreported as no Drawing')
    except RuntimeError as exc:
        assert type(exc) is RuntimeError
        assert exc.args == ('build sentinel',)
    else:
        pytest.fail('runtime source did not raise RuntimeError')
    assert RUNTIME_SOURCE == original
    assert RUNTIME_SOURCE.encode('utf-8') == original_bytes
