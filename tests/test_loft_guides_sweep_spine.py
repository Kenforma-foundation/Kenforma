"""
tests/test_loft_guides_sweep_spine.py
=====================================
Loft follows named guide curves; sweep follows a curved spine.

This slice extends the existing loft / sweep paths. A spine
sketch is ``MakePipeShell``. A loft guide is also
``MakePipeShell``: all-circle sections use
``BRepFill_ContactOnBorder``; polygon sections sweep the
profile along the guide with CorrectedFrenet. When neither
``BRepOffsetAPI_MakePipeShell`` nor ``AddGuide`` exists,
evaluation raises by those names. The viewport does not emit
the unguided frustum when guides or a non-straight spine
would make that seed a lie; a circular-arc spine plus a
circular profile emits a torus sector; a line, line-chain,
or polyline spine emits oriented frustum segments (#1491).

What is in this slice
---------------------
* ``Part.loft(..., guides=)`` — one named open curve (line,
  line chain, arc). Circle sections follow the guide; polygon
  sections are swept along it. A wrap with neither
  ``MakePipeShell`` nor ``AddGuide`` is refused by name.
* ``Part.sweep(..., spine=)`` — the start circle follows that
  sketch. ``sketch_end`` / ``length`` may be omitted.
* STEP export of the spine sweep. Viewport honesty for both.
* Ring / empty section, empty guide, empty spine still refused.

What is not
-----------
* DualBrep / CADFS.
* Decision 9 boolean-build / warn-and-write changes.
* Eccentric (offset-axis) reducer — ``tests/test_loft_eccentric_reducer.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent


def reducer(*, guides: bool) -> Part:
    """Concentric circles, 1 in → 0.5 in over 2 in.

    Optional XZ rail: (1, 0) → (1.5, 1) → (0.5, 2) in (x, z).
    Endpoints sit on the section circles; the kink bows outward.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='guided_loft_probe', material=Material.aluminum())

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

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        a = sk.point(1 * inch, 0 * inch, name='a')
        mid = sk.point(1.5 * inch, 1 * inch, name='m')
        b = sk.point(0.5 * inch, 2 * inch, name='b')
        sk.line(a, mid, name='g0')
        sk.line(mid, b, name='g1')
        return sk

    rail()
    if guides:
        part.loft(large, small, guides='rail', name='Reducer')
    else:
        part.loft(large, small, name='Reducer')
    return part


def arc_rail_reducer() -> Part:
    """Same reducer with an arc rail through the kink's three points."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='arc_rail_reducer', material=Material.aluminum())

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

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        centre = sk.point(
            (5.0 / 12.0) * inch, (11.0 / 12.0) * inch, name='C')
        sk.arc(
            centre,
            radius=1.0865337342004413 * inch,
            start_angle=-57.52880770915151 * degree,
            sweep_angle=143.13010235415598 * degree,
            name='g',
        )
        return sk

    rail()
    part.loft(large, small, guides='rail', name='Reducer')
    return part


def elbow() -> Part:
    """90° pipe: 0.25 in tube along a 1 in XY arc."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='elbow_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    return part


