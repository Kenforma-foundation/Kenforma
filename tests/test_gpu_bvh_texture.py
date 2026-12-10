"""
tests/test_gpu_bvh_texture.py
=============================
The BVH node table as a texture, and the guard that would have caught
why it had to become one.

What happened
-------------
Andrew ran `--suite synthetic --instances 1000` on the RTX PRO 2000 and
the shader did not compile: ``error C1068: too much data in type
constructor``, nine consecutive lines. The emitter wrote the node table
as ten GLSL array constructors, and at 1 999 nodes the largest was
**21 292 characters on a single line**.

It was not an arity mistake. Every array declared N and carried exactly
N elements — a check on arity passes on the failing shader, which is
worth knowing because that is the check the failure first suggested. The
limit is on how much data a driver will accept in one constructor, GLSL
3.30 does not specify one, and it therefore cannot be designed against.

Nothing caught it because a BVH over N instances has 2N−1 nodes: the
starfighter emits 25-element arrays, a hundred instances emit 199, and
everything anyone had run was fine. The guard below is written in the
dimension that actually failed — bytes in one constructor, and the
length of the longest emitted line — not in the dimension that looked
like it had.
"""

from __future__ import annotations

import re

import numpy as np
import pytest

from kenforma import bvh
from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter
from kenforma.gpu import bvh_texture as bt


def _emitter(n: int):
    parts = [(i, AABB(min=[i * 0.2, 0, 0], max=[i * 0.2 + 0.1, 0.1, 0.1]))
             for i in range(n)]
    return BVHGlslEmitter(BVHBuilder().build(parts), ['return 1.0;'] * n)


def _nodes(n: int):
    parts = [(i, AABB(min=[i * 0.2, 0, 0], max=[i * 0.2 + 0.1, 0.1, 0.1]))
             for i in range(n)]
    return BVHBuilder().build(parts)


# ── the guard ────────────────────────────────────────────────────────────────

class TestNoConstructorCarriesBulkData:
    """The dimension that failed on Andrew's card, checked at a size
    nobody had compiled."""

    @pytest.mark.parametrize('n', [8, 100, 1000])
    def test_no_array_constructor_is_emitted_at_all(self, n):
        pre, scene = _emitter(n).emit()
        for src in (pre, scene, _emitter(n).emit_instance_id()):
            assert not re.search(r'(?:float|int)\s+\w+\[\d+\]\s*=\s*'
                                 r'(?:float|int)\[\]', src), \
                'the node table is back in the source'

    @pytest.mark.parametrize('n', [8, 100, 1000])
    def test_no_emitted_line_is_bulk_data(self, n):
        """21 292 characters on one line is what the driver choked on.
        A few hundred is a formatted statement; tens of thousands is a
        data table wearing a statement's clothes."""
        pre, scene = _emitter(n).emit()
        longest = max(len(line) for line in (pre + scene).splitlines())
        assert longest < 2000, f'{n} instances emit a {longest}-char line'

    def test_the_source_stops_growing_with_the_node_count(self):
        """The property that makes 10 000 instances possible at all: the
        traversal's text is the same whatever the tree holds."""
        small, _ = _emitter(8).emit()
        large, _ = _emitter(1000).emit()
        # The per-part bodies and dispatch still scale; the node table
        # must not. Compare only the emitted BVH preamble tail.
        def _tail(src):
            return src[src.index('const int _BVH_N'):]
        assert len(_tail(large)) - len(_tail(small)) < 200

    def test_an_arity_check_would_not_have_caught_it(self):
        """Recorded because it was the first hypothesis, and acting on it
        would have produced a test that passes on the failing shader.

        Every constructor the old emitter wrote was well-formed: N
        declared, N elements. The bug was the size of a legal thing.
        """
        n = 40
        nodes = _nodes(n)
        arrays = {
            'mn_x': [f'{d.bbox.min[0]:.6f}' for d in nodes],
            'lft': [str(d.left) for d in nodes],
        }
        for name, values in arrays.items():
            declared = len(nodes)
            assert len(values) == declared, name      # arity was always fine


# ── the packing ──────────────────────────────────────────────────────────────

