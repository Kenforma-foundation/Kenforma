"""
tests/test_face_ops.py
======================
Part.thicken / offset_face / delete_face register features, refuse
bad inputs, and survive undo / pickle. B-rep volume is
``tests/test_face_ops_occ.py``.
"""

from __future__ import annotations

import pickle

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.part.face_ops import (
    BOTH_SIDE_LABEL, DELETE_FACE_VIEWPORT_UNAVAILABLE,
    DELETE_WOULD_OPEN, FACE_OP_EDIT_NO_SPAN,
    FACE_THICKEN_OUTWARD_ONLY, MIDPLANE_SIDE_LABEL,
    MIN_THICKNESS_MM, NONPOSITIVE_DISTANCE,
    NONPOSITIVE_THICKNESS, OFFSET_FACE_VIEWPORT_UNAVAILABLE,
    THICKEN_UNCHANGED, THICKEN_VIEWPORT_UNAVAILABLE,
    THICKNESS2_REQUIRES_BOTH, TOO_THIN,
    VIEWPORT_PREVIEW_UNAVAILABLE, thickness_offsets_mm,
    thicken_span_mm,
)
from kenforma.units import UnitSystem, degree, mm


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


class TestThicknessOffsets:

    def test_one_side_is_the_whole_thickness(self):
        assert thickness_offsets_mm(4.0, 'one', False) == (0.0, 4.0)
        assert thickness_offsets_mm(4.0, 'one', True) == (4.0, 0.0)
        assert thicken_span_mm(4.0, 'one') == 4.0

    def test_midplane_splits_the_thickness(self):
        assert thickness_offsets_mm(4.0, 'midplane', False) == (2.0, 2.0)
        assert thicken_span_mm(4.0, 'midplane') == 4.0

    def test_both_defaults_t2_to_t(self):
        assert thickness_offsets_mm(4.0, 'both', False) == (4.0, 4.0)
        assert thicken_span_mm(4.0, 'both') == 8.0

    def test_both_takes_t_and_t2(self):
        assert thickness_offsets_mm(4.0, 'both', False, 3.0) == (3.0, 4.0)
        assert thickness_offsets_mm(4.0, 'both', True, 3.0) == (4.0, 3.0)
        assert thicken_span_mm(4.0, 'both', 3.0) == 7.0

    def test_dialog_labels_are_the_published_sentences(self):
        assert MIDPLANE_SIDE_LABEL == (
            'Midplane: total thickness T, split T/2 each side')
        assert BOTH_SIDE_LABEL == (
            'Both: T for the first side, T2 for the second, '
            'T2 defaults to T')


class TestTheUnbuiltKindsLeaveFaceOpsOut:

    def test_thicken_is_not_in_it(self):
        assert 'thicken' not in UNBUILT_FEATURE_KINDS

    def test_offset_face_is_not_in_it(self):
        assert 'offset_face' not in UNBUILT_FEATURE_KINDS

    def test_delete_face_is_not_in_it(self):
        assert 'delete_face' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_them_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('thicken').occ_eval == 'kenforma.export._step.face_ops:build_thicken'
        assert get_feature('offset_face').occ_eval == 'kenforma.export._step.face_ops:build_offset_face'
        assert get_feature('delete_face').occ_eval == 'kenforma.export._step.face_ops:build_delete_face'
        assert 'def build_thicken(' in source
        assert 'def build_offset_face(' in source
        assert 'def build_delete_face(' in source


