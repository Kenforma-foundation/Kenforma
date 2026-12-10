"""
docs/design/fillet-variable-setback.md — authoring, hash, names,
expected attrs, seam reach. Public ``radius=(r0, r1)``.

Section 7 tests here: 3, 4, 5, 6, 7, 9, 13, 15, 16.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.build_order import check_build_order
from kenforma.color import ColorRegistry
from kenforma.drawing.binding.expected import expected_attrs
from kenforma.geometry.hashing import (
    GEOMETRY_HASH_VERSION,
    face_geometry_hash,
    feature_geometry_hash,
    part_geometry_hash,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

from tests.test_geometry_hash import EXAMPLE_HASHES


REPO = Path(__file__).resolve().parent.parent
SETBACK_SENTENCE = (
    "Part.fillet cannot apply a vertex setback: OpenCASCADE's "
    "BRepFilletAPI_MakeFillet has no setback-distance API. The vertex "
    "blend, when three filleted edges meet, is computed from the incoming "
    "radii only. See the Later row Variable/face fillet setbacks."
)

#: main's feature_geometry_hash of the three constant nodes in test 4.
NAMED_EDGE_HASH = (
    '635e9d6de48eb4b2ae0cc9aab3f91183d937f9df12718e0667911d81053cb775'
)
WHOLE_FACE_HASH = (
    '12a11b76dc6435d1972911218c65c0e07a4de1daa152bba474464bf5fd01e8ed'
)
LATER_OK_HASH = (
    '97643ee35f105aa9f60802a4335366cdb034def15fb8cd089e34829e3e36806c'
)


def _cube() -> Part:
    part = Part(
        name='h',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='Box')
    return part


def _store_radius_end(node, end_mm: float) -> None:
    """Test-only hook: write ``radius_end_si`` without a public 2-tuple."""
    node.params['radius_end_si'] = float(end_mm) / 1000.0


def _rounding_names(part):
    return sorted(
        face.identifier for face in part.named_faces()
        if face.identifier.endswith(('.fillet', '.chamfer'))
    )


class TestSetbackIsRefusedAtAuthoring:
    """Section 7 test 9 and the §1.2 / §1.4 setback row."""

    def test_setback_raises_the_named_sentence(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(TypeError) as caught:
            part.fillet('Box.top.edge_0', radius=1 * mm, setback=1 * mm)
        assert str(caught.value) == SETBACK_SENTENCE
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_setback_zero_pair_is_still_refused(self):
        part = _cube()
        with pytest.raises(TypeError) as caught:
            part.fillet(
                'Box.top', radius=1 * mm, setback=(0 * mm, 0 * mm),
            )
        assert str(caught.value) == SETBACK_SENTENCE

    def test_setback_is_not_stored(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        assert 'setback' not in node.params
        assert 'setback_si' not in node.params

    def test_chamfer_has_no_setback_parameter(self):
        part = _cube()
        with pytest.raises(TypeError, match='setback'):
            part.chamfer('Box.top', distance=1 * mm, setback=1 * mm)

    def test_production_tree_has_no_setback_store_or_occ_call(self):
        # PR #4723 shipped setback fillets in the dedicated @register_feature
        # plugin kenforma/features/fillet_setback.py; legacy Part.fillet stays
        # setback-free.
        hits = []
        for path in (REPO / 'kenforma').rglob('*.py'):
            rel = path.relative_to(REPO).as_posix()
            if rel == 'kenforma/features/fillet_setback.py':
                continue
            text = path.read_text(encoding='utf-8')
            if 'setback_si' in text or 'SetBack' in text:
                hits.append(rel)
        assert hits == []


class TestPublicTwoTuple:
    """Section 7 test 3 — public ``radius=(r0, r1)`` authoring table."""

    def test_two_tuple_stores_radius_end_si(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var',
        )
        assert node.params['radius_si'] == pytest.approx(0.001)
        assert node.params['radius_end_si'] == pytest.approx(0.003)
        assert node.params['selector_kind'] == 'edge'

    def test_positional_two_tuple_is_valid(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', (1 * mm, 3 * mm), name='Pos')
        assert node.params['radius_end_si'] == pytest.approx(0.003)

    def test_equal_tuple_collapses(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=(2 * mm, 2 * mm), name='Eq',
        )
        assert 'radius_end_si' not in node.params
        assert node.params['radius_si'] == pytest.approx(0.002)

    def test_sum_that_equals_collapses_and_matches_constant_hash(self):
        part = _cube()
        collapsed = part.fillet(
            'Box.top.edge_0',
            radius=(0.1 * mm + 0.2 * mm, 0.3 * mm),
            name='Same',
        )
        constant = part.fillet(
            'Box.top.edge_1', radius=0.3 * mm, name='Same',
        )
        assert 'radius_end_si' not in collapsed.params
        assert feature_geometry_hash(collapsed, part) == feature_geometry_hash(
            constant, part)

    def test_list_is_refused_and_does_not_register(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(TypeError, match='2-tuple of length Quantities'):
            part.fillet('Box.top.edge_0', radius=[1 * mm, 3 * mm])
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_three_tuple_is_refused(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(TypeError, match='2-tuple of length Quantities'):
            part.fillet('Box.top.edge_0', radius=(1 * mm, 2 * mm, 3 * mm))
        assert part.n_features == before

    def test_array_quantity_is_refused(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(TypeError) as caught:
            part.fillet('Box.top.edge_0', radius=(1, 3) * mm)
        assert str(caught.value) == (
            "Part.fillet(radius=...) two-radius is a 2-tuple of "
            "length Quantities, start then end, e.g. "
            "radius=(1*mm, 3*mm); got an array Quantity."
        )
        assert part.n_features == before

    def test_non_length_end_is_kenforma_sentence(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(TypeError, match='each end of the two-radius'):
            part.fillet('Box.top.edge_0', radius=(1 * mm, 2 * degree))
        assert part.n_features == before

    def test_bare_end_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError, match='each end of the two-radius'):
            part.fillet('Box.top.edge_0', radius=(1 * mm, 2))

    def test_nested_law_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError, match='each end of the two-radius'):
            part.fillet(
                'Box.top.edge_0',
                radius=((1 * mm, 3 * mm), 2 * mm),
            )

    def test_whole_face_two_tuple_is_refused(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(TypeError, match='named-edge fillet'):
            part.fillet('Box.top', radius=(1 * mm, 3 * mm))
        assert part.n_features == before

    def test_zero_start_is_refused_and_does_not_register(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(ValueError, match='must be positive'):
            part.fillet(
                'Box.top.edge_0', radius=(0 * mm, 3 * mm), name='Bad',
            )
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_negative_end_is_refused_and_does_not_register(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(ValueError, match='must be positive'):
            part.fillet(
                'Box.top.edge_0', radius=(1 * mm, -3 * mm), name='Bad',
            )
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_chamfer_tuple_never_reaches_the_two_radius_parser(self):
        part = _cube()
        with pytest.raises(TypeError, match='requires a length Quantity'):
            part.chamfer('Box.top', distance=(1 * mm, 3 * mm))


class TestFiniteRadius:
    """S1: finite check on the shared fillet/chamfer path.

    The check lives in ``_round_edges_of_face``, so chamfer inherits
    it. That is pinned here rather than scoped to fillet only: a
    non-finite chamfer distance would otherwise register (``nan <= 0``
    is false).
    """

    def test_fillet_nan_is_refused_and_does_not_register(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(ValueError, match='must be a finite length'):
            part.fillet('Box.top.edge_0', radius=float('nan') * mm)
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_fillet_inf_is_refused_and_does_not_register(self):
        part = _cube()
        before = part.n_features
        names = [node.name for node in part.features]
        with pytest.raises(ValueError, match='must be a finite length'):
            part.fillet('Box.top.edge_0', radius=float('inf') * mm)
        assert part.n_features == before
        assert [node.name for node in part.features] == names

    def test_chamfer_nan_is_refused_on_the_shared_path(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(ValueError, match='must be a finite length'):
            part.chamfer('Box.top.edge_0', distance=float('nan') * mm)
        assert part.n_features == before

    def test_chamfer_inf_is_refused_on_the_shared_path(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(ValueError, match='must be a finite length'):
            part.chamfer('Box.top.edge_0', distance=float('inf') * mm)
        assert part.n_features == before


class TestHashFreeze:
    """Section 7 test 4."""

    def test_geometry_hash_version_stays_one(self):
        assert GEOMETRY_HASH_VERSION == 1

    @pytest.mark.parametrize('name', [
        'filleted_block', 'open_box', 'sae_manifold', 'castle_dice_tower',
        'chamfered_block', 'variable_radius_fillet',
    ])
    def test_fillet_and_chamfer_example_pins_are_unchanged(self, name):
        assert name in EXAMPLE_HASHES

    def test_constant_named_edge_digest(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=2 * mm, name='R1')
        assert feature_geometry_hash(node, part) == NAMED_EDGE_HASH
        assert 'radius_end_si' not in node.params

    def test_constant_whole_face_digest(self):
        part = _cube()
        node = part.fillet('Box.top', radius=2 * mm, name='R1')
        assert feature_geometry_hash(node, part) == WHOLE_FACE_HASH
        assert 'radius_end_si' not in node.params

    def test_later_features_ok_digest(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=2 * mm, name='R1',
            later_features_ok=True,
        )
        assert feature_geometry_hash(node, part) == LATER_OK_HASH

    def test_public_pair_hash_follows_stored_ends(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='A',
        )
        forward = feature_geometry_hash(node, part)
        node.params['radius_si'] = 0.003
        node.params['radius_end_si'] = 0.001
        assert feature_geometry_hash(node, part) != forward
        other = _cube()
        collapsed = other.fillet(
            'Box.top.edge_0', radius=(2 * mm, 2 * mm), name='R1',
        )
        assert feature_geometry_hash(collapsed, other) == NAMED_EDGE_HASH

    def test_one_to_three_moves_when_either_end_moves(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='Var')
        constant = feature_geometry_hash(node, part)
        _store_radius_end(node, 3.0)
        one_to_three = feature_geometry_hash(node, part)
        node.params['radius_si'] = 0.0015
        moved_start = feature_geometry_hash(node, part)
        node.params['radius_si'] = 0.001
        node.params['radius_end_si'] = 0.004
        moved_end = feature_geometry_hash(node, part)
        node.params['radius_si'] = 0.003
        node.params['radius_end_si'] = 0.001
        three_to_one = feature_geometry_hash(node, part)
        assert one_to_three != constant
        assert moved_start != one_to_three
        assert moved_end != one_to_three
        assert three_to_one != one_to_three


class TestNamesUnchanged:
    """Section 7 test 5. Names are pure-Python."""

    def test_named_edge_emits_one_side_fillet(self):
        part = _cube()
        part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        _store_radius_end(part.get_feature('R1'), 3.0)
        names = _rounding_names(part)
        assert names == ['Box.top.side_3.fillet']
        assert not any('.vertex_' in face.identifier
                       for face in part.named_faces())
        assert not any('.edge_' in face.identifier
                       and face.identifier.endswith('.fillet')
                       for face in part.named_faces())
        assert part.named_face('Box.top').identifier == 'Box.top'
        assert part.named_face('Box.side_3').identifier == 'Box.side_3'

    def test_alias_survives_constant_to_two_radius(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        rail = part.named_face('Box.top.side_3.fillet')
        part.rename_face(rail.identifier, 'RailAlias')
        constant_hash = face_geometry_hash(rail, part)
        _store_radius_end(node, 3.0)
        assert part.named_face('RailAlias').identifier == rail.identifier
        assert face_geometry_hash(rail, part) != constant_hash


class TestExpectedAttrs:
    """Section 7 test 6."""

    def test_two_radius_rail_is_unknown(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        rail = part.named_face('Box.top.side_3.fillet')
        constant = expected_attrs(rail, part)
        assert constant['kind'] == 'cylinder'
        _store_radius_end(node, 3.0)
        variable = expected_attrs(rail, part)
        assert variable['kind'] == 'unknown'
        assert 'S-shaped two-radius' in variable['reason']


class TestSeamReachUsesMaxRadius:
    """Section 7 test 13."""

    def _cut_inset(self, part, inset_mm: float = 2.0):
        lo = inset_mm * mm
        hi = (20.0 - inset_mm) * mm

        @part.sketch(part.offset_plane(part.XY_plane, offset=20 * mm),
                     name='cut_sk')
        def cut(sk):
            sk.polyline(
                [(lo, lo), (hi, lo), (hi, hi), (lo, hi)],
                name='inset',
            )
            return sk

        part.cut_extrude(cut, depth=5 * mm, name='Cut1')

    def test_two_radius_one_to_three_warns_at_two_mm_inset(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        _store_radius_end(node, 3.0)
        self._cut_inset(part)
        warnings = check_build_order(part)
        assert any('R1' in item and 'Rounding belongs last' in item
                   for item in warnings)

    def test_constant_one_mm_does_not_warn_at_two_mm_inset(self):
        part = _cube()
        part.fillet('Box.top.edge_0', radius=1 * mm, name='R1')
        self._cut_inset(part)
        warnings = check_build_order(part)
        assert not any('R1' in item for item in warnings)


class TestOneNamedEdgeAfterDedup:
    """Section 7 test 16."""

    def test_single_and_deduped_list_accept_a_two_tuple(self):
        part = _cube()
        one = part.fillet(
            ['Box.top.edge_0'], radius=(1 * mm, 3 * mm), name='A',
        )
        assert one.params['selector_kind'] == 'edge'
        assert one.params['radius_end_si'] == pytest.approx(0.003)
        two = part.fillet(
            ['Box.top.edge_0', 'Box.top.edge_0'],
            radius=(1 * mm, 3 * mm), name='B',
        )
        assert two.params['selector_kind'] == 'edge'
        assert two.params['selectors'] == ['Box.top.edge_0']
        assert two.params['radius_end_si'] == pytest.approx(0.003)

    def test_two_distinct_edges_refuse_a_two_tuple(self):
        part = _cube()
        before = part.n_features
        with pytest.raises(TypeError, match='one named edge'):
            part.fillet(
                ['Box.top.edge_0', 'Box.top.edge_1'],
                radius=(1 * mm, 3 * mm), name='Two',
            )
        assert part.n_features == before


class TestUndoTwoRadius:
    """Section 7 test 15."""

    def test_undo_restores_constant_node(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=2 * mm, name='R1')
        original = part_geometry_hash(part)
        with part.undo_group('to two-radius'):
            node.params['radius_si'] = 0.001
            node.params['radius_end_si'] = 0.003
        assert node.params.get('radius_end_si') == pytest.approx(0.003)
        assert part.undo()
        restored = part.get_feature('R1')
        assert 'radius_end_si' not in restored.params
        assert restored.params['radius_si'] == pytest.approx(0.002)
        assert part_geometry_hash(part) == original

    def test_undo_of_public_two_tuple_restores_the_tree(self):
        part = _cube()
        original = part_geometry_hash(part)
        before = part.n_features
        names = [node.name for node in part.features]
        part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var',
        )
        assert part.get_feature('Var') is not None
        assert part.undo()
        assert part.n_features == before
        assert [node.name for node in part.features] == names
        assert part.get_feature('Var') is None
        assert part_geometry_hash(part) == original


TWO_RADIUS_WITH_SETS = (
    "Part.fillet cannot combine a two-radius pair "
    "(radius=(r0, r1)) with sets="
)
TWO_RADIUS_INSIDE_SET = (
    "Part.fillet cannot put a two-radius pair inside "
    "sets=; a two-radius pair applies to one named edge"
)
TWO_RADIUS_WITH_TANGENT_CHAIN = (
    "Part.fillet cannot combine a two-radius pair "
    "(radius=(r0, r1)) with tangent_chain="
)
TWO_RADIUS_OMIT = (
    "'Var': the viewport can only draw a constant-radius fillet, "
    "and this feature is a two-radius fillet from 1 mm to 3 mm. "
    "The B-rep still builds; drawing a constant radius would "
    "disagree with the solid."
)


class TestTwoRadiusU3Refusals:
    """A 2-tuple does not mix with #2634 sets= or tangent_chain=."""

    def test_tuple_combined_with_sets_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError) as caught:
            part.fillet(
                radius=(1 * mm, 3 * mm),
                sets=[(2 * mm, ['Box.top.edge_0'])],
            )
        assert str(caught.value) == TWO_RADIUS_WITH_SETS

    def test_tuple_inside_a_set_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError) as caught:
            part.fillet(
                sets=[((1 * mm, 3 * mm), ['Box.top.edge_0'])],
            )
        assert str(caught.value) == TWO_RADIUS_INSIDE_SET

    def test_tuple_combined_with_tangent_chain_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError) as caught:
            part.fillet(
                'Box.top.edge_0',
                radius=(1 * mm, 3 * mm),
                tangent_chain=True,
            )
        assert str(caught.value) == TWO_RADIUS_WITH_TANGENT_CHAIN

    def test_tuple_combined_with_tangent_chain_false_is_refused(self):
        part = _cube()
        with pytest.raises(TypeError) as caught:
            part.fillet(
                'Box.top.edge_0',
                radius=(1 * mm, 3 * mm),
                tangent_chain=False,
            )
        assert str(caught.value) == TWO_RADIUS_WITH_TANGENT_CHAIN


