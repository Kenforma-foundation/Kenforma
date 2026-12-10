"""Per-walk identity/name index in ``kenforma.part.active``.

Pins the #3801 ContextVar table: it exists only during ``_walk``,
nested and successive walks restore the previous token, walk
answers match the no-reuse path, ``ranked_face_stems`` is bounded
per walk, and feature names are hashable strings.

Indexed versus no-reuse still shares ``_WalkIndex`` and
``_walk_body``; that is reuse/lifetime equivalence, not an
independent pre-index linear-oracle proof. Canonical
``ranked_face_stems`` order and duplicate-occurrence identity are
the independent anchors. Unhashable stand-in names remain an
unsupported boundary (``TypeError``), not a public string-name
validator.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from kenforma.part import FeatureNode, Material, Part
from kenforma.part import active as active_mod
from kenforma.part.active import (
    _WALK_INDEX,
    _WalkIndex,
    active_feature_nodes,
    feature_sources,
    publishing_feature_nodes,
    rebuild_notices,
    skipped_dependents,
)
from kenforma.part.feature_names import (
    DuplicateFeatureNameWarning,
    ranked_face_stems,
)
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'

#: Small shipped parts: enough kinds (extrude, fillet, shell, cut,
#: boolean, pattern) without the castle-scale walk.
_EQUIVALENCE_EXAMPLES = (
    'filleted_block.kenforma',
    'first_hour.kenforma',
    'open_box.kenforma',
    'bracket.kenforma',
    'cut_plate.kenforma',
    'chamfered_block.kenforma',
    'patterned_plate.kenforma',
)


def _units():
    return UnitSystem(length=mm, angle=degree)


def _tiny_part():
    part = Part(units=_units(), name='pad', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(outline, depth=4 * mm, name='Pad')
    return part


def _load(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.part is not None, name
    return result.part


def _disable_walk_index(monkeypatch):
    """Rebuild a table on every ``_index_for`` (no ContextVar reuse).

    Still the same ``_WalkIndex`` class and ``_walk_body`` path — a
    coupled oracle, not an independent reconstruction of the
    pre-index linear resolver.
    """

    def no_reuse(feats):
        if feats is not None and not isinstance(feats, (list, tuple)):
            feats = active_mod._features_of(feats)
        return _WalkIndex(list(feats or ()))

    monkeypatch.setattr(active_mod, '_index_for', no_reuse)


def _walk_snapshot(part):
    return {
        'active': [
            (node.name, node.kind) for node in active_feature_nodes(part)
        ],
        'published': [
            (node.name, node.kind) for node in publishing_feature_nodes(part)
        ],
        'skipped': [
            (node.name, why) for node, why in skipped_dependents(part)
        ],
        'notices': list(rebuild_notices(part)),
        'stems': [
            (feat.name, stem) for feat, stem in ranked_face_stems(part._features)
        ],
    }


def _attrs_snapshot(part):
    from kenforma.drawing.binding.expected import expected_attrs

    faces = part.all_named_faces()
    return {face.identifier: expected_attrs(face, part) for face in faces}


@dataclass
class _StandIn:
    name: object
    kind: str = 'extrude'
    params: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    suppressed: bool = False


class _Tree:
    def __init__(self, features, rollback=None):
        self._features = list(features)
        self._rollback_index = rollback


def _chain(n: int) -> _Tree:
    """n sketch/extrude pairs; each extrude names the previous pad."""
    nodes = []
    for i in range(n):
        nodes.append(_StandIn(name=f'sk{i}', kind='sketch'))
        params = {'sketch': f'sk{i}'}
        if i:
            params['up_to'] = f'Pad{i - 1}.top'
        nodes.append(_StandIn(name=f'Pad{i}', kind='extrude', params=params))
    return _Tree(nodes)


def _count_ranked_face_stems(part, monkeypatch):
    import kenforma.part.feature_names as names_mod

    orig = names_mod.ranked_face_stems
    calls = {'n': 0}

    def spy(features):
        calls['n'] += 1
        return orig(features)

    monkeypatch.setattr(names_mod, 'ranked_face_stems', spy)
    active_feature_nodes(part)
    return calls['n']


# ── Lifetime ──────────────────────────────────────────────────────────────────


class TestWalkIndexLifetime:
    def test_the_index_is_none_outside_a_walk(self):
        part = _tiny_part()
        assert _WALK_INDEX.get() is None
        active_feature_nodes(part)
        assert _WALK_INDEX.get() is None

    def test_the_index_is_installed_only_during_the_walk(self, monkeypatch):
        part = _tiny_part()
        seen = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            current = _WALK_INDEX.get()
            seen.append(current)
            assert current is index
            assert isinstance(current, _WalkIndex)
            assert current.matches(full)
            return orig(walk_part, full, index, **kwargs)

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        assert _WALK_INDEX.get() is None
        active_feature_nodes(part)
        assert seen and seen[0].matches(list(part._features))
        assert _WALK_INDEX.get() is None

    def test_a_raising_walk_still_clears_the_index(self, monkeypatch):
        part = _tiny_part()
        orig = active_mod._walk_body

        def boom(walk_part, full, index, **kwargs):
            assert _WALK_INDEX.get() is index
            raise RuntimeError('walk failed')

        monkeypatch.setattr(active_mod, '_walk_body', boom)
        with pytest.raises(RuntimeError, match='walk failed'):
            active_feature_nodes(part)
        assert _WALK_INDEX.get() is None
        monkeypatch.setattr(active_mod, '_walk_body', orig)
        # A later walk still runs after the failed one.
        assert [node.name for node in active_feature_nodes(part)][-1] == 'Pad'

    def test_a_failed_index_build_never_installs_the_context(self, monkeypatch):
        part = _tiny_part()

        def boom(feats):
            raise RuntimeError('index failed')

        monkeypatch.setattr(active_mod, '_WalkIndex', boom)
        with pytest.raises(RuntimeError, match='index failed'):
            active_feature_nodes(part)
        assert _WALK_INDEX.get() is None

    def test_rename_between_walks_is_visible_on_the_next_index(self, monkeypatch):
        part = _tiny_part()
        indexes = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            indexes.append(index)
            return orig(walk_part, full, index, **kwargs)

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        first = [node.name for node in active_feature_nodes(part)]
        pad = part.get_feature('Pad')
        pad.name = 'RenamedPad'
        second = [node.name for node in active_feature_nodes(part)]
        assert indexes[0] is not indexes[1]
        assert 'Pad' in first and 'RenamedPad' in second
        assert indexes[1].stem_feature.get('RenamedPad') is pad
        assert 'Pad' not in indexes[1].stem_feature
        assert _WALK_INDEX.get() is None

    def test_a_list_edit_between_walks_is_not_stale(self, monkeypatch):
        part = _tiny_part()
        indexes = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            indexes.append(index)
            return orig(walk_part, full, index, **kwargs)

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        before = [node.name for node in active_feature_nodes(part)]
        removed = part._features[-1]
        part._features = list(part._features[:-1])
        after = [node.name for node in active_feature_nodes(part)]
        assert indexes[0] is not indexes[1]
        assert removed.name in before
        assert removed.name not in after
        assert not indexes[1].contains(removed)

    def test_an_in_place_list_delete_between_walks_is_not_stale(
            self, monkeypatch):
        part = _tiny_part()
        features = part._features
        outline, pad = features
        expected_after = (outline,)
        expected_stems = [
            (feat.name, stem) for feat, stem in ranked_face_stems(list(expected_after))
        ]
        indexes = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            indexes.append(index)
            return orig(walk_part, full, index, **kwargs)

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        before = tuple(active_feature_nodes(part))
        assert before == (outline, pad)
        assert features is part._features
        del features[-1:]
        assert part._features is features
        after = tuple(active_feature_nodes(part))
        assert after == expected_after
        assert after[0] is outline
        assert indexes[0] is not indexes[1]
        assert not indexes[1].contains(pad)
        assert pad.name not in indexes[1].stem_feature
        assert [
            (feat.name, stem) for feat, stem in ranked_face_stems(features)
        ] == expected_stems
        assert list(indexes[1].stem_feature.items()) == [
            (stem, feat) for feat, stem in ranked_face_stems(features)
        ]
        assert _WALK_INDEX.get() is None

    def test_a_suppress_unsuppress_cycle_is_not_stale(self, monkeypatch):
        part = _tiny_part()
        outline = part.get_feature('outline')
        pad = part.get_feature('Pad')
        original_active = (outline, pad)
        suppressed_active = ()
        skipped_reason = "its source 'outline' is suppressed"
        indexes = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            indexes.append(index)
            return orig(walk_part, full, index, **kwargs)

        def capture():
            start = len(indexes)
            nodes = tuple(active_feature_nodes(part))
            used = indexes[start:]
            assert used
            return nodes, used[-1]

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        first, idx0 = capture()
        assert first == original_active
        assert skipped_dependents(part) == []
        assert _WALK_INDEX.get() is None

        part.suppress(outline)
        suppressed, idx1 = capture()
        skipped = skipped_dependents(part)
        assert suppressed == suppressed_active
        assert outline not in suppressed and pad not in suppressed
        assert [node for node, _why in skipped] == [pad]
        assert skipped[0][1] == skipped_reason
        assert idx0 is not idx1
        assert idx1.contains(outline) and idx1.contains(pad)
        assert _WALK_INDEX.get() is None

        part.unsuppress(outline)
        restored, idx2 = capture()
        assert restored == original_active
        assert restored[0] is outline and restored[1] is pad
        assert skipped_dependents(part) == []
        assert idx1 is not idx2
        assert _WALK_INDEX.get() is None

    def test_rollback_is_read_afresh_on_the_next_walk(self):
        part = _load('bracket.kenforma')
        full = [node.name for node in active_feature_nodes(part)]
        part.rollback_to('Boss1')
        rolled = [node.name for node in active_feature_nodes(part)]
        assert rolled == ['flange_profile', 'Boss1']
        assert rolled != full
        assert _WALK_INDEX.get() is None

    def test_standalone_feature_sources_does_not_install_the_index(self):
        part = _tiny_part()
        node = part.get_feature('Pad')
        assert _WALK_INDEX.get() is None
        assert feature_sources(node, part._features)
        assert _WALK_INDEX.get() is None


# ── ContextVar reset ──────────────────────────────────────────────────────────


class TestWalkIndexContextVarReset:
    def test_successive_walks_do_not_leak_an_index(self, monkeypatch):
        part = _tiny_part()
        indexes = []
        orig = active_mod._walk_body

        def wrapped(walk_part, full, index, **kwargs):
            indexes.append(_WALK_INDEX.get())
            result = orig(walk_part, full, index, **kwargs)
            indexes.append(_WALK_INDEX.get())
            return result

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        active_feature_nodes(part)
        assert _WALK_INDEX.get() is None
        active_feature_nodes(part)
        assert _WALK_INDEX.get() is None
        assert indexes[0] is not indexes[2]
        assert indexes[0] is indexes[1]
        assert indexes[2] is indexes[3]

    def test_a_nested_walk_restores_the_outer_index(self, monkeypatch):
        part = _tiny_part()
        seen = []
        orig = active_mod._walk_body
        depth = {'n': 0}
        nested = {'n': 0}
        initial_depth = depth['n']

        def wrapped(walk_part, full, index, **kwargs):
            depth['n'] += 1
            try:
                seen.append(id(_WALK_INDEX.get()))
                if depth['n'] == 1:
                    nested['n'] += 1
                    active_feature_nodes(walk_part)
                    restored = _WALK_INDEX.get()
                    seen.append(id(restored))
                    assert restored is index
                return orig(walk_part, full, index, **kwargs)
            finally:
                depth['n'] -= 1

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        sentinel = object()
        token = _WALK_INDEX.set(sentinel)
        try:
            active_feature_nodes(part)
            assert depth['n'] == initial_depth
            assert _WALK_INDEX.get() is sentinel
            active_feature_nodes(part)
            assert depth['n'] == initial_depth
            assert _WALK_INDEX.get() is sentinel
        finally:
            _WALK_INDEX.reset(token)
        assert nested['n'] == 2
        assert seen[0] != seen[1]
        assert seen[0] == seen[2]
        assert seen[3] != seen[4]
        assert seen[3] == seen[5]
        assert _WALK_INDEX.get() is None

    def test_an_inner_walk_exception_still_resets_the_outer_token(
            self, monkeypatch):
        part = _tiny_part()
        orig = active_mod._walk_body
        depth = {'n': 0}
        nested = {'n': 0}
        initial_depth = depth['n']
        outer = {}

        def wrapped(walk_part, full, index, **kwargs):
            depth['n'] += 1
            try:
                if depth['n'] == 1:
                    nested['n'] += 1
                    outer['token'] = _WALK_INDEX.get()
                    with pytest.raises(RuntimeError, match='inner walk'):
                        active_feature_nodes(walk_part)
                    restored = _WALK_INDEX.get()
                    assert restored is outer['token']
                    assert restored is index
                    return orig(walk_part, full, index, **kwargs)
                raise RuntimeError('inner walk')
            finally:
                depth['n'] -= 1

        monkeypatch.setattr(active_mod, '_walk_body', wrapped)
        sentinel = object()
        token = _WALK_INDEX.set(sentinel)
        try:
            active_feature_nodes(part)
            assert depth['n'] == initial_depth
            assert _WALK_INDEX.get() is sentinel
            active_feature_nodes(part)
            assert depth['n'] == initial_depth
            assert _WALK_INDEX.get() is sentinel
        finally:
            _WALK_INDEX.reset(token)
        assert nested['n'] == 2
        assert _WALK_INDEX.get() is None


# ── Equivalence ───────────────────────────────────────────────────────────────


class TestWalkIndexEquivalence:
    """Indexed versus no-reuse is reuse/lifetime equivalence.

    Both arms share ``_WalkIndex`` and ``_walk_body`` (the no-reuse
    helper still constructs that same resolver). A common bug in
    either can survive both. Canonical ``ranked_face_stems`` order
    and duplicate-occurrence identity are the independent anchors.
    """

    @pytest.mark.parametrize('example', _EQUIVALENCE_EXAMPLES)
    def test_walk_dump_matches_the_no_reuse_path(self, example, monkeypatch):
        indexed = _walk_snapshot(_load(example))
        _disable_walk_index(monkeypatch)
        disabled = _walk_snapshot(_load(example))
        assert indexed == disabled

    @pytest.mark.parametrize('example', _EQUIVALENCE_EXAMPLES)
    def test_ranked_stems_match_the_canonical_generator(self, example):
        part = _load(example)
        index = _WalkIndex(list(part._features))
        generated = list(ranked_face_stems(part._features))
        assert list(index.stem_feature.items()) == [
            (stem, feat) for feat, stem in generated
        ]

    @pytest.mark.parametrize('example', _EQUIVALENCE_EXAMPLES)
    def test_expected_attrs_match_the_no_reuse_path(self, example, monkeypatch):
        indexed = _attrs_snapshot(_load(example))
        _disable_walk_index(monkeypatch)
        disabled = _attrs_snapshot(_load(example))
        assert indexed == disabled
        assert indexed  # the examples publish named faces

    def test_attrs_snapshot_propagates_unexpected_named_face_error(self):
        class _Boom:
            def all_named_faces(self):
                raise RuntimeError('named faces boom')

        with pytest.raises(RuntimeError, match='named faces boom'):
            try:
                _attrs_snapshot(_Boom())
            except pytest.skip.Exception as skipped:
                # A broad except-and-skip in _attrs_snapshot must not
                # hide this regression as a skip.
                pytest.fail(
                    'unexpected named-face error was skipped instead of '
                    f'propagating: {skipped}'
                )

    def test_duplicate_name_order_matches_the_feature_list(self):
        part = Part(units=_units(), name='ribs', material=Material.aluminum())
        nodes = []
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
            for i, depth in enumerate((5, 20, 1)):
                @part.sketch(part.XY_plane, name=f'Sk{i}')
                def profile(sk, i=i):
                    x0 = (20.0 * i) * mm
                    sk.polyline([
                        (x0, 0 * mm),
                        (x0 + 10 * mm, 0 * mm),
                        (x0 + 10 * mm, 10 * mm),
                        (x0, 10 * mm),
                    ])
                    return sk

                nodes.append(part.extrude(profile, depth=depth * mm, name='Rib'))
        index = _WalkIndex(list(part._features))
        assert index.by_name['Rib'][0] is nodes[0]
        assert [item.name for item in index.by_name['Rib']] == ['Rib', 'Rib', 'Rib']
        assert index.by_name['Rib'] == [
            item for item in part._features if item.name == 'Rib'
        ]
        assert list(index.stem_feature)[:3] == ['Rib', 'Rib.occ_2', 'Rib.occ_3']
        assert index.stem_feature['Rib'] is nodes[0]
        assert index.stem_feature['Rib.occ_2'] is nodes[1]
        assert index.stem_feature['Rib.occ_3'] is nodes[2]


# ── Call bound ────────────────────────────────────────────────────────────────


class TestWalkIndexCallBound:
    def test_ranked_face_stems_is_called_once_per_walk(self, monkeypatch):
        part = _tiny_part()
        assert _count_ranked_face_stems(part, monkeypatch) == 1

    def test_the_count_does_not_grow_quadratically_with_tree_size(
            self, monkeypatch):
        import kenforma.part.feature_names as names_mod

        orig = names_mod.ranked_face_stems
        counts = []
        sizes = (6, 18, 48)
        for n in sizes:
            calls = {'n': 0}

            def spy(features, _calls=calls):
                _calls['n'] += 1
                return orig(features)

            monkeypatch.setattr(names_mod, 'ranked_face_stems', spy)
            active_feature_nodes(_chain(n))
            counts.append(calls['n'])
        # Exact per-walk bound at three sizes. Growth inequalities
        # would be redundant given counts == [1, 1, 1].
        assert counts == [1, 1, 1]

    def test_standalone_feature_sources_may_rebuild_the_table(self, monkeypatch):
        part = _tiny_part()
        import kenforma.part.feature_names as names_mod

        orig = names_mod.ranked_face_stems
        calls = {'n': 0}

        def spy(features):
            calls['n'] += 1
            return orig(features)

        monkeypatch.setattr(names_mod, 'ranked_face_stems', spy)
        feature_sources(part.get_feature('Pad'), part._features)
        # Outside ``_walk`` the helpers do not share a ContextVar index.
        # >= 1 is not a claim that a standalone call builds exactly once.
        assert calls['n'] >= 1


# ── Unhashable-name boundary ──────────────────────────────────────────────────


class TestUnhashableNameBoundary:
    def test_feature_node_names_are_hashable_strings(self):
        name_ann = FeatureNode.__annotations__['name']
        assert name_ann in (str, 'str')
        node = FeatureNode('Pad', 'extrude', {})
        assert isinstance(node.name, str)
        hash(node.name)

    @pytest.mark.parametrize('example', _EQUIVALENCE_EXAMPLES)
    def test_shipped_example_names_are_hashable_strings(self, example):
        part = _load(example)
        for node in part._features:
            assert isinstance(node.name, str)
            hash(node.name)
        index = _WalkIndex(list(part._features))
        for key in index.by_name:
            hash(key)

    def test_an_unhashable_stand_in_name_is_not_indexed(self):
        """``_WalkIndex.by_name`` keys raw ``name`` values.

        Supported names are hashable strings. A permissive stand-in
        whose name is unhashable is outside that boundary: indexing
        raises ``TypeError`` rather than falling back to an equality
        scan. This pin is the documented unsupported case, not a
        public string-name validator or a restored linear scan.
        """
        with pytest.raises(TypeError, match='unhashable'):
            _WalkIndex([_StandIn(name=['Rib'])])
