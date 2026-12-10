"""
tests/test_wrap.py
==================
Part.wrap registers a wrap feature, refuses bad inputs, and
survives undo / pickle / .kenforma load. B-rep volume is
``tests/test_wrap_occ.py``.
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.part.wrap import (
    NO_OCC, NONPOSITIVE_DEPTH, OPEN_SKETCH, UNKNOWN_MODE,
    WRAP_VIEWPORT_UNAVAILABLE, normalize_wrap_mode, sketch_bbox_si,
    sketch_box_fits_chart, wrap_sketch_is_open,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _cylinder(*, extra=None):
    part = Part(
        name='pipe',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='blank')
    def blank(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 20 * mm)
        return sk

    part.extrude(blank, depth=40 * mm, name='Boss')

    @part.sketch(part.XY_plane, name='stamp')
    def stamp(sk):
        sk.polyline([
            (2 * mm, 5 * mm), (12 * mm, 5 * mm),
            (12 * mm, 15 * mm), (2 * mm, 15 * mm),
        ])
        return sk

    stamp()
    if extra is not None:
        extra(part)
    return part


class TestTheUnbuiltKindsLeaveWrapOut:

    def test_wrap_is_not_in_it(self):
        assert 'wrap' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_it_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('wrap').occ_eval == 'kenforma.export._step.wrap:build_wrap'
        assert 'def build_wrap(' in source


class TestPartWrap:

    def test_it_registers_the_feature(self):
        part = _cylinder()
        node = part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            mode='emboss',
            depth=1 * mm,
            name='Stamp',
        )
        assert node.kind == 'wrap'
        assert node.name == 'Stamp'
        assert node.params['sketch'] == 'stamp'
        assert node.params['face'] == 'Boss.lateral'
        assert node.params['faces'] == ['Boss.lateral']
        assert node.params['mode'] == 'emboss'
        assert node.params['depth_si'] == pytest.approx(0.001)
        assert part.get_feature('Stamp') is node

    def test_depth_as_third_arg_defaults_to_emboss(self):
        part = _cylinder()
        node = part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            1.5 * mm,
            name='Stamp',
        )
        assert node.params['mode'] == 'emboss'
        assert node.params['depth_si'] == pytest.approx(0.0015)

    def test_auto_name_is_wrap1(self):
        part = _cylinder()
        node = part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            depth=1 * mm,
        )
        assert node.name == 'Wrap1'

    def test_a_bare_float_depth_is_refused(self):
        part = _cylinder()
        with pytest.raises(TypeError, match='Quantity'):
            part.wrap(
                part.get_feature('stamp').params['sketch'],
                'Boss.lateral',
                depth=1.0,
            )

    def test_a_nonpositive_depth_is_refused(self):
        part = _cylinder()
        with pytest.raises(ValueError, match='positive') as exc:
            part.wrap(
                part.get_feature('stamp').params['sketch'],
                'Boss.lateral',
                depth=0 * mm,
            )
        assert str(exc.value) == NONPOSITIVE_DEPTH
        with pytest.raises(ValueError, match='positive'):
            part.wrap(
                part.get_feature('stamp').params['sketch'],
                'Boss.lateral',
                depth=-1 * mm,
            )

    def test_an_unknown_mode_is_refused(self):
        part = _cylinder()
        with pytest.raises(ValueError, match='emboss') as exc:
            part.wrap(
                part.get_feature('stamp').params['sketch'],
                'Boss.lateral',
                mode='inflate',
                depth=1 * mm,
            )
        assert str(exc.value) == UNKNOWN_MODE.format(value='inflate')

    def test_an_open_sketch_is_refused(self):
        part = _cylinder()

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([
                (2 * mm, 5 * mm), (12 * mm, 5 * mm),
                (12 * mm, 15 * mm),
            ], closed=False)
            return sk

        with pytest.raises(ValueError, match='closed') as exc:
            part.wrap(path, 'Boss.lateral', depth=1 * mm)
        assert str(exc.value) == OPEN_SKETCH

    def test_an_unknown_face_raises_now(self):
        part = _cylinder()
        with pytest.raises(KeyError):
            part.wrap(
                part.get_feature('stamp').params['sketch'],
                'NoSuch.lateral',
                depth=1 * mm,
            )

    def test_no_occ_message_is_the_published_literal(self):
        assert NO_OCC == 'pythonocc-core is required for Part.wrap.'

    def test_normalize_wrap_mode_docstring_omits_scribe(self):
        assert 'scribe' not in (normalize_wrap_mode.__doc__ or '').lower()
        assert normalize_wrap_mode('emboss') == 'emboss'
        assert normalize_wrap_mode('deboss') == 'deboss'

    def test_an_unknown_segment_is_refused(self):
        from kenforma.export._step.wrap import _segment_points
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError, match='does not map'):
            _segment_points(('spline', 0.0, 0.0, 1.0, 1.0), 20.0)

    def test_a_slot_of_lines_and_arcs_is_closed(self):
        part = _cylinder()

        @part.sketch(part.XY_plane, name='slot')
        def slot(sk):
            sk.arc(sk.point(14 * mm, 12 * mm), 4 * mm,
                   270 * degree, -180 * degree)
            sk.line(sk.point(14 * mm, 16 * mm), sk.point(26 * mm, 16 * mm))
            sk.arc(sk.point(26 * mm, 12 * mm), 4 * mm,
                   90 * degree, -180 * degree)
            sk.line(sk.point(26 * mm, 8 * mm), sk.point(14 * mm, 8 * mm))
            return sk

        assert wrap_sketch_is_open(slot()) is False
        node = part.wrap(slot, 'Boss.lateral', depth=1 * mm, name='Slot')
        assert node.kind == 'wrap'
        assert node.params['sketch'] == 'slot'


class TestWrapChartHelpers:

    def test_an_offset_box_does_not_fit_the_chart(self):
        radius_mm = 20.0
        u_min, u_max = 0.0, 2.0 * 3.141592653589793
        v_min, v_max = 0.0, 40.0
        on_face = (0.002, 0.005, 0.012, 0.015)
        assert sketch_box_fits_chart(
            on_face, radius_mm, u_min, u_max, v_min, v_max) is True
        shifted = (0.500, 0.005, 0.510, 0.015)
        assert sketch_box_fits_chart(
            shifted, radius_mm, u_min, u_max, v_min, v_max) is False
        negative = (-0.010, 0.005, 0.000, 0.015)
        assert sketch_box_fits_chart(
            negative, radius_mm, u_min, u_max, v_min, v_max) is False

    def test_sketch_bbox_uses_rotated_ellipse_extents(self):
        import math

        part = _cylinder()

        @part.sketch(part.XY_plane, name='oval')
        def oval(sk):
            sk.ellipse(sk.point(20 * mm, 20 * mm), 10 * mm, 2 * mm, 45.0)
            return sk

        box = sketch_bbox_si(oval())
        cx, cy = 0.020, 0.020
        major, minor = 0.010, 0.002
        ang = math.radians(45.0)
        hx = math.hypot(major * math.cos(ang), minor * math.sin(ang))
        hy = math.hypot(major * math.sin(ang), minor * math.cos(ang))
        assert box[0] == pytest.approx(cx - hx, abs=1e-12)
        assert box[2] == pytest.approx(cx + hx, abs=1e-12)
        assert box[1] == pytest.approx(cy - hy, abs=1e-12)
        assert box[3] == pytest.approx(cy + hy, abs=1e-12)
        assert box[0] != pytest.approx(cx - major, abs=1e-6)


class TestWrapUndoAndRoundTrip:

    def test_undo_removes_wrap(self):
        part = _cylinder()
        part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            depth=1 * mm,
            name='Stamp',
        )
        assert part.get_feature('Stamp') is not None
        assert part.undo()
        assert part.get_feature('Stamp') is None
        assert part.redo()
        assert part.get_feature('Stamp') is not None

    def test_pickle_round_trip_keeps_params(self):
        part = _cylinder()
        part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            mode='deboss',
            depth=2 * mm,
            name='Stamp',
        )
        restored = pickle.loads(pickle.dumps(part))
        node = restored.get_feature('Stamp')
        assert node.kind == 'wrap'
        assert node.params['mode'] == 'deboss'
        assert node.params['depth_si'] == pytest.approx(0.002)
        assert node.params['face'] == 'Boss.lateral'
        assert node.params['sketch'] == 'stamp'

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(
                name='pipe',
                units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane, name='blank')
            def blank(sk):
                sk.circle(sk.point(0 * mm, 0 * mm), 20 * mm)
                return sk

            part.extrude(blank, depth=40 * mm, name='Boss')

            @part.sketch(part.XY_plane, name='stamp')
            def stamp(sk):
                sk.polyline([
                    (2 * mm, 5 * mm), (12 * mm, 5 * mm),
                    (12 * mm, 15 * mm), (2 * mm, 15 * mm),
                ])
                return sk

            part.wrap(stamp, 'Boss.lateral', mode='emboss',
                      depth=1 * mm, name='Stamp')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Stamp')
        assert node.kind == 'wrap'
        assert node.params['mode'] == 'emboss'
        assert node.params['depth_si'] == pytest.approx(0.001)
        assert node.params['face'] == 'Boss.lateral'
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Stamp').params == node.params


class TestWrapViewportAndPropagation:

    def test_viewport_leaves_it_undrawn(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        assert WRAP_VIEWPORT_UNAVAILABLE == (
            'Wrap built; viewport preview unavailable for this body')
        part = _cylinder()
        part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            depth=1 * mm,
            name='Stamp',
        )
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Stamp' in compiler._viewport_omissions
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Stamp']
        assert reasons == [WRAP_VIEWPORT_UNAVAILABLE]
        notice = _undrawn_notice_text([
            ('Stamp', 'wrap', WRAP_VIEWPORT_UNAVAILABLE)])
        assert notice == WRAP_VIEWPORT_UNAVAILABLE

    def test_propagation_keeps_host_names(self):
        from kenforma.geometry import FaceStatus

        part = _cylinder()
        before = {face.identifier for face in part.named_faces()}
        part.wrap(
            part.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            depth=1 * mm,
            name='Stamp',
        )
        after = {face.identifier for face in part.named_faces()}
        assert 'Boss.lateral' in after
        assert before <= after
        host = part._face_registry.get('Boss.lateral')
        assert host is not None
        assert host.status is FaceStatus.ACTIVE

    def test_existing_hashes_do_not_move(self):
        from kenforma.geometry import part_geometry_hash

        bare = _cylinder()
        wrapped = _cylinder()
        wrapped.wrap(
            wrapped.get_feature('stamp').params['sketch'],
            'Boss.lateral',
            depth=1 * mm,
            name='Stamp',
        )
        assert part_geometry_hash(bare) != part_geometry_hash(wrapped)
        clone = _cylinder()
        assert part_geometry_hash(bare) == part_geometry_hash(clone)
