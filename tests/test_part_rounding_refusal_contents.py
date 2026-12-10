"""
tests/test_part_rounding_refusal_contents.py
============================================
A rejected rounding request must not mutate existing node contents
or the face-alias store.

``tests/test_part_fillet_validation_contract.py`` already pins
feature identities, ``(name, kind)``, history IDs/labels, and
counters. It does not copy ``params`` / ``suppressed`` / ``status``
or the alias maps. If an existing node is edited in place, that
reference-based lookup still passes. This module is the residual
observation: detached scalars and containers, including a nonempty
``Box.depth_si``, suppressed/status values, and active/inactive
aliases.

Representative early and late refusals only — not another copy of
the whole diagnostic matrix. No OCC. Topology lives in
``test_part_fillet_chamfer_vertex_occ.py``.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.part.feature_names import next_auto_name
from kenforma.units import UnitSystem, degree, mm


# Independent oracles — not imported from kenforma.part._fillet_parity.
CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE = (
    'Part.chamfer_vertex: distances must be positive.'
)
FULL_ROUND_GOT_NONE = (
    'Part.fillet_full_round requires a NamedFace or an identifier '
    'string, got NoneType.'
)
FACE_FILLET_NEEDS_FACES = (
    'Part.fillet_faces needs a named face or a non-empty list of '
    'named faces.'
)
MALFORMED_VERTEX = (
    "Not a vertex identifier: 'not_a_vertex'. Expected "
    "'<face>.vertex_<N>', e.g. 'Box.top.vertex_0'."
)
UNKNOWN_FACE = 'NoSuch'
NEG_INF_MM_TEXT = '-inf mm'
FACE_FILLET_NEG_INF_RADIUS = (
    'Part.fillet_faces(r=...) must be positive, got -inf mm.'
)
SEEDED_REDO = 'seeded-redo'
PARKED_ALIAS = 'ParkedFace'
PARKED_IDENTIFIER = 'Pin.top'


def _boxed():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='parity',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 40 * mm),
            (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(box_sk, depth=40 * mm, name='Box')
    part.named_face('Box.top').rename('MountFace')

    @part.sketch(part.XY_plane, name='pin_sk')
    def pin_sk(sk):
        sk.polyline([
            (50 * mm, 0 * mm),
            (60 * mm, 0 * mm),
            (60 * mm, 10 * mm),
            (50 * mm, 10 * mm),
        ])
        return sk

    part.extrude(pin_sk, depth=10 * mm, name='Pin')
    part.named_face('Pin.top').rename(PARKED_ALIAS)
    # String suppress parks the Pin alias without pushing undo.
    part.suppress('Pin')
    _plant_redo(part)
    # Warm legitimate lazy registry lookups before the baseline so a
    # later cache publication is not confused with authoring mutation.
    part.named_face('Box.top')
    part.named_face('Box.bottom')
    part.named_face('Box.side_0')
    part.named_face('Box.side_2')
    part.named_face('MountFace')
    part.named_faces()
    part.aliases()
    dict(getattr(part, '_inactive_face_aliases', {}) or {})
    return part


def _plant_redo(part):
    """Leave a real redo entry a refused rounding must not clear."""
    names_before = tuple(node.name for node in part.features)
    with part.undo_group(SEEDED_REDO):
        part.chamfer_vertex(
            'Box.top.vertex_0', 2 * mm, 3 * mm, 4 * mm)
    assert tuple(node.name for node in part.features) != names_before
    assert part.undo() is True
    assert tuple(node.name for node in part.features) == names_before
    assert part.redo_history == (SEEDED_REDO,)
    assert part.can_redo is True
    assert len(part._redo_stack) == 1
    assert part._undo_stack
    return part


@pytest.fixture
def boxed():
    return _boxed()


def _detach_box_params(params):
    """Known Box scalars/containers. Never the live params mapping."""
    depth_si = params['depth_si']
    return {
        'sketch': params['sketch'],
        'depth_si': float(depth_si),
        'direction': params['direction'],
        'symmetric': bool(params['symmetric']),
        'up_to': params['up_to'],
        'draft_si': params['draft_si'],
        'draft_dir': params['draft_dir'],
        'thin': bool(params['thin']),
        'thickness_si': params['thickness_si'],
        'thin_dir': params['thin_dir'],
    }


def _counters_copy(counters):
    """Independent mapping copy. Do not store the live snapshot dict."""
    return dict(counters or {})


def _snap_contents(snap):
    """Copied snapshot counters. Not an alias of the live dict."""
    if not isinstance(snap, dict):
        return snap
    return {
        'counters': _counters_copy(snap.get('counters')),
    }


def _contents_snapshot(part):
    """Detached projection of existing nodes and the alias store."""
    features = tuple(part.features)
    names = tuple(node.name for node in features)
    box = part.get_feature('Box')
    sketch = part.get_feature('box_sk')
    pin = part.get_feature('Pin')
    assert box is not None
    assert sketch is not None
    assert pin is not None
    assert box.kind == 'extrude'
    assert sketch.kind == 'sketch'
    assert pin.kind == 'extrude'
    assert 'depth_si' in box.params
    assert box.params['depth_si'] is not None
    box_params = _detach_box_params(box.params)
    assert box_params['depth_si'] == pytest.approx(0.04)
    assert box_params['depth_si'] != 0.0
    assert box_params['sketch'] == 'box_sk'
    assert hasattr(box, 'suppressed')
    assert hasattr(box, 'status')
    assert hasattr(sketch, 'suppressed')
    assert hasattr(sketch, 'status')
    aliases = dict(part.aliases())
    inactive_live = getattr(part, '_inactive_face_aliases', {}) or {}
    inactive = dict(inactive_live)
    assert 'MountFace' in aliases
    assert aliases['MountFace'] == 'Box.top'
    assert PARKED_ALIAS in inactive
    assert inactive[PARKED_ALIAS] == PARKED_IDENTIFIER
    canonical = part.named_face('MountFace').identifier
    assert canonical == 'Box.top'
    statuses = tuple(node.status.value for node in features)
    suppressed = tuple(bool(node.suppressed) for node in features)
    assert statuses == ('pending', 'pending', 'pending', 'pending')
    assert suppressed == (False, False, False, True)
    undo = tuple(part._undo_stack)
    redo = tuple(part._redo_stack)
    undo_labels = part.undo_history
    redo_labels = part.redo_history
    counters = dict(part._counters)
    return {
        'n': part.n_features,
        'ids': tuple(id(node) for node in features),
        'order': tuple((node.name, node.kind) for node in features),
        'lookup_ids': {name: id(part.get_feature(name)) for name in names},
        'box_id': id(box),
        'sketch_id': id(sketch),
        'box_params': box_params,
        'statuses': statuses,
        'suppressed': suppressed,
        'aliases': tuple(sorted(aliases.items())),
        'inactive_aliases': tuple(sorted(inactive.items())),
        'alias_canonical': canonical,
        'counters': counters,
        'undo_labels': undo_labels,
        'redo_labels': redo_labels,
        'undo_count': len(undo_labels),
        'redo_count': len(redo_labels),
        'undo_n': len(undo),
        'redo_n': len(redo),
        'undo_ids': tuple(id(snap) for snap in undo),
        'redo_ids': tuple(id(snap) for snap in redo),
        'undo_snaps': tuple(_snap_contents(snap) for snap in undo),
        'redo_snaps': tuple(_snap_contents(snap) for snap in redo),
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'next_vertex': next_auto_name(part, 'VertexChamfer'),
        'next_face': next_auto_name(part, 'FaceFillet'),
        'next_full': next_auto_name(part, 'FullRound'),
    }


def _identity_view(snap):
    """The #3821 fields: identities, names, history labels, counters."""
    return (
        snap['n'],
        snap['ids'],
        snap['order'],
        snap['lookup_ids'],
        snap['undo_labels'],
        snap['redo_labels'],
        snap['counters'],
        snap['next_vertex'],
        snap['next_face'],
        snap['next_full'],
    )


