"""Freeze-bar refusals and legacy empty payloads must not mutate state.

``Part.freeze`` / ``apply_freeze_table`` already refuse unknown names,
broken prefix features, and future/non-convertible table versions, and
they treat a missing payload as a no-op. Existing tests pin those paths
only by substring, or only on an unfrozen Part. This module pins the
already-shipped transactional contract on an *already frozen* Part:

* ``apply_freeze_table(None)``, ``{}``, and other falsy envelopes that
  ``_unwrap_table`` leaves empty do not thaw the bar or touch history
* future and currently rejected non-convertible versions raise the
  authored sentence and leave bar, cache, model, and history untouched
* ``freeze(None)``, an unknown name, and a broken freeze target reject
  without consuming undo or dropping the previous frozen state
* a valid explicit unfreeze table and a valid freeze each push one
  interactive undo; undo/redo restore the observable bar/table
* the same successful request under ``source_run`` adds no undo

No OCC. Cache identity is a WeakKey sentinel, not a shape copy.
``tests/test_part_freeze.py`` and ``tests/test_freeze_copy_isolation.py``
are unchanged. Duplicate freeze is *not* a no-op (it still pushes undo);
that existing behaviour is left alone.
"""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from kenforma.part import FeatureStatus, Material, Part
from kenforma.part._freeze import _FROZEN_SOLIDS
from kenforma.part.active import source_run
from kenforma.part.feature_names import FeatureNameError
from kenforma.units import UnitSystem, degree, mm


# Independent oracles — not imported from kenforma.part._freeze.
_RESOLVABLE = "'Pad' (extrude), 'Fillet3' (fillet)"
NONE_REFUSAL = (
    'Feature name None was not found. '
    f'Names that resolve: {_RESOLVABLE}.'
)
# Unknown names go FeatureNameError(str(KeyError(...))), so the
# visible diagnostic is the KeyError rendering of the authored sentence.
UNKNOWN_REFUSAL = (
    '"Feature name \'NoSuchFeature\' was not found. '
    f'Names that resolve: {_RESOLVABLE}."'
)
BROKEN_REFUSAL = "Cannot freeze after 'Fillet3': feature 'Pad' is broken."
PAD_TABLE = {'version': 1, 'after': 'Pad'}
FILLET_TABLE = {'version': 1, 'after': 'Fillet3'}
SEEDED_PREFIX = 'seeded-prefix'


def _bad_version_message(got):
    return f'Freeze table version {got!r} is not supported (expected 1).'


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _boxed():
    """Pad + Fillet3, the named fixture the refusal sentences mention."""
    part = _part()
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='Pad_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(profile, depth=10.0 * mm, name='Pad')
    part.fillet(
        part.named_face('Pad.top'),
        radius=1.0 * mm,
        name='Fillet3',
    )
    return part


def _seeded_frozen(*, broken=False):
    """Frozen on Pad, with undo *and* redo, plus a cache sentinel.

    Two successful freezes then one undo parks the bar on Pad and leaves
    the Fillet3 freeze on redo. The cache entry is a dummy 3-tuple so
    refusals can assert identity without copying OCC handles. Status of
    Pad is flipped only for the broken-target case, and only after the
    bar is already live.
    """
    part = _boxed()
    part.freeze(after='Pad')
    part.freeze(after='Fillet3')
    assert part.undo() is True
    assert part.freeze_after == 'Pad'
    assert part.undo_history != ()
    assert part.redo_history != ()
    if broken:
        part.get_feature('Pad').status = FeatureStatus.ERROR
    sentinel = object()
    through = part._freeze_through_index()
    assert through is not None
    _FROZEN_SOLIDS[part] = (through, SEEDED_PREFIX, sentinel)
    return part


def _params_picture(node):
    """Scalar values plus identity of non-scalars (Sketch, planes).

    Sketch.__eq__ is not value equality; storing object ids avoids
    deepcopying handles and does not go through that operator.
    """
    items = []
    for key, value in node.params.items():
        if value is None or type(value) in (bool, int, float, str):
            items.append((key, value))
        else:
            items.append((key, type(value).__name__, id(value)))
    return tuple(items)


def _scalar_params(node):
    return tuple(
        (key, value)
        for key, value in node.params.items()
        if value is None or type(value) in (bool, int, float, str)
    )


def _scalars_from_picture(rows):
    return tuple(
        tuple(item for item in row if len(item) == 2)
        for row in rows
    )


