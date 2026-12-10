"""
tests/test_flex.py
==================
Part.flex registers a history node, refuses bad inputs, and
survives undo / pickle / .kenforma load. B-rep volume is
``tests/test_flex_occ.py``.
"""

from __future__ import annotations

import math
import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.export.step import FeatureBuildError
from kenforma.geometry import FaceStatus
from kenforma.part.flex import (
    ANGLE_WRAP,
    AXIS_PARALLEL,
    BAD_AXIS,
    BAD_MODE,
    BODY_NOT_SOLID,
    FACE_OP_AFTER_FLEX,
    KWARG_NOT_FOR_MODE,
    MISSING_ANGLE,
    MISSING_DISTANCE,
    MISSING_FACTOR,
    NAMED_FACE_AFTER_FLEX,
    NONPOSITIVE_DEFLECTION,
    NONPOSITIVE_FACTOR,
    SELF_FOLD,
    STRETCH_INVERT,
    SWEEP_BACK,
    TRIM_COINCIDENT,
    TRIM_COUNT,
    TRIM_NOT_PARALLEL,
    ZERO_ANGLE,
    ZERO_DISTANCE,
    bend_collision_message,
    default_deflection_si,
)
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm

from tests.test_geometry_hash import EXAMPLE_HASHES


def _box(*, extra=None, depth=40):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=depth * mm, name='Boss')
    if extra is not None:
        extra(part)
    return part


def _trim(part):
    return (
        part.offset_plane(part.XY_plane, 10 * mm),
        part.offset_plane(part.XY_plane, 30 * mm),
    )


class TestTheUnbuiltKindsLeaveFlexOut:

    def test_flex_is_not_in_it(self):
        assert 'flex' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry import flex
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('flex').occ_eval == 'kenforma.geometry.flex:build_flex'
        assert hasattr(flex, 'build_flex')