def _assert_contents_unchanged(part, before):
    after = _contents_snapshot(part)
    assert after == before
    assert part.get_feature('Box') is not None
    assert id(part.get_feature('Box')) == before['box_id']
    assert id(part.get_feature('box_sk')) == before['sketch_id']
    assert part.named_face('MountFace').identifier == before['alias_canonical']
    assert part.aliases()['MountFace'] == 'Box.top'
    assert before['inactive_aliases'] == ((PARKED_ALIAS, PARKED_IDENTIFIER),)
    assert after['inactive_aliases'] == before['inactive_aliases']
    assert dict(part._inactive_face_aliases) == {
        PARKED_ALIAS: PARKED_IDENTIFIER,
    }
    assert before['redo_n'] > 0
    assert after['redo_n'] == before['redo_n']
    assert after['redo_labels'] == before['redo_labels']
    assert after['redo_ids'] == before['redo_ids']
    assert part._undo_stack
    assert part._redo_stack
    undo_top = part._undo_stack[-1]
    redo_top = part._redo_stack[-1]
    # Copies, not aliases: writing 999 into the newest undo snapshot's
    # counters must not be mirrored in the pictured mapping.
    assert before['undo_snaps'][-1]['counters'] is not undo_top.get(
        'counters')
    assert after['undo_snaps'][-1]['counters'] is not undo_top.get(
        'counters')
    assert before['redo_snaps'][-1]['counters'] is not redo_top.get(
        'counters')
    assert after['redo_snaps'][-1]['counters'] is not redo_top.get(
        'counters')