class TestViewportOmit:
    """Section 7 test 7. Uses #2634 ``_note_rounding_undrawn``."""

    def test_two_radius_still_uses_append_undrawn(self):
        """U3 two-radius omit stays on last_undrawn; U4 G5 adds record_viewport_omit."""
        assert hasattr(GlslSdfCompiler, 'record_viewport_omit')
        assert '_note_rounding_undrawn' in dir(GlslSdfCompiler)
        assert '_append_undrawn' in dir(GlslSdfCompiler)

    def test_two_radius_compiles_without_raising(self):
        part = _cube()
        part.fillet('Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var')
        compiler = GlslSdfCompiler()
        source = compiler.compile(part)
        assert 'sdf_round_intersect' not in source
        assert ('Var', 'fillet', TWO_RADIUS_OMIT) in compiler.last_undrawn

    def test_undrawn_notice_does_not_name_the_feature_twice(self):
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = _cube()
        part.fillet('Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        notice = _undrawn_notice_text(compiler.last_undrawn)
        assert notice == TWO_RADIUS_OMIT
        assert notice.count("'Var'") == 1
        assert 'Not drawn: Var' not in notice

    def test_suppressed_two_radius_has_no_omit_sentence(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var',
        )
        part.suppress(node)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert not any(
            item[0] == 'Var' for item in compiler.last_undrawn)

    def test_filleted_block_has_no_omit(self):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(REPO / 'examples' / 'filleted_block.kenforma'))
        assert result.part is not None
        compiler = GlslSdfCompiler()
        compiler.compile(result.part)
        assert not any(
            item[1] == 'fillet' for item in compiler.last_undrawn)