class TestPartThicken:

    def test_it_registers_a_sketch_thicken(self):
        part = _box()

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        node = part.thicken(sheet, 2 * mm, name='Plate')
        assert node.kind == 'thicken'
        assert node.name == 'Plate'
        assert node.params['sketch'] == 'sheet'
        assert node.params['thickness_si'] == pytest.approx(0.002)
        assert node.params['side'] == 'one'
        assert node.params['flip'] is False
        assert part.get_feature('Plate') is node

    def test_it_registers_a_face_thicken(self):
        part = _box()
        node = part.thicken('Boss.top', 2 * mm, name='Coat')
        assert node.kind == 'thicken'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['thickness_si'] == pytest.approx(0.002)
        assert 'Boss.top' in {
            face.identifier for face in part.all_named_faces()
            if face.status.name == 'INTERIOR'
        }

    def test_aliases_normalise(self):
        part = _box()

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        node = part.thicken(
            sheet, 2 * mm, side='both_sides', name='Plate')
        assert node.params['side'] == 'both'
        assert node.params['thickness2_si'] == pytest.approx(0.002)

    def test_both_stores_thickness2(self):
        part = _box()

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        node = part.thicken(
            sheet, 2 * mm, side='both', thickness2=3 * mm,
            name='Plate')
        assert node.params['thickness_si'] == pytest.approx(0.002)
        assert node.params['thickness2_si'] == pytest.approx(0.003)

    def test_thickness2_without_both_is_refused(self):
        part = _box()
        with pytest.raises(ValueError, match="side='both'") as exc:
            part.thicken(
                'Boss.top', 2 * mm, side='one', thickness2=3 * mm,
                name='Nope')
        assert str(exc.value) == THICKNESS2_REQUIRES_BOTH
        assert THICKNESS2_REQUIRES_BOTH == (
            "Part.thicken(thickness2=...) is only used when side='both'.")

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        with pytest.raises(ValueError, match="side='both'"):
            part.thicken(
                sheet, 2 * mm, side='midplane', thickness2=3 * mm,
                name='Nope')

    def test_a_face_thicken_only_adds_outward(self):
        part = _box()
        with pytest.raises(ValueError, match='only adds outward') as exc:
            part.thicken('Boss.top', 2 * mm, flip=True, name='Nope')
        assert str(exc.value) == FACE_THICKEN_OUTWARD_ONLY.format(name='Nope')
        assert FACE_THICKEN_OUTWARD_ONLY == (
            "'{name}': Thicken on a solid face only adds outward; "
            "use Offset Face to move a face inward.")
        with pytest.raises(ValueError, match='only adds outward'):
            part.thicken('Boss.top', 2 * mm, side='midplane', name='Nope')
        with pytest.raises(ValueError, match='only adds outward'):
            part.thicken('Boss.top', 2 * mm, side='both', name='Nope')

    def test_a_bare_float_thickness2_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.thicken(
                'Boss.top', 2 * mm, side='both', thickness2=3.0,
                name='Nope')

    def test_auto_name_is_thicken1(self):
        part = _box()
        node = part.thicken('Boss.top', 2 * mm)
        assert node.name == 'Thicken1'

    def test_named_faces_are_registered(self):
        part = _box()

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        part.thicken(sheet, 2 * mm, name='Plate')
        ids = {face.identifier for face in part.named_faces()}
        assert 'Plate.top' in ids
        assert 'Plate.bottom' in ids
        assert 'Plate.side_0' in ids

    def test_a_bare_float_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.thicken('Boss.top', 2.0, name='Nope')

    def test_a_nonpositive_thickness_is_refused(self):
        part = _box()
        with pytest.raises(ValueError, match='positive'):
            part.thicken('Boss.top', 0 * mm, name='Nope')
        assert NONPOSITIVE_THICKNESS

    def test_thinner_than_the_minimum_is_refused(self):
        part = _box()
        with pytest.raises(ValueError, match='at least'):
            part.thicken(
                'Boss.top',
                (MIN_THICKNESS_MM * 0.1) * mm,
                name='Nope',
            )
        assert '1e-3' in TOO_THIN or '0.001' in TOO_THIN

    def test_a_bad_side_is_refused(self):
        part = _box()
        with pytest.raises(ValueError, match='side'):
            part.thicken('Boss.top', 2 * mm, side='diagonal')

    def test_an_unknown_face_raises_now(self):
        part = _box()
        with pytest.raises(KeyError):
            part.thicken('NoSuch.top', 2 * mm, name='Nope')


