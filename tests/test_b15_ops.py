"""
tests/test_b15_ops.py
=====================
Part.move_body / delete_body / split / intersect / Part.derived
register features, refuse bad inputs, and survive pickle /
.kenforma load. B-rep volume is ``tests/test_b15_ops_occ.py``.
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import (
    UNBUILT_FEATURE_KINDS,
    boolean_operand_names,
    propagate_all,
)
from kenforma.geometry.face import FaceStatus
from kenforma.part import FeatureNode, Material, Part, _PUBLIC_PART_METHODS
from kenforma.part.multibody import (
    BAD_COPY,
    BAD_ROTATE,
    BAD_SPLIT_NAMES,
    BAD_TRANSLATE,
    BODY_OP_KINDS,
    DELETE_NEEDS_BODY,
    DERIVED_NEEDS_PART,
    DERIVED_NEEDS_PLANE,
    EMPTY_INTERSECT,
    INTERSECT_NEEDS_BODIES,
    MOVE_NEEDS_BODY,
    OCC_REQUIRED,
    ONLY_BODY,
    PLANE_MISSES,
    SPLIT_NAME_TAKEN,
    SPLIT_NEEDS_PLANE,
    UNKNOWN_BODY,
    named_bodies,
    part_has_body_op,
    unknown_body,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _box(*, extra=None, origin=(0.0, 0.0), size=10.0, name='Pad'):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    ox, oy = origin

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (ox * mm, oy * mm), ((ox + size) * mm, oy * mm),
            ((ox + size) * mm, (oy + size) * mm), (ox * mm, (oy + size) * mm),
        ])
        return sk

    part.extrude(outline, depth=size * mm, name=name)
    if extra is not None:
        extra(part)
    return part


def _two_cubes(*, overlap=False):
    part = Part(
        name='pair',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='a_sk')
    def a(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    left = part.extrude(a, depth=10 * mm, name='A')

    ox = 5.0 if overlap else 20.0

    @part.sketch(part.XY_plane, name='b_sk')
    def b(sk):
        sk.polyline([
            (ox * mm, 0 * mm), ((ox + 10) * mm, 0 * mm),
            ((ox + 10) * mm, 10 * mm), (ox * mm, 10 * mm),
        ])
        return sk

    right = part.extrude(b, depth=10 * mm, name='B')
    part.union(left, right, merge=False, name='Join')
    return part, left, right


def _three_cubes(*, overlap=True):
    part = Part(
        name='triple',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    def _cube(ox, oy, name):
        @part.sketch(part.XY_plane, name=f'{name}_sk')
        def profile(sk):
            sk.polyline([
                (ox * mm, oy * mm), ((ox + 10) * mm, oy * mm),
                ((ox + 10) * mm, (oy + 10) * mm), (ox * mm, (oy + 10) * mm),
            ])
            return sk
        return part.extrude(profile, depth=10 * mm, name=name)

    if overlap:
        a = _cube(0.0, 0.0, 'A')
        b = _cube(5.0, 5.0, 'B')
        c = _cube(3.0, 3.0, 'C')
    else:
        a = _cube(0.0, 0.0, 'A')
        b = _cube(20.0, 0.0, 'B')
        c = _cube(40.0, 0.0, 'C')
    part.union(a, b, c, merge=False, name='Join')
    return part


def _state(part):
    return (
        part.n_features,
        dict(part._counters),
        part.named_bodies(),
        tuple(node.name for node in part._features),
    )


class TestTheKindsAreShipped:

    def test_body_ops_are_not_unbuilt(self):
        for kind in BODY_OP_KINDS:
            assert kind not in UNBUILT_FEATURE_KINDS

    def test_they_are_public_part_methods(self):
        assert BODY_OP_KINDS <= _PUBLIC_PART_METHODS

    def test_the_evaluator_handles_them_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry import multibody
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS,
            step_export_source,
        )
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        for kind in ('move_body', 'delete_body', 'split', 'intersect', 'derived'):
            assert get_feature(kind).occ_eval == f'kenforma.geometry.multibody:build_{kind}'
            assert kind in SHIPPED_FEATURE_KINDS
        assert hasattr(multibody, 'build_move_body')
        assert hasattr(multibody, 'build_delete_body')
        assert hasattr(multibody, 'build_split')
        assert hasattr(multibody, 'build_intersect')
        assert hasattr(multibody, 'build_derived')

    def test_cache_and_freeze_gates_share_part_has_body_op(self):
        from kenforma.geometry.format_spec import step_export_source

        source = step_export_source()
        assert 'part_has_body_op' in source
        # Cache (use_cache=False) and frozen seed/resume.
        assert source.count('part_has_body_op(') >= 2
        assert 'or part_has_body_op(self)' in source
        assert 'and not part_has_body_op(self)' in source

    def test_part_has_body_op_is_true_for_any_b15_kind(self):
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator.__new__(FeatureEvaluator)
        ev._part_has_body_op = None
        ev._part = _box()
        assert part_has_body_op(ev) is False
        ev._part_has_body_op = None
        ev._part.split(
            ev._part.offset_plane(ev._part.YZ_plane, 5 * mm),
            names=('A', 'B'), name='S',
        )
        assert part_has_body_op(ev) is True
        assert ev._part_has_body_op is True

    def test_split_follow_on_refusal_does_not_say_union(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        ev = FeatureEvaluator.__new__(FeatureEvaluator)
        ev._multibody_union = True
        ev._multibody_source = 'split'
        with pytest.raises(FeatureBuildError) as exc:
            ev._require_not_multibody_union(FeatureNode(
                name='Boss', kind='extrude', params={}))
        message = str(exc.value)
        assert 'extrude needs one solid' in message
        assert 'multi-body split' in message
        assert 'union (merge=False)' not in message
        assert 'Use merge=True' not in message

        ev._multibody_source = 'intersect'
        with pytest.raises(FeatureBuildError) as exc:
            ev._require_not_multibody_union(FeatureNode(
                name='Boss', kind='extrude', params={}))
        assert 'multi-body intersect' in str(exc.value)
        assert 'Use merge=True' not in str(exc.value)

        ev._multibody_source = 'union'
        with pytest.raises(FeatureBuildError) as exc:
            ev._require_not_multibody_union(FeatureNode(
                name='Boss', kind='fillet', params={}))
        union_msg = str(exc.value)
        assert 'multi-body union (merge=False)' in union_msg
        assert 'Use merge=True' in union_msg

    def test_fillet_variable_follows_the_same_body_op_guard_as_fillet(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        ev = FeatureEvaluator.__new__(FeatureEvaluator)
        ev._multibody_union = True
        for source in ('split', 'intersect', 'move_body'):
            ev._multibody_source = source
            with pytest.raises(FeatureBuildError) as exc:
                ev._require_not_multibody_union(FeatureNode(
                    name='Round', kind='fillet', params={}))
            fillet_msg = str(exc.value)
            with pytest.raises(FeatureBuildError) as exc:
                ev._require_not_multibody_union(FeatureNode(
                    name='VarRail', kind='fillet_variable', params={}))
            var_msg = str(exc.value)
            assert 'fillet needs one solid' in fillet_msg
            assert 'fillet_variable needs one solid' in var_msg
            assert f'multi-body {source}' in fillet_msg
            assert f'multi-body {source}' in var_msg
            assert 'Use merge=True' not in var_msg
        ev._multibody_union = False
        ev._multibody_source = None
        ev._require_not_multibody_union(FeatureNode(
            name='VarRail', kind='fillet_variable', params={}))

    def test_body_op_tracker_sets_the_flag_from_the_map(self):
        from kenforma.export.step import FeatureEvaluator

        ev = FeatureEvaluator.__new__(FeatureEvaluator)
        ev._multibody_union = False
        ev._multibody_source = None
        ev._body_shapes = {'A': object(), 'B': object()}
        ev._note_applied_feature(FeatureNode(
            name='S', kind='split', params={}))
        assert ev._multibody_union is True
        assert ev._multibody_source == 'split'
        ev._body_shapes = {'Keep': object()}
        ev._note_applied_feature(FeatureNode(
            name='Keep', kind='intersect', params={}))
        assert ev._multibody_union is False
        assert ev._multibody_source is None


class TestNamedBodies:

    def test_one_extrude_is_one_body(self):
        part = _box()
        assert part.named_bodies() == ('Pad',)
        assert named_bodies(part) == ('Pad',)

    def test_merge_false_union_keeps_operand_names(self):
        part, _a, _b = _two_cubes()
        assert part.named_bodies() == ('A', 'B')


class TestPartMoveBody:

    def test_it_registers_the_feature(self):
        part = _box()
        node = part.move_body(
            'Pad',
            translate=(10 * mm, 0 * mm, 0 * mm),
            name='Shift',
        )
        assert node.kind == 'move_body'
        assert node.params['body'] == 'Pad'
        assert node.params['translate_si'] == pytest.approx((0.01, 0.0, 0.0))
        assert node.params['rotate_si'] == pytest.approx((0.0, 0.0, 0.0))
        assert node.params['copy'] is False
        assert part.get_feature('Shift') is node

    def test_auto_name_is_move1(self):
        part = _box()
        node = part.move_body('Pad', translate=(1 * mm, 0 * mm, 0 * mm))
        assert node.name == 'Move1'

    def test_copy_adds_a_named_body(self):
        part = _box()
        node = part.move_body(
            part.get_feature('Pad'),
            translate=(20 * mm, 0 * mm, 0 * mm),
            copy=True,
            name='Copy',
        )
        assert node.params['copy'] is True
        assert node.params['copy_name'] == 'Copy'
        assert part.named_bodies() == ('Pad', 'Copy')

    def test_a_bare_float_translate_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.move_body('Pad', translate=(10, 0, 0))

    def test_a_bad_translate_shape_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.move_body('Pad', translate=(10 * mm, 0 * mm))
        assert str(exc.value) == BAD_TRANSLATE

    def test_a_bad_rotate_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.move_body('Pad', rotate=90 * degree)
        assert str(exc.value) == BAD_ROTATE

    def test_copy_must_be_bool(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.move_body('Pad', copy='yes')
        assert str(exc.value) == BAD_COPY

    def test_missing_body_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.move_body(None)
        assert str(exc.value) == MOVE_NEEDS_BODY

    def test_unknown_body_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.move_body('NoSuch')
        assert str(exc.value) == unknown_body('move_body', 'NoSuch', ('Pad',))
        assert UNKNOWN_BODY


class TestPartDeleteBody:

    def test_the_only_body_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.delete_body('Pad')
        assert str(exc.value) == ONLY_BODY.format(body='Pad')

    def test_it_registers_after_a_copy(self):
        part = _box()
        part.move_body('Pad', translate=(20 * mm, 0 * mm, 0 * mm),
                       copy=True, name='Copy')
        node = part.delete_body('Copy', name='Drop')
        assert node.kind == 'delete_body'
        assert node.params['body'] == 'Copy'
        assert part.named_bodies() == ('Pad',)

    def test_unknown_body_is_refused(self):
        part = _box()
        part.move_body('Pad', translate=(20 * mm, 0 * mm, 0 * mm),
                       copy=True, name='Copy')
        with pytest.raises(ValueError) as exc:
            part.delete_body('Ghost')
        assert str(exc.value) == unknown_body(
            'delete_body', 'Ghost', ('Pad', 'Copy'))

    def test_missing_body_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.delete_body(None)
        assert str(exc.value) == DELETE_NEEDS_BODY


class TestPartSplit:

    def test_it_registers_named_halves(self):
        part = _box()
        node = part.split(part.YZ_plane, name='Halves')
        assert node.kind == 'split'
        assert node.params['plane_kind'] == 'YZ'
        assert node.params['result_names'] == (
            ['Halves.positive', 'Halves.negative'])
        assert part.named_bodies() == (
            'Halves.positive', 'Halves.negative')

    def test_auto_name_is_split1(self):
        part = _box()
        node = part.split(part.offset_plane(part.YZ_plane, 5 * mm))
        assert node.name == 'Split1'
        assert node.params['result_names'] == [
            'Split1.positive', 'Split1.negative']

    def test_custom_names(self):
        part = _box()
        node = part.split(part.YZ_plane, names=('Left', 'Right'))
        assert node.params['result_names'] == ['Left', 'Right']
        assert part.named_bodies() == ('Left', 'Right')

    def test_bad_names_are_refused(self):
        part = _box()
        before = _state(part)
        with pytest.raises(ValueError) as exc:
            part.split(part.YZ_plane, names=('OnlyOne',))
        assert str(exc.value) == BAD_SPLIT_NAMES
        assert _state(part) == before
        assert part._counters.get('Split', 0) == 0
        assert part.get_feature('Split1') is None

    def test_duplicate_half_names_are_refused(self):
        part = _box()
        before = _state(part)
        with pytest.raises(ValueError) as exc:
            part.split(part.YZ_plane, names=('A', 'A'))
        assert str(exc.value) == SPLIT_NAME_TAKEN.format(name='A')
        assert _state(part) == before
        assert part.n_features == before[0]
        assert part._counters == before[1]

    def test_a_live_body_name_is_refused(self):
        part, _a, _b = _two_cubes()
        before = _state(part)
        with pytest.raises(ValueError) as exc:
            part.split(part.YZ_plane, body='A', names=('B', 'Left'))
        assert str(exc.value) == SPLIT_NAME_TAKEN.format(name='B')
        assert _state(part) == before
        assert part.named_bodies() == ('A', 'B')

    def test_a_non_principal_plane_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.split('not-a-plane')
        assert str(exc.value) == SPLIT_NEEDS_PLANE


class TestPartIntersect:

    def test_it_registers_the_feature(self):
        part, a, b = _two_cubes(overlap=True)
        node = part.intersect(a, b, name='Keep')
        assert node.kind == 'intersect'
        assert node.params['bodies'] == ['A', 'B']
        assert part.named_bodies() == ('Keep',)

    def test_fewer_than_two_bodies_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.intersect('Pad')
        assert str(exc.value) == INTERSECT_NEEDS_BODIES

    def test_unknown_body_is_refused(self):
        part, _a, _b = _two_cubes(overlap=True)
        with pytest.raises(ValueError) as exc:
            part.intersect('A', 'Ghost')
        assert str(exc.value) == unknown_body(
            'intersect', 'Ghost', ('A', 'B'))
        assert EMPTY_INTERSECT
        assert PLANE_MISSES

    def test_three_bodies_mark_every_operand(self):
        part = _three_cubes(overlap=True)
        node = part.intersect('A', 'B', 'C', name='Keep')
        assert boolean_operand_names(node) == ['A', 'B', 'C']
        assert part.named_bodies() == ('Keep',)
        reg = propagate_all(part)
        removed = {face.identifier for face in reg.all_faces()
                   if face.status is FaceStatus.REMOVED}
        assert any(name.startswith('A.') for name in removed)
        assert any(name.startswith('B.') for name in removed)
        assert any(name.startswith('C.') for name in removed)


class TestPartDerived:

    def test_it_creates_a_linked_part(self):
        src = _box()
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        assert derived is not src
        assert derived._derived_source is src
        node = derived.get_feature('left')
        assert node.kind == 'derived'
        assert node.params['plane_kind'] == 'YZ'
        assert node.params['source'] == 'block'
        assert derived.named_bodies() == ('left',)

    def test_a_non_part_source_is_refused(self):
        with pytest.raises(TypeError) as exc:
            Part.derived('nope', mirror=None)
        assert str(exc.value) == DERIVED_NEEDS_PART.format(got='str')

    def test_a_missing_plane_is_refused(self):
        src = _box()
        with pytest.raises(ValueError) as exc:
            Part.derived(src, mirror=None)
        assert str(exc.value) == DERIVED_NEEDS_PLANE


class TestB15UndoAndRoundTrip:

    def test_undo_removes_the_features(self):
        part = _box()
        part.move_body('Pad', translate=(5 * mm, 0 * mm, 0 * mm), name='Shift')
        part.split(part.offset_plane(part.YZ_plane, 5 * mm), name='Halves')
        assert part.get_feature('Halves') is not None
        assert part.undo()
        assert part.get_feature('Halves') is None
        assert part.undo()
        assert part.get_feature('Shift') is None

    def test_pickle_round_trip_keeps_params(self):
        part = _box()
        part.move_body(
            'Pad',
            translate=(10 * mm, 0 * mm, 0 * mm),
            rotate=(0 * degree, 0 * degree, 90 * degree),
            copy=True,
            name='Copy',
        )
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('Copy')
        assert node.kind == 'move_body'
        assert node.params['body'] == 'Pad'
        assert node.params['copy'] is True
        assert node.params['translate_si'] == pytest.approx((0.01, 0.0, 0.0))
        assert restored.named_bodies() == ('Pad', 'Copy')

    def test_derived_pickle_keeps_the_source_link(self):
        src = _box()
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        restored = pickle.loads(pickle.dumps(derived))
        assert restored._derived_source is not None
        assert restored._derived_source.get_feature('Pad') is not None
        node = restored.get_feature('left')
        assert node.kind == 'derived'
        assert node.params['plane_kind'] == 'YZ'

    def test_old_pickle_without_derived_source_loads(self):
        part = _box()
        blob = pickle.dumps(part)
        restored = pickle.loads(blob)
        assert getattr(restored, '_derived_source', None) is None
        assert restored.get_feature('Pad') is not None
        assert restored.named_bodies() == ('Pad',)

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, mm

            part = Part(
                name='block',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def pad_profile(sk):
                sk.polyline(
                    [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                    name='outline',
                )
                return sk

            part.extrude(pad_profile, depth=10 * mm, name='Pad')
            part.move_body(
                'Pad',
                translate=(5 * mm, 0 * mm, 0 * mm),
                copy=True,
                name='Copy',
            )
            part.split(
                part.offset_plane(part.YZ_plane, 10 * mm),
                body='Pad',
                names=('L', 'R'),
                name='Cut',
            )
        ''')
        loaded = execute_kenforma_source(source)['part']
        assert loaded.get_feature('Copy').kind == 'move_body'
        assert loaded.get_feature('Cut').params['result_names'] == ['L', 'R']
        assert loaded.named_bodies() == ('L', 'R', 'Copy')
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Copy').params == (
            loaded.get_feature('Copy').params)
        assert again.geometry_hash == loaded.geometry_hash

    def test_existing_example_hash_is_unchanged(self):
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run('examples/filleted_block.kenforma')
        assert result.success and result.part is not None
        assert part_geometry_hash(result.part) == (
            'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1'
        )


class TestRefusalLeavesStateUnchanged:
    """A refused call must not spend an auto-name or leave orphans."""

    def test_unknown_body_does_not_consume_move(self):
        part = _box()
        before = _state(part)
        with pytest.raises(ValueError):
            part.move_body('Ghost', translate=(1 * mm, 0 * mm, 0 * mm))
        assert _state(part) == before
        assert part._counters.get('Move', 0) == 0

    def test_only_body_does_not_consume_delete(self):
        part = _box()
        before = _state(part)
        with pytest.raises(ValueError) as exc:
            part.delete_body('Pad')
        assert str(exc.value) == ONLY_BODY.format(body='Pad')
        assert _state(part) == before
        assert part._counters.get('Delete', 0) == 0

    def test_bad_split_names_do_not_consume_split1(self):
        part = _box()
        n = part.n_features
        counters = dict(part._counters)
        with pytest.raises(ValueError) as exc:
            part.split(part.YZ_plane, names=('OnlyOne',))
        assert str(exc.value) == BAD_SPLIT_NAMES
        assert part.n_features == n
        assert part._counters == counters
        assert part.get_feature('Split1') is None
        assert part.named_bodies() == ('Pad',)


class TestPinnedRefusalSentences:

    def test_occ_required_names_the_op(self):
        assert OCC_REQUIRED.format(op='move_body') == (
            'pythonocc-core is required for Part.move_body.')
        assert OCC_REQUIRED.format(op='split') == (
            'pythonocc-core is required for Part.split.')

    def test_require_occ_raises_the_sentence(self, monkeypatch):
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry import multibody

        def boom():
            raise ImportError('blocked')

        monkeypatch.setattr(multibody, '_import_occ', boom)
        with pytest.raises(FeatureBuildError) as exc:
            multibody.require_occ('split')
        assert str(exc.value) == OCC_REQUIRED.format(op='split')
