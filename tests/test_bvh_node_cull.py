"""
tests/test_bvh_node_cull.py
===========================
Stopping the descent at a node whose whole subtree the camera culled.

`matSkipped` is tested when the traversal reaches a *leaf*, so an
internal node every one of whose leaves is culled is still walked, node
by node, to discover that. #334 measured the consequence from the other
side: a scene panned fully off screen — 100 % culled — still cost
758.1 ms against 11 ms for a real one-instance scene.

`--bvh-cull node` marks such a node and stops there. Node cull skips
exactly what the leaf test would discard: the same instances the leaf
``matSkipped`` would reject, taken at the node instead of after the
descent. The image matches that leaf result.

**Measured on llvmpipe, hypotheses only** (`--ab bvh-cull`, arms
interleaved, image diffed against a same-arm control every time):

===================================  ========  ==================
scene, 464x300                       culled    leaf -> node
===================================  ========  ==================
1 000 instances, ``--zoom 3``        198       **1.045x SLOWER**
100 instances, ``--pan 0.5``         partial   1.004x (in noise)
100 instances, ``--pan 1.0``         76        1.507x faster
1 000 instances, ``--pan 1.0``       1 000     **235x faster**
===================================  ========  ==================

So it is a large win only where large contiguous parts of the tree are
empty, and a small loss where they are not: the comparison is paid on
every internal node and the saving needs whole subtrees. **Every one of
those four framings rendered a pixel-identical image**, control zero.

That measurement is why it started as a flag. It now ships: a fully
skipped subtree is never entered. ``--bvh-cull leaf`` is the A/B that
still walks to the leaf. With nothing culled the comparison is not
taken (internal nodes stay ``-1``, leaves stay ``>= 0``), so the
image is the one the leaf walk would have produced.
"""

from __future__ import annotations

import pytest

from kenforma.bvh import (
    AABB, BVHBuilder, CULL_MODES, SUBTREE_CULLED, cull_mode, set_cull_mode,
    subtree_culled,
)
from kenforma.gpu.bvh_texture import pack_bvh_nodes, unpack_node