class TestPartOffsetFace:

    def test_it_registers_the_feature(self):
        part = _box()
        node = part.offset_face('Boss.top', 2 * mm, name='Raise')
        assert node.kind == 'offset_face'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['distance_si'] == pytest.approx(0.002)
        assert part.get_feature('Raise') is node

    def test_auto_name_is_offset1(self):
        part = _box()
        node = part.offset_face('Boss.top', 2 * mm)
        assert node.name == 'Offset1'

    def test_a_bare_float_is_refused(self):
        part = _box()
        with pytest.raises(TypeError, match='Quantity'):
            part.offset_face('Boss.top', 2.0)

    def test_a_zero_distance_is_refused(self):
        part = _box()
        with pytest.raises(ValueError, match='non-zero'):
            part.offset_face('Boss.top', 0 * mm)
        assert NONPOSITIVE_DISTANCE

    def test_an_unknown_face_raises_now(self):
        part = _box()
        with pytest.raises(KeyError):
            part.offset_face('NoSuch.top', 2 * mm)


class TestPartDeleteFace:

    def test_it_registers_the_feature(self):
        part = _box()
        node = part.delete_face('Boss.top', name='Open')
        assert node.kind == 'delete_face'
        assert node.params['faces'] == ['Boss.top']
        assert part.get_feature('Open') is node
        assert part._face_registry.get('Boss.top').status.name == 'REMOVED'

    def test_auto_name_is_deleteface1(self):
        part = _box()
        node = part.delete_face('Boss.top')
        assert node.name == 'DeleteFace1'

    def test_an_unknown_face_raises_now(self):
        part = _box()
        with pytest.raises(KeyError):
            part.delete_face('NoSuch.top')