def _picture(part):
    """Bar, table, features, cache-visible entry, and both history stacks.

    Reads ``_FROZEN_SOLIDS`` directly. ``_frozen_solid`` / ``_copy_frozen_solid``
    can drop a mismatched sentinel, so they are not used as snapshotters.
    """
    features = tuple(part.features)
    entry = _FROZEN_SOLIDS.get(part)
    if entry is None:
        cache = None
    else:
        through, prefix_hash, solid = entry
        cache = (through, prefix_hash, id(solid), solid)
    return {
        'after': part.freeze_after,
        'table': part.freeze_table(),
        'ready': part._frozen_geometry_ready,
        'n': part.n_features,
        'list_id': id(part._features),
        'ids': tuple(id(node) for node in features),
        'order': tuple((node.name, node.kind) for node in features),
        'statuses': tuple(node.status for node in features),
        'params': tuple(_params_picture(node) for node in features),
        'param_ids': tuple(id(node.params) for node in features),
        'cache': cache,
        'in_cache': part in _FROZEN_SOLIDS,
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_ids': tuple(id(snap) for snap in part._undo_stack),
        'redo_ids': tuple(id(snap) for snap in part._redo_stack),
        'undo_list_id': id(part._undo_stack),
        'redo_list_id': id(part._redo_stack),
    }


def _assert_picture(part, before):
    after = _picture(part)
    assert after['after'] == before['after']
    assert after['table'] == before['table']
    assert after['ready'] is before['ready']
    assert after['n'] == before['n']
    assert after['list_id'] == before['list_id']
    assert after['ids'] == before['ids']
    assert after['order'] == before['order']
    assert after['statuses'] == before['statuses']
    assert after['params'] == before['params']
    assert after['param_ids'] == before['param_ids']
    assert after['cache'] == before['cache']
    assert after['in_cache'] is before['in_cache']
    if before['cache'] is not None:
        assert _FROZEN_SOLIDS[part][2] is before['cache'][3]
    assert after['undo'] == before['undo']
    assert after['redo'] == before['redo']
    assert after['can_undo'] is before['can_undo']
    assert after['can_redo'] is before['can_redo']
    assert after['undo_ids'] == before['undo_ids']
    assert after['redo_ids'] == before['redo_ids']
    assert after['undo_list_id'] == before['undo_list_id']
    assert after['redo_list_id'] == before['redo_list_id']


@contextmanager
def _forbid_history_and_cache_writes(part):
    """Fail if a no-op or refusal reaches undo or cache invalidation."""
    original_push = part._push_undo
    original_invalidate = part._invalidate_frozen_cache

    def _push():
        raise AssertionError(
            'freeze refusal/no-op must not push interactive undo')

    def _invalidate():
        raise AssertionError(
            'freeze refusal/no-op must not invalidate the frozen cache')

    part._push_undo = _push
    part._invalidate_frozen_cache = _invalidate
    try:
        yield
    finally:
        part._push_undo = original_push
        part._invalidate_frozen_cache = original_invalidate


def _assert_seeded_bar(part, *, after='Pad', broken=False):
    assert part.freeze_after == after
    assert part.freeze_table() == {'version': 1, 'after': after}
    assert part._frozen_geometry_ready is True
    pad = part.get_feature('Pad')
    fillet = part.get_feature('Fillet3')
    assert pad.name == 'Pad'
    assert fillet.name == 'Fillet3'
    if broken:
        assert pad.status is FeatureStatus.ERROR
    else:
        assert pad.status is FeatureStatus.PENDING


class TestMissingPayloadPreservesActiveBar:
    @pytest.mark.parametrize(
        'payload',
        [
            pytest.param(None, id='none'),
            pytest.param({}, id='empty-dict'),
            # _unwrap_table passes a non-dict through; falsy stays a no-op.
            # {'freeze': {}} is *not* empty: nested has no version/after/
            # states/inserts, so unwrap returns the outer dict and the
            # loader treats it as an explicit unfreeze.
            pytest.param([], id='empty-non-dict'),
        ],
    )
    def test_missing_payload_preserves_active_bar_and_history(self, payload):
        part = _seeded_frozen()
        before = _picture(part)
        _assert_seeded_bar(part)
        with _forbid_history_and_cache_writes(part):
            part.apply_freeze_table(payload)
        _assert_picture(part, before)
        _assert_seeded_bar(part)
        assert part.freeze_after == 'Pad'
        assert part.freeze_table() == PAD_TABLE
        assert part.undo_history == before['undo']
        assert part.redo_history == before['redo']


