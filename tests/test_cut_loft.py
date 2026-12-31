"""
tests/test_cut_loft.py
======================
``Part.cut_loft`` registers a hollow loft, subtracts it from the
current body, and refuses a miss or an empty result.

Same arguments as ``loft``. The feature is ``kind='loft'`` with
``hollow=True``, the cut_revolve pattern. Suppress, rollback, and
save/load follow loft.

OCC volume pins live under ``pytest.mark.occ``.
"""

from __future__ import annotations

import pickle
from types import SimpleNamespace

import pytest

from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.feature_edit import (
    LOFT_NEED_TWO_SECTIONS,
    LoftEdit,
    apply_edit,
    edit_action_label,
    loft_edit_from_feature,
    loft_edit_from_source,
    loft_edit_title,
    loft_unknown_section_message,
    parse_loft_sections,
)
from kenforma.ui.picking import Refusal


def _part(name='cut_loft'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _square_circle_sketches(part, *, x0=0.0, z0=0.0, height=50.0,
                            radius_mm=10.0):
    """20 mm square and circle, optionally shifted.

    The default pair sits inside a 50 mm cube at the origin: square
    from (15, 15) to (35, 35) on XY, circle at (25, 25) on the top
    plane. ``radius_mm`` is the circle (QA r=10 / r=15).
    """
    z0_q = z0 * mm
    height_q = height * mm
    base = (part.XY_plane if z0 == 0.0
            else part.offset_plane(part.XY_plane, offset=z0_q))
    top = part.offset_plane(part.XY_plane, offset=z0_q + height_q)

    @part.sketch(base, name='square')
    def square(sk):
        sk.polyline([
            ((15 + x0) * mm, 15 * mm),
            ((35 + x0) * mm, 15 * mm),
            ((35 + x0) * mm, 35 * mm),
            ((15 + x0) * mm, 35 * mm),
        ])
        return sk

    @part.sketch(top, name='circle')
    def circle(sk):
        c = sk.point((25 + x0) * mm, 25 * mm, name='O')
        sk.circle(c, radius=radius_mm * mm, name='bore')
        return sk

    return square, circle


def _guided_squares(part, *, height=50.0):
    """Matching squares with a vertex on XZ, plus that corner rail.

    The guided-loft precheck needs a polygon vertex on the rail.
    Both sections share (15, 0); the XZ rail is (15, 0) → (15, height).
    """
    top = part.offset_plane(part.XY_plane, offset=height * mm)

    @part.sketch(part.XY_plane, name='square0')
    def square0(sk):
        sk.polyline([
            (15 * mm, 0 * mm), (35 * mm, 0 * mm),
            (35 * mm, 20 * mm), (15 * mm, 20 * mm),
        ])
        return sk

    @part.sketch(top, name='square1')
    def square1(sk):
        sk.polyline([
            (15 * mm, 0 * mm), (35 * mm, 0 * mm),
            (35 * mm, 20 * mm), (15 * mm, 20 * mm),
        ])
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        a = sk.point(15 * mm, 0 * mm, name='a')
        b = sk.point(15 * mm, height * mm, name='b')
        sk.line(a, b, name='g')
        return sk

    rail()
    return square0, square1


def cube_with_cut_loft(*, cut=True, x0=0.0, name='Bore',
                       radius_mm=10.0, z0=0.0, height=50.0):
    """50 mm cube, optional square-to-circle cut loft through it."""
    part = _part('cube_cut')

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (50 * mm, 0 * mm),
            (50 * mm, 50 * mm), (0 * mm, 50 * mm),
        ])
        return sk

    part.extrude(block, depth=50 * mm, name='Cube')
    square, circle = _square_circle_sketches(
        part, x0=x0, z0=z0, height=height, radius_mm=radius_mm)
    if cut:
        part.cut_loft(square, circle, name=name)
    return part


def cut_loft_nobody(*, name='Bore', radius_mm=10.0):
    """Square-to-circle cut loft with no prior body — kernel refuses."""
    part = _part('nobody')
    square, circle = _square_circle_sketches(part, radius_mm=radius_mm)
    part.cut_loft(square, circle, name=name)
    return part


def loft_only(*, x0=0.0, name='Tool'):
    """The same square-to-circle loft as an additive solid."""
    part = _part('loft_only')
    square, circle = _square_circle_sketches(part, x0=x0)
    part.loft(square, circle, name=name)
    return part


