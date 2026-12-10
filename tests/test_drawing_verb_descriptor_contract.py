"""
tests/test_drawing_verb_descriptor_contract.py
==============================================
DrawingVerb constructor diagnostics and no-execution behaviour.

``DrawingVerb`` is already shipped as a frozen dataclass whose
``__post_init__`` validates bucket, tier, kind, missing action runner,
and noncallable edit emitter in that order. Existing
``tests/test_drawing_commands.py`` checks only ``ValueError`` type for
invalid bucket/tier and missing action run. This module pins the
remaining constructor contract:

* valid edit and action descriptors keep caller metadata, callback
  references, and defaults as supplied, without invoking emit, run,
  or choices
* exact ``ValueError`` text for the five existing refusal branches
* first-refusal order when several fields are invalid
* ``dataclasses.replace`` revalidates without mutating the original or
  executing callbacks
* frozen-field assignment raises ``FrozenInstanceError``

No catalog, export, GUI, or filesystem work. Messages are independent
literals, not production formatters or ``str`` of the enum tuples.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from kenforma.drawing.commands import CallerField, DrawingVerb


# Independent oracles — not str(BUCKETS/TIERS/KINDS) and not the
# production f-strings. id='probe' matches the refusal fixtures.
BUCKET_REFUSAL = (
    "'probe' bucket 'invalid' is not one of "
    "('layout', 'annotate', 'tables', 'sheet', 'check_export')."
)
TIER_REFUSAL = (
    "'probe' tier 'invalid' is not one of "
    "('primary', 'overflow', 'palette', 'context', 'hide')."
)
KIND_REFUSAL = "'probe' kind 'invalid' is not one of ('edit', 'action')."
ACTION_NEEDS_RUN = "'probe' is an action verb and needs run."
EDIT_NEEDS_EMIT = "'probe' is an edit verb and needs emit."


class _CallLog:
    """Records emit / run / choices. Never touches a drawing or file.

    Bound methods are captured once on the instance so callback
    identity stays stable (``log.emit is log.emit``).
    """

    def __init__(self):
        self.calls = []
        self.emit = self._emit
        self.run = self._run
        self.choices = self._choices

    def _emit(self, *args, **kwargs):
        self.calls.append(('emit', args, kwargs))
        return None

    def _run(self, *args, **kwargs):
        self.calls.append(('run', args, kwargs))
        return None

    def _choices(self, drawing, chosen):
        self.calls.append(('choices', drawing, chosen))
        return ()


def _field(log, *, name='text', label='Text', required=False):
    return CallerField(
        name=name,
        label=label,
        required=required,
        choices=log.choices,
    )


def _edit_kwargs(log, **overrides):
    kwargs = dict(
        id='probe',
        label='Probe',
        bucket='layout',
        tier='primary',
        emit=log.emit,
        kind='edit',
        caller_fields=(_field(log),),
        tooltip='Probe tip',
    )
    kwargs.update(overrides)
    return kwargs


def _action_kwargs(log, **overrides):
    kwargs = dict(
        id='probe',
        label='Probe',
        bucket='check_export',
        tier='overflow',
        emit=log.emit,
        kind='action',
        run=log.run,
    )
    kwargs.update(overrides)
    return kwargs


def _assert_silent(log):
    assert log.calls == []


def _read_fields(verb):
    """Touch every descriptor field. Construction is not execution."""
    return (
        verb.id,
        verb.label,
        verb.bucket,
        verb.tier,
        verb.emit,
        verb.kind,
        verb.run,
        verb.caller_fields,
        verb.tooltip,
    )


def test_valid_edit_descriptor_keeps_supplied_fields_without_running():
    log = _CallLog()
    field = _field(log, name='note', label='Note text', required=False)
    verb = DrawingVerb(
        id='note',
        label='Note',
        bucket='annotate',
        tier='primary',
        emit=log.emit,
        caller_fields=(field,),
        tooltip='Write a sheet note',
    )
    assert verb.id == 'note'
    assert verb.label == 'Note'
    assert verb.bucket == 'annotate'
    assert verb.tier == 'primary'
    assert verb.emit is log.emit
    assert verb.kind == 'edit'
    assert verb.run is None
    assert verb.caller_fields == (field,)
    assert verb.caller_fields[0] is field
    assert verb.caller_fields[0].choices is log.choices
    assert verb.tooltip == 'Write a sheet note'
    _read_fields(verb)
    _ = field.name, field.label, field.required, field.choices
    _assert_silent(log)


def test_valid_action_descriptor_keeps_supplied_fields_without_running():
    log = _CallLog()
    verb = DrawingVerb(
        id='check',
        label='Check',
        bucket='check_export',
        tier='overflow',
        emit=log.emit,
        kind='action',
        run=log.run,
    )
    assert verb.id == 'check'
    assert verb.label == 'Check'
    assert verb.bucket == 'check_export'
    assert verb.tier == 'overflow'
    assert verb.emit is log.emit
    assert verb.kind == 'action'
    assert verb.run is log.run
    assert verb.caller_fields == ()
    assert verb.tooltip == ''
    _read_fields(verb)
    _assert_silent(log)


@pytest.mark.parametrize(
    'overrides, message',
    [
        pytest.param(
            {'bucket': 'invalid'},
            BUCKET_REFUSAL,
            id='invalid-bucket',
        ),
        pytest.param(
            {'tier': 'invalid'},
            TIER_REFUSAL,
            id='invalid-tier',
        ),
        pytest.param(
            {'kind': 'invalid'},
            KIND_REFUSAL,
            id='invalid-kind',
        ),
        pytest.param(
            {'kind': 'action'},
            ACTION_NEEDS_RUN,
            id='action-missing-run',
        ),
        pytest.param(
            {'emit': None},
            EDIT_NEEDS_EMIT,
            id='edit-noncallable-emit',
        ),
    ],
)
def test_descriptor_rejection_diagnostics(overrides, message):
    log = _CallLog()
    kwargs = _edit_kwargs(log, **overrides)
    with pytest.raises(ValueError) as caught:
        DrawingVerb(**kwargs)
    assert type(caught.value) is ValueError
    assert str(caught.value) == message
    _assert_silent(log)


def test_multiple_invalid_fields_refuse_bucket_first():
    log = _CallLog()
    kwargs = _edit_kwargs(
        log,
        bucket='invalid',
        tier='invalid',
        kind='invalid',
        emit=None,
        run=None,
    )
    with pytest.raises(ValueError) as caught:
        DrawingVerb(**kwargs)
    assert type(caught.value) is ValueError
    assert str(caught.value) == BUCKET_REFUSAL
    _assert_silent(log)


def test_action_missing_run_refuses_before_noncallable_emit():
    log = _CallLog()
    kwargs = _edit_kwargs(log, kind='action', emit=None, run=None)
    with pytest.raises(ValueError) as caught:
        DrawingVerb(**kwargs)
    assert type(caught.value) is ValueError
    assert str(caught.value) == ACTION_NEEDS_RUN
    _assert_silent(log)


def test_replace_succeeds_without_mutating_original_or_running():
    log = _CallLog()
    other = _CallLog()
    original = DrawingVerb(**_edit_kwargs(log))
    _assert_silent(log)
    updated = replace(original, tooltip='Other tip', tier='palette')
    assert original.tooltip == 'Probe tip'
    assert original.tier == 'primary'
    assert original.emit is log.emit
    assert original.kind == 'edit'
    assert original.run is None
    assert updated.tooltip == 'Other tip'
    assert updated.tier == 'palette'
    assert updated.id == original.id
    assert updated.label == original.label
    assert updated.bucket == original.bucket
    assert updated.emit is original.emit
    assert updated.kind == original.kind
    assert updated.run is original.run
    assert updated.caller_fields is original.caller_fields
    swapped = replace(original, emit=other.emit)
    assert original.emit is log.emit
    assert swapped.emit is other.emit
    _read_fields(original)
    _read_fields(updated)
    _read_fields(swapped)
    _assert_silent(log)
    _assert_silent(other)


def test_replace_action_metadata_without_running():
    log = _CallLog()
    original = DrawingVerb(**_action_kwargs(log))
    updated = replace(original, label='Export', tooltip='Write a sheet')
    assert original.label == 'Probe'
    assert original.tooltip == ''
    assert original.run is log.run
    assert original.emit is log.emit
    assert updated.label == 'Export'
    assert updated.tooltip == 'Write a sheet'
    assert updated.kind == 'action'
    assert updated.run is original.run
    assert updated.emit is original.emit
    _read_fields(original)
    _read_fields(updated)
    _assert_silent(log)


@pytest.mark.parametrize(
    'overrides, message',
    [
        pytest.param(
            {'bucket': 'invalid'},
            BUCKET_REFUSAL,
            id='replace-invalid-bucket',
        ),
        pytest.param(
            {'tier': 'invalid'},
            TIER_REFUSAL,
            id='replace-invalid-tier',
        ),
        pytest.param(
            {'kind': 'invalid'},
            KIND_REFUSAL,
            id='replace-invalid-kind',
        ),
        pytest.param(
            {'kind': 'action'},
            ACTION_NEEDS_RUN,
            id='replace-edit-to-action-without-run',
        ),
        pytest.param(
            {'emit': None},
            EDIT_NEEDS_EMIT,
            id='replace-noncallable-emit',
        ),
    ],
)
def test_replace_revalidates_edit_refusals(overrides, message):
    log = _CallLog()
    original = DrawingVerb(**_edit_kwargs(log))
    snapshot = _read_fields(original)
    with pytest.raises(ValueError) as caught:
        replace(original, **overrides)
    assert type(caught.value) is ValueError
    assert str(caught.value) == message
    assert _read_fields(original) == snapshot
    assert original.emit is log.emit
    _assert_silent(log)


def test_replace_cleared_action_run_refuses():
    log = _CallLog()
    original = DrawingVerb(**_action_kwargs(log))
    snapshot = _read_fields(original)
    with pytest.raises(ValueError) as caught:
        replace(original, run=None)
    assert type(caught.value) is ValueError
    assert str(caught.value) == ACTION_NEEDS_RUN
    assert _read_fields(original) == snapshot
    assert original.run is log.run
    _assert_silent(log)


def test_replace_multiple_invalid_fields_refuse_bucket_first():
    log = _CallLog()
    original = DrawingVerb(**_edit_kwargs(log))
    with pytest.raises(ValueError) as caught:
        replace(
            original,
            bucket='invalid',
            tier='invalid',
            kind='action',
            emit=None,
            run=None,
        )
    assert type(caught.value) is ValueError
    assert str(caught.value) == BUCKET_REFUSAL
    assert original.bucket == 'layout'
    assert original.tier == 'primary'
    assert original.kind == 'edit'
    assert original.emit is log.emit
    _assert_silent(log)


def test_frozen_field_assignment_raises_frozen_instance_error():
    log = _CallLog()
    verb = DrawingVerb(**_edit_kwargs(log))
    snapshot = _read_fields(verb)
    with pytest.raises(FrozenInstanceError) as caught:
        verb.label = 'Changed'
    assert type(caught.value) is FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        verb.bucket = 'annotate'
    with pytest.raises(FrozenInstanceError):
        verb.kind = 'action'
    with pytest.raises(FrozenInstanceError):
        verb.emit = log.run
    with pytest.raises(FrozenInstanceError):
        verb.run = log.run
    assert _read_fields(verb) == snapshot
    assert verb.emit is log.emit
    _assert_silent(log)
