"""
tests/test_move_face.py
=======================
Part.move_face registers a history node, refuses bad inputs, and
survives undo / pickle / .kenforma load. B-rep volume is
``tests/test_move_face_occ.py``.
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.part.face_ops import (
    MOVE_FACE_VIEWPORT_UNAVAILABLE, TOO_SMALL_TRANSLATE,
    ZERO_TRANSLATE,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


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


class TestTheUnbuiltKindsLeaveMoveFaceOut:

    def test_move_face_is_not_in_it(self):
        assert 'move_face' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('move_face').occ_eval == 'kenforma.export._step.face_ops:build_move_face'
        assert 'def build_move_face(' in source


class TestPartMoveFace:

    def test_it_registers_the_feature(self):
        part = _box()
        node = part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        assert node.kind == 'move_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['translate_si'] == pytest.approx(
            [0.0, 0.0, 0.002])
        assert part.get_feature('Raise') is node

    def test_auto_name_is_moveface1(self):
        part = _box()
        node = part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))
        assert node.name == 'MoveFace1'

    def test_a_bare_float_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.move_face('Boss.top', 2.0)

    def test_a_zero_vector_is_refused(self):
        part = _box()
        with pytest.raises(ValueError) as exc:
            part.move_face(
                'Boss.top', (0 * mm, 0 * mm, 0 * mm), name='Nope')
        assert str(exc.value) == ZERO_TRANSLATE.format(name='Nope')
        assert ZERO_TRANSLATE == (
            "'{name}': move_face translate must be a non-zero length.")

    def test_below_minimum_is_refused(self):
        part = _box()
        tiny = 1e-7 * mm
        with pytest.raises(ValueError) as exc:
            part.move_face(
                'Boss.top', (0 * mm, 0 * mm, tiny), name='Nope')
        assert str(exc.value) == TOO_SMALL_TRANSLATE.format(name='Nope')

    def test_an_unknown_face_raises_now(self):
        part = _box()
        with pytest.raises(KeyError):
            part.move_face(
                'NoSuch.top', (0 * mm, 0 * mm, 2 * mm), name='Nope')


class TestMoveFaceUndoAndRoundTrip:

    def test_undo_removes_the_feature(self):
        part = _box()
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        assert part.get_feature('Raise') is not None
        assert part.undo()
        assert part.get_feature('Raise') is None
        assert part.redo()
        assert part.get_feature('Raise') is not None

    def test_pickle_round_trip_keeps_params(self):
        part = _box()
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('Raise')
        assert node.kind == 'move_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['translate_si'] == pytest.approx(
            [0.0, 0.0, 0.002])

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

            part.extrude(pad_profile, depth=10 * mm, name='Boss')
            part.move_face(
                'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Raise')
        assert node.kind == 'move_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['translate_si'] == pytest.approx(
            [0.0, 0.0, 0.002])
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Raise').params == node.params


class TestMoveFaceViewportAndPropagation:

    def test_viewport_leaves_it_undrawn(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        assert MOVE_FACE_VIEWPORT_UNAVAILABLE == (
            'Move face built; viewport preview unavailable for this body')
        part = _box()
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Raise' in compiler._viewport_omissions
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Raise']
        assert reasons == [MOVE_FACE_VIEWPORT_UNAVAILABLE]
        notice = _undrawn_notice_text([
            ('Raise', 'move_face', MOVE_FACE_VIEWPORT_UNAVAILABLE)])
        assert notice == MOVE_FACE_VIEWPORT_UNAVAILABLE
        assert notice == (
            'Move face built; viewport preview unavailable for this body')

    def test_a_failed_move_is_not_recorded_as_built(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _box()
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        compiler = GlslSdfCompiler()
        compiler.skip_viewport_omit_names = frozenset({'Raise'})
        compiler.compile(part)
        assert 'Raise' not in compiler._viewport_omissions
        assert [item[0] for item in compiler.last_undrawn
                if item[0] == 'Raise'] == []

    def test_a_refused_move_face_is_not_recorded_as_built(self):
        from pathlib import Path

        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        assert 'move_face' in VIEWPORT_UNAVAILABLE_BY_KIND
        window_src = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'mainwindow.py').read_text(encoding='utf-8')
        start = window_src.index('def _set_face_op_omit_skip')
        end = window_src.index('\n    def ', start + 1)
        skip_fn = window_src[start:end]
        assert 'VIEWPORT_UNAVAILABLE_BY_KIND' in skip_fn
        assert "('thicken', 'offset_face', 'delete_face')" not in skip_fn

        part = _box()
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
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
        assert 'Raise' not in compiler._viewport_omissions
        assert [item[0] for item in compiler.last_undrawn
                if item[0] == 'Raise'] == []
        assert 'built' not in ' '.join(
            item[2] for item in compiler.last_undrawn
            if item[0] == 'Raise').lower()

    def test_propagation_keeps_host_names(self):
        from kenforma.geometry import FaceStatus

        part = _box()
        before = {face.identifier for face in part.named_faces()}
        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        after = {face.identifier for face in part.named_faces()}
        assert 'Boss.top' in after
        assert before <= after
        host = part._face_registry.get('Boss.top')
        assert host is not None
        assert host.status is FaceStatus.ACTIVE

    def test_propagate_move_face_returns_the_host_names(self):
        from kenforma.features.move_face import propagate_move_face

        part = _box()
        node = part.move_face(
            'Boss.top', (0 * mm, 0 * mm, -2 * mm), name='Lower')
        assert propagate_move_face(
            part._face_registry, node, part) == ['Boss.top']
        outward = part.move_face(
            ['Boss.top', 'Boss.bottom'],
            (0 * mm, 0 * mm, 2 * mm), name='Shift')
        assert propagate_move_face(
            part._face_registry, outward, part) == [
            'Boss.top', 'Boss.bottom']
