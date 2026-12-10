"""
tests/test_loft_builds.py
=========================
A loft builds a solid through two closed sections, names its faces,
and exports.

``loft`` has left ``UNBUILT_FEATURE_KINDS``. The evaluator runs
``BRepOffsetAPI_ThruSections`` on the section wires; the propagator
names ``.start`` / ``.end`` and either ``.side_<i>`` or ``.lateral``;
the GLSL compiler redraws the two-section XY seed (circles →
``sdf_frustum``, axis-aligned boxes → interpolated ``sdf_box2d``).

What is in this slice
---------------------
* Two or more closed sketches (polyline, circle, ellipse, or closed
  line loop) lofted in the order given.
* Faces named ``<Loft>.start``, ``<Loft>.end``, and laterals.
* The viewport emits the two-section XY circle / box seed.

What is not
-----------
* A ring (two concentric circles) or an empty section — still refused.
* Guide curves and a curved sweep spine live in
  ``tests/test_loft_guides_sweep_spine.py``.
* Eccentric (offset-axis) reducer lives in
  ``tests/test_loft_eccentric_reducer.py``.
* The four booleans. Decision 9 (booleans export with a warning)
  is untouched; those kinds stay in ``UNBUILT_FEATURE_KINDS``.
  ``shell`` now builds (``tests/test_shell_builds.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent


def duct(*, lofted: bool) -> Part:
    """A 2 in × 2 in square tapering to 1.5 in × 1.5 in over 1 in.

    The outlet sits inside the inlet's footprint so a real loft is a
    truncated pyramid, not a prism. Volume of a frustum of a pyramid
    is ``h/3 * (A1 + A2 + sqrt(A1*A2))``.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='loft_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='inlet')
    def inlet(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    top = part.offset_plane(part.XY_plane, offset=1 * inch)

    @part.sketch(top, name='outlet')
    def outlet(sk):
        sk.polyline([(0.25 * inch, 0.25 * inch), (1.75 * inch, 0.25 * inch),
                     (1.75 * inch, 1.75 * inch), (0.25 * inch, 1.75 * inch)])
        return sk

    inlet_sk = inlet()
    outlet_sk = outlet()
    if lofted:
        part.loft(inlet_sk, outlet_sk, name='Duct')
    return part


def reducer() -> Part:
    """Two concentric circles on parallel XY planes — the frustum seed."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='loft_circle_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=1 * inch, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=2 * inch)

    @part.sketch(top, name='small')
    def small(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.5 * inch, name='outer')
        return sk

    part.loft(large, small, name='Reducer')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_loft_is_not_in_it(self):
        assert 'loft' not in UNBUILT_FEATURE_KINDS

    def test_shell_is_not_in_it(self):
        """Shell left the set when MakeThickSolid started hollowing
        the solid. Shipping a loft must not put it back."""
        assert 'shell' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_handles_loft_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        spec = get_feature('loft')
        assert spec is not None and spec.occ_eval == 'kenforma.features.loft:eval_loft'
        assert 'def _loft(' in source

    def test_every_kind_in_it_is_one_the_evaluator_skips(self):
        handled_earlier = {
            'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror',
            'fillet', 'chamfer', 'loft', 'shell', 'draft', 'rib',
            'thicken', 'offset_face', 'delete_face',
        }
        assert not (UNBUILT_FEATURE_KINDS & handled_earlier)


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestPartLoft:

    def test_it_registers_the_feature(self):
        part = duct(lofted=True)
        node = part._feature_index['Duct']
        assert node.kind == 'loft'
        assert node.params['sketches'] == ['inlet', 'outlet']

    def test_a_list_of_sketches_is_the_same_call(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='loft_list', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)])
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='b')
        def b(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)])
            return sk

        node = part.loft([a, b], name='Through')
        assert node.params['sketches'] == ['a', 'b']

    def test_one_section_is_refused(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='one_section', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='only')
        def only(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        sk = only()
        with pytest.raises(ValueError, match='at least two'):
            part.loft(sk, name='Nope')

    def test_an_empty_profile_is_refused(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='empty_loft', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            return sk

        with pytest.raises(ValueError, match='no profile'):
            part.loft(a, b, name='Nope')


# ── Naming, no OpenCASCADE ───────────────────────────────────────────────────


class TestALoftNamesItsFaces:

    def test_the_caps_and_sides_are_named(self):
        got = names(duct(lofted=True))
        assert 'Duct.start' in got
        assert 'Duct.end' in got
        assert 'Duct.side_0' in got
        assert 'Duct.side_1' in got
        assert 'Duct.side_2' in got
        assert 'Duct.side_3' in got
        assert 'Duct.lateral' not in got

    def test_the_caps_resolve(self):
        part = duct(lofted=True)
        assert part.named_face('Duct.start').identifier == 'Duct.start'
        assert part.named_face('Duct.end').identifier == 'Duct.end'
        assert part.named_face('Duct.side_0').identifier == 'Duct.side_0'

    def test_a_circle_loft_names_one_lateral(self):
        got = names(reducer())
        assert 'Reducer.start' in got
        assert 'Reducer.end' in got
        assert 'Reducer.lateral' in got
        assert not any(n.startswith('Reducer.side_') for n in got)

    def test_sketches_alone_name_nothing(self):
        assert names(duct(lofted=False)) == []

    def test_a_boolean_still_says_why_it_does_not_resolve(self):
        """Unbuilt kinds other than loft keep the honest miss."""
        from kenforma.part import FeatureNode

        part = duct(lofted=True)
        part._register_feature(FeatureNode(
            name='Join', kind='smooth_union', params={'a': 'Duct', 'b': 'Duct'},
        ))
        with pytest.raises(KeyError) as caught:
            part.named_face('Join.anything')
        message = str(caught.value)
        assert 'smooth_union' in message
        assert 'does not build' in message


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportDrawsTheXySeed:

    def test_a_box_loft_changes_the_emitted_scene(self):
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(duct(lofted=False))
        emitted = compiler.compile(duct(lofted=True))
        assert emitted != baseline
        assert 'sdf_box2d' in emitted
        assert 'mix(' in emitted

    def test_a_circle_loft_emits_a_frustum(self):
        emitted = GlslSdfCompiler().compile(reducer())
        assert 'sdf_frustum' in emitted

    def test_the_box_field_is_negative_inside_and_positive_outside(self):
        """The isosurface, not just the string. A point on the axis of
        the truncated pyramid is inside; a point well outside the
        larger section is not."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(duct(lofted=True))
        inside = field(np.array([[0.0254, 0.0254, 0.0127]]))
        outside = field(np.array([[0.20, 0.20, 0.0127]]))
        assert inside[0] < 0.0
        assert outside[0] > 0.0

    def test_loft_is_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'loft' in emit


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheNamesMatchTheSolid:
    """The assertion that cannot drift.

    A hardcoded volume would go on passing if the evaluator stopped
    lofting. What is pinned is that the registry and the B-rep agree
    a truncated pyramid exists — measured on both, not assumed on
    either.
    """

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        return evaluator.evaluate()[1][0], evaluator.warnings

    def _measure(self, solid):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return props.Mass(), seen.Size()

    def test_the_loft_exports(self):
        solid, warnings = self._solid(duct(lofted=True))
        volume, faces = self._measure(solid)
        # Truncated pyramid, measured on the OCC solid (the analytical
        # h/3*(A1+A2+sqrt(A1*A2)) is 50543.114 mm³; ThruSections is
        # a few tenths of a percent under that).
        assert volume == pytest.approx(50526.781, rel=1e-6)
        assert faces == 6
        assert not any('loft' in w.lower() for w in warnings)

    def test_sketches_alone_build_no_solid(self):
        from kenforma.export.step import FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        evaluator = FeatureEvaluator(duct(lofted=False))
        _compound, solids = evaluator.evaluate()
        assert solids == []

    def test_one_name_per_body_on_the_solid(self):
        part = duct(lofted=True)
        _volume, built = self._measure(self._solid(part)[0])
        assert (len(names(part)), built) == (6, 6)

    def test_a_circle_loft_is_a_frustum(self):
        solid, warnings = self._solid(reducer())
        volume, faces = self._measure(solid)
        # Cone frustum, measured on the OCC solid (the analytical
        # πh/3*(R²+Rr+r²) is 60066.195 mm³).
        assert volume == pytest.approx(60061.727, rel=1e-6)
        assert faces == 3
        assert not any('loft' in w.lower() for w in warnings)

    def test_circle_and_ellipse_lofts_keep_their_solid(self):
        """Circle and ellipse seams do not move in this commit.

        Correspondence is called on analytic sections but the wires
        stay as built: the measured volume, a valid shape, and no
        loft warning.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        circle, circle_warnings = self._solid(reducer())
        volume, faces = self._measure(circle)
        assert volume == pytest.approx(60061.727, rel=1e-6)
        assert faces == 3
        assert BRepCheck_Analyzer(circle).IsValid()
        assert not any('loft' in w.lower() for w in circle_warnings)

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='ellipse_loft', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='large')
        def large(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.ellipse(o, 1 * inch, 0.5 * inch, 0 * degree, name='oval')
            return sk

        top = part.offset_plane(part.XY_plane, offset=2 * inch)

        @part.sketch(top, name='small')
        def small(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.ellipse(o, 0.5 * inch, 0.25 * inch, 0 * degree, name='oval')
            return sk

        part.loft(large, small, name='Oval')
        ellipse, ellipse_warnings = self._solid(part)
        ellipse_volume, ellipse_faces = self._measure(ellipse)
        # Elliptic frustum, same radii ratio and height as the circle
        # loft, so the volume is half the circular frustum (the minor
        # axis is half the major). Measured 30030.863 mm³ on the OCC
        # solid, 7.9.0 and 8.0.1.
        assert ellipse_volume == pytest.approx(30030.863, rel=1e-6)
        assert ellipse_faces == 3
        assert BRepCheck_Analyzer(ellipse).IsValid()
        assert not any('loft' in w.lower() for w in ellipse_warnings)

    def test_a_ring_section_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='ring_loft', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='ring')
        def ring(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            sk.circle(o, radius=0.5 * inch, name='inner')
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='disc')
        def disc(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.75 * inch, name='outer')
            return sk

        part.loft(ring, disc, name='BadRing')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'BadRing'" in str(caught.value)
        assert 'circles' in str(caught.value)

    def test_export_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        path = tmp_path / 'duct.step'
        result = export_step(duct(lofted=True), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('loft' in w.lower() for w in result.warnings)


def _slot_loop(sk, straight_mm: float, radius_mm: float):
    """Closed stadium: two lines and two semicircle arcs."""
    half = 0.5 * straight_mm
    r = radius_mm
    bl = sk.point(-half * mm, -r * mm)
    br = sk.point(half * mm, -r * mm)
    tr = sk.point(half * mm, r * mm)
    tl = sk.point(-half * mm, r * mm)
    sk.line(bl, br)
    sk.arc(sk.point(half * mm, 0 * mm), r * mm,
           start_angle=-90 * degree, sweep_angle=180 * degree)
    sk.line(tr, tl)
    sk.arc(sk.point(-half * mm, 0 * mm), r * mm,
           start_angle=90 * degree, sweep_angle=180 * degree)


def _slot_loft(straight_a, radius_a, straight_b, radius_b, height_mm,
               name='SlotLoft'):
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='slot_loft', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='bottom')
    def bottom(sk):
        _slot_loop(sk, straight_a, radius_a)
        return sk

    top = part.offset_plane(part.XY_plane, offset=height_mm * mm)

    @part.sketch(top, name='top')
    def top_sk(sk):
        _slot_loop(sk, straight_b, radius_b)
        return sk

    part.loft(bottom, top_sk, name=name)
    return part


def _square_loft(bottom_pts, top_pts, height_mm, name='SquareLoft'):
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='square_loft', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='bottom')
    def bottom(sk):
        sk.polyline([(x * mm, y * mm) for x, y in bottom_pts])
        return sk

    top = part.offset_plane(part.XY_plane, offset=height_mm * mm)

    @part.sketch(top, name='top')
    def top_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in top_pts])
        return sk

    part.loft(bottom, top_sk, name=name)
    return part


def _loft_solid(part):
    from kenforma.export.step import FeatureEvaluator

    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    return solids[0]


def _volume_and_valid(solid):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass()), BRepCheck_Analyzer(solid).IsValid()


@pytest.mark.occ
class TestRuledLoftFallsBackForArcsAndWinding:
    """The sewn-polygon path is only for straight, valid sections.

    A slot (2 lines + 2 arcs) has the same vertex count as a
    quad, so the old path flattened the arcs and returned an
    invalid open shell. ThruSections of that prism is the exact
    stadium volume. Opposite winding and a rotated start vertex
    likewise have to fall back rather than wrap an open shell.
    """

    def test_slot_to_slot_is_the_exact_prism(self):
        solid = _loft_solid(_slot_loft(40.0, 5.0, 40.0, 5.0, 20.0))
        volume, valid = _volume_and_valid(solid)
        assert valid
        assert volume == pytest.approx(9570.796, rel=1e-3)

    def test_slot_to_smaller_slot_is_valid(self):
        solid = _loft_solid(_slot_loft(40.0, 5.0, 20.0, 3.0, 20.0))
        volume, valid = _volume_and_valid(solid)
        assert valid
        assert volume == pytest.approx(5959.587, rel=1e-3)

    def test_opposite_winding_squares_are_valid(self):
        solid = _loft_solid(_square_loft(
            [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)],
            [(0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0)],
            20.0,
        ))
        volume, valid = _volume_and_valid(solid)
        assert valid
        assert volume > 0.0
        assert volume == pytest.approx(2000.0, rel=1e-3)

    def test_start_vertex_offset_by_two_is_valid(self):
        square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        solid = _loft_solid(_square_loft(square, square[2:] + square[:2], 20.0))
        _volume, valid = _volume_and_valid(solid)
        assert valid