@pytest.fixture(scope="module")
def bench():
    """The benchmark script, loaded the way its own tests load it."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" \
        / "run_render_benchmark.py"
    spec = importlib.util.spec_from_file_location("run_render_benchmark",
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _grid(n=13):
    return BVHBuilder().build(
        [(i, AABB(min=[i * 0.2, 0.0, 0.0], max=[i * 0.2 + 0.1, 0.1, 0.1]))
         for i in range(n)])


@pytest.fixture
def restore_mode():
    previous = cull_mode()
    yield
    set_cull_mode(previous)


class TestTheMode:

    def test_node_ships(self):
        assert cull_mode() == 'node'
        assert CULL_MODES == ('leaf', 'node')

    def test_setting_it_returns_the_previous_value(self, restore_mode):
        assert set_cull_mode('leaf') == 'node'
        assert cull_mode() == 'leaf'

    def test_an_unknown_mode_is_refused(self, restore_mode):
        with pytest.raises(ValueError, match='cull mode'):
            set_cull_mode('sometimes')


class TestSubtreeCulled:

    def test_nothing_culled_marks_nothing(self):
        nodes = _grid()
        assert not any(subtree_culled(nodes, [False] * 13))

    def test_everything_culled_marks_every_node_including_the_root(self):
        nodes = _grid()
        got = subtree_culled(nodes, [True] * 13)
        assert all(got)
        assert got[0], 'the root is the one worth reaching'

    def test_a_partial_cull_marks_only_settled_subtrees(self):
        nodes = _grid()
        got = subtree_culled(nodes, [True] * 6 + [False] * 7)
        assert 0 < sum(got) < len(nodes)
        # Every marked node must have no live leaf beneath it.
        for i, marked in enumerate(got):
            if not marked:
                continue
            stack, leaves = [i], []
            while stack:
                node = nodes[stack.pop()]
                if node.part_idx >= 0:
                    leaves.append(node.part_idx)
                else:
                    stack += [c for c in (node.left, node.right) if c >= 0]
            assert all(p < 6 for p in leaves), (
                f'node {i} is marked culled and has live leaves {leaves}')

    def test_a_leaf_follows_its_own_instance(self):
        nodes = _grid(4)
        skipped = [False, True, False, True]
        got = subtree_culled(nodes, skipped)
        for i, node in enumerate(nodes):
            if node.part_idx >= 0:
                assert got[i] is skipped[node.part_idx]

    def test_an_empty_tree_is_not_a_crash(self):
        assert subtree_culled([], []) == []

    def test_a_short_skipped_list_defaults_to_live(self):
        """Defensive, and in the safe direction: an instance the mask
        does not cover leaves its leaf *live*, so the traversal descends
        as it does today rather than skipping geometry it was never told
        about. The instances the mask does cover are still culled — this
        is about the tail, not about disabling the rule."""
        nodes = _grid()
        got = subtree_culled(nodes, [True] * 3)
        for i, node in enumerate(nodes):
            if node.part_idx >= 3:
                assert not got[i], (
                    f"instance {node.part_idx} is past the end of the mask "
                    f"and its leaf was marked culled anyway")
        assert not got[0], "the root cannot be culled from a short mask"

    def test_the_packed_index_matches_the_explicit_walk(self):
        """The 100k harness reuses TlasWalkIndex. Same mark."""
        from kenforma.gpu.tlas_walk import TlasWalkIndex
        nodes = _grid()
        skipped = [True] * 6 + [False] * 7
        index = TlasWalkIndex.from_nodes(nodes)
        assert subtree_culled(nodes, skipped) == subtree_culled(
            nodes, skipped, index=index)
        assert subtree_culled(nodes, [True] * 13, index=index) == (
            subtree_culled(nodes, [True] * 13))

    def test_it_does_not_assume_parents_come_before_children(self):
        """The builder emits parents first today, so a reverse scan of
        the list would work and be shorter. It would also go silently
        wrong the day a different build order lands, settling a parent
        from children it had not reached — and a wrong answer here is
        skipped geometry. Reversing the list must not change the
        answer per node."""
        nodes = _grid()
        skipped = [True] * 6 + [False] * 7
        forward = subtree_culled(nodes, skipped)

        remap = {old: len(nodes) - 1 - old for old in range(len(nodes))}
        shuffled = [None] * len(nodes)
        for old, node in enumerate(nodes):
            moved = type(node)(
                bbox=node.bbox,
                left=remap[node.left] if node.left >= 0 else -1,
                right=remap[node.right] if node.right >= 0 else -1,
                part_idx=node.part_idx)
            shuffled[remap[old]] = moved
        # The root moved with everything else, so walk from where it is.
        root = remap[0]
        assert shuffled[root].part_idx < 0 or len(nodes) == 1
        reordered = _subtree_culled_from(shuffled, skipped, root)
        for old in range(len(nodes)):
            assert reordered[remap[old]] == forward[old], (
                'the answer depends on the order the nodes are listed in')


def _subtree_culled_from(nodes, skipped, root):
    """`subtree_culled` walks from index 0. The shuffled tree above has
    its root elsewhere, so this repeats the walk from a given root —
    only to make the ordering test possible, not as a second
    implementation of the rule."""
    out = [False] * len(nodes)
    stack, seen = [(root, False)], set()
    while stack:
        index, expanded = stack.pop()
        node = nodes[index]
        if node.part_idx >= 0:
            out[index] = (bool(skipped[node.part_idx])
                          if node.part_idx < len(skipped) else False)
            continue
        kids = [c for c in (node.left, node.right) if 0 <= c < len(nodes)]
        if not expanded:
            if index in seen:
                continue
            seen.add(index)
            stack.append((index, True))
            stack.extend((c, False) for c in kids)
            continue
        out[index] = bool(kids) and all(out[c] for c in kids)
    return out


class TestThePackedTable:

    def test_an_internal_node_carries_the_marker(self):
        nodes = _grid()
        rows = pack_bvh_nodes(nodes, subtree_culled(nodes, [True] * 13))
        internal = [i for i, n in enumerate(nodes) if n.part_idx < 0]
        assert internal
        for i in internal:
            assert unpack_node(rows, i)['part_idx'] == SUBTREE_CULLED

    def test_a_leaf_never_does_however_culled_it_is(self):
        """`matSkipped` already handles a culled leaf, and the slot the
        marker rides in is the part index the *pick* traversal reads.
        Overwriting it would answer a click with -2."""
        nodes = _grid()
        rows = pack_bvh_nodes(nodes, subtree_culled(nodes, [True] * 13))
        for i, node in enumerate(nodes):
            if node.part_idx >= 0:
                assert unpack_node(rows, i)['part_idx'] == node.part_idx

    def test_no_mask_packs_exactly_what_it_always_did(self):
        import numpy as np
        nodes = _grid()
        assert np.array_equal(pack_bvh_nodes(nodes),
                              pack_bvh_nodes(nodes, None))

    def test_an_all_false_mask_changes_nothing_either(self):
        import numpy as np
        nodes = _grid()
        assert np.array_equal(pack_bvh_nodes(nodes),
                              pack_bvh_nodes(nodes, [False] * len(nodes)))


class TestTheEmittedTraversal:

    @staticmethod
    def _emit():
        from kenforma.bvh import BVHGlslEmitter
        nodes = _grid()
        bodies = ['return sdf_cylinder_z(p, 0.05, 0.1);'] * 13
        emitter = BVHGlslEmitter(nodes, bodies)
        preamble, scene = emitter.emit()
        return preamble, scene, emitter.emit_instance_id()

    def test_with_the_mode_off_the_source_is_what_it_always_was(
            self, restore_mode):
        """The same rule `--bvh-prune-k` follows: with the experiment off
        the traversal text is character-identical, so an A/B measures the
        rule and not a reshuffle of the source around it."""
        set_cull_mode('leaf')
        preamble, scene, ident = self._emit()
        assert '_BVH_CULLED' not in preamble
        assert '_BVH_CULLED' not in scene
        assert '_BVH_CULLED' not in ident

    def test_with_it_on_both_traversals_carry_the_branch(self,
                                                         restore_mode):
        """Both: `sdf_scene` decides the distance and `sdf_instance_id`
        decides what a click names. A subtree skipped by one and walked
        by the other is how a pick comes to name a part whose surface is
        not where it was drawn."""
        set_cull_mode('node')
        _preamble, scene, ident = self._emit()
        assert '_pi <= _BVH_CULLED' in scene
        assert '_pi <= _BVH_CULLED' in ident

    def test_the_marker_constant_is_emitted_from_the_python_one(
            self, restore_mode):
        """So renumbering it cannot leave the shader testing the old
        value — the same argument the emphasis kind codes carry."""
        set_cull_mode('node')
        preamble, _scene, _ident = self._emit()
        assert f'const int _BVH_CULLED = {SUBTREE_CULLED};' in preamble


class TestTheBenchmarkOffersIt:

    def test_the_knob_is_registered_for_the_ab_mode(self, bench):
        assert 'bvh-cull' in bench.AB_KNOBS
        spec = bench.AB_KNOBS['bvh-cull']
        assert spec['arms'] == ('node', 'leaf')
        assert bench._resolve(spec['get'])() == spec['arms'][0]

    def test_the_flag_is_offered_and_says_what_it_costs(self, bench,
                                                        capsys):
        with pytest.raises(SystemExit):
            bench.main(['--help'])
        out = capsys.readouterr().out
        assert '--bvh-cull WHERE' in out
        assert '758.1 ms' in out, (
            'the help should carry the measurement that motivates it')