class TestEndInsetSitsInsideRunoff:
    """#2893 item 5. Pure math on ``_end_inset_mm``; no OCC.

    On main the 0.25·L cap (L < 0.2 mm) and the 0.05 mm absolute
    ceiling term ``min(0.05, 0.25·L)`` (which binds for L < 1 mm)
    sit farther in than f·L. This pin fails without the 0.5·f·L
    clamp.
    """

    def test_short_edge_inset_is_inside_the_runoff_station(self):
        from kenforma.export import step as step_mod

        # Literals: 0.5·f·L with f = 0.10, not the module constants.
        expected = {
            0.02: 0.001,
            0.1: 0.005,
            0.15: 0.0075,
            0.199: 0.00995,
            0.2: 0.01,
            0.5: 0.025,
            0.99: 0.0495,
        }
        for length, want in expected.items():
            inset = step_mod._end_inset_mm(length)
            assert inset == pytest.approx(want)
            assert inset < 0.10 * length + 1e-15

    def test_twenty_mm_and_metre_insets_are_unchanged(self):
        from kenforma.export import step as step_mod

        assert step_mod._end_inset_mm(20.0) == pytest.approx(0.05)
        assert step_mod._end_inset_mm(20000.0) == pytest.approx(50.0)
        # Without the clamp L = 0.1 mm is 0.025 (0.25·L).
        assert step_mod._end_inset_mm(0.1) == pytest.approx(0.005)
        assert step_mod._end_inset_mm(0.1) != pytest.approx(0.025)
        assert step_mod._end_inset_mm(0.2) == pytest.approx(0.01)
        assert step_mod._end_inset_mm(0.99) == pytest.approx(0.0495)