class TestBadVersionPreservesActiveState:
    @pytest.mark.parametrize(
        'payload, got',
        [
            pytest.param(
                {'version': 2, 'after': 'Fillet3'}, 2, id='int-2'),
            pytest.param(
                {'version': 99, 'after': 'Fillet3'}, 99, id='int-99'),
            pytest.param(
                {'version': '2', 'after': 'Fillet3'}, '2', id='str-2'),
            pytest.param(
                {'version': 2.0, 'after': 'Fillet3'}, 2.0, id='float-2'),
            pytest.param(
                {'version': 'two', 'after': 'Fillet3'}, 'two',
                id='nonconvertible-str'),
            pytest.param(
                {'version': [], 'after': 'Fillet3'}, [],
                id='nonconvertible-list'),
            pytest.param(
                {'version': {}, 'after': 'Fillet3'}, {},
                id='nonconvertible-dict'),
            pytest.param(
                {'version': 1 + 2j, 'after': 'Fillet3'}, 1 + 2j,
                id='nonconvertible-complex'),
            pytest.param(
                {'freeze': {'version': 2, 'after': 'Fillet3'}}, 2,
                id='wrapped-int-2'),
            pytest.param(
                {'freeze_format': 2, 'freeze_after': 'Fillet3'}, 2,
                id='legacy-format-key'),
        ],
    )
    def test_bad_version_exact_message_preserves_active_state(
            self, payload, got):
        part = _seeded_frozen()
        before = _picture(part)
        _assert_seeded_bar(part)
        with _forbid_history_and_cache_writes(part):
            with pytest.raises(ValueError) as caught:
                part.apply_freeze_table(payload)
        assert type(caught.value) is ValueError
        assert str(caught.value) == _bad_version_message(got)
        _assert_picture(part, before)
        _assert_seeded_bar(part)
        assert part.freeze_after == 'Pad'
        assert part.freeze_table() == PAD_TABLE


class TestUnknownNoneBrokenFreezeIsTransactional:
    @pytest.mark.parametrize(
        'case',
        [
            pytest.param('none', id='freeze-none'),
            pytest.param('unknown', id='unknown-name'),
            pytest.param('broken', id='broken-prefix'),
        ],
    )
    def test_unknown_none_broken_freeze_is_transactional(self, case):
        part = _seeded_frozen(broken=(case == 'broken'))
        before = _picture(part)
        _assert_seeded_bar(part, broken=(case == 'broken'))

        if case == 'none':
            exc_type = FeatureNameError
            message = NONE_REFUSAL
        elif case == 'unknown':
            exc_type = FeatureNameError
            message = UNKNOWN_REFUSAL
        else:
            exc_type = ValueError
            message = BROKEN_REFUSAL

        with _forbid_history_and_cache_writes(part):
            with pytest.raises(exc_type) as caught:
                if case == 'none':
                    part.freeze(None)
                elif case == 'unknown':
                    part.freeze(after='NoSuchFeature')
                else:
                    part.freeze(after='Fillet3')
        assert type(caught.value) is exc_type
        assert str(caught.value) == message
        _assert_picture(part, before)
        _assert_seeded_bar(part, broken=(case == 'broken'))
        assert part.freeze_after == 'Pad'
        assert part.freeze_table() == PAD_TABLE
        pad = part.get_feature('Pad')
        fillet = part.get_feature('Fillet3')
        assert pad is part.features[before['order'].index(('Pad', 'extrude'))]
        assert fillet is part.features[
            before['order'].index(('Fillet3', 'fillet'))]
        if case == 'broken':
            assert pad.status is FeatureStatus.ERROR
        else:
            assert pad.status is FeatureStatus.PENDING
        assert fillet.status is FeatureStatus.PENDING