def _assert_unnamed_matches_control(part, operate):
    control = _boxed()
    got = operate(part)
    expected = operate(control)
    assert got.name == expected.name


def _refuse(part, call, exc_type, message):
    before = _contents_snapshot(part)
    with pytest.raises(exc_type) as caught:
        call()
    assert type(caught.value) is exc_type
    if exc_type is KeyError:
        assert caught.value.args == (message,)
    else:
        assert str(caught.value) == message
    _assert_contents_unchanged(part, before)
    return before


def _valid_full_round(part):
    return part.fillet_full_round('Box.side_0', 'Box.top', 'Box.side_2')


def _valid_fillet_faces(part):
    return part.fillet_faces(['Box.top'], ['Box.side_0'], 3 * mm)


def _valid_chamfer_vertex(part):
    return part.chamfer_vertex('Box.top.vertex_0', 2 * mm, 3 * mm, 4 * mm)


def _call_full_round_early_none(part):
    part.fillet_full_round(None, 'Box.top', 'Box.side_2')


def _call_full_round_late_unknown(part):
    part.fillet_full_round('Box.side_0', 'Box.top', 'NoSuch')


def _call_fillet_faces_early_empty(part):
    part.fillet_faces([], ['Box.side_0'], 3 * mm)


def _call_fillet_faces_late_neg_inf(part):
    part.fillet_faces(['Box.top'], ['Box.side_0'], float('-inf') * mm)


def _call_chamfer_early_neg_inf_d1(part):
    part.chamfer_vertex(
        'Box.top.vertex_0', float('-inf') * mm, 3 * mm, 4 * mm)


def _call_chamfer_late_neg_inf_d3(part):
    part.chamfer_vertex(
        'Box.top.vertex_0', 2 * mm, 3 * mm, float('-inf') * mm)


def _call_chamfer_late_bad_vertex(part):
    part.chamfer_vertex('not_a_vertex', 2 * mm, 3 * mm, 4 * mm)


class TestFixtureProjectsRealContents:
    def test_snapshot_fields_are_populated(self, boxed):
        snap = _contents_snapshot(boxed)
        assert snap['n'] == 4
        assert snap['order'] == (
            ('box_sk', 'sketch'),
            ('Box', 'extrude'),
            ('pin_sk', 'sketch'),
            ('Pin', 'extrude'),
        )
        assert snap['box_params']['depth_si'] == pytest.approx(0.04)
        assert snap['box_params']['sketch'] == 'box_sk'
        assert snap['statuses'] == (
            'pending', 'pending', 'pending', 'pending')
        assert snap['suppressed'] == (False, False, False, True)
        assert snap['aliases'] == (('MountFace', 'Box.top'),)
        assert snap['inactive_aliases'] == (
            (PARKED_ALIAS, PARKED_IDENTIFIER),)
        assert snap['alias_canonical'] == 'Box.top'
        assert snap['undo_count'] == 4
        assert snap['redo_count'] == 1
        assert snap['redo_n'] == 1
        assert snap['redo_labels'] == (SEEDED_REDO,)
        assert snap['can_undo'] is True
        assert snap['can_redo'] is True
        assert snap['next_full'] == 'FullRound1'
        assert snap['next_face'] == 'FaceFillet1'
        assert snap['next_vertex'] == 'VertexChamfer1'