class TestFaceOpsUndoAndRoundTrip:

    def test_undo_removes_thicken(self):
        part = _box()
        part.thicken('Boss.top', 2 * mm, name='Coat')
        assert part.get_feature('Coat') is not None
        assert part.undo()
        assert part.get_feature('Coat') is None
        assert part.redo()
        assert part.get_feature('Coat') is not None

    def test_undo_removes_offset_face(self):
        part = _box()
        part.offset_face('Boss.top', 2 * mm, name='Raise')
        assert part.undo()
        assert part.get_feature('Raise') is None
        assert part.redo()
        assert part.get_feature('Raise') is not None

    def test_undo_removes_delete_face(self):
        part = _box()
        part.delete_face('Boss.top', name='Open')
        assert part.undo()
        assert part.get_feature('Open') is None
        assert part._face_registry.get('Boss.top').status.name == 'ACTIVE'

    def test_pickle_round_trip_keeps_params(self):
        part = _box()

        @part.sketch(part.XY_plane, name='sheet')
        def sheet(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        part.thicken(
            sheet, 3 * mm, side='midplane', flip=True, name='Coat')
        part.offset_face('Boss.side_0', -1 * mm, name='Inset')
        part.delete_face('Boss.bottom', name='Open')
        restored = pickle.loads(pickle.dumps(part))
        coat = restored.get_feature('Coat')
        assert coat.params['thickness_si'] == pytest.approx(0.003)
        assert coat.params['side'] == 'midplane'
        assert coat.params['flip'] is True
        assert coat.params['sketch'] == 'sheet'
        assert 'thickness2_si' not in coat.params
        inset = restored.get_feature('Inset')
        assert inset.params['distance_si'] == pytest.approx(-0.001)
        assert restored.get_feature('Open').params['faces'] == ['Boss.bottom']

        part2 = _box()

        @part2.sketch(part2.XY_plane, name='sheet')
        def sheet2(sk):
            sk.polyline([
                (20 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 10 * mm), (20 * mm, 10 * mm),
            ])
            return sk

        part2.thicken(
            sheet2, 2 * mm, side='both', thickness2=5 * mm,
            name='Coat2')
        restored2 = pickle.loads(pickle.dumps(part2))
        coat2 = restored2.get_feature('Coat2')
        assert coat2.params['thickness2_si'] == pytest.approx(0.005)


class TestViewportNotice:

    def test_the_viewport_notice_is_the_published_sentence(self):
        assert VIEWPORT_PREVIEW_UNAVAILABLE == (
            'Thicken built; viewport preview unavailable for this body')
        assert THICKEN_VIEWPORT_UNAVAILABLE == (
            'Thicken built; viewport preview unavailable for this body')
        assert OFFSET_FACE_VIEWPORT_UNAVAILABLE == (
            'Offset face built; viewport preview unavailable for this body')
        assert DELETE_FACE_VIEWPORT_UNAVAILABLE == (
            'Delete face built; viewport preview unavailable for this body')

    def test_viewport_leaves_thicken_undrawn_on_the_shared_gate(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = _box()
        part.thicken('Boss.top', 2 * mm, name='Coat')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Coat' in compiler._viewport_omissions
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Coat']
        assert reasons == [VIEWPORT_PREVIEW_UNAVAILABLE]
        notice = _undrawn_notice_text([
            ('Coat', 'thicken', VIEWPORT_PREVIEW_UNAVAILABLE)])
        assert notice == VIEWPORT_PREVIEW_UNAVAILABLE
        assert notice == (
            'Thicken built; viewport preview unavailable for this body')

    def test_viewport_leaves_offset_and_delete_undrawn(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = _box()
        part.offset_face('Boss.top', 2 * mm, name='Raise')
        part.delete_face('Boss.bottom', name='Open')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Raise' in compiler._viewport_omissions
        assert 'Open' in compiler._viewport_omissions
        raise_reasons = [item[2] for item in compiler.last_undrawn
                         if item[0] == 'Raise']
        open_reasons = [item[2] for item in compiler.last_undrawn
                        if item[0] == 'Open']
        assert raise_reasons == [OFFSET_FACE_VIEWPORT_UNAVAILABLE]
        assert open_reasons == [DELETE_FACE_VIEWPORT_UNAVAILABLE]
        assert _undrawn_notice_text([
            ('Raise', 'offset_face', OFFSET_FACE_VIEWPORT_UNAVAILABLE),
        ]) == OFFSET_FACE_VIEWPORT_UNAVAILABLE
        assert _undrawn_notice_text([
            ('Open', 'delete_face', DELETE_FACE_VIEWPORT_UNAVAILABLE),
        ]) == DELETE_FACE_VIEWPORT_UNAVAILABLE

    def test_a_failed_face_op_is_not_recorded_as_built(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _box()
        part.thicken('Boss.top', 2 * mm, name='Coat')
        part.offset_face('Boss.side_0', 1 * mm, name='Raise')
        compiler = GlslSdfCompiler()
        compiler.skip_viewport_omit_names = frozenset({'Coat'})
        compiler.compile(part)
        assert 'Coat' not in compiler._viewport_omissions
        assert 'Raise' in compiler._viewport_omissions
        assert [item[0] for item in compiler.last_undrawn
                if item[0] == 'Coat'] == []


class TestPinnedRefusalSentences:

    def test_the_box_cap_sentence_is_the_published_literal(self):
        assert DELETE_WOULD_OPEN == (
            'Deleting {face} would open the body; Delete Face only '
            'removes faces its neighbours can close over — use Shell '
            'to open a face.')
        assert DELETE_WOULD_OPEN.format(face='Boss.top') == (
            'Deleting Boss.top would open the body; Delete Face only '
            'removes faces its neighbours can close over — use Shell '
            'to open a face.')

    def test_the_edit_span_sentence_is_the_published_literal(self):
        assert FACE_OP_EDIT_NO_SPAN == (
            'Could not replace the feature call in the source.')

    def test_thicken_unchanged_is_the_published_literal(self):
        assert THICKEN_UNCHANGED == (
            "'{name}': thicken left the solid's volume unchanged at "
            "{volume:.3f} mm3. That is an error, not a silent no-op.")


class TestVolumeUnchangedIsAnError:

    def test_gprop_noise_on_a_box_is_a_noop(self):
        from kenforma.export._step.face_ops import (
            _OFFSET_NOOP_MM, _volume_delta_is_noop,
        )

        # 10 mm cube. 1e-6 · |V| is OCC GProp noise (~1e-3 mm³).
        assert _volume_delta_is_noop(1000.0, 1000.0)
        assert _volume_delta_is_noop(1000.0, 1000.0005)
        assert not _volume_delta_is_noop(1000.0, 1200.0)
        # The S4 inject is distance_si=-1e-12 → 1e-9 mm, below the
        # build-time no-op floor (OCC fuzzy / GProp would otherwise
        # treat it as a real offset).
        assert 1e-12 * 1000.0 < _OFFSET_NOOP_MM
        assert _OFFSET_NOOP_MM > 1e-9