def circle_in_the_arc_plane() -> Part:
    """P3: the same quarter-turn, circle drawn in the arc's own plane.

    The circle is centred on the path start, so it is not
    perpendicular to the tangent. Correction has to turn it.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='coplanar_elbow', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    return part


def circle_off_the_spine() -> Part:
    """Perpendicular circle whose centre is one tube radius off the arc."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='offset_elbow', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        # World (1 in, 0, 0.25 in): 6.35 mm off the XY arc.
        o = sk.point(1 * inch, 0.25 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Offset')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


# part_geometry_hash of the builders above, on f0789307. The sweep
# placement fix must not move kernel parameters. Elbow is the arc
# pipe; reducer is the straight loft (no spine, cone path).
_ELBOW_PARAM_HASH = (
    'sha256:bb02d38163abb54bf715ff652980d4b0041a2c50caa795a3c5b39eccb2ec7387'
)
_REDUCER_PARAM_HASH = (
    'sha256:dffe02ed9d9883c94db91f7c3adfc7653efbc4e471e086dfba3f9f168a00c79a'
)


def _dist(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _planar_centroid_m(solid, *, nearest):
    """Centroid, in metres, of the planar face closest to ``nearest``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    best = None
    best_d = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = walk.Current()
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
            walk.Next()
            continue
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        point = (centre.X() / 1000.0, centre.Y() / 1000.0, centre.Z() / 1000.0)
        distance = _dist(point, nearest)
        if best_d is None or distance < best_d:
            best, best_d = point, distance
        walk.Next()
    assert best is not None
    return best


def _section_centroid_m(solid, point, normal):
    """Centroid, in metres, of the solid cut by the plane at ``point``."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    px, py, pz = (c * 1000.0 for c in point)
    plane = gp_Pln(gp_Pnt(px, py, pz), gp_Dir(*normal))
    tool = BRepBuilderAPI_MakeFace(plane, -100.0, 100.0, -100.0, 100.0).Face()
    section = BRepAlgoAPI_Section(solid, tool)
    section.Build()
    assert section.IsDone()
    props = GProp_GProps()
    brepgprop.LinearProperties(section.Shape(), props)
    centre = props.CentreOfMass()
    return (centre.X() / 1000.0, centre.Y() / 1000.0, centre.Z() / 1000.0)


def _sdf_section_centroid(field, origin, normal, *, inside, half=0.02, n=81):
    """Centroid of the SDF section in the plane through ``origin``.

    Points whose field is at most ``inside`` belong to the section.
    A cap is the zero set (``inside`` a small positive). An interior
    cut is the negative set. The window is wide enough to contain a
    section that is one tube radius off the spine, so a centred
    window cannot hide that offset.
    """
    import numpy as np

    nrm = np.asarray(normal, dtype=float)
    nrm = nrm / np.linalg.norm(nrm)
    tmp = np.array([1.0, 0.0, 0.0]) if abs(nrm[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(nrm, tmp)
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(nrm, e1)
    coords = np.linspace(-half, half, n)
    uu, vv = np.meshgrid(coords, coords, indexing='ij')
    base = np.asarray(origin, dtype=float)
    points = base + uu[..., None] * e1 + vv[..., None] * e2
    flat = points.reshape(-1, 3)
    distance = field(flat)
    chosen = flat[distance <= inside]
    assert chosen.shape[0] > 0
    return tuple(float(c) for c in chosen.mean(axis=0))


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_loft_and_sweep_stay_out(self):
        assert 'loft' not in UNBUILT_FEATURE_KINDS
        assert 'sweep' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        """Union / difference / intersection now build."""
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_adds_guides_and_a_spine(self):
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'BRepOffsetAPI_MakePipeShell' in source
        assert 'BRepFill_ContactOnBorder' in source
        assert 'def _make_pipe_shell(' in source
        assert 'SetMode(False)' in source
        assert source.count('with_correction=False') >= 2
        assert 'with_correction' in source
        assert 'def _sweep_along_spine(' in source
        assert 'def _open_wire(' in source
        assert '_construction_entity_ids' in source
        assert 'maker.AddGuide(' not in source
        # All-spline stays off the polygon pipe path (KR-A B4). Mixed
        # spline/polygon is a separate #2887 flag, not ``all_polygons``.
        assert "all(kind == 'polygon' for kind in kinds)" in source
        assert "kind in ('polygon', 'spline')" not in source
        assert 'mixed_spline_polygon' in source
        import inspect
        from kenforma.export.step import _make_pipe_shell
        param = inspect.signature(_make_pipe_shell).parameters['with_correction']
        assert param.default is inspect.Parameter.empty


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestPartLoftGuides:

    def test_a_named_guide_is_stored(self):
        part = reducer(guides=True)
        node = part._feature_index['Reducer']
        assert node.kind == 'loft'
        assert node.params['sketches'] == ['large', 'small']
        assert node.params['guides'] == ['rail']

    def test_a_list_of_guide_names_is_the_same_call(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='guide_list', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='b')
        def b(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        @part.sketch(part.XZ_plane, name='rail')
        def rail(sk):
            p0 = sk.point(1 * inch, 0 * inch, name='p0')
            p1 = sk.point(1 * inch, 1 * inch, name='p1')
            sk.line(p0, p1, name='g')
            return sk

        rail()
        node = part.loft(a, b, guides=['rail'], name='Through')
        assert node.params['guides'] == ['rail']

    def test_a_construction_line_on_a_guide_is_skipped(self):
        """KR-B S2: construction on a loft guide is not a path edge."""
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='guide_cl', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        @part.sketch(part.XZ_plane, name='rail')
        def rail(sk):
            p0 = sk.point(0 * mm, 0 * mm)
            p1 = sk.point(0 * mm, 10 * mm)
            sk.line(p0, p1, name='path')
            extra = sk.line(p0, sk.point(5 * mm, 0 * mm), name='spoke')
            sk.construction(extra, name='CL')
            return sk

        rail()
        node = part.loft(a, b, guides='rail', name='Box')
        assert node.params['guides'] == ['rail']

    def test_a_guide_callable_is_the_same_call(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='guide_fn', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='b')
        def b(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        @part.sketch(part.XZ_plane, name='rail')
        def rail(sk):
            p0 = sk.point(1 * inch, 0 * inch, name='p0')
            p1 = sk.point(1 * inch, 1 * inch, name='p1')
            sk.line(p0, p1, name='g')
            return sk

        node = part.loft(a, b, guides=rail, name='Through')
        assert node.params['guides'] == ['rail']

    def test_no_guides_omits_the_key(self):
        part = reducer(guides=False)
        assert 'guides' not in part._feature_index['Reducer'].params

    def test_an_empty_guide_is_refused(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='empty_guide', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        @part.sketch(part.XZ_plane, name='blank')
        def blank(sk):
            return sk

        blank()
        with pytest.raises(ValueError, match='empty guide'):
            part.loft(a, b, guides='blank', name='Nope')

    def test_a_circle_guide_is_refused(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='circle_guide', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='b')
        def b(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        @part.sketch(part.XZ_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='outer')
            return sk

        disc()
        with pytest.raises(ValueError, match='open curve'):
            part.loft(a, b, guides='disc', name='Nope')

    def test_an_unknown_guide_name_is_refused(self):
        part = reducer(guides=False)
        with pytest.raises(ValueError, match='not a sketch'):
            part.loft(
                part.get_feature('large').params['sketch'],
                part.get_feature('small').params['sketch'],
                guides='missing',
                name='Nope',
            )

    def test_an_empty_section_is_still_refused(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='empty_section', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            return sk

        with pytest.raises(ValueError, match='no profile'):
            part.loft(a, b, name='Nope')


class TestPartSweepSpine:

    def test_a_named_spine_is_stored(self):
        part = elbow()
        node = part._feature_index['Elbow']
        assert node.kind == 'sweep'
        assert node.params['spine'] == 'path'
        assert node.params['sketch_start'] == 'profile'
        assert 'length_si' not in node.params

    def test_straight_sweep_omits_spine(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='straight', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='large')
        def large(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        @part.sketch(part.XY_plane, name='small')
        def small(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='outer')
            return sk

        node = part.sweep(large, small, length=2 * inch, name='Stub')
        assert 'spine' not in node.params
        assert node.params['length_si'] == pytest.approx(0.0508)

    def test_an_empty_spine_is_refused(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='empty_spine', material=Material.aluminum())

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.XY_plane, name='blank')
        def blank(sk):
            return sk

        with pytest.raises(ValueError, match='empty'):
            part.sweep(profile, spine=blank, name='Nope')

    def test_a_circle_spine_is_refused(self):
        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='circle_spine', material=Material.aluminum())

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        with pytest.raises(ValueError, match='open curve'):
            part.sweep(profile, spine=disc, name='Nope')

    def test_the_caps_are_still_named(self):
        got = names(elbow())
        assert 'Elbow.top' in got
        assert 'Elbow.bottom' in got
        assert 'Elbow.lateral' in got


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportIsHonest:

    def test_a_guided_loft_does_not_emit_the_unguided_frustum(self):
        compiler = GlslSdfCompiler()
        unguided = compiler.compile(reducer(guides=False))
        guided = compiler.compile(reducer(guides=True))
        assert 'sdf_frustum' in unguided
        assert 'sdf_frustum' not in guided
        assert guided != unguided

    def test_an_arc_spine_emits_a_torus_sector(self):
        emitted = GlslSdfCompiler().compile(elbow())
        assert 'sdf_torus' in emitted
        assert 'sdf_frustum' not in emitted

    def test_the_elbow_field_is_negative_inside_the_tube(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(elbow())
        # On the 45° spine, at the tube centre — inside.
        s = 0.0254 / math.sqrt(2.0)
        inside = field(np.array([[s, s, 0.0]]))
        # Far outside the bend.
        outside = field(np.array([[0.20, 0.20, 0.20]]))
        # Opposite the 90° sector (on −X).
        backside = field(np.array([[-0.0254, 0.0, 0.0]]))
        assert inside[0] < 0.0
        assert outside[0] > 0.0
        assert backside[0] > 0.0

    def test_loft_and_sweep_are_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'loft' in emit
        assert 'sweep' in emit
        assert 'guides' in emit
        assert 'torus' in emit
        assert 'polyline' in emit


class TestKernelParamHashesStayPut:
    """Placement is an exporter concern. The feature parameters are not."""

    def test_the_elbow_and_the_straight_reducer_keep_their_hashes(self):
        from kenforma.geometry.hashing import part_geometry_hash

        assert part_geometry_hash(elbow()) == _ELBOW_PARAM_HASH
        assert part_geometry_hash(reducer(guides=False)) == _REDUCER_PARAM_HASH


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheNamesMatchTheSolid:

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

    def test_a_guide_changes_the_solid_or_is_refused(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        unguided, w0 = self._solid(reducer(guides=False))
        v0, f0 = self._measure(unguided)
        assert v0 == pytest.approx(60061.727, rel=1e-6)
        assert f0 == 3
        guided, w1 = self._solid(arc_rail_reducer())
        v1, f1 = self._measure(guided)
        assert v1 == pytest.approx(161446.884209, abs=0.05)
        assert v1 > v0
        assert f1 >= 3
        assert not any('loft' in w.lower() for w in w0 + w1)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(reducer(guides=True)).evaluate()
        assert str(caught.value).startswith(
            "'Reducer': loft guide is off the solid")
        assert 'limit 0.05 mm' in str(caught.value)

    def test_a_guided_ring_section_is_still_refused(self):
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

        @part.sketch(part.XZ_plane, name='rail')
        def rail(sk):
            a = sk.point(1 * inch, 0 * inch, name='a')
            b = sk.point(0.75 * inch, 1 * inch, name='b')
            sk.line(a, b, name='g')
            return sk

        rail()
        part.loft(ring, disc, guides='rail', name='BadRing')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == (
            "'BadRing': sketch 'ring' has 2 circles; a loft of a ring "
            "(or of two disjoint discs) is not in this slice. Use one "
            "closed profile per section."
        )

    def test_the_elbow_exports(self):
        solid, warnings = self._solid(elbow())
        volume, faces = self._measure(solid)
        # Quarter torus: (1/4) * 2π² R r². R=25.4 mm, r=6.35 mm
        # → 4934.802 mm³. PipeShell may sit a few tenths off.
        expected = 0.25 * 2.0 * (math.pi ** 2) * 25.4 * (6.35 ** 2)
        assert volume == pytest.approx(expected, rel=5e-2)
        assert faces >= 3
        assert not any('sweep' in w.lower() for w in warnings)
        assert not any('off the spine' in w.lower() for w in warnings)

    def test_guided_loft_export_writes_or_refuses(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import export_step
        path = tmp_path / 'guided_duct.step'
        result = export_step(arc_rail_reducer(), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('loft' in w.lower() for w in result.warnings)
        kinked = tmp_path / 'kinked.step'
        refused = export_step(reducer(guides=True), kinked)
        assert not refused.success
        assert any(
            "loft guide is off the solid" in error
            and 'limit 0.05 mm' in error
            for error in refused.errors
        )

    def test_elbow_export_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        path = tmp_path / 'elbow.step'
        result = export_step(elbow(), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('sweep' in w.lower() for w in result.warnings)

    def test_the_elbow_axis_lies_on_the_sketched_path(self):
        """Start-cap and mid-path centroids sit on the spine.

        Contact used to translate the already-centred circle until
        the path start lay on the profile edge, so the quarter
        torus kept its volume and sat one tube radius off the
        sketch. Volume alone cannot see that.
        """
        solid, _warnings = self._solid(elbow())
        volume, _faces = self._measure(solid)
        assert volume == pytest.approx(5054.18, abs=0.01)

        start = (0.0254, 0.0, 0.0)
        mid = (0.0254 / math.sqrt(2.0), 0.0254 / math.sqrt(2.0), 0.0)
        start_cap = _planar_centroid_m(solid, nearest=start)
        assert _dist(start_cap, start) < 1e-6
        section = _section_centroid_m(
            solid, mid, (-1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0), 0.0))
        assert _dist(section, mid) < 1e-6

    def test_the_step_section_centroid_matches_the_sdf(self):
        """The viewport torus was already on the path. STEP must match it."""
        from kenforma.gpu.glsl_eval import compile_part_field

        part = elbow()
        solid, _warnings = self._solid(part)
        field = compile_part_field(part)
        start = (0.0254, 0.0, 0.0)
        mid = (0.0254 / math.sqrt(2.0), 0.0254 / math.sqrt(2.0), 0.0)
        start_n = (0.0, 1.0, 0.0)
        mid_n = (-1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0), 0.0)

        step_start = _planar_centroid_m(solid, nearest=start)
        sdf_start = _sdf_section_centroid(field, start, start_n, inside=1e-4)
        assert _dist(step_start, sdf_start) < 1e-6

        step_mid = _section_centroid_m(solid, mid, mid_n)
        sdf_mid = _sdf_section_centroid(field, mid, mid_n, inside=-1e-4)
        assert _dist(step_mid, sdf_mid) < 1e-6

    def test_a_circle_in_the_arc_plane_sweeps_on_the_path(self):
        """P3: a coplanar circle is corrected onto the spine.

        Without correction this exports a zero-volume solid that
        still passes BRepCheck. With correction it is the same
        quarter torus as the perpendicular elbow.
        """
        solid, warnings = self._solid(circle_in_the_arc_plane())
        volume, _faces = self._measure(solid)
        assert volume == pytest.approx(5054.182, abs=0.01)
        assert not any('off the spine' in w.lower() for w in warnings)

        mid = (0.0254 / math.sqrt(2.0), 0.0254 / math.sqrt(2.0), 0.0)
        section = _section_centroid_m(
            solid, mid, (-1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0), 0.0))
        assert _dist(section, mid) < 1e-6

    def test_a_non_positive_sweep_volume_is_refused(self, monkeypatch):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        monkeypatch.setattr(
            FeatureEvaluator, '_solid_volume', lambda *_args, **_kwargs: 0.0)
        with pytest.raises(FeatureBuildError):
            FeatureEvaluator(elbow()).evaluate()

    def test_a_circle_off_the_spine_warns_and_the_example_stays_quiet(self):
        """Off-spine is a warning. The expansion loop's circle is on the wire.

        Distance is to the spine wire. The example's circle sits at the
        origin, and the centerline passes through that point, so the
        warning stays quiet. The two-section bore still fails
        MakePipeShell; that failure is the same on the base commit.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.runner import KenformaRunner

        solid, warnings = self._solid(circle_off_the_spine())
        volume, _faces = self._measure(solid)
        assert volume > 0.0
        assert any('off the spine' in w.lower() for w in warnings)

        example = REPO_ROOT / 'examples' / 'pipe_expansion_loop.kenforma'
        loaded = KenformaRunner().run(str(example))
        assert loaded.errors == [], loaded.errors
        evaluator = FeatureEvaluator(loaded.part)
        try:
            evaluator.evaluate()
        except FeatureBuildError:
            pass
        assert not any(
            'off the spine' in w.lower() for w in evaluator.warnings)