class TestThePacking:

    def test_a_node_round_trips(self):
        nodes = _nodes(50)
        rows = bt.pack_bvh_nodes(nodes)
        for i in (0, 1, len(nodes) // 2, len(nodes) - 1):
            got = bt.unpack_node(rows, i)
            assert np.allclose(got['min'], nodes[i].bbox.min, atol=1e-5)
            assert np.allclose(got['max'], nodes[i].bbox.max, atol=1e-5)
            assert got['radius'] == pytest.approx(nodes[i].bbox.radius(),
                                                  rel=1e-5)
            assert got['part_idx'] == nodes[i].part_idx
            assert got['left'] == nodes[i].left
            assert got['right'] == nodes[i].right

    def test_an_interior_node_keeps_its_negative_part_index(self):
        """-1 distinguishes an interior node from leaf 0, and a float
        texture that rounded it to 0 would make the root a leaf."""
        nodes = _nodes(16)
        rows = bt.pack_bvh_nodes(nodes)
        interior = [i for i, d in enumerate(nodes) if d.part_idx < 0]
        assert interior
        for i in interior:
            assert bt.unpack_node(rows, i)['part_idx'] == -1

    def test_child_indices_survive_being_floats(self):
        """Node indices go through float32. Exact below 2^24, which is
        far past the ceiling, but worth pinning: an off-by-one child
        index walks the wrong subtree and deletes geometry."""
        nodes = _nodes(300)
        rows = bt.pack_bvh_nodes(nodes)
        for i, nd in enumerate(nodes):
            got = bt.unpack_node(rows, i)
            assert (got['left'], got['right']) == (nd.left, nd.right)

    def test_the_texture_stays_inside_the_guaranteed_size(self):
        """Sized against GL 3.3's guaranteed 1024, not against one card —
        the same rule the brick atlas follows, and for the same reason:
        a scene that fits here fits everywhere."""
        rows = bt.pack_bvh_nodes(_nodes(2000))
        assert rows.shape[0] <= bt.MAX_TEXTURE_EDGE
        assert rows.shape[1] <= bt.MAX_TEXTURE_EDGE
        assert rows.dtype == np.float32

    def test_it_is_wide_before_it_is_tall(self):
        """A single row of 2 000 nodes would be 6 000 texels wide and
        overflow the guarantee in the other axis instead."""
        rows = bt.pack_bvh_nodes(_nodes(2000))
        assert rows.shape[1] == bt.NODES_PER_ROW * bt.TEXELS_PER_NODE

    def test_the_single_texture_ceiling_is_no_longer_a_hard_stop(self):
        """#211's 262 144-node 2-D table is one layer. Past it the
        packer returns a 2-D array rather than refusing the scene."""
        class _Fake:
            bbox = AABB(min=[0, 0, 0], max=[1, 1, 1])
            left = right = part_idx = -1
        rows = bt.pack_bvh_nodes([_Fake()] * (bt.MAX_NODES + 1))
        assert rows.ndim == 4
        assert rows.shape[0] == 2
        assert rows.shape[1] == bt.MAX_TEXTURE_EDGE
        assert rows.shape[2] == bt.NODES_PER_ROW * bt.TEXELS_PER_NODE

    def test_the_tiled_ceiling_is_a_number_and_not_a_driver_message(self):
        """Too many nodes is still refused here, with the count and
        the limit — now the float32-index / layer budget, not one
        2-D texture."""
        class _Huge:
            def __len__(self):
                return bt.MAX_TILED_NODES + 1

            def __iter__(self):
                raise AssertionError('must refuse before iterating')

        with pytest.raises(ValueError, match='exceeds'):
            bt.pack_bvh_nodes(_Huge())

    def test_an_empty_tree_packs_to_something_uploadable(self):
        assert bt.pack_bvh_nodes([]).shape[0] == 1


# ── the shader reads what the packer wrote ───────────────────────────────────

class TestTheShaderAgreesWithThePacker:

    def test_the_emitted_accessors_carry_the_packers_constants(self):
        src = bt.node_fetch_glsl()
        assert f'const int _BVH_NPR = {bt.NODES_PER_ROW};' in src
        assert f'const int _BVH_TPN = {bt.TEXELS_PER_NODE};' in src
        assert f'_bvhTexel(node, {bt.MIN_TEXEL})' in src
        assert f'_bvhTexel(node, {bt.MAX_TEXEL})' in src
        assert f'_bvhTexel(node, {bt.CHILD_TEXEL})' in src

    def test_changing_a_constant_changes_the_emitted_text(self, monkeypatch):
        monkeypatch.setattr(bt, 'NODES_PER_ROW', 77)
        assert 'const int _BVH_NPR = 77;' in bt.node_fetch_glsl()

    def test_the_traversal_reads_the_node_through_the_accessors(self):
        _pre, scene = _emitter(8).emit()
        assert '_bvhMin(_nd)' in scene and '_bvhMax(_nd)' in scene
        assert '_bvhKids(_nd)' in scene
        assert '_nmax.w' in scene        # the part index
        assert '_nmin.w' in scene        # the radius

    def test_the_texel_arithmetic_matches_the_packers(self):
        """One formula, two languages. A mismatch reads another node's
        bounds — a coherent tree, the wrong one.

        NODES_PER_ROW is a power of two, so the shader shifts and masks
        rather than dividing: a GPU has no integer divide unit, and the
        traversal does this twice per node visit on a value that only
        exists once the node comes off the stack. The check is that the
        emitted expression agrees with divmod, not that it is spelled a
        particular way.
        """
        src = bt.node_fetch_glsl()
        m = re.search(r'ivec2\(\(node & (\d+)\) \* _BVH_TPN \+ texel,'
                      r'\s*\(node >> (\d+)\)\)', src)
        assert m, 'the shader no longer indexes the way pack_bvh_nodes lays out'
        mask, shift = int(m.group(1)), int(m.group(2))
        assert mask == bt.NODES_PER_ROW - 1
        assert 1 << shift == bt.NODES_PER_ROW
        for node in (0, 1, 255, 256, 257, 1998, 262143):
            r, c = divmod(node, bt.NODES_PER_ROW)
            assert (node & mask, node >> shift) == (c, r)

    def test_a_non_power_of_two_row_width_falls_back_to_division(self,
                                                                 monkeypatch):
        """The shift is an optimisation of one layout, not the layout.
        If NODES_PER_ROW ever stops being a power of two, the emitter has
        to stay correct rather than mask against the wrong number."""
        monkeypatch.setattr(bt, 'NODES_PER_ROW', 77)
        src = bt.node_fetch_glsl()
        assert '(node % _BVH_NPR)' in src and '(node / _BVH_NPR)' in src
        assert '&' not in src.split('ivec2 _bvhTexel')[1].split('}')[0]

    def test_the_traversal_costs_two_fetches_per_node_visit(self):
        """What the accessor path actually charges, counted rather than
        assumed — the number the texture/array A/B is trying to explain.

        Both bounds are read before the test that rejects the node, and
        both are needed for it: the box distance is
        ``max(min - p, max(p - max, 0))``. So a rejected node still costs
        two fetches, and most visited nodes are rejected — that is what a
        BVH is. The third fetch, the children, is paid only by an
        interior node that was not rejected.
        """
        _pre, scene = _emitter(100).emit()
        body = scene[:scene.index('if (_bd2 > d * d) continue;')]
        assert body.count('_bvhMin(_nd)') == 1
        assert body.count('_bvhMax(_nd)') == 1
        assert '_bvhKids' not in body
        after = scene[scene.index('if (_bd2 > d * d) continue;'):]
        assert after.count('_bvhKids(_nd)') == 1


# ── the array table, kept for measurement ────────────────────────────────────
#
# Moving the node table into a texture fixed the compile and cost the
# starfighter 2.5x at 1280x800 — 37.601 ms to 94.844 ms. A cause cannot
# be assigned to that without measuring one accessor against the other on
# the same scene at the same resolution, so the shape #211 replaced is
# emitted again behind `--bvh-table array`.
#
# What makes the comparison worth anything is that only the accessor
# differs: the traversal source is byte-identical between the two, which
# is what the first test below pins.

class TestTheArrayTableIsAnABPathAndNothingElse:

    def test_the_traversal_is_identical_between_the_two(self):
        """Otherwise the A/B measures two changes and attributes both to
        one of them."""
        em = _emitter(13)
        previous = bvh.set_node_table('array')
        try:
            _pre_a, scene_a = em.emit()
            id_a = em.emit_instance_id()
        finally:
            bvh.set_node_table(previous)
        _pre_t, scene_t = em.emit()
        assert scene_a == scene_t
        assert id_a == em.emit_instance_id()

    def test_the_accessor_signatures_are_the_same_three(self):
        nodes = _nodes(13)
        for text in (bt.node_array_glsl(nodes), bt.node_fetch_glsl()):
            for fn in ('_bvhMin', '_bvhMax', '_bvhKids'):
                assert f'vec4 {fn}(int node)' in text

    def test_the_array_path_declares_no_sampler(self):
        """The uniform is simply absent; glUniform1i on a location of -1
        is a no-op, so the viewport's unconditional bind is harmless."""
        assert 'sampler2D' not in bt.node_array_glsl(_nodes(13))

    def test_texture_is_what_ships(self):
        assert bvh.node_table() == 'texture'
        pre, _scene = _emitter(13).emit()
        assert 'sampler2D' in pre

    def test_an_unknown_mode_is_refused(self):
        with pytest.raises(ValueError, match='node table mode'):
            bvh.set_node_table('buffer')

    def test_set_returns_the_previous_value(self):
        previous = bvh.set_node_table('array')
        try:
            assert previous == 'texture'
            assert bvh.node_table() == 'array'
        finally:
            bvh.set_node_table(previous)


class TestTheArrayTableRefusesTheSizeThatFailed:
    """It is the path that could not compile. It has to say so at the
    size where that starts, rather than emitting a shader the driver
    will reject with a message about type constructors."""

    def test_the_starfighter_scale_fits(self):
        """13 instances, 25 nodes — the scene the A/B is actually for."""
        fits, longest = bt.array_table_fits(_nodes(13))
        assert fits and longest < bt.MAX_ARRAY_LINE_CHARS

    def test_a_thousand_instances_does_not(self):
        fits, longest = bt.array_table_fits(_nodes(1000))
        assert not fits
        # The shader Andrew's card rejected carried 21 292 characters on
        # one line. Reproducing that order of magnitude is the point:
        # this is the same shape, not a smaller stand-in for it.
        assert longest > 20000

    def test_emitting_it_raises_rather_than_producing_the_bad_shader(self):
        with pytest.raises(ValueError) as e:
            bt.node_array_glsl(_nodes(1000))
        assert 'C1068' in str(e.value)
        assert '1999' in str(e.value).replace(' ', '')

    def test_the_emitter_propagates_the_refusal(self):
        em = _emitter(1000)
        previous = bvh.set_node_table('array')
        try:
            with pytest.raises(ValueError, match='C1068'):
                em.emit()
        finally:
            bvh.set_node_table(previous)

    def test_the_ceiling_is_the_one_the_default_path_is_held_to(self):
        """Two numbers that must not drift apart: the guard above says no
        emitted line reaches 2 000 characters, and this path is refused
        at the same length rather than at a node count."""
        assert bt.MAX_ARRAY_LINE_CHARS == 2000

    def test_the_measurement_formats_the_table_it_reports_on(self):
        """`array_table_fits` must not estimate. The driver counted
        characters in a constructor, so this counts the characters that
        would actually be emitted."""
        nodes = _nodes(13)
        _fits, longest = bt.array_table_fits(nodes)
        emitted = max(len(line)
                      for line in bt.node_array_glsl(nodes).splitlines())
        assert longest == emitted


class TestTheArrayTableCarriesTheSameNumbers:
    """Different accessor, same tree. If the two paths disagreed about a
    node the A/B would be comparing two scenes."""

    def test_the_two_paths_are_float32_equivalent_not_bit_identical(self):
        """Worth pinning because the difference is visible in a
        measurement someone will take.

        The array literals are `%.7g`; the texture carries float32. They
        agree to about seven digits, which moves a node bound by up to
        ~4e-7 and sends a handful of prune decisions the other way — the
        starfighter counts 127 659 524 leaf evaluations through the
        texture and 127 659 521 through the array. Rounding, not a
        disagreement about the tree, and 2.4e-8 of the total.

        A test asserting exact equality here would fail, and one
        asserting nothing would let a real divergence through.
        """
        nodes = _nodes(13)
        rows = bt.pack_bvh_nodes(nodes)
        text = bt.node_array_glsl(nodes)
        body = text.split('_bvhMinX[_BVH_AN] = float[')[1]
        body = body.split('(', 1)[1].split(')')[0]
        literals = [float(v) for v in body.split(',')]
        texels = [bt.unpack_node(rows, i)['min'][0] for i in range(len(nodes))]

        assert literals == pytest.approx(texels, rel=1e-6, abs=0)
        assert any(a != b for a, b in zip(literals, texels)), (
            'if these ever become bit-identical the docstring in '
            'node_array_glsl is wrong and should be corrected')

    def test_every_node_matches_the_packed_texture(self):
        nodes = _nodes(9)
        rows = bt.pack_bvh_nodes(nodes)
        text = bt.node_array_glsl(nodes)

        def column(name):
            body = text.split(f'{name}[_BVH_AN] = float[')[1]
            body = body.split('(', 1)[1].split(')')[0]
            return [float(v) for v in body.split(',')]

        for i in range(len(nodes)):
            node = bt.unpack_node(rows, i)
            assert column('_bvhMinX')[i] == pytest.approx(node['min'][0],
                                                          rel=1e-6)
            assert column('_bvhRad')[i] == pytest.approx(node['radius'],
                                                         rel=1e-6)
            assert column('_bvhPart')[i] == node['part_idx']
            assert column('_bvhLeft')[i] == node['left']
            assert column('_bvhRight')[i] == node['right']

    def test_an_interior_nodes_negative_part_index_survives(self):
        nodes = _nodes(9)
        text = bt.node_array_glsl(nodes)
        parts = text.split('_bvhPart[_BVH_AN] = float[')[1]
        parts = parts.split('(', 1)[1].split(')')[0]
        assert any(float(v) < 0 for v in parts.split(','))


# ── the switch that was prepared, measured, and removed ──────────────────────
#
# `auto` chose the array path below the size at which its longest emitted
# line reaches the driver-safe ceiling -- about 90 instances -- on the
# reading that the array was the faster of the two down there. llvmpipe
# put the array 1.16x ahead and an earlier 1280x800 laptop pair put the
# texture 2.5x behind, so the sign looked settled and only the size was
# in doubt.
#
# Andrew's RTX PRO 2000, starfighter (13 instances) at 1854x1131,
# timer_query, n=120, 2026-09-09:
#
#     array     240.1 ms      4.2 fps
#     texture   158.8 ms      6.3 fps     1.51x FASTER
#
# Thirteen instances is exactly where `auto` would have taken the array.
# So it was a switch to the slower path, and it is gone rather than
# redefined -- a mode whose name says "choose" and whose behaviour is
# "always texture" is a trap for the next reader.
#
# The character ceiling stays, because it is not about speed: at 1 999
# nodes the array table is 21 292 characters on one line and the driver
# answers `error C1068: too much data in type constructor`. The array
# path now refuses above it instead of emitting it.

class TestTheAutoModeIsGoneAndTheCeilingIsNot:

    def test_the_default_is_the_texture(self):
        assert bvh.node_table() == 'texture'

    def test_auto_is_no_longer_a_mode(self):
        assert bvh.NODE_TABLE_MODES == ('texture', 'array')
        with pytest.raises(ValueError, match='node table mode'):
            bvh.set_node_table('auto')

    def test_an_unknown_mode_is_still_refused(self):
        with pytest.raises(ValueError, match='node table mode'):
            bvh.set_node_table('buffer')

    def test_an_explicit_mode_passes_through_untouched(self):
        assert bvh.resolve_node_table(_nodes(1000), 'texture') == 'texture'
        assert bvh.resolve_node_table(_nodes(4), 'array') == 'array'

    def test_it_reads_the_live_mode_when_not_told_one(self):
        previous = bvh.set_node_table('array')
        try:
            assert bvh.resolve_node_table(_nodes(4)) == 'array'
        finally:
            bvh.set_node_table(previous)

    def test_the_array_path_refuses_a_table_it_cannot_emit(self):
        """The one thing that must not happen quietly. At 1 000 instances
        the array table is tens of thousands of characters on a line and
        #224 is what that looks like from the outside: a driver error on
        the one machine with a card. The refusal names the count and the
        ceiling instead."""
        with pytest.raises(ValueError, match='2 000-character'):
            bvh.resolve_node_table(_nodes(1000), 'array')

    def test_the_two_sides_of_the_ceiling_still_differ(self):
        """A boundary test that never crosses the boundary proves
        nothing. These two counts sit either side of it for this
        geometry, and the ceiling is in characters because geometry whose
        coordinates format longer reaches it sooner."""
        below, above = _nodes(90), _nodes(91)
        assert bt.array_table_fits(below)[0]
        assert not bt.array_table_fits(above)[0]
        assert bvh.resolve_node_table(below, 'array') == 'array'
        with pytest.raises(ValueError):
            bvh.resolve_node_table(above, 'array')

    def test_the_shipped_path_emits_a_texture_at_every_size(self):
        """Including thirteen instances, where `auto` would have taken
        the array. This is the case the card measured 1.51x faster."""
        for n in (13, 1000):
            pre, _scene = _emitter(n).emit()
            assert 'sampler2D' in pre
            assert 'float[' not in pre

    def test_the_traversal_is_the_same_either_side(self):
        """The two representations must agree about what they answer, so
        that an A/B measures storage and not shape."""
        previous = bvh.set_node_table('array')
        try:
            _pre_a, scene_a = _emitter(13).emit()
        finally:
            bvh.set_node_table(previous)
        _pre_b, scene_b = _emitter(1000).emit()
        # Node counts differ, so the stack depth constant does; the
        # traversal body around it must not.
        body = 'vec4 _nmin = _bvhMin(_nd);'
        assert body in scene_a and body in scene_b
        assert scene_a.count('_bvhKids(_nd)') == scene_b.count('_bvhKids(_nd)')