def _matching_squares(part, *, inset=15.0, size=20.0, height=50.0,
                      name0='sq0', name1='sq1'):
    """Two matching inset squares on XY and a parallel top plane."""
    lo, hi = inset, inset + size
    top = part.offset_plane(part.XY_plane, offset=height * mm)

    @part.sketch(part.XY_plane, name=name0)
    def square0(sk):
        sk.polyline([
            (lo * mm, lo * mm), (hi * mm, lo * mm),
            (hi * mm, hi * mm), (lo * mm, hi * mm),
        ])
        return sk

    @part.sketch(top, name=name1)
    def square1(sk):
        sk.polyline([
            (lo * mm, lo * mm), (hi * mm, lo * mm),
            (hi * mm, hi * mm), (lo * mm, hi * mm),
        ])
        return sk

    return square0, square1


def loft_then_cut_loft(*, duct='Duct', name='Bore'):
    """Additive square-to-circle loft, then a smaller cut loft through it."""
    part = _part('loft_then_cut')
    square, circle = _square_circle_sketches(part, radius_mm=15.0)
    part.loft(square, circle, name=duct)
    inner0, inner1 = _matching_squares(
        part, inset=20.0, size=10.0, height=50.0,
        name0='inner_sq', name1='inner_ci')
    part.cut_loft(inner0, inner1, name=name)
    return part


def cube_with_square_cut_loft(*, name='Bore'):
    """50 mm cube with a matching-square cut loft (placeable .side_N)."""
    part = cube_only()
    square0, square1 = _matching_squares(part)
    part.cut_loft(square0, square1, name=name)
    return part


def cube_only():
    part = _part('cube_only')

    @part.sketch(part.XY_plane, name='block')
    def block(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (50 * mm, 0 * mm),
            (50 * mm, 50 * mm), (0 * mm, 50 * mm),
        ])
        return sk

    part.extrude(block, depth=50 * mm, name='Cube')
    return part


_CUT_LOFT_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='cube_cut',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='block')
def block(sk):
    sk.polyline([(0 * mm, 0 * mm), (50 * mm, 0 * mm),
                 (50 * mm, 50 * mm), (0 * mm, 50 * mm)])
    return sk

part.extrude(block, depth=50 * mm, name='Cube')