class TestIssue3461EndStationFollowups:
    """#3461 leftover from #3456: clamp form and 0.05 mm term."""

    def test_runoff_is_min_of_f_and_quarter_edge(self):
        from kenforma.export import step as step_mod

        for length in (0.02, 0.1, 0.2, 1.0, 20.0, 20000.0):
            assert step_mod._runoff_mm(length) == pytest.approx(
                min(0.10, 0.25) * length)

    def test_inset_clamp_uses_runoff_not_raw_f_L(self, monkeypatch):
        """KR-A N1 / QA2 N6: clamp against min(f, 0.25)·L, not raw f·L.

        At the shipping f = 0.10 the two forms match. With f patched
        to 0.40, raw 0.5·f·L at L = 0.1 mm is 0.02; the runoff
        station is 0.25·L, so the inset must be 0.0125.
        """
        import kenforma.export._step.fillet_chamfer as fc

        monkeypatch.setattr(fc, '_ACUTE_END_RUNOFF_FRACTION', 0.40)
        assert fc._runoff_mm(0.1) == pytest.approx(0.025)
        assert fc._end_inset_mm(0.1) == pytest.approx(0.0125)
        assert fc._end_inset_mm(0.1) != pytest.approx(0.02)
        # Shipping f is unchanged for the unpatched literals.
        monkeypatch.setattr(fc, '_ACUTE_END_RUNOFF_FRACTION', 0.10)
        assert fc._end_inset_mm(0.1) == pytest.approx(0.005)

    def test_absolute_inset_is_a_multiple_of_classifier_tolerance(self):
        """#3461 / KR-A S1: literal 0.05 mm; 0.05 / 1e-6 == 5e4."""
        from kenforma.export import step as step_mod

        assert step_mod._EDGE_END_INSET_ABS_MM == 0.05
        assert 0.05 / 1e-6 == pytest.approx(5e4)
        assert 0.05 == pytest.approx(
            5e4 * step_mod._FACE_CLASSIFIER_TOL_MM)
        assert step_mod._EDGE_END_INSET_ABS_OVER_CLASSIFIER == pytest.approx(
            5e4)
        assert step_mod._EDGE_END_INSET_ABS_MM != (
            step_mod._EDGE_END_INSET_ABS_OVER_CLASSIFIER
            * step_mod._FACE_CLASSIFIER_TOL_MM)
        probe = step_mod._end_probe_mm(step_mod._end_inset_mm(20.0))
        assert probe == pytest.approx(0.01)