class TestObserverNoticesDetachedMutations:
    """Copied depth/status/suppression/alias/history edits fail equality.

    The live Part is not mutated. This is the reference-alias blind
    spot: identities can stay equal while contents change.
    """

    def test_copied_depth_status_suppression_and_alias_are_visible(
            self, boxed):
        snap = _contents_snapshot(boxed)
        identity = _identity_view(snap)

        changed_depth = dict(snap)
        changed_depth['box_params'] = dict(snap['box_params'])
        changed_depth['box_params']['depth_si'] = 0.0
        assert changed_depth != snap
        assert _identity_view(changed_depth) == identity

        changed_status = dict(snap)
        changed_status['statuses'] = ('error', snap['statuses'][1])
        assert changed_status != snap
        assert _identity_view(changed_status) == identity

        changed_suppressed = dict(snap)
        changed_suppressed['suppressed'] = (snap['suppressed'][0], True)
        assert changed_suppressed != snap
        assert _identity_view(changed_suppressed) == identity

        changed_alias = dict(snap)
        changed_alias['aliases'] = (('MountFace', 'Box.bottom'),)
        assert changed_alias != snap
        assert _identity_view(changed_alias) == identity

        changed_inactive = dict(snap)
        changed_inactive['inactive_aliases'] = ()
        assert changed_inactive != snap
        assert _identity_view(changed_inactive) == identity

        changed_undo_counters = dict(snap)
        mutated_snaps = []
        for pictured in snap['undo_snaps']:
            counters = dict(pictured['counters'])
            counters['Boss'] = 999
            mutated_snaps.append({'counters': counters})
        changed_undo_counters['undo_snaps'] = tuple(mutated_snaps)
        assert changed_undo_counters != snap
        assert _identity_view(changed_undo_counters) == identity

        # The live object was not used as the failure oracle.
        live = _contents_snapshot(boxed)
        assert live == snap


class TestFullRoundRefusalPreservesContents:
    def test_early_none_f1(self, boxed):
        _refuse(boxed, lambda: _call_full_round_early_none(boxed),
                TypeError, FULL_ROUND_GOT_NONE)
        _assert_unnamed_matches_control(boxed, _valid_full_round)

    def test_late_unknown_f2_after_earlier_faces_resolve(self, boxed):
        _refuse(boxed, lambda: _call_full_round_late_unknown(boxed),
                KeyError, UNKNOWN_FACE)
        _assert_unnamed_matches_control(boxed, _valid_full_round)


class TestFaceFilletRefusalPreservesContents:
    def test_pint_pretty_format_of_negative_infinity(self):
        """Boundary of the composed -inf radius diagnostic."""
        assert str(float('-inf') * mm) == NEG_INF_MM_TEXT

    def test_early_empty_first_set(self, boxed):
        _refuse(boxed, lambda: _call_fillet_faces_early_empty(boxed),
                TypeError, FACE_FILLET_NEEDS_FACES)
        _assert_unnamed_matches_control(boxed, _valid_fillet_faces)

    def test_late_neg_inf_radius_after_face_sets_resolve(self, boxed):
        _refuse(boxed, lambda: _call_fillet_faces_late_neg_inf(boxed),
                ValueError, FACE_FILLET_NEG_INF_RADIUS)
        _assert_unnamed_matches_control(boxed, _valid_fillet_faces)


class TestVertexChamferRefusalPreservesContents:
    def test_early_neg_inf_d1(self, boxed):
        _refuse(boxed, lambda: _call_chamfer_early_neg_inf_d1(boxed),
                ValueError, CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE)
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_late_neg_inf_d3_after_valid_d1_d2(self, boxed):
        _refuse(boxed, lambda: _call_chamfer_late_neg_inf_d3(boxed),
                ValueError, CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE)
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_late_invalid_vertex_after_valid_distances(self, boxed):
        _refuse(boxed, lambda: _call_chamfer_late_bad_vertex(boxed),
                ValueError, MALFORMED_VERTEX)
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)
