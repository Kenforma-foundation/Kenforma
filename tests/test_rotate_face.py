"""
tests/test_rotate_face.py
=========================
Part.rotate_face registers a history node, refuses bad inputs, and
survives undo / pickle / .kenforma load. B-rep volume is
``tests/test_rotate_face_occ.py``.
"""

from __future__ import annotations

import math
import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.part.face_ops import (
    ANGLE_TOO_LARGE, AXIS_NOT_IN_PLANE, ROTATE_FACE_VIEWPORT_UNAVAILABLE,
    ROTATE_FACE_WALLS_NOT_SQUARE, ZERO_ANGLE, ZERO_AXIS,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm, radian


def _box(*, extra=None):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if extra is not None:
        extra(part)
    return part


def _axis_on_top(*, z_mm=10.0):
    return ((0 * mm, 0 * mm, z_mm * mm), (1.0, 0.0, 0.0))


class TestTheUnbuiltKindsLeaveRotateFaceOut:

    def test_rotate_face_is_not_in_it(self):
        assert 'rotate_face' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('rotate_face').occ_eval == 'kenforma.export._step.face_ops:build_rotate_face'
        assert 'def build_rotate_face(' in source


class TestPartRotateFace:

    def test_it_registers_the_feature(self):
        part = _box()
        angle = math.atan(0.25) * radian
        node = part.rotate_face(
            'Boss.top', _axis_on_top(), angle, name='Tilt')
        assert node.kind == 'rotate_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['axis_origin_si'] == pytest.approx(
            [0.0, 0.0, 0.010])
        assert node.params['axis_dir'] == pytest.approx([1.0, 0.0, 0.0])
        assert node.params['angle_si'] == pytest.approx(math.atan(0.25))
        assert part.get_feature('Tilt') is node

    def test_auto_name_is_rotateface1(self):
        part = _box()
        node = part.rotate_face(
            'Boss.top', _axis_on_top(), math.atan(0.25) * radian)
        assert node.name == 'RotateFace1'

    def test_a_bare_float_angle_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.rotate_face('Boss.top', _axis_on_top(), 15.0)

    def test_a_zero_angle_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.rotate_face(
                'Boss.top', _axis_on_top(), 0 * degree, name='Nope')
        assert str(exc.value) == ZERO_ANGLE.format(name='Nope')
        assert ZERO_ANGLE == (
            "'{name}': rotate_face angle must be a non-zero angle.")

    def test_a_right_angle_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.rotate_face(
                'Boss.top', _axis_on_top(), 90 * degree, name='Nope')
        assert str(exc.value) == ANGLE_TOO_LARGE.format(name='Nope')
        assert ANGLE_TOO_LARGE == (
            "'{name}': rotate_face angle must be inside ±90 degrees.")

    def test_in_plane_tols_are_the_shared_constants(self):
        from kenforma.export._step.errors import _HEAL_MAX_TOLERANCE_MM
        from kenforma.export._step.face_ops import (
            _AXIS_IN_PLANE_DOT, _AXIS_IN_PLANE_OFFSET_MM, _OFFSET_NOOP_MM,
        )
        assert _AXIS_IN_PLANE_DOT == _OFFSET_NOOP_MM
        assert _AXIS_IN_PLANE_OFFSET_MM == _HEAL_MAX_TOLERANCE_MM

    def test_axis_not_in_plane_names_the_face_plane(self):
        assert AXIS_NOT_IN_PLANE == (
            "'{name}': rotate_face of {face!r} needs an axis that lies in "
            "the face plane. An out-of-plane axis is a follow-up.")
        assert 'offset or out-of-plane' not in AXIS_NOT_IN_PLANE
        assert ROTATE_FACE_WALLS_NOT_SQUARE == (
            "'{name}': rotate_face of {face!r} needs adjacent faces "
            "perpendicular to the host. A draft or chamfer wall is a follow-up.")

    def test_a_zero_axis_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.rotate_face(
                'Boss.top',
                ((0 * mm, 0 * mm, 10 * mm), (0.0, 0.0, 0.0)),
                15 * degree, name='Nope')
        assert str(exc.value) == ZERO_AXIS.format(name='Nope')

    def test_an_unknown_face_raises_now(self):
        part = _box()
        with pytest.raises(KeyError):
            part.rotate_face(
                'NoSuch.top', _axis_on_top(), 15 * degree, name='Nope')

    def test_a_named_edge_frame_method_is_accepted(self):
        from kenforma.geometry.edge import EdgeFrame

        part = _box()

        class _Edge:
            def frame(self):
                return EdgeFrame(
                    kind='line',
                    point=(0.0, 0.0, 0.010),
                    direction=(1.0, 0.0, 0.0),
                )

        node = part.rotate_face(
            'Boss.top', _Edge(), math.atan(0.25) * radian, name='FromEdge')
        assert node.params['axis_dir'] == pytest.approx([1.0, 0.0, 0.0])
        assert node.params['axis_origin_si'] == pytest.approx(
            [0.0, 0.0, 0.010])