class TestPartFlex:

    def test_it_registers_a_bend(self):
        part = _box()
        node = part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=90 * degree, name='Bend1')
        assert node.kind == 'flex'
        assert node.params['body'] == 'Boss'
        assert node.params['mode'] == 'bend'
        assert node.params['angle_si'] == pytest.approx(math.pi / 2.0)
        assert node.params['faceted'] is True
        assert node.params['deflection_si'] > 0.0
        assert node.params['deflection_auto'] is True
        assert 'factor' not in node.params
        assert 'distance_si' not in node.params
        assert 'axis' not in node.params
        assert part.get_feature('Bend1') is node

    def test_auto_name_is_flex1(self):
        part = _box()
        node = part.flex(
            'Boss', 'twist', trim_planes=_trim(part), angle=45 * degree)
        assert node.name == 'Flex1'
        assert node.params['mode'] == 'twist'

    def test_taper_stores_factor_only(self):
        part = _box()
        node = part.flex(
            'Boss', 'taper', trim_planes=_trim(part),
            factor=0.5, name='Tap')
        assert node.params['factor'] == pytest.approx(0.5)
        assert 'angle_si' not in node.params
        assert 'distance_si' not in node.params

    def test_stretch_stores_distance_only(self):
        part = _box()
        node = part.flex(
            'Boss', 'stretch', trim_planes=_trim(part),
            distance=20 * mm, name='Pull')
        assert node.params['distance_si'] == pytest.approx(0.020)
        assert 'angle_si' not in node.params
        assert 'factor' not in node.params

    def test_a_feature_node_body_is_accepted(self):
        part = _box()
        boss = part.get_feature('Boss')
        node = part.flex(
            boss, 'bend', trim_planes=_trim(part),
            angle=30 * degree, name='FromNode')
        assert node.params['body'] == 'Boss'

    def test_named_faces_are_accepted_as_trim_planes(self):
        part = _box(depth=10)
        node = part.flex(
            'Boss', 'twist',
            trim_planes=('Boss.bottom', 'Boss.top'),
            angle=15 * degree, name='FaceTrim')
        assert node.params['trim_planes'] == ['Boss.bottom', 'Boss.top']

    def test_a_bad_mode_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'squash', trim_planes=_trim(part), angle=90 * degree)
        assert str(exc.value) == BAD_MODE.format(value='squash')

    def test_factor_is_refused_on_bend(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=90 * degree, factor=0.5)
        assert str(exc.value) == KWARG_NOT_FOR_MODE.format(
            mode='bend', kwarg='factor')

    def test_angle_is_refused_on_taper(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex(
                'Boss', 'taper', trim_planes=_trim(part),
                factor=0.5, angle=90 * degree)
        assert str(exc.value) == KWARG_NOT_FOR_MODE.format(
            mode='taper', kwarg='angle')

    def test_factor_is_refused_on_stretch(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex(
                'Boss', 'stretch', trim_planes=_trim(part),
                distance=10 * mm, factor=0.5)
        assert str(exc.value) == KWARG_NOT_FOR_MODE.format(
            mode='stretch', kwarg='factor')

    def test_missing_angle_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex('Boss', 'twist', trim_planes=_trim(part))
        assert str(exc.value) == MISSING_ANGLE.format(mode='twist')

    def test_missing_factor_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex('Boss', 'taper', trim_planes=_trim(part))
        assert str(exc.value) == MISSING_FACTOR

    def test_missing_distance_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex('Boss', 'stretch', trim_planes=_trim(part))
        assert str(exc.value) == MISSING_DISTANCE

    def test_a_bare_float_angle_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part), angle=90.0)

    def test_a_zero_angle_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=0 * degree, name='Nope')
        assert str(exc.value) == ZERO_ANGLE.format(name='Nope')

    def test_a_zero_distance_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'stretch', trim_planes=_trim(part),
                distance=0 * mm, name='Nope')
        assert str(exc.value) == ZERO_DISTANCE.format(name='Nope')

    def test_a_nonpositive_factor_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'taper', trim_planes=_trim(part), factor=0.0)
        assert str(exc.value) == NONPOSITIVE_FACTOR

    def test_a_compress_past_zero_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'stretch', trim_planes=_trim(part),
                distance=-20 * mm, name='Nope')
        assert str(exc.value) == STRETCH_INVERT.format(name='Nope')

    def test_one_trim_plane_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=(part.XY_plane,),
                angle=90 * degree)
        assert str(exc.value) == TRIM_COUNT.format(value=(part.XY_plane,))

    def test_non_parallel_trim_planes_are_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend',
                trim_planes=(part.XY_plane, part.XZ_plane),
                angle=90 * degree, name='Nope')
        assert str(exc.value) == TRIM_NOT_PARALLEL.format(name='Nope')

    def test_coincident_trim_planes_are_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend',
                trim_planes=(part.XY_plane, part.XY_plane),
                angle=90 * degree, name='Nope')
        assert str(exc.value) == TRIM_COINCIDENT.format(name='Nope')

    def test_a_missing_body_raises_now(self):
        part = _box()
        with pytest.raises(KeyError, match='was not found'):
            part.flex(
                'NoSuch', 'bend', trim_planes=_trim(part),
                angle=90 * degree)

    def test_a_sketch_body_is_refused(self):
        part = _box()
        with pytest.raises(TypeError) as exc:
            part.flex(
                'outline', 'bend', trim_planes=_trim(part),
                angle=90 * degree)
        assert str(exc.value) == BODY_NOT_SOLID.format(kind='sketch')

    def test_deflection_is_stored_and_must_be_positive(self):
        part = _box()
        node = part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=45 * degree, deflection=0.2 * mm, name='Tol')
        assert node.params['deflection_si'] == pytest.approx(0.0002)
        assert 'deflection_auto' not in node.params
        part2 = _box()
        with pytest.raises(ValueError) as exc:
            part2.flex(
                'Boss', 'bend', trim_planes=_trim(part2),
                angle=45 * degree, deflection=0 * mm)
        assert str(exc.value) == NONPOSITIVE_DEFLECTION

    def test_default_deflection_scales_with_the_trim_gap(self):
        part = _box()
        node = part.flex(
            'Boss', 'twist', trim_planes=_trim(part), angle=15 * degree)
        assert node.params['deflection_si'] == pytest.approx(
            default_deflection_si(0.020))
        assert node.params['deflection_auto'] is True

    def test_a_self_folding_bend_is_refused_at_call_time(self):
        part = _box()
        before = list(part.features)
        with pytest.raises(FeatureBuildError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=180 * degree, name='Fold')
        assert str(exc.value) == SELF_FOLD.format(name='Fold')
        assert list(part.features) == before
        assert part.get_feature('Fold') is None

    def test_a_large_radius_270_bend_is_refused_at_call_time(self):
        part = _box(depth=80)
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 70 * mm)
        before = list(part.features)
        with pytest.raises(FeatureBuildError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=(lo, hi),
                angle=270 * degree, name='Sweep')
        assert str(exc.value) == SWEEP_BACK.format(name='Sweep')
        assert list(part.features) == before
        assert part.get_feature('Sweep') is None

    def test_bend_collision_message_pins_fold_and_sweep_back(self):
        assert bend_collision_message(
            'Fold', math.pi, 20.0, -10.0, 30.0, -10.0, 10.0,
        ) == SELF_FOLD.format(name='Fold')
        assert bend_collision_message(
            'Sweep', 1.5 * math.pi, 60.0, -10.0, 70.0, -10.0, 10.0,
        ) == SWEEP_BACK.format(name='Sweep')
        assert bend_collision_message(
            'Ok', 0.5 * math.pi, 20.0, -10.0, 30.0, -10.0, 10.0,
        ) is None

    def test_unmet_deflection_raises_after_refine(self, monkeypatch):
        from kenforma.geometry import flex as flex_mod
        from kenforma.part.flex import CHORD_ERROR

        monkeypatch.setattr(flex_mod, '_REFINE_PASSES', 0)
        node = type('N', (), {'name': 'Bend1'})()
        pts = [(0.0, 0.0, 10.0), (0.0, 0.0, 30.0), (1.0, 0.0, 10.0)]
        faces = [(0, 1, 2)]
        with pytest.raises(FeatureBuildError) as exc:
            flex_mod._refine_mesh_to_deflection(
                node, pts, faces,
                mode='bend', origin=(10.0, 10.0, 10.0),
                normal=(0.0, 0.0, 1.0),
                u=(0.0, -1.0, 0.0), v=(1.0, 0.0, 0.0),
                length=20.0, angle=math.pi / 2.0,
                factor=1.0, distance=0.0, deflection=0.01,
            )
        message = str(exc.value)
        assert message.startswith("'Bend1': flex mesh chord error ")
        assert message.endswith('exceeds deflection 0.010000 mm.')
        assert message == CHORD_ERROR.format(
            name='Bend1',
            error=float(message.split()[5]),
            deflection=0.01,
        )

    def test_a_360_degree_angle_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=360 * degree, name='Wrap')
        assert str(exc.value) == ANGLE_WRAP.format(name='Wrap')
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'twist', trim_planes=_trim(part),
                angle=-360 * degree, name='Wrap')
        assert str(exc.value) == ANGLE_WRAP.format(name='Wrap')

    def test_axis_is_stored_and_must_not_be_the_trim_normal(self):
        part = _box()
        node = part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=30 * degree, axis='X', name='AroundX')
        assert node.params['axis'] == pytest.approx([1.0, 0.0, 0.0])
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=30 * degree, axis='Z', name='Nope')
        assert str(exc.value) == AXIS_PARALLEL.format(name='Nope')
        with pytest.raises(ValueError) as exc:
            part.flex(
                'Boss', 'bend', trim_planes=_trim(part),
                angle=30 * degree, axis='nope')
        assert str(exc.value) == BAD_AXIS.format(value='nope')

    def test_host_faces_are_removed_after_flex(self):
        part = _box()
        assert part.named_face('Boss.top').status is FaceStatus.ACTIVE
        part.flex(
            'Boss', 'taper', trim_planes=_trim(part),
            factor=0.5, name='Tap')
        face = part._face_registry.get('Boss.top')
        assert face is not None
        assert face.status is FaceStatus.REMOVED
        assert part.named_faces() == []

    def test_named_face_after_bend_is_refused(self):
        part = _box()
        part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=90 * degree, name='Bend1')
        with pytest.raises(FeatureBuildError) as exc:
            part.named_face('Boss.top')
        assert str(exc.value) == NAMED_FACE_AFTER_FLEX.format(mode='bend')

    def test_fillet_after_bend_is_refused(self):
        part = _box()
        part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=90 * degree, name='Bend1')
        with pytest.raises(FeatureBuildError) as exc:
            part.fillet('Boss.top', radius=1 * mm)
        assert str(exc.value) == FACE_OP_AFTER_FLEX.format(
            op='fillet', mode='bend')

    def test_chamfer_after_twist_is_refused(self):
        part = _box()
        part.flex(
            'Boss', 'twist', trim_planes=_trim(part),
            angle=45 * degree, name='Twist1')
        with pytest.raises(FeatureBuildError) as exc:
            part.chamfer('Boss.top', distance=1 * mm)
        assert str(exc.value) == FACE_OP_AFTER_FLEX.format(
            op='chamfer', mode='twist')

    def test_shell_after_bend_is_refused(self):
        part = _box()
        part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=45 * degree, name='Bend1')
        with pytest.raises(FeatureBuildError) as exc:
            part.shell(1 * mm)
        assert str(exc.value) == FACE_OP_AFTER_FLEX.format(
            op='shell', mode='bend')

    def test_draft_after_twist_is_refused(self):
        part = _box()
        part.flex(
            'Boss', 'twist', trim_planes=_trim(part),
            angle=20 * degree, name='Twist1')
        with pytest.raises(FeatureBuildError) as exc:
            part.draft('Boss.side_0', 2 * degree)
        assert str(exc.value) == FACE_OP_AFTER_FLEX.format(
            op='draft', mode='twist')