@part.sketch(part.XY_plane, name='square')
def square(sk):
    sk.polyline([(15 * mm, 15 * mm), (35 * mm, 15 * mm),
                 (35 * mm, 35 * mm), (15 * mm, 35 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=50 * mm)

@part.sketch(top, name='circle')
def circle(sk):
    c = sk.point(25 * mm, 25 * mm, name='O')
    sk.circle(c, radius=10 * mm, name='bore')
    return sk

part.cut_loft(square, circle, name='Bore')
"""


class TestPartCutLoft:
    def test_it_is_a_public_part_method(self):
        assert 'cut_loft' in _PUBLIC_PART_METHODS

    def test_it_registers_as_a_hollow_loft(self):
        part = cube_with_cut_loft()
        node = part.get_feature('Bore')
        assert node.kind == 'loft'
        assert node.params['hollow'] is True
        assert node.params['sketches'] == ['square', 'circle']
        assert node.method == 'cut_loft'

    def test_a_list_of_sketches_is_the_same_call(self):
        part = cube_only()
        square, circle = _square_circle_sketches(part)
        node = part.cut_loft([square, circle], name='Through')
        assert node.params['sketches'] == ['square', 'circle']
        assert node.params['hollow'] is True

    def test_guides_pass_through(self):
        part = cube_only()
        square0, square1 = _guided_squares(part)
        node = part.cut_loft(square0, square1, guides='rail', name='Guided')
        assert node.params['guides'] == ['rail']
        assert node.params['sketches'] == ['square0', 'square1']
        assert node.params['hollow'] is True

    def test_smooth_and_continuity_pass_through(self):
        part = cube_only()
        square, circle = _square_circle_sketches(part)
        node = part.cut_loft(
            square, circle, name='Smooth',
            smooth=True, continuity='C1', max_degree=5,
        )
        assert node.params['smooth'] is True
        assert node.params['continuity'] == 'C1'
        assert node.params['max_degree'] == 5
        assert node.params['hollow'] is True

    def test_one_section_is_refused(self):
        part = cube_only()
        square, _circle = _square_circle_sketches(part)
        with pytest.raises(ValueError, match='at least two profiles'):
            part.cut_loft(square, name='Nope')

    def test_auto_name_shares_the_loft_counter(self):
        part = cube_only()
        square, circle = _square_circle_sketches(part)
        node = part.cut_loft(square, circle)
        assert node.name.startswith('Loft')

    def test_hollow_is_stamped_before_register(self):
        part = cube_only()
        square, circle = _square_circle_sketches(part)
        node = part.cut_loft(square, circle, name='Bore')
        assert node.params['hollow'] is True
        assert 'hollow' in part.get_feature('Bore').params


class TestCutLoftSuppressRollbackSaveLoad:
    def test_suppress_and_unsuppress_toggle_the_flag(self):
        part = cube_with_cut_loft()
        node = part.get_feature('Bore')
        assert not node.suppressed
        part.suppress(node)
        assert part.get_feature('Bore').suppressed
        part.unsuppress('Bore')
        assert not part.get_feature('Bore').suppressed

    def test_rollback_to_the_cube_parks_before_the_cut(self):
        part = cube_with_cut_loft()
        part.rollback_to('Cube')
        assert part.rollback_feature_name == 'Cube'
        part.rollback_to(None)
        assert part.rollback_feature_name is None

    def test_pickle_round_trip_keeps_params(self):
        part = cube_with_cut_loft()
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Bore')
        assert node.kind == 'loft'
        assert node.params['hollow'] is True
        assert node.params['sketches'] == ['square', 'circle']
        assert node.method == 'cut_loft'

    def test_save_and_reload_round_trips(self, tmp_path):
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'cube_cut.kenforma'
        path.write_text(_CUT_LOFT_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('Bore')
        assert node.kind == 'loft'
        assert node.params['hollow'] is True
        assert node.params['sketches'] == ['square', 'circle']
        reload_path = tmp_path / 'cube_cut_reload.kenforma'
        reload_path.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        second = execute_kenforma_source(
            reload_path.read_text(encoding='utf-8'))['part']
        loaded = second.get_feature('Bore')
        assert loaded.params == node.params
        assert loaded.method == 'cut_loft'


class TestCutLoftEditDialog:
    def test_feature_tree_label_names_cut_loft(self):
        feat = SimpleNamespace(
            name='Bore', kind='loft',
            params={'sketches': ['square', 'circle'], 'hollow': True},
            method='cut_loft',
        )
        assert edit_action_label(feat) == 'Edit cut loft "Bore"…'
        edit = loft_edit_from_feature(feat)
        assert edit.call_kind == 'cut_loft'
        assert edit.sketches == ('square', 'circle')

    def test_source_finds_part_cut_loft(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, name='Bore')\n"
        )
        got = loft_edit_from_source(source, 'Bore')
        assert isinstance(got, LoftEdit)
        assert got.call_kind == 'cut_loft'
        assert got.sketches == ('inlet', 'outlet')

    def test_unnamed_cut_loft_matches_the_auto_name(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet)\n"
        )
        got = loft_edit_from_source(source, 'Loft1')
        assert isinstance(got, LoftEdit)
        assert got.call_kind == 'cut_loft'

    def test_apply_edit_pins_name_and_keeps_cut_loft(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet)\n"
        )
        got = apply_edit(source, LoftEdit(
            name='Loft1', sketches=('inlet', 'outlet'),
            call_kind='cut_loft'))
        assert 'part.cut_loft(inlet, outlet' in got.text
        assert "name='Loft1'" in got.text
        assert 'cut loft' in got.summary

    def test_guides_stay_put_on_a_cut_loft(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, guides='rail', name='Bore')\n"
        )
        current = loft_edit_from_source(source, 'Bore')
        got = apply_edit(source, current)
        assert "guides='rail'" in got.text
        assert 'part.cut_loft' in got.text

    def test_apply_edit_rewrites_cut_loft_sections(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, name='Bore')\n"
        )
        got = apply_edit(source, LoftEdit(
            name='Bore', sketches=('square', 'circle'),
            call_kind='cut_loft'))
        assert 'part.cut_loft(square, circle' in got.text
        assert "name='Bore'" in got.text
        assert 'part.cut_loft' in got.text

    def test_apply_edit_refuses_invalid_cut_loft_sections(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, name='Bore')\n"
        )
        got = apply_edit(source, LoftEdit(
            name='Bore', sketches=('start end',),
            call_kind='cut_loft'))
        assert isinstance(got, Refusal)
        assert 'not a sketch name' in str(got)
        assert 'part.cut_loft(inlet, outlet' in source
        got = apply_edit(source, LoftEdit(
            name='Bore', sketches=('a)', 'b'),
            call_kind='cut_loft'))
        assert isinstance(got, Refusal)
        assert 'not a sketch name' in str(got)

    def test_apply_edit_preserves_quoted_cut_loft_sections(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft('square', 'circle', name='Bore')\n"
        )
        got = apply_edit(source, LoftEdit(
            name='Bore', sketches=('inlet', 'outlet'),
            call_kind='cut_loft'))
        assert "part.cut_loft('inlet', 'outlet'" in got.text
        assert 'part.cut_loft(inlet, outlet' not in got.text

    def test_parse_loft_sections_refuses_invalid_text(self):
        assert parse_loft_sections('inlet, outlet') == ('inlet', 'outlet')
        assert parse_loft_sections("'square', \"circle\"") == (
            'square', 'circle')
        got = parse_loft_sections('start end')
        assert isinstance(got, Refusal)
        assert 'not a sketch name' in str(got)
        got = parse_loft_sections('a)')
        assert isinstance(got, Refusal)

    def test_parse_loft_sections_refuses_one_section(self):
        got = parse_loft_sections('inlet')
        assert isinstance(got, Refusal)
        assert str(got) == LOFT_NEED_TWO_SECTIONS
        assert parse_loft_sections('') == got
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, name='Bore')\n"
        )
        applied = apply_edit(source, LoftEdit(
            name='Bore', sketches=('inlet',), call_kind='cut_loft'))
        assert isinstance(applied, Refusal)
        assert str(applied) == LOFT_NEED_TWO_SECTIONS
        assert 'part.cut_loft(inlet, outlet' in source

    def test_parse_loft_sections_refuses_an_unknown_name(self):
        sketches = ('square', 'circle')
        got = parse_loft_sections('foo, bar', sketches=sketches)
        assert isinstance(got, Refusal)
        assert str(got) == loft_unknown_section_message('foo', sketches)
        assert str(got) == (
            "'foo' is not a sketch. Sketches that exist: circle, square.")
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='duct')\n"
            "part.cut_loft(inlet, outlet, name='Bore')\n"
        )
        live = [
            SimpleNamespace(kind='sketch', name='inlet'),
            SimpleNamespace(kind='sketch', name='outlet'),
            SimpleNamespace(kind='loft', name='Bore'),
        ]
        applied = apply_edit(
            source,
            LoftEdit(name='Bore', sketches=('foo', 'bar'),
                     call_kind='cut_loft'),
            live=live)
        assert isinstance(applied, Refusal)
        assert str(applied) == loft_unknown_section_message(
            'foo', ('inlet', 'outlet'))
        assert 'part.cut_loft(inlet, outlet' in source


class TestCutLoftFaceNames:
    def test_cube_and_bore_names_survive_the_cut(self):
        part = cube_with_cut_loft()
        active = {f.identifier for f in part.named_faces()}
        all_ids = {f.identifier for f in part.all_named_faces()}
        assert 'Cube.top' in active
        assert 'Cube.bottom' in active
        assert 'Cube.side_0' in active
        assert 'Bore.start' in all_ids
        assert 'Bore.end' in all_ids
        assert 'Bore.lateral' in all_ids
        assert part.named_face('Cube.top').identifier == 'Cube.top'
        assert part.plane_from_face('Cube.top').source_face == 'Cube.top'
        fillet = part.fillet(
            part.named_face('Cube.side_0'), radius=1 * mm, name='Round')
        assert fillet.params['selector'] == 'Cube.side_0'


class TestCutLoftViewport:
    def test_analytic_cut_loft_emits_sdf_subtract(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = cube_only()
        top = part.offset_plane(part.XY_plane, offset=50 * mm)

        @part.sketch(part.XY_plane, name='inlet')
        def inlet(sk):
            sk.polyline([
                (15 * mm, 15 * mm), (35 * mm, 15 * mm),
                (35 * mm, 35 * mm), (15 * mm, 35 * mm),
            ])
            return sk

        @part.sketch(top, name='outlet')
        def outlet(sk):
            sk.polyline([
                (18 * mm, 18 * mm), (32 * mm, 18 * mm),
                (32 * mm, 32 * mm), (18 * mm, 32 * mm),
            ])
            return sk

        part.cut_loft(inlet, outlet, name='Pocket')
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_subtract' in glsl

    def test_a_refused_cut_does_not_emit_the_tool_as_the_scene(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.loft_fallback import (
            collect_loft_fallback_meshes, loft_reaches_final,
        )

        part = cut_loft_nobody()
        node = part.get_feature('Bore')
        assert node.params.get('hollow') is True
        assert loft_reaches_final(part, 'Bore') is False
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_subtract' not in glsl
        assert '1e9' in glsl
        meshes = collect_loft_fallback_meshes(part, [])
        assert meshes.is_empty()

    def test_edit_title_is_cut_loft_not_the_feature_name(self):
        part = cube_with_cut_loft()
        edit = loft_edit_from_feature(part.get_feature('Bore'))
        assert edit.call_kind == 'cut_loft'
        assert loft_edit_title(edit) == 'Edit Cut Loft: Bore'
        assert loft_edit_title(edit) != f"Edit {edit.name}"


def _measure(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


def _solid(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    return FeatureEvaluator(part).evaluate()[1][0]


@pytest.mark.occ
class TestCutLoftSolid:
    def test_volume_is_cube_minus_loft(self):
        cube_vol = _measure(_solid(cube_only()))
        loft_vol = _measure(_solid(loft_only()))
        cut_vol = _measure(_solid(cube_with_cut_loft()))
        expected = cube_vol - loft_vol
        assert cut_vol == pytest.approx(expected, rel=1e-6)
        assert cut_vol < cube_vol

    def test_a_cut_that_misses_the_body_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_cut_loft(x0=200.0, name='Miss')
        with pytest.raises(FeatureBuildError, match='does not intersect'):
            FeatureEvaluator(part).evaluate()

    def test_imported_body_miss_is_refused(self, tmp_path):
        from kenforma.export.step import (
            FeatureBuildError, FeatureEvaluator, export_step,
        )

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        cube_path = tmp_path / 'cube.step'
        written = export_step(cube_only(), cube_path)
        assert written.success, written.errors
        part = _part('imported_cut')
        part.import_step(cube_path, name='Housing')
        square, circle = _square_circle_sketches(part, x0=200.0)
        part.cut_loft(square, circle, name='Miss')
        with pytest.raises(FeatureBuildError, match='does not intersect'):
            FeatureEvaluator(part).evaluate()

    def test_step_export_round_trips_volume_and_solid_count(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator, export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_cut_loft()
        _compound, solids = FeatureEvaluator(part).evaluate()
        assert len(solids) == 1
        native_vol = _measure(solids[0])
        path = tmp_path / 'cut_loft.step'
        written = export_step(part, path)
        assert written.success, written.errors
        assert path.exists() and path.stat().st_size > 0

        imported = _part('reimport')
        imported.import_step(path, name='Imported')
        _imp_compound, imp_solids = FeatureEvaluator(imported).evaluate()
        assert len(imp_solids) == 1
        assert _measure(imp_solids[0]) == pytest.approx(native_vol, rel=1e-6)

    def test_a_ring_section_on_the_cut_path_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_only()
        top = part.offset_plane(part.XY_plane, offset=50 * mm)

        @part.sketch(part.XY_plane, name='ring')
        def ring(sk):
            o = sk.point(25 * mm, 25 * mm, name='O')
            sk.circle(o, radius=20 * mm, name='outer')
            sk.circle(o, radius=10 * mm, name='inner')
            return sk

        @part.sketch(top, name='disc')
        def disc(sk):
            o = sk.point(25 * mm, 25 * mm, name='O')
            sk.circle(o, radius=15 * mm, name='outer')
            return sk

        part.cut_loft(ring, disc, name='BadRing')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'BadRing'" in str(caught.value)
        assert 'circles' in str(caught.value)

    def test_suppress_and_unsuppress_restore_the_volume(self):
        part = cube_with_cut_loft()
        cut_vol = _measure(_solid(part))
        part.suppress('Bore')
        suppressed_vol = _measure(_solid(part))
        assert suppressed_vol == pytest.approx(_measure(_solid(cube_only())),
                                               rel=1e-6)
        part.unsuppress('Bore')
        restored = _measure(_solid(part))
        assert restored == pytest.approx(cut_vol, rel=1e-6)

    def test_rollback_to_the_cube_restores_the_volume(self):
        part = cube_with_cut_loft()
        cut_vol = _measure(_solid(part))
        part.rollback_to('Cube')
        rolled = _measure(_solid(part))
        assert rolled == pytest.approx(_measure(_solid(cube_only())),
                                       rel=1e-6)
        part.rollback_to(None)
        restored = _measure(_solid(part))
        assert restored == pytest.approx(cut_vol, rel=1e-6)

    def test_guides_build_a_cut(self):
        part = cube_only()
        square0, square1 = _guided_squares(part)
        part.cut_loft(square0, square1, guides='rail', name='Guided')
        vol = _measure(_solid(part))
        assert vol < _measure(_solid(cube_only()))


def _bbox_span_mm(a, b):
    return max(abs(x - y) for x, y in zip(a, b)) * 1000.0


def _viewport_meshes(part):
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.loft_fallback import collect_loft_fallback_meshes

    compiler = GlslSdfCompiler()
    compiler.compile(part)
    return collect_loft_fallback_meshes(part, compiler.last_undrawn)


@pytest.mark.occ
class TestCutLoftViewportMesh:
    """QA1 #3582: viewport mesh is the cut solid, not the loft tool."""

    def test_mesh_matches_the_cut_solid_hole_present(self):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import copy_solid
        from kenforma.geometry.step_tessellate import tessellate_shape

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_cut_loft()
        meshes = _viewport_meshes(part)
        assert not meshes.is_empty()
        assert getattr(meshes, 'replace_sdf', False) is True

        ev = FeatureEvaluator(part, posed=False)
        _compound, shapes = ev.evaluate(use_cache=False)
        final = tessellate_shape(copy_solid(shapes[0]))
        tool = tessellate_shape(copy_solid(ev._lookup_seed('Bore')[0]))
        mesh = meshes.meshes[0]
        assert _bbox_span_mm(mesh.bbox_si[0], final.bbox_si[0]) < 0.2
        assert _bbox_span_mm(mesh.bbox_si[1], final.bbox_si[1]) < 0.2
        assert meshes.n_triangles == final.n_triangles
        assert meshes.n_triangles != tool.n_triangles
        # Hole: the cut solid is smaller than the cube; the tool seed
        # is the raised cylinder, not the cube-with-bore.
        cube_hi = (0.050, 0.050, 0.050)
        assert _bbox_span_mm(mesh.bbox_si[1], cube_hi) < 0.5
        assert _bbox_span_mm(tool.bbox_si[1], cube_hi) > 5.0 or (
            tool.bbox_si[1][0] < 0.040)
        assert ev._solid_volume(shapes[0]) < ev._solid_volume(
            ev._lookup_seed('Cube')[0])

    def test_overshooting_tool_is_not_drawn(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        # Tool stations z = −5 → 55 mm. The cube is 0 → 50 mm.
        # The tool seed would stick out; the cut result must not.
        part = cube_with_cut_loft(z0=-5.0, height=60.0)
        meshes = _viewport_meshes(part)
        assert not meshes.is_empty()
        lo, hi = meshes.meshes[0].bbox_si
        assert lo[2] * 1000.0 > -1.0
        assert hi[2] * 1000.0 < 51.0

    def test_a_radius_change_re_tessellates(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        r10 = _viewport_meshes(cube_with_cut_loft(radius_mm=10.0))
        r15 = _viewport_meshes(cube_with_cut_loft(radius_mm=15.0))
        assert not r10.is_empty() and not r15.is_empty()
        pos10 = tuple(tuple(float(v) for v in p) for p in r10.meshes[0].positions)
        pos15 = tuple(tuple(float(v) for v in p) for p in r15.meshes[0].positions)
        assert pos10 != pos15
        assert r10.n_triangles != r15.n_triangles or pos10 != pos15

    def test_a_refused_cut_draws_no_tool(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.loft_fallback import collect_loft_fallback_meshes

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cut_loft_nobody()
        with pytest.raises(FeatureBuildError, match='needs a solid to cut'):
            FeatureEvaluator(part, posed=False).evaluate()
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert '1e9' in glsl
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        assert not getattr(meshes, 'refuse_notices', {})
        additive = loft_only()
        tool_meshes = _viewport_meshes(additive)
        assert not tool_meshes.is_empty()

    def test_additive_then_cut_loft_draws_one_body_mesh(self):
        from kenforma.ui.gl.loft_fallback import meshed_loft_names

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = loft_then_cut_loft()
        meshes = _viewport_meshes(part)
        assert not meshes.is_empty()
        assert getattr(meshes, 'replace_sdf', False) is True
        names = [mesh.feature_name for mesh in meshes.meshes]
        assert names == ['Bore']
        assert meshed_loft_names(meshes) == {'Bore'}
        assert len(meshes.meshes) == 1

    def test_a_cut_that_misses_the_body_shows_a_refuse_notice(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.loft_fallback import (
            collect_loft_fallback_meshes, notice_after_fallback,
        )
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_cut_loft(x0=200.0, name='Bore')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        refused = getattr(meshes, 'refuse_notices', {}) or {}
        assert refused['Bore'] == (
            'Cut Loft Bore refused: cut_loft does not intersect the body')
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        reasons = [row[2] for row in rewritten if row[0] == 'Bore']
        assert reasons == [refused['Bore']]
        notice = _undrawn_notice_text(rewritten)
        assert refused['Bore'] in notice
        assert 'Not drawn: Bore' not in notice

    def test_a_successful_cut_is_not_a_fallback_notice(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.loft_fallback import (
            MESH_DRAWN_PREFIX, collect_loft_fallback_meshes,
            notice_after_fallback,
        )

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_cut_loft()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert not meshes.is_empty()
        assert 'Bore' not in getattr(meshes, 'notice_names', set())
        assert 'Bore' in getattr(meshes, 'product_names', set())
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        assert all(row[0] != 'Bore' for row in rewritten)
        assert all(MESH_DRAWN_PREFIX not in row[2] for row in rewritten
                   if row[0] == 'Bore')

    def test_feature_bvh_pick_resolves_to_the_cut_loft(self):
        from kenforma.gpu.face_pick import FaceResolver
        from kenforma.gpu.feature_bvh import FeatureBvh

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cube_with_square_cut_loft()
        meshes = _viewport_meshes(part)
        assert not meshes.is_empty()
        assert getattr(meshes, 'replace_sdf', False) is True
        assert meshes.meshes[0].feature_name == 'Bore'
        # Inset wall at y = 15 mm, mid-height. Cube sides are at 0 / 50.
        point = (0.025, 0.015, 0.025)
        tree = FeatureBvh(part)
        assert tree.leaf('Bore') is not None
        collected = tree.collect(point)
        assert any(ident.startswith('Bore.') for ident in collected)
        got, why = FaceResolver(part, use_bvh=True).resolve(point)
        assert why is None
        assert got is not None and got.startswith('Bore.')

    def test_a_refused_cut_has_no_phantom_picks(self):
        from kenforma.gpu.face_pick import FaceResolver
        from kenforma.gpu.feature_bvh import FeatureBvh
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        from kenforma.ui.gl.loft_fallback import (
            collect_loft_fallback_meshes, meshed_loft_names,
        )

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = cut_loft_nobody()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        assert meshed_loft_names(meshes) == set()
        assert not any(
            getattr(mesh, 'feature_name', None) == 'Bore'
            for mesh in getattr(meshes, 'meshes', ()) or ())
        # Mid-tool, away from the section planes. Nothing was drawn,
        # so a click there must not resolve to the refused cut.
        point = (0.025, 0.025, 0.025)
        got, _why = FaceResolver(part, use_bvh=True).resolve(point)
        assert got is None or not str(got).startswith('Bore')
        tree = FeatureBvh(part)
        leaf = tree.leaf('Bore')
        if leaf is not None:
            assert not leaf.trusted
            assert leaf.box is None