class TestRotateFaceUndoAndRoundTrip:

    def test_undo_removes_the_feature(self):
        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')
        assert part.get_feature('Tilt') is not None
        assert part.undo()
        assert part.get_feature('Tilt') is None
        assert part.redo()
        assert part.get_feature('Tilt') is not None

    def test_pickle_round_trip_keeps_params(self):
        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), math.atan(0.25) * radian, name='Tilt')
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('Tilt')
        assert node.kind == 'rotate_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['axis_origin_si'] == pytest.approx(
            [0.0, 0.0, 0.010])
        assert node.params['axis_dir'] == pytest.approx([1.0, 0.0, 0.0])
        assert node.params['angle_si'] == pytest.approx(math.atan(0.25))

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

            part.extrude(pad_profile, depth=10 * mm, name='Boss')
            part.rotate_face(
                'Boss.top',
                ((0 * mm, 0 * mm, 10 * mm), (1.0, 0.0, 0.0)),
                15 * degree, name='Tilt')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Tilt')
        assert node.kind == 'rotate_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['axis_origin_si'] == pytest.approx(
            [0.0, 0.0, 0.010])
        assert node.params['axis_dir'] == pytest.approx([1.0, 0.0, 0.0])
        assert node.params['angle_si'] == pytest.approx(math.radians(15.0))
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Tilt').params == node.params


class TestRotateFaceViewportAndPropagation:

    def test_viewport_leaves_it_undrawn(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        assert ROTATE_FACE_VIEWPORT_UNAVAILABLE == (
            'Rotate face built; viewport preview unavailable for this body')
        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Tilt' in compiler._viewport_omissions
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Tilt']
        assert reasons == [ROTATE_FACE_VIEWPORT_UNAVAILABLE]
        notice = _undrawn_notice_text([
            ('Tilt', 'rotate_face', ROTATE_FACE_VIEWPORT_UNAVAILABLE)])
        assert notice == ROTATE_FACE_VIEWPORT_UNAVAILABLE
        assert notice == (
            'Rotate face built; viewport preview unavailable for this body')

    def test_a_failed_rotate_is_not_recorded_as_built(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')
        compiler = GlslSdfCompiler()
        compiler.skip_viewport_omit_names = frozenset({'Tilt'})
        compiler.compile(part)
        assert 'Tilt' not in compiler._viewport_omissions
        assert [item[0] for item in compiler.last_undrawn
                if item[0] == 'Tilt'] == []

    def test_a_refused_rotate_face_is_not_recorded_as_built(self):
        from pathlib import Path

        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        assert 'rotate_face' in VIEWPORT_UNAVAILABLE_BY_KIND
        window_src = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'mainwindow.py').read_text(encoding='utf-8')
        start = window_src.index('def _set_face_op_omit_skip')
        end = window_src.index('\n    def ', start + 1)
        skip_fn = window_src[start:end]
        assert 'VIEWPORT_UNAVAILABLE_BY_KIND' in skip_fn
        assert "('thicken', 'offset_face', 'delete_face')" not in skip_fn

        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')
        compiler = GlslSdfCompiler()
        try:
            from kenforma.ui.mainwindow import KenformaMainWindow
        except ImportError:
            KenformaMainWindow = None
        if KenformaMainWindow is not None:
            window = type('W', (), {})()
            window._viewport = type('V', (), {
                '_gl_widget': type('G', (), {'_compiler': compiler})(),
            })()
            KenformaMainWindow._set_face_op_omit_skip(
                window, type('R', (), {'success': False, 'part': part})())
        else:
            compiler.skip_viewport_omit_names = frozenset(
                node.name for node in part.features
                if getattr(node, 'kind', None) in VIEWPORT_UNAVAILABLE_BY_KIND)
        compiler.compile(part)
        assert 'Tilt' not in compiler._viewport_omissions
        assert [item[0] for item in compiler.last_undrawn
                if item[0] == 'Tilt'] == []
        assert 'built' not in ' '.join(
            item[2] for item in compiler.last_undrawn
            if item[0] == 'Tilt').lower()

    def test_propagation_keeps_host_names(self):
        from kenforma.geometry import FaceStatus

        part = _box()
        before = {face.identifier for face in part.named_faces()}
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')
        after = {face.identifier for face in part.named_faces()}
        assert 'Boss.top' in after
        assert before <= after
        host = part._face_registry.get('Boss.top')
        assert host is not None
        assert host.status is FaceStatus.ACTIVE

    def test_propagate_rotate_face_returns_the_host_names(self):
        from kenforma.features.rotate_face import propagate_rotate_face

        part = _box()
        node = part.rotate_face(
            'Boss.top', _axis_on_top(), -15 * degree, name='Lower')
        assert propagate_rotate_face(
            part._face_registry, node, part) == ['Boss.top']

    def test_host_names_survive_a_later_cut(self):
        from kenforma.geometry import FaceStatus

        part = _box()
        part.rotate_face(
            'Boss.top', _axis_on_top(), 15 * degree, name='Tilt')

        @part.sketch(part.plane_from_face('Boss.top'), name='slot')
        def slot(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (8 * mm, 2 * mm),
                (8 * mm, 8 * mm), (2 * mm, 8 * mm),
            ])
            return sk

        part.cut_extrude(slot, depth=4 * mm, name='Pocket')
        assert part.get_feature('Pocket') is not None
        host = part._face_registry.get('Boss.top')
        assert host is not None
        assert host.status is FaceStatus.ACTIVE
        assert 'Boss.top' in {face.identifier for face in part.named_faces()}
