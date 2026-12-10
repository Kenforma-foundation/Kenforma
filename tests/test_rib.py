"""
tests/test_rib.py
=================
Part.rib registers a feature, refuses a closed profile, and
survives undo / pickle / save-load. B-rep volume is
``tests/test_rib_occ.py``.
"""

from __future__ import annotations

import pickle

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import FeatureNode, Material, Part
from kenforma.part.rib import (
    CLOSED_PROFILE, MIN_THICKNESS_MM, NONPOSITIVE_THICKNESS, TOO_THIN,
)
from kenforma.units import UnitSystem, degree, mm


def _l_bracket():
    part = Part(
        name='bracket',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(base, depth=8 * mm, name='Base')

    @part.sketch(part.XY_plane, name='upright')
    def upright(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (8 * mm, 0 * mm),
            (8 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(upright, depth=40 * mm, name='Upright')

    mid = part.offset_plane(part.XZ_plane, offset=20 * mm)

    @part.sketch(mid, name='rib_profile')
    def rib_profile(sk):
        a = sk.point(20 * mm, 8 * mm)
        b = sk.point(8 * mm, 20 * mm)
        sk.line(a, b)
        return sk

    return part, rib_profile


def _far_l_bracket():
    """L whose inner corner is at (92, 92) mm, far from the origin."""
    part = Part(
        name='bracket',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline([
            (80 * mm, 80 * mm), (120 * mm, 80 * mm),
            (120 * mm, 120 * mm), (80 * mm, 120 * mm),
        ])
        return sk

    part.extrude(base, depth=92 * mm, name='Base')

    @part.sketch(part.XY_plane, name='upright')
    def upright(sk):
        sk.polyline([
            (80 * mm, 80 * mm), (92 * mm, 80 * mm),
            (92 * mm, 120 * mm), (80 * mm, 120 * mm),
        ])
        return sk

    part.extrude(upright, depth=120 * mm, name='Upright')
    mid = part.offset_plane(part.XZ_plane, offset=100 * mm)

    @part.sketch(mid, name='rib_profile')
    def rib_profile(sk):
        a = sk.point(80 * mm, 92 * mm)
        b = sk.point(92 * mm, 80 * mm)
        sk.line(a, b)
        return sk

    return part, rib_profile


class TestTheUnbuiltKindsLeaveRibOut:

    def test_rib_is_not_in_it(self):
        assert 'rib' not in UNBUILT_FEATURE_KINDS

    def test_the_evaluator_handles_rib_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        spec = get_feature('rib')
        assert spec is not None and spec.occ_eval == 'kenforma.export._step.rib:eval_rib'
        assert 'plugin_spec = get_feature(ft)' in source
        assert 'def eval_rib(' in source
        assert 'def build_rib_tool(' in source


class TestPartRib:

    def test_it_registers_the_feature(self):
        part, profile = _l_bracket()
        node = part.rib(
            profile, thickness=4 * mm, name='Gusset',
        )
        assert node.kind == 'rib'
        assert node.name == 'Gusset'
        assert node.params['sketch'] == 'rib_profile'
        assert node.params['thickness_si'] == pytest.approx(0.004)
        assert node.params['thickness_side'] == 'midplane'
        assert node.params['direction'] == 'parallel'
        assert node.params['flip'] is False
        assert node.params['fill_flip'] is False
        assert part.get_feature('Gusset') is node

    def test_aliases_normalise(self):
        part, profile = _l_bracket()
        node = part.rib(
            profile, thickness=3 * mm,
            thickness_side='both_sides',
            direction='normal_to_sketch',
            name='Web',
        )
        assert node.params['thickness_side'] == 'both'
        assert node.params['direction'] == 'normal'

    def test_auto_name_is_rib1(self):
        part, profile = _l_bracket()
        node = part.rib(profile, thickness=4 * mm)
        assert node.name == 'Rib1'

    def test_named_faces_are_registered(self):
        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        ids = {face.identifier for face in part.named_faces()}
        assert 'Gusset.top' in ids
        assert 'Gusset.bottom' in ids
        assert 'Gusset.side_0' in ids

    def test_a_bare_float_is_refused(self):
        part, profile = _l_bracket()
        with pytest.raises(TypeError, match='Quantity'):
            part.rib(profile, 4.0, name='Nope')

    def test_a_nonpositive_thickness_is_refused(self):
        part, profile = _l_bracket()
        with pytest.raises(ValueError, match='positive'):
            part.rib(profile, 0 * mm, name='Nope')
        assert NONPOSITIVE_THICKNESS

    def test_a_closed_profile_is_refused(self):
        part, _profile = _l_bracket()

        @part.sketch(part.XY_plane, name='closed')
        def closed(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        with pytest.raises(ValueError, match='open sketch profile'):
            part.rib(closed, thickness=2 * mm, name='Nope')
        assert 'open' in CLOSED_PROFILE

    def test_a_bad_side_is_refused(self):
        part, profile = _l_bracket()
        with pytest.raises(ValueError, match='thickness_side'):
            part.rib(profile, thickness=2 * mm, thickness_side='diagonal')

    def test_a_bad_direction_is_refused(self):
        part, profile = _l_bracket()
        with pytest.raises(ValueError, match='direction'):
            part.rib(profile, thickness=2 * mm, direction='up')

    def test_thinner_than_the_minimum_is_refused(self):
        part, profile = _l_bracket()
        with pytest.raises(ValueError, match='at least'):
            part.rib(
                profile,
                thickness=(MIN_THICKNESS_MM * 0.1) * mm,
                name='Nope',
            )
        assert '1e-3' in TOO_THIN or '0.001' in TOO_THIN

    def test_an_open_polyline_of_three_points_is_accepted(self):
        part, _profile = _l_bracket()
        mid = part.offset_plane(part.XZ_plane, offset=20 * mm)

        @part.sketch(mid, name='chain')
        def chain(sk):
            sk.polyline(
                [
                    (20 * mm, 8 * mm),
                    (14 * mm, 14 * mm),
                    (8 * mm, 20 * mm),
                ],
                closed=False,
                name='rib_chain',
            )
            return sk

        node = part.rib(chain, thickness=4 * mm, name='Chain')
        assert node.kind == 'rib'
        assert node.params['sketch'] == 'chain'

    def test_a_closed_three_point_polyline_is_still_refused(self):
        part, _profile = _l_bracket()

        @part.sketch(part.XY_plane, name='tri')
        def tri(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        with pytest.raises(ValueError, match='open sketch profile'):
            part.rib(tri, thickness=2 * mm, name='Nope')


class TestRibUndoAndRoundTrip:

    def test_undo_removes_the_feature(self):
        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        assert part.get_feature('Gusset') is not None
        assert part.undo()
        assert part.get_feature('Gusset') is None

    def test_pickle_round_trip_keeps_params(self):
        part, profile = _l_bracket()
        part.rib(
            profile, thickness=4 * mm,
            thickness_side='one', direction='normal',
            flip=True, name='Gusset',
        )
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Gusset')
        assert node.kind == 'rib'
        assert node.params['thickness_si'] == pytest.approx(0.004)
        assert node.params['thickness_side'] == 'one'
        assert node.params['direction'] == 'normal'
        assert node.params['flip'] is True
        assert node.params['fill_flip'] is False
        assert node.params['sketch'] == 'rib_profile'

    def test_save_load_round_trip(self, tmp_path):
        from kenforma.geometry import part_geometry_hash
        from kenforma.units import execute_kenforma_source
        from kenforma.ui.rib_emit import apply_placement
        from kenforma.ui.rib_place import RibPlacement
        from kenforma.ui.sketch_emit import SourceEdit

        source = (
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem, degree, mm\n"
            "part = Part(name='bracket',\n"
            "            units=UnitSystem(length=mm, angle=degree),\n"
            "            material=Material.aluminum())\n"
            "@part.sketch(part.XY_plane, name='base')\n"
            "def base(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),\n"
            "                 (40 * mm, 40 * mm), (0 * mm, 40 * mm)])\n"
            "    return sk\n"
            "part.extrude(base, depth=8 * mm, name='Base')\n"
            "@part.sketch(part.XY_plane, name='upright')\n"
            "def upright(sk):\n"
            "    sk.polyline([(0 * mm, 0 * mm), (8 * mm, 0 * mm),\n"
            "                 (8 * mm, 40 * mm), (0 * mm, 40 * mm)])\n"
            "    return sk\n"
            "part.extrude(upright, depth=40 * mm, name='Upright')\n"
            "mid = part.offset_plane(part.XZ_plane, offset=20 * mm)\n"
            "@part.sketch(mid, name='rib_profile')\n"
            "def rib_profile(sk):\n"
            "    a = sk.point(20 * mm, 8 * mm)\n"
            "    b = sk.point(8 * mm, 20 * mm)\n"
            "    sk.line(a, b)\n"
            "    return sk\n"
        )
        lineno = next(
            i for i, line in enumerate(source.splitlines(), 1)
            if line.startswith('def rib_profile'))
        edit = apply_placement(source, RibPlacement(
            sketch_lineno=lineno,
            sketch_name='rib_profile',
            thickness=4.0,
            thickness_side='one',
            direction='normal',
            flip=True,
            name='Gusset',
        ))
        assert isinstance(edit, SourceEdit), edit
        path = tmp_path / 'gusset.kenforma'
        path.write_text(edit.text, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('Gusset')
        assert node.kind == 'rib'
        assert node.params['thickness_si'] == pytest.approx(0.004)
        assert node.params['thickness_side'] == 'one'
        assert node.params['direction'] == 'normal'
        assert node.params['flip'] is True
        reload_path = tmp_path / 'gusset_reload.kenforma'
        reload_path.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = execute_kenforma_source(
            reload_path.read_text(encoding='utf-8'))['part']
        loaded = second.get_feature('Gusset')
        assert loaded.params == node.params
        assert part_geometry_hash(second) == part_geometry_hash(part)


class TestRibHashAndViewport:

    def test_two_builds_hash_the_same(self):
        from kenforma.geometry import part_geometry_hash

        a, profile_a = _l_bracket()
        a.rib(profile_a, thickness=4 * mm, name='Gusset')
        b, profile_b = _l_bracket()
        b.rib(profile_b, thickness=4 * mm, name='Gusset')
        assert part_geometry_hash(a) == part_geometry_hash(b)

    def test_each_rib_param_moves_the_hash(self):
        from kenforma.geometry import part_geometry_hash

        def _hash(**kwargs):
            part, profile = _l_bracket()
            part.rib(profile, name='Gusset', **kwargs)
            return part_geometry_hash(part)

        base = _hash(thickness=4 * mm)
        assert _hash(thickness=5 * mm) != base
        assert _hash(thickness=4 * mm, thickness_side='one') != base
        assert _hash(thickness=4 * mm, direction='normal') != base
        one = _hash(thickness=4 * mm, thickness_side='one')
        assert _hash(thickness=4 * mm, thickness_side='one', flip=True) != one
        assert _hash(thickness=4 * mm, fill_flip=True) != base

    def test_an_open_polyline_hash_differs_from_a_closed_one(self):
        from kenforma.geometry import part_geometry_hash

        def _box(*, closed):
            part = Part(
                name='box',
                units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane, name='outline')
            def outline(sk):
                sk.polyline(
                    [
                        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
                    ],
                    closed=closed,
                    name='box',
                )
                return sk

            part.extrude(outline, depth=5 * mm, name='Boss')
            return part

        closed = part_geometry_hash(_box(closed=True))
        opened = part_geometry_hash(_box(closed=False))
        assert closed != opened
        assert closed == part_geometry_hash(_box(closed=True))

    def test_extrude_accepts_an_open_polyline(self):
        """Extrude / revolve / sweep do not refuse closed=False.

        The evaluator still closes the profile wire (``poly.Close()``).
        Rib is what honours an open polyline as a path.
        """
        part = Part(
            name='box',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline(
                [
                    (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                    (10 * mm, 10 * mm), (0 * mm, 10 * mm),
                ],
                closed=False,
                name='box',
            )
            return sk

        node = part.extrude(outline, depth=5 * mm, name='Boss')
        assert node.kind == 'extrude'

    def test_a_non_rib_example_hash_did_not_move(self):
        from kenforma.geometry import part_geometry_hash
        from kenforma.runner import KenformaRunner

        from tests.test_geometry_hash import EXAMPLE_HASHES

        result = KenformaRunner().run('examples/filleted_block.kenforma')
        assert result.success and result.part is not None
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES['filleted_block']

    def test_the_viewport_emits_the_rib(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        names = [item[0] for item in compiler.last_undrawn]
        assert 'Gusset' not in names
        assert 'sdf_union' in glsl or '_sdPolygonEdge' in glsl
        assert compiler._seed_var.get('Gusset')

    def test_viewport_fill_matches_the_kernel_and_ignores_flip(self):
        from kenforma.part.rib import rib_fill_polygon_uv, thickness_offsets_mm
        from kenforma.ui.gl.compiler import GlslSdfCompiler, _rib_fill_polygon_uv

        pts = [(0.020, 0.008), (0.008, 0.020)]
        boxes = [
            ((0.0, 0.0), (0.040, 0.008)),
            ((0.0, 0.0), (0.008, 0.040)),
        ]
        kernel = rib_fill_polygon_uv(pts, body_boxes_uv=boxes)
        view = _rib_fill_polygon_uv(pts, body_boxes_uv=boxes)
        assert kernel is not None
        assert view == kernel
        assert (0.008, 0.008) in kernel
        assert (0.020, 0.020) not in kernel
        assert thickness_offsets_mm(4.0, 'one', False) == (0.0, 4.0)
        assert thickness_offsets_mm(4.0, 'one', True) == (4.0, 0.0)

        def _compile(*, flip):
            part, profile = _l_bracket()
            part.rib(
                profile, thickness=4 * mm,
                thickness_side='one', flip=flip, name='Gusset',
            )
            compiler = GlslSdfCompiler()
            glsl = compiler.compile(part)
            return compiler, glsl

        plain, glsl_a = _compile(flip=False)
        flipped, glsl_b = _compile(flip=True)
        assert 'Gusset' not in [item[0] for item in plain.last_undrawn]
        assert 'Gusset' not in [item[0] for item in flipped.last_undrawn]
        assert '0.008000' in glsl_a and '0.008000' in glsl_b
        w_plain = GlslSdfCompiler._two_sided_w_span(
            {'depth_1_si': 0.004, 'depth_2_si': 0.0}, 1, 0.004)
        w_flip = GlslSdfCompiler._two_sided_w_span(
            {'depth_1_si': 0.0, 'depth_2_si': 0.004}, 1, 0.004)
        assert w_plain != w_flip

    def test_viewport_fill_matches_kernel_when_the_l_is_far_from_origin(self):
        from kenforma.part.rib import (
            body_boxes_uv_for_rib, rib_fill_polygon_uv,
        )
        from kenforma.geometry.sketch_frame import sketch_frame_for_node
        from kenforma.ui.gl.compiler import GlslSdfCompiler, _rib_fill_polygon_uv

        pts = [(0.080, 0.092), (0.092, 0.080)]
        boxes = [
            ((0.080, 0.000), (0.120, 0.092)),
            ((0.080, 0.000), (0.092, 0.120)),
        ]
        kernel = rib_fill_polygon_uv(pts, body_boxes_uv=boxes)
        view = _rib_fill_polygon_uv(pts, body_boxes_uv=boxes)
        assert kernel == view
        assert (0.092, 0.092) in kernel
        assert (0.080, 0.080) not in kernel

        part, profile = _far_l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        rib = part.get_feature('Gusset')
        sketch_node = next(
            n for n in part.features if n.name == 'rib_profile')
        frame = sketch_frame_for_node(sketch_node)
        live_boxes = body_boxes_uv_for_rib(part, rib, frame)
        live = rib_fill_polygon_uv(pts, body_boxes_uv=live_boxes)
        assert (0.092, 0.092) in live
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert 'Gusset' not in [item[0] for item in compiler.last_undrawn]
        assert compiler._seed_var.get('Gusset')
        assert '0.092000' in glsl

    def test_fill_ray_starts_at_the_centroid_not_the_endpoint_midpoint(self):
        from kenforma.part.rib import (
            fill_ray_origin_uv, rib_fill_polygon_uv,
        )

        pts = [(0.0, 0.008), (0.020, 0.000), (0.000, 0.000)]
        origin = fill_ray_origin_uv(pts)
        midpoint = (0.5 * (pts[0][0] + pts[-1][0]),
                    0.5 * (pts[0][1] + pts[-1][1]))
        assert origin == pytest.approx((0.020 / 3.0, 0.008 / 3.0))
        assert origin != pytest.approx(midpoint)

        plus_box = [((0.010, 0.0035), (0.040, 0.008))]
        minus_box = [((-0.040, -0.010), (-0.001, 0.010))]
        boxes = plus_box + minus_box
        kernel = rib_fill_polygon_uv(pts, body_boxes_uv=boxes)
        assert kernel is not None
        corner = kernel[-1]
        assert corner[0] < 0.0

    def test_the_viewport_notice_is_the_published_sentence(self):
        from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE

        assert VIEWPORT_PREVIEW_UNAVAILABLE == (
            'Rib built; viewport preview unavailable for this body')

    def test_viewport_leaves_a_normal_rib_undrawn(self):
        from kenforma.part.rib import (
            VIEWPORT_PREVIEW_UNAVAILABLE, rib_viewport_preview_blocked,
        )
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part, profile = _l_bracket()
        part.rib(
            profile, thickness=2 * mm,
            direction='normal', name='Web',
        )
        rib = part.get_feature('Web')
        assert rib_viewport_preview_blocked(part, rib)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Web' in [item[0] for item in compiler.last_undrawn]
        assert compiler._seed_var.get('Web') is None
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Web']
        assert reasons == [VIEWPORT_PREVIEW_UNAVAILABLE]
        notice = _undrawn_notice_text(compiler.last_undrawn)
        assert notice == (
            'Rib built; viewport preview unavailable for this body')

    def test_viewport_leaves_rib_undrawn_after_a_fillet(self):
        from kenforma.part.rib import (
            VIEWPORT_PREVIEW_UNAVAILABLE, rib_viewport_preview_blocked,
        )
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part, profile = _l_bracket()
        part.fillet(part.named_face('Base.top'), radius=1 * mm, name='Round')
        part.rib(profile, thickness=4 * mm, name='Gusset')
        rib = part.get_feature('Gusset')
        assert rib_viewport_preview_blocked(part, rib)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        names = [item[0] for item in compiler.last_undrawn]
        assert 'Gusset' in names
        reasons = [item[2] for item in compiler.last_undrawn
                   if item[0] == 'Gusset']
        assert reasons == [VIEWPORT_PREVIEW_UNAVAILABLE]
        assert compiler._seed_var.get('Gusset') is None
        notice = _undrawn_notice_text([
            ('Gusset', 'rib', VIEWPORT_PREVIEW_UNAVAILABLE)])
        assert notice == VIEWPORT_PREVIEW_UNAVAILABLE
        assert notice == (
            'Rib built; viewport preview unavailable for this body')

    def test_viewport_leaves_rib_undrawn_after_a_cut(self):
        from kenforma.part.rib import (
            VIEWPORT_PREVIEW_UNAVAILABLE, rib_viewport_preview_blocked,
        )
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part, profile = _l_bracket()

        @part.sketch(part.XY_plane, name='slot')
        def slot(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (10 * mm, 2 * mm),
                (10 * mm, 6 * mm), (2 * mm, 6 * mm),
            ])
            return sk

        part.cut_extrude(slot, depth=10 * mm, name='Slot')
        part.rib(profile, thickness=4 * mm, name='Gusset')
        assert rib_viewport_preview_blocked(part, part.get_feature('Gusset'))
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Gusset' in [item[0] for item in compiler.last_undrawn]
        assert any(
            item[2] == VIEWPORT_PREVIEW_UNAVAILABLE
            for item in compiler.last_undrawn if item[0] == 'Gusset')
        assert compiler._seed_var.get('Gusset') is None

    def _inject_solid(self, part, *, name, kind, before=None):
        from kenforma.part.feature_names import OccurrenceFeatureIndex

        node = FeatureNode(name=name, kind=kind, params={})
        part._register_feature(node)
        if before is None:
            return node
        features = list(part._features)
        idx = next(i for i, n in enumerate(features) if n.name == before)
        features.remove(node)
        features.insert(idx, node)
        part._features = features
        part._feature_index = OccurrenceFeatureIndex(part._features)
        return node

    def test_viewport_leaves_rib_undrawn_on_a_box_only_body(self):
        from kenforma.part.rib import (
            VIEWPORT_PREVIEW_UNAVAILABLE, rib_viewport_preview_blocked,
        )
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = Part(
            name='stock',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )
        part._register_feature(
            FeatureNode(name='Stock', kind='box', params={}))

        @part.sketch(part.XY_plane, name='rib_profile')
        def rib_profile(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(10 * mm, 10 * mm)
            sk.line(a, b)
            return sk

        part.rib(rib_profile, thickness=4 * mm, name='Gusset')
        assert rib_viewport_preview_blocked(part, part.get_feature('Gusset'))
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Gusset' in [item[0] for item in compiler.last_undrawn]
        assert any(
            item[2] == VIEWPORT_PREVIEW_UNAVAILABLE
            for item in compiler.last_undrawn if item[0] == 'Gusset')

    def test_viewport_leaves_rib_undrawn_on_box_plus_extrude(self):
        from kenforma.part.rib import rib_viewport_preview_blocked

        part, profile = _l_bracket()
        self._inject_solid(part, name='Stock', kind='box')
        part.rib(profile, thickness=4 * mm, name='Gusset')
        assert rib_viewport_preview_blocked(part, part.get_feature('Gusset'))

    def test_viewport_leaves_rib_undrawn_after_an_earlier_rib(self):
        from kenforma.part.rib import rib_viewport_preview_blocked

        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='First')
        mid = part.offset_plane(part.XZ_plane, offset=12 * mm)

        @part.sketch(mid, name='second_profile')
        def second_profile(sk):
            a = sk.point(16 * mm, 8 * mm)
            b = sk.point(8 * mm, 16 * mm)
            sk.line(a, b)
            return sk

        part.rib(second_profile, thickness=4 * mm, name='Second')
        assert not rib_viewport_preview_blocked(
            part, part.get_feature('First'))
        assert rib_viewport_preview_blocked(
            part, part.get_feature('Second'))

    def test_suppressed_box_does_not_block_the_preview(self):
        from kenforma.part.rib import rib_viewport_preview_blocked

        part, profile = _l_bracket()
        box = self._inject_solid(part, name='Stock', kind='box')
        box.suppressed = True
        part.rib(profile, thickness=4 * mm, name='Gusset')
        assert not rib_viewport_preview_blocked(
            part, part.get_feature('Gusset'))

    def test_rolled_back_box_does_not_block_the_preview(self):
        from kenforma.part.rib import rib_viewport_preview_blocked

        part, profile = _l_bracket()
        self._inject_solid(
            part, name='Stock', kind='box', before='Upright')
        part.rollback_to('Base')
        part.rib(profile, thickness=4 * mm, name='Gusset')
        # Stock sits after Base, so the bar parks it; only Base
        # (an extrude) is an earlier active solid.
        assert not rib_viewport_preview_blocked(
            part, part.get_feature('Gusset'))

    def test_status_after_place_includes_the_preview_notice(self):
        from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE
        from kenforma.ui.rib_emit import status_after_rib

        part, profile = _l_bracket()
        self._inject_solid(part, name='Stock', kind='box')
        part.rib(profile, thickness=4 * mm, name='Gusset')
        text = status_after_rib('Rib Gusset', part, 'Gusset')
        assert text == f'Rib Gusset — {VIEWPORT_PREVIEW_UNAVAILABLE}'
        plain, _profile = _l_bracket()
        plain.rib(_profile, thickness=4 * mm, name='Gusset')
        assert status_after_rib('Rib Gusset', plain, 'Gusset') == 'Rib Gusset'

    def test_status_comes_from_the_gate_not_last_undrawn(self):
        from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE
        from kenforma.ui.rib_emit import status_after_rib

        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        # Extrude-only body: the gate is clear even if last_undrawn lied.
        assert status_after_rib('Rib Gusset', part, 'Gusset') == 'Rib Gusset'
        assert VIEWPORT_PREVIEW_UNAVAILABLE not in status_after_rib(
            'Rib Gusset', part, 'Gusset')

    def test_body_boxes_skip_a_suppressed_extrude(self):
        from kenforma.geometry.sketch_frame import sketch_frame_for_node
        from kenforma.part.rib import body_boxes_uv_for_rib

        def _boxes(part, rib_name='Gusset'):
            rib = part.get_feature(rib_name)
            sketch_node = next(
                n for n in part.features if n.name == 'rib_profile')
            frame = sketch_frame_for_node(sketch_node)
            return body_boxes_uv_for_rib(part, rib, frame)

        live, profile = _l_bracket()
        live.rib(profile, thickness=4 * mm, name='Gusset')
        parked, parked_profile = _l_bracket()
        parked.get_feature('Upright').suppressed = True
        parked.rib(parked_profile, thickness=4 * mm, name='Gusset')
        assert len(_boxes(live)) == 2
        assert len(_boxes(parked)) == 1

    def test_editing_a_fillet_shows_no_rib_notice(self):
        import inspect

        from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE
        from kenforma.ui.mainwindow import KenformaMainWindow

        src = inspect.getsource(KenformaMainWindow._edit_feature)
        assert src.count('_show_rib_status') == 1
        rib_branch = src.split('if isinstance(asked, RibEdit):', 1)[1]
        show_at = rib_branch.find('_show_rib_status')
        next_branch = rib_branch.find('\n        if isinstance(asked,')
        assert 0 <= show_at < next_branch
        fillet = src.split('if isinstance(asked, (FilletEdit, ChamferEdit)):')[1]
        assert '_show_rib_status' not in fillet.split(
            'if isinstance(asked, HoleEdit):')[0]
        assert VIEWPORT_PREVIEW_UNAVAILABLE not in fillet

    def test_viewport_still_draws_when_fillet_is_after_the_rib(self):
        from kenforma.part.rib import rib_viewport_preview_blocked
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part, profile = _l_bracket()
        part.rib(profile, thickness=4 * mm, name='Gusset')
        part.fillet(part.named_face('Base.top'), radius=1 * mm, name='Round')
        assert not rib_viewport_preview_blocked(
            part, part.get_feature('Gusset'))
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Gusset' not in [item[0] for item in compiler.last_undrawn]
        assert compiler._seed_var.get('Gusset')


class TestRibFailurePaths:
    """B7 / S12: clip, cut, fuse, and retry rules without OCC."""

    def test_thickness_is_not_grown_to_help_the_fuse(self):
        import inspect
        from pathlib import Path

        import kenforma.export._step.rib as rib_mod

        assert not hasattr(rib_mod, '_THICK_OVERLAP_MM')
        assert not hasattr(rib_mod, '_thickness_overlap_mm')
        assert not hasattr(rib_mod, '_FUSE_TOUCH_FUZZY_STEPS_MM')
        assert rib_mod._FUSE_TOUCH_FUZZY_MM <= 0.05
        assert rib_mod.ONE_SIDE_NORMAL_JOIN.format(name='Web') == (
            "'Web': one-sided normal rib could not be joined to the part; "
            "try Both sides or a parallel rib")
        assert rib_mod._join_failure_message(
            _FakeNode('Web'), 'Web').endswith('single solid.')
        one = _FakeNode('Web')
        one.params = {'thickness_side': 'one', 'direction': 'normal'}
        assert rib_mod._join_failure_message(
            one, 'Web') == rib_mod.ONE_SIDE_NORMAL_JOIN.format(name='Web')
        mid_n = _FakeNode('Gusset')
        mid_n.params = {'thickness_side': 'midplane', 'direction': 'normal'}
        assert rib_mod._join_failure_message(
            mid_n, 'Gusset') == rib_mod.ONE_SIDE_NORMAL_JOIN.format(
            name='Gusset')
        src = inspect.getsource(rib_mod._fuse_touching_faces)
        assert "run_boolean_op(\n            'union'" in src
        assert "'fuse'" not in src
        assert '_compact_solids' in src
        assert '_verified_sew' in src
        assert '0.25' not in src
        assert '1.0' not in src
        assert '_one_solid(evaluator, united)' in src
        assert 'raise RibBuildError' in src
        assert 'op.SetFuzzyValue' not in Path(rib_mod.__file__).read_text(
            encoding='utf-8')
        build_src = inspect.getsource(rib_mod.build_rib_tool)
        assert '_extend_open_wire' not in build_src
        assert '_overlap_into_walls' in build_src
        assert 'thick_dir' in inspect.getsource(rib_mod._overlap_into_walls)
        assert '_perp_to_thick' in inspect.getsource(rib_mod._overlap_into_walls)
        assert '_common' in inspect.getsource(rib_mod._overlap_into_walls)
        tool_src = inspect.getsource(rib_mod._tool_from_fill)
        assert '_reaches_body(clipped' in tool_src
        assert 'return added' in tool_src
        assert 'return clipped' not in tool_src
        assert '_ray_hit_mm' in tool_src
        assert 'min(float(hit), extent)' in tool_src
        assert "pts if direction == 'normal' else None" in build_src

    def test_empty_fill_is_only_reach_or_empty_clip(self):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step.rib import _is_empty_fill

        assert _is_empty_fill(RibBuildError('x', reason='no_reach'))
        assert _is_empty_fill(RibBuildError('x', reason='empty_clip'))
        assert not _is_empty_fill(RibBuildError(
            "'Gusset': rib clip box failed (RuntimeError: x).",
            reason='clip_box'))
        assert not _is_empty_fill(RibBuildError(
            "'Gusset': rib cut from the existing body failed (BOP).",
            reason='cut'))
        assert not _is_empty_fill(FeatureBuildError(
            "'Gusset': rib profile does not reach a face of the existing "
            "body."))
        assert not _is_empty_fill(FeatureBuildError(
            "'Gusset': rib clip against the body box is empty."))

    def test_cut_failure_surfaces_and_does_not_retry(self, monkeypatch):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step import rib as rib_mod

        calls = []

        def boom(base, direction, length, fail):
            calls.append(direction)
            raise RibBuildError(
                "'Gusset': rib cut from the existing body failed (BOP).",
                reason='cut')

        monkeypatch.setattr(rib_mod, '_prism', boom)
        with pytest.raises(FeatureBuildError, match='cut from the existing body'):
            rib_mod._added_along_fill(
                None, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
                retry_opposite=True)
        assert len(calls) == 1

    def test_clear_hit_never_retries_the_other_side(self, monkeypatch):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step import rib as rib_mod

        calls = []

        def empty(base, direction, length, fail):
            calls.append(direction)
            raise RibBuildError(
                "'Gusset': rib clip against the body box is empty.",
                reason='empty_clip')

        monkeypatch.setattr(rib_mod, '_prism', empty)
        with pytest.raises(FeatureBuildError, match='clip against the body box is empty'):
            rib_mod._added_along_fill(
                None, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
                retry_opposite=False)
        assert len(calls) == 1

    def test_ambiguous_retries_the_opposite_side(self, monkeypatch):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step import rib as rib_mod

        calls = []

        def empty(base, direction, length, fail):
            calls.append(direction)
            raise RibBuildError(
                "'Gusset': rib clip against the body box is empty.",
                reason='empty_clip')

        monkeypatch.setattr(rib_mod, '_prism', empty)
        with pytest.raises(FeatureBuildError, match='clip against the body box is empty'):
            rib_mod._added_along_fill(
                None, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
                retry_opposite=True)
        assert len(calls) == 2
        assert calls[1] == (-1.0, 0.0, 0.0)

    def test_tool_from_fill_checks_reach_on_the_clip_and_returns_the_cut(
            self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        reaches = []
        monkeypatch.setattr(
            rib_mod, '_prism', lambda *a, **k: 'raw')
        monkeypatch.setattr(
            rib_mod, '_clip_to_body_bbox', lambda *a, **k: 'clipped')
        monkeypatch.setattr(
            rib_mod, '_added_material', lambda *a, **k: 'added')

        def _reach(shape, body, *, name):
            reaches.append(shape)
            return True

        monkeypatch.setattr(rib_mod, '_reaches_body', _reach)

        class Ev:
            def _solid_volume(self, shape):
                return 1.0

        ev = Ev()
        assert rib_mod._tool_from_fill(
            ev, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset') == 'added'
        assert rib_mod._tool_from_fill(
            ev, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
            keep_body_overlap=True) == 'added'
        assert reaches == ['clipped', 'clipped']

    def test_tool_from_fill_caps_length_at_the_first_hit(
            self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        lengths = []
        monkeypatch.setattr(
            rib_mod, '_prism',
            lambda base, direction, length, fail: (
                lengths.append(length) or 'raw'))
        monkeypatch.setattr(
            rib_mod, '_clip_to_body_bbox', lambda *a, **k: 'clipped')
        monkeypatch.setattr(
            rib_mod, '_added_material', lambda *a, **k: 'added')
        monkeypatch.setattr(
            rib_mod, '_reaches_body', lambda *a, **k: True)

        class Ev:
            def _solid_volume(self, shape):
                return 1.0

        ev = Ev()
        pts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]
        monkeypatch.setattr(rib_mod, '_ray_hit_mm', lambda *a, **k: 3.0)
        assert rib_mod._tool_from_fill(
            ev, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
            pts=pts) == 'added'
        assert lengths == [3.0]
        lengths.clear()
        monkeypatch.setattr(rib_mod, '_ray_hit_mm', lambda *a, **k: None)
        assert rib_mod._tool_from_fill(
            ev, 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
            pts=pts) == 'added'
        assert lengths == [10.0]

    def test_both_fill_sides_are_fused_when_both_reach(self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        calls = []

        def _tool(evaluator, strip, fill_dir, extent, body, name,
                  thick_dir=None, keep_body_overlap=False, pts=None):
            calls.append(fill_dir)
            return fill_dir

        class Ev:
            def _fuse(self, a, b):
                return (a, b)

        monkeypatch.setattr(rib_mod, '_tool_from_fill', _tool)
        got = rib_mod._added_along_fill(
            Ev(), 'strip', (1.0, 0.0, 0.0), 10.0, 'body', 'Gusset',
            retry_opposite=True)
        assert calls == [(1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)]
        assert got == ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0))

    def test_clip_box_read_failure(self):
        from kenforma.export._step.errors import RibBuildError
        from kenforma.export._step.rib import _clip_to_body_bbox

        class Ev:
            def _bbox_corners_mm(self, body):
                return None

        with pytest.raises(RibBuildError, match='bounding box') as caught:
            _clip_to_body_bbox(Ev(), 'tool', 'body', 'Gusset')
        assert caught.value.feature == 'Gusset'

    def test_common_failure(self, monkeypatch):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step import rib as rib_mod

        monkeypatch.setattr(rib_mod, '_make_body_clip_box', lambda c: 'box')
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)

        class Ev:
            def _bbox_corners_mm(self, body):
                return (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)

            def _common(self, tool, box):
                raise FeatureBuildError('BOP common failed')

        with pytest.raises(RibBuildError, match='clip against the body box failed'):
            rib_mod._clip_to_body_bbox(Ev(), 'tool', 'body', 'Gusset')

    def test_cut_from_body_failure(self, monkeypatch):
        from kenforma.export._step.errors import FeatureBuildError, RibBuildError
        from kenforma.export._step import rib as rib_mod

        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)

        class Ev:
            def _cut(self, clipped, body):
                raise FeatureBuildError('BOP cut failed')

        with pytest.raises(RibBuildError, match='cut from the existing body failed'):
            rib_mod._added_material(Ev(), 'clipped', 'body', 'strip', 'Gusset')

    def test_fuse_invalid_solid(self):
        from kenforma.export._step.errors import RibBuildError
        from kenforma.export._step.rib import check_rib_fuse

        ev = _FakeEval(
            volume=1.0, fused='fused', valid=False, solids=1)
        with pytest.raises(RibBuildError, match='invalid solid') as caught:
            check_rib_fuse(ev, _FakeNode('Gusset'), 'cur', 'new')
        assert caught.value.feature == 'Gusset'

    def test_fuse_not_single_solid(self):
        from kenforma.export._step.errors import RibBuildError
        from kenforma.export._step.rib import check_rib_fuse

        ev = _FakeEval(
            volume=1.0, fused='fused', valid=True, solids=2)
        with pytest.raises(RibBuildError, match='single solid'):
            check_rib_fuse(ev, _FakeNode('Gusset'), 'cur', 'new')

    def test_touching_fuse_raises_and_does_not_return_a_compound(
            self, monkeypatch):
        from kenforma.export._step.errors import RibBuildError
        from kenforma.export._step import rib as rib_mod

        class Ev:
            def _imported_shape_solid_count(self, shape):
                return 2

            def _shape_is_valid(self, shape):
                return True

            def _solid_volume(self, shape):
                return 1.0

            def _fuse(self, current, new):
                return 'compound'

        monkeypatch.setattr(
            rib_mod, '_fuse_with_glue', lambda *a, **k: 'compound')
        monkeypatch.setattr(
            rib_mod, '_sew_faces_to_solid', lambda *a, **k: 'compound')
        monkeypatch.setattr(
            rib_mod, '_solids_of', lambda s: [])
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)

        def _union(*_a, **_k):
            return 'compound'

        monkeypatch.setattr(
            'kenforma.export._pattern_boolean.run_boolean_op', _union)

        with pytest.raises(RibBuildError, match='single solid') as caught:
            rib_mod._fuse_touching_faces(Ev(), 'body', 'blade', 'Web')
        assert caught.value.feature == 'Web'

    def test_verified_sew_rejects_a_volume_that_moved(self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        class Ev:
            def _imported_shape_solid_count(self, shape):
                return 1

            def _shape_is_valid(self, shape):
                return True

            def _solid_volume(self, shape):
                return 99.0

        monkeypatch.setattr(
            rib_mod, '_sew_faces_to_solid', lambda *a, **k: 'sewn')
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)
        monkeypatch.setattr(rib_mod, '_shape_is_closed', lambda s: True)
        assert rib_mod._verified_sew(Ev(), 'body', 'blade', 2.0) is None

    def test_buried_root_is_none_without_a_thickness_axis(self):
        from kenforma.export._step.rib import _buried_root

        class Ev:
            def _common(self, a, b):
                raise AssertionError('no common without thick_dir')

        assert _buried_root(Ev(), 'tool', 'body', None) is None

    def test_buried_root_keeps_the_common_sliver(self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        class Ev:
            def _common(self, shifted, body):
                return 'root'

            def _solid_volume(self, shape):
                return 0.5

        monkeypatch.setattr(
            rib_mod, '_translate_shape', lambda *a, **k: 'shifted')
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)
        assert rib_mod._buried_root(
            Ev(), 'tool', 'body', (1.0, 0.0, 0.0)) == ('root', 'shifted')

    def test_inward_dirs_are_the_axes_that_enter_the_body(
            self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        def _inside(solid, point, *, name):
            return point[0] < 8.0 or point[2] < 8.0

        monkeypatch.setattr(rib_mod, '_point_is_in_solid', _inside)
        assert rib_mod._inward_dirs_at_ends(
            'body', [(20.0, 20.0, 8.0), (8.0, 20.0, 20.0)],
            name='Web') == ((0.0, 0.0, -1.0), (-1.0, 0.0, 0.0))

    def test_overlap_into_walls_fuses_the_root_perp_to_thickness(
            self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        shifts = []
        fused = []
        inv = 2.0 ** -0.5
        thick = (inv, 0.0, inv)

        class Ev:
            def _common(self, shifted, body):
                shifts.append(shifted)
                return 'root-%d' % len(shifts)

            def _solid_volume(self, shape):
                return 0.5

            def _fuse(self, tool, root):
                fused.append(root)
                return 'fused-%d' % len(fused)

        monkeypatch.setattr(
            rib_mod, '_compact_solids', lambda ev, s: s)
        monkeypatch.setattr(
            rib_mod, '_inward_dirs_at_ends',
            lambda *a, **k: ((0.0, 0.0, -1.0), (-1.0, 0.0, 0.0)))
        monkeypatch.setattr(
            rib_mod, '_translate_shape',
            lambda shape, dx, dy, dz: (shape, (dx, dy, dz)))
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)
        got = rib_mod._overlap_into_walls(
            Ev(), 'blade', 'body', [(20.0, 20.0, 8.0), (8.0, 20.0, 20.0)],
            'Web', thick)
        assert got == 'fused-2'
        assert fused == ['root-1', 'root-2']
        for _shape, delta in shifts:
            along = delta[0] * thick[0] + delta[2] * thick[2]
            assert along == pytest.approx(0.0, abs=1e-12)
            assert (delta[0] ** 2 + delta[1] ** 2 + delta[2] ** 2) ** 0.5 == (
                pytest.approx(0.05))

    def test_overlap_shift_fuses_the_tool_with_the_shift(self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        class Ev:
            def _fuse(self, tool, shifted):
                assert tool == 'tool'
                assert shifted == 'shifted'
                return 'overlapped'

        monkeypatch.setattr(
            rib_mod, '_buried_root',
            lambda *a, **k: ('root', 'shifted'))
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)
        assert rib_mod._with_overlap_shift(
            Ev(), 'tool', 'body', (1.0, 0.0, 0.0)) == 'overlapped'

    def test_verified_sew_keeps_a_closed_solid_at_expected_volume(
            self, monkeypatch):
        from kenforma.export._step import rib as rib_mod

        class Ev:
            def _imported_shape_solid_count(self, shape):
                return 1

            def _shape_is_valid(self, shape):
                return True

            def _solid_volume(self, shape):
                return 2.0

        monkeypatch.setattr(
            rib_mod, '_sew_faces_to_solid', lambda *a, **k: 'sewn')
        monkeypatch.setattr(rib_mod, '_is_null', lambda s: False)
        monkeypatch.setattr(rib_mod, '_shape_is_closed', lambda s: True)
        assert rib_mod._verified_sew(Ev(), 'body', 'blade', 2.0) == 'sewn'

    def test_fuse_zero_delta(self):
        from kenforma.export._step.errors import RibBuildError
        from kenforma.export._step.rib import check_rib_fuse

        ev = _FakeEval(
            volume=10.0, fused='fused', valid=True, solids=1)
        with pytest.raises(RibBuildError, match='added no volume'):
            check_rib_fuse(ev, _FakeNode('Gusset'), 'cur', 'new')


class _FakeNode:
    def __init__(self, name):
        self.name = name


class _FakeEval:
    def __init__(self, *, volume, fused, valid, solids):
        self._volume = volume
        self._fused = fused
        self._valid = valid
        self._solids = solids

    def _solid_volume(self, shape):
        return self._volume

    def _fuse(self, current, new):
        return self._fused

    def _shape_is_valid(self, shape):
        return self._valid

    def _imported_shape_solid_count(self, shape):
        return self._solids