class TestExplicitUnfreezeAndFreezeUndoRedo:
    @pytest.mark.parametrize(
        'payload',
        [
            pytest.param({'version': 1}, id='version-only'),
            pytest.param(
                {'version': 1, 'after': None}, id='version-after-none'),
            pytest.param(
                {'freeze': {'version': 1}}, id='wrapped-version-only'),
        ],
    )
    def test_explicit_unfreeze_undo_redo(self, payload):
        part = _seeded_frozen()
        before = _picture(part)
        _assert_seeded_bar(part)

        part.apply_freeze_table(payload)

        assert part.freeze_after is None
        assert part.freeze_table() == {}
        assert part._frozen_geometry_ready is False
        assert part not in _FROZEN_SOLIDS
        assert part.undo_history == before['undo'] + (None,)
        assert part.redo_history == ()
        assert part.can_undo is True
        assert part.can_redo is False
        assert part.n_features == before['n']
        assert tuple(id(n) for n in part.features) == before['ids']
        assert tuple((n.name, n.kind) for n in part.features) == before['order']
        assert tuple(n.status for n in part.features) == before['statuses']
        assert tuple(_params_picture(n) for n in part.features) == before['params']
        assert tuple(id(n.params) for n in part.features) == before['param_ids']

        assert part.undo() is True
        assert part.freeze_after == 'Pad'
        assert part.freeze_table() == PAD_TABLE
        assert part._frozen_geometry_ready is True
        assert part.undo_history == before['undo']
        assert part.redo_history == (None,)
        assert tuple((n.name, n.kind) for n in part.features) == before['order']
        assert tuple(n.status for n in part.features) == before['statuses']
        assert tuple(_scalar_params(n) for n in part.features) == (
            _scalars_from_picture(before['params']))

        assert part.redo() is True
        assert part.freeze_after is None
        assert part.freeze_table() == {}
        assert part._frozen_geometry_ready is False
        assert part.undo_history == before['undo'] + (None,)
        assert part.redo_history == ()

    @pytest.mark.parametrize(
        'request_freeze',
        [
            pytest.param('_freeze_method', id='freeze-method'),
            pytest.param('_apply_table', id='apply-table'),
            pytest.param('_wrapped_table', id='wrapped-table'),
        ],
    )
    def test_valid_freeze_undo_redo(self, request_freeze):
        part = _seeded_frozen()
        before = _picture(part)
        _assert_seeded_bar(part)

        if request_freeze == '_freeze_method':
            part.freeze(after='Fillet3')
        elif request_freeze == '_apply_table':
            part.apply_freeze_table({'version': 1, 'after': 'Fillet3'})
        else:
            part.apply_freeze_table(
                {'freeze': {'version': 1, 'after': 'Fillet3'}})

        assert part.freeze_after == 'Fillet3'
        assert part.freeze_table() == FILLET_TABLE
        assert part._frozen_geometry_ready is True
        assert part.undo_history == before['undo'] + (None,)
        assert part.redo_history == ()
        assert part.can_undo is True
        assert part.can_redo is False
        assert tuple(id(n) for n in part.features) == before['ids']
        assert tuple((n.name, n.kind) for n in part.features) == before['order']
        assert tuple(_params_picture(n) for n in part.features) == before['params']

        assert part.undo() is True
        assert part.freeze_after == 'Pad'
        assert part.freeze_table() == PAD_TABLE
        assert part.undo_history == before['undo']
        assert part.redo_history == (None,)
        assert tuple((n.name, n.kind) for n in part.features) == before['order']
        assert tuple(_scalar_params(n) for n in part.features) == (
            _scalars_from_picture(before['params']))

        assert part.redo() is True
        assert part.freeze_after == 'Fillet3'
        assert part.freeze_table() == FILLET_TABLE
        assert part.undo_history == before['undo'] + (None,)
        assert part.redo_history == ()

    def test_unfreeze_when_already_clear_is_still_noop(self):
        part = _boxed()
        before = _picture(part)
        assert part.freeze_after is None
        with _forbid_history_and_cache_writes(part):
            part.unfreeze()
        _assert_picture(part, before)
        assert part.freeze_after is None
        assert part.freeze_table() == {}


class TestSourceRunSuccessAddsNoInteractiveHistory:
    @pytest.mark.parametrize(
        'action',
        [
            pytest.param('freeze', id='freeze-method'),
            pytest.param('apply_freeze', id='apply-freeze-table'),
            pytest.param('unfreeze', id='unfreeze-method'),
            pytest.param('apply_unfreeze', id='apply-unfreeze-table'),
        ],
    )
    def test_source_run_success_adds_no_interactive_history(self, action):
        part = _seeded_frozen()
        before = _picture(part)
        _assert_seeded_bar(part)

        with source_run():
            if action == 'freeze':
                part.freeze(after='Fillet3')
            elif action == 'apply_freeze':
                part.apply_freeze_table(
                    {'version': 1, 'after': 'Fillet3'})
            elif action == 'unfreeze':
                part.unfreeze()
            else:
                part.apply_freeze_table({'version': 1})

        assert part.undo_history == before['undo']
        assert part.redo_history == before['redo']
        assert part.can_undo is before['can_undo']
        assert part.can_redo is before['can_redo']
        assert tuple(id(snap) for snap in part._undo_stack) == before['undo_ids']
        assert tuple(id(snap) for snap in part._redo_stack) == before['redo_ids']
        assert tuple((n.name, n.kind) for n in part.features) == before['order']
        assert tuple(_params_picture(n) for n in part.features) == before['params']
        assert tuple(n.status for n in part.features) == before['statuses']

        if action in ('freeze', 'apply_freeze'):
            assert part.freeze_after == 'Fillet3'
            assert part.freeze_table() == FILLET_TABLE
            assert part._frozen_geometry_ready is True
        else:
            assert part.freeze_after is None
            assert part.freeze_table() == {}
            assert part._frozen_geometry_ready is False
            assert part not in _FROZEN_SOLIDS