class TestFlexUndoAndRoundTrip:

    def test_undo_removes_the_feature(self):
        part = _box()
        part.flex(
            'Boss', 'bend', trim_planes=_trim(part),
            angle=90 * degree, name='Bend1')
        assert part.get_feature('Bend1') is not None
        assert part.undo()
        assert part.get_feature('Bend1') is None
        assert part.redo()
        assert part.get_feature('Bend1') is not None

    def test_pickle_round_trip_keeps_params(self):
        part = _box()
        part.flex(
            'Boss', 'stretch', trim_planes=_trim(part),
            distance=10 * mm, name='Pull')
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('Pull')
        assert node.kind == 'flex'
        assert node.params['mode'] == 'stretch'
        assert node.params['body'] == 'Boss'
        assert node.params['distance_si'] == pytest.approx(0.010)
        assert 'angle_si' not in node.params

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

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

            part.extrude(pad_profile, depth=40 * mm, name='Boss')
            lo = part.offset_plane(part.XY_plane, 10 * mm)
            hi = part.offset_plane(part.XY_plane, 30 * mm)
            part.flex(
                'Boss', 'twist', trim_planes=(lo, hi),
                angle=45 * degree, name='Twist1')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Twist1')
        assert node.kind == 'flex'
        assert node.params['mode'] == 'twist'
        assert node.params['body'] == 'Boss'
        assert node.params['angle_si'] == pytest.approx(math.radians(45.0))
        assert 'factor' not in node.params
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Twist1').params == node.params
        assert part_geometry_hash(again) == part_geometry_hash(loaded)

    def test_old_example_geometry_hash_is_unchanged(self):
        result = KenformaRunner().run('examples/first_hour.kenforma')
        assert result.success
        assert result.part.geometry_hash == EXAMPLE_HASHES['first_hour']
        assert all(
            getattr(node, 'kind', None) != 'flex'
            for node in result.part.features
        )
