"""
tests/test_drawing_verb_noncallable_emit.py
===========================================
Pin DrawingVerb refusal of a non-None, non-callable edit emitter.

``tests/test_drawing_verb_descriptor_contract.py`` already covers the
``emit is None`` branch. A mutation of ``not callable(self.emit)`` to
``self.emit is None`` therefore survives. This module passes a string,
an int, and a plain object on construction, plus ``replace(...,
emit='not callable')``, so the callable check cannot be narrowed.

Action verbs with a non-callable emit are current-main policy outside
this gap and are not pinned here.

No catalog, GUI, or filesystem work. Messages are independent
literals, not production formatters.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from kenforma.drawing.commands import DrawingVerb


# Independent oracles — not the production f-strings. id='probe'
# matches the refusal fixtures.
EDIT_NEEDS_EMIT = "'probe' is an edit verb and needs emit."
BUCKET_REFUSAL = (
    "'probe' bucket 'invalid' is not one of "
    "('layout', 'annotate', 'tables', 'sheet', 'check_export')."
)


class _CallLog:
    """Records emit. Construction and replace must not invoke it."""

    def __init__(self):
        self.calls = []
        self.emit = self._emit

    def _emit(self, *args, **kwargs):
        self.calls.append(('emit', args, kwargs))
        return None


class _CallableEmit:
    """A class instance with ``__call__``, not a function or lambda."""

    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return None


def _edit_kwargs(emit, **overrides):
    kwargs = dict(
        id='probe',
        label='Probe',
        bucket='layout',
        tier='primary',
        emit=emit,
        kind='edit',
    )
    kwargs.update(overrides)
    return kwargs


@pytest.mark.parametrize(
    'emit',
    [
        pytest.param('not callable', id='string'),
        pytest.param(0, id='int-zero'),
        pytest.param(object(), id='plain-object'),
    ],
)
def test_construction_refuses_non_none_noncallable_emit(emit):
    kwargs = _edit_kwargs(emit)
    with pytest.raises(ValueError) as caught:
        DrawingVerb(**kwargs)
    assert type(caught.value) is ValueError
    assert str(caught.value) == EDIT_NEEDS_EMIT


def test_replace_refuses_noncallable_string_emit_without_mutating_or_running():
    log = _CallLog()
    original = DrawingVerb(**_edit_kwargs(log.emit))
    assert original.emit is log.emit
    assert log.calls == []
    with pytest.raises(ValueError) as caught:
        replace(original, emit='not callable')
    assert type(caught.value) is ValueError
    assert str(caught.value) == EDIT_NEEDS_EMIT
    assert original.emit is log.emit
    assert original.id == 'probe'
    assert original.label == 'Probe'
    assert original.bucket == 'layout'
    assert original.tier == 'primary'
    assert original.kind == 'edit'
    assert log.calls == []


def test_invalid_bucket_refuses_before_non_none_noncallable_emit():
    kwargs = _edit_kwargs('not callable', bucket='invalid')
    with pytest.raises(ValueError) as caught:
        DrawingVerb(**kwargs)
    assert type(caught.value) is ValueError
    assert str(caught.value) == BUCKET_REFUSAL


def test_callable_instance_accepted_without_invocation():
    emitter = _CallableEmit()
    verb = DrawingVerb(**_edit_kwargs(emitter))
    assert verb.emit is emitter
    assert verb.kind == 'edit'
    assert verb.bucket == 'layout'
    assert verb.tier == 'primary'
    assert emitter.calls == []


def test_lambda_emit_accepted_without_invocation():
    calls = []
    kwargs = _edit_kwargs(lambda *args, **kwargs: calls.append((args, kwargs)))
    emit = kwargs['emit']
    verb = DrawingVerb(**kwargs)
    assert verb.emit is emit
    assert verb.kind == 'edit'
    assert verb.bucket == 'layout'
    assert verb.tier == 'primary'
    assert calls == []
