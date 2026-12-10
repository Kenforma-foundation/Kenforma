"""
tests/test_loft_eccentric_reducer.py
===================================
Offset / non-coaxial loft sections are an eccentric reducer.

This slice sits on the #507 loft + #667 guide paths. Two closed
circles on parallel XY planes whose centres do not share an axis
are the ASME flush-wall spelling (offset = R − r). ThruSections
builds that solid from the wires as they sit; there is no second
maker and no invented geometry. A maker that does not finish
raises ``FeatureBuildError`` rather than exporting a coaxial
stand-in.

What is in this slice
---------------------
* ``Part.loft`` of two offset circles — API, names, ``bbox_si``.
* Viewport: interpolated centre + radius, not ``sdf_frustum``.
* STEP of the offset wires. Volume matches the concentric
  frustum; the centroid / AABB prove the offset.
* ``examples/eccentric_reducer.kenforma`` — the measurable part.

What is not
-----------
* DualBrep / CADFS.
* Decision 9 boolean-build / warn-and-write changes.
* ``cut_loft``. ``cut_sweep`` stays coaxial; a hollow eccentric
  bore is not this slice.
* Guide-curve attach — still #667 probe-or-refuse.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / 'examples' / 'eccentric_reducer.kenforma'

INCH_M = 0.0254


def concentric() -> Part:
    """1 in → 0.5 in over 2 in, both centres on the origin."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='concentric_probe', material=Material.aluminum())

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


def eccentric(*, offset_in: float = 0.5) -> Part:
    """Same radii / length as :func:`concentric`, small centre +X.

    ``offset_in=0.5`` is the flush-wall spelling (R − r). A larger
    offset sticks out of the large circle's XY footprint so
    ``bbox_si`` itself proves the eccentricity.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='eccentric_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=1 * inch, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=2 * inch)

    @part.sketch(top, name='small')
    def small(sk):
        o = sk.point(offset_in * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.5 * inch, name='outer')
        return sk

    part.loft(large, small, name='Reducer')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


def frustum_volume_mm3(r0_mm: float, r1_mm: float, h_mm: float) -> float:
    return math.pi * h_mm / 3.0 * (r0_mm ** 2 + r0_mm * r1_mm + r1_mm ** 2)


def eccentric_centroid_x_mm(
        r0_mm: float, r1_mm: float, offset_mm: float) -> float:
    """Area-weighted centroid X of linearly interpolated circles.

    Cross-section area A(t) = π r(t)², r(t) = r0 + t (r1 − r0),
    centre c(t) = t · offset. The z-integral cancels; this is
    independent of height.
    """
    dr = r1_mm - r0_mm
    den = r0_mm ** 2 + r0_mm * dr + dr ** 2 / 3.0
    num = offset_mm * (
        r0_mm ** 2 / 2.0 + 2.0 * r0_mm * dr / 3.0 + dr ** 2 / 4.0)
    return num / den


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_loft_stays_out(self):
        assert 'loft' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        """Union / difference / intersection now build."""
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_does_not_invent_a_second_maker(self):
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'def _loft(' in source
        assert 'BRepOffsetAPI_ThruSections' in source
        # Offset sections reuse the same ThruSections path. A
        # dedicated eccentric prim would be a second solid.
        assert 'MakeEccentric' not in source
        # DualBrep / CADFS stay parked. Wave 209 leftover notes
        # may name the park; a class, import, or call would be
        # the implementation this pin refuses.
        assert 'class DualBrep' not in source
        assert 'import DualBrep' not in source
        assert 'from DualBrep' not in source
        assert 'DualBrep(' not in source
        assert 'class CADFS' not in source
        assert 'import CADFS' not in source
        assert 'from CADFS' not in source
        assert 'CADFS(' not in source


# ── API / bbox, no OpenCASCADE ───────────────────────────────────────────────


class TestPartLoftEccentric:

    def test_the_offset_centres_are_stored_on_the_sketches(self):
        part = eccentric()
        node = part._feature_index['Reducer']
        assert node.kind == 'loft'
        assert node.params['sketches'] == ['large', 'small']
        assert 'guides' not in node.params
        large = part.get_feature('large').params['sketch']
        small = part.get_feature('small').params['sketch']
        lc = next(iter(large._circles.values()))
        sc = next(iter(small._circles.values()))
        assert float(lc.center.x) == pytest.approx(0.0)
        assert float(sc.center.x) == pytest.approx(INCH_M * 0.5)
        assert float(lc.radius) == pytest.approx(INCH_M)
        assert float(sc.radius) == pytest.approx(INCH_M * 0.5)

    def test_the_caps_are_still_named(self):
        got = names(eccentric())
        assert 'Reducer.start' in got
        assert 'Reducer.end' in got
        assert 'Reducer.lateral' in got

    def test_flush_bbox_matches_the_concentric_footprint(self):
        """Flush-wall offset = R − r keeps the small circle inside
        the large one's XY box. The measurable difference is the
        centroid (OCC) and the viewport field, not this AABB."""
        lo_c, hi_c = concentric().bbox_si()
        lo_e, hi_e = eccentric().bbox_si()
        assert lo_c == pytest.approx((-INCH_M, -INCH_M, 0.0))
        assert hi_c == pytest.approx((INCH_M, INCH_M, 2 * INCH_M))
        assert lo_e == pytest.approx(lo_c)
        assert hi_e == pytest.approx(hi_c)

    def test_an_overhanging_offset_grows_the_box(self):
        lo, hi = eccentric(offset_in=1.0).bbox_si()
        assert lo[0] == pytest.approx(-INCH_M)
        assert hi[0] == pytest.approx(1.5 * INCH_M)
        assert hi[2] == pytest.approx(2 * INCH_M)


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportIsHonest:

    def test_offset_circles_do_not_emit_the_coaxial_frustum(self):
        compiler = GlslSdfCompiler()
        coaxial = compiler.compile(concentric())
        offset = compiler.compile(eccentric())
        assert 'sdf_frustum' in coaxial
        assert 'sdf_frustum' not in offset
        assert 'mix(' in offset
        assert offset != coaxial

    def test_the_field_is_the_offset_solid_not_the_concentric_one(self):
        """At mid-height a point on +X is inside the eccentric
        solid and outside the concentric frustum of the same
        radii. That is the honesty the coaxial seed would fail."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field_e = compile_part_field(eccentric())
        field_c = compile_part_field(concentric())
        # z = 1 in, r_mid = 0.75 in. Point at x = 0.90 in.
        # Concentric centre 0 → 0.90 > 0.75, outside.
        # Eccentric centre 0.25 in → 0.65 < 0.75, inside.
        probe = np.array([[0.90 * INCH_M, 0.0, 1.0 * INCH_M]])
        assert field_e(probe)[0] < 0.0
        assert field_c(probe)[0] > 0.0
        # Far outside both.
        far = np.array([[0.20, 0.20, 0.20]])
        assert field_e(far)[0] > 0.0
        # On the large-end axis — inside both.
        axis = np.array([[0.0, 0.0, 0.1 * INCH_M]])
        assert field_e(axis)[0] < 0.0

    def test_loft_lists_the_eccentric_seed(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'loft' in emit
        assert 'eccentric' in emit or 'offset' in emit

    def test_the_scaled_field_stays_one_lipschitz(self):
        """The interpolated seed is divided by 1 + (|Δc| + |Δr|)/h
        so brick_grid occupancy stays sound. An unscaled field on
        this fixture read 1.11."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(eccentric())
        rng = np.random.default_rng(3)
        a = rng.uniform(-0.15, 0.15, (8000, 3))
        b = a + rng.normal(scale=0.01, size=a.shape)
        step = np.maximum(np.linalg.norm(a - b, axis=-1), 1e-12)
        ratio = float(np.max(np.abs(field(a) - field(b)) / step))
        assert ratio <= 1.0 + 1e-6


# ── Shipped example ──────────────────────────────────────────────────────────


class TestTheShippedExample:

    def test_it_is_an_offset_loft(self):
        from kenforma.runner import KenformaRunner

        result = KenformaRunner().run(str(EXAMPLE))
        assert result.success, result.errors
        part = result.part
        node = part.get_feature('Reducer')
        assert node.kind == 'loft'
        assert node.params['sketches'] == ['large', 'small']
        small = part.get_feature('small').params['sketch']
        sc = next(iter(small._circles.values()))
        assert float(sc.center.x) == pytest.approx(0.5 * INCH_M)
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_frustum' not in glsl
        assert 'mix(' in glsl


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheSolidIsEccentric:

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        return evaluator.evaluate()[1][0], evaluator.warnings

    def _props(self, solid):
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
        com = props.CentreOfMass()
        return props.Mass(), seen.Size(), (com.X(), com.Y(), com.Z())

    def test_volume_matches_the_concentric_frustum(self):
        """Offset does not change cross-section area. The analytical
        πh/3 (R² + Rr + r²) is 60066.195 mm³; ThruSections of the
        concentric pair was measured at 60061.727 mm³."""
        solid, warnings = self._solid(eccentric())
        volume, faces, com = self._props(solid)
        expected = frustum_volume_mm3(25.4, 12.7, 50.8)
        assert volume == pytest.approx(expected, rel=2e-3)
        assert volume == pytest.approx(60061.727, rel=2e-3)
        assert faces == 3
        assert not any('loft' in w.lower() for w in warnings)
        # Not on the axis — that is the whole point.
        assert com[0] != pytest.approx(0.0, abs=0.5)

    def test_the_centroid_sits_on_the_offset_side(self):
        solid, _warnings = self._solid(eccentric())
        _volume, _faces, com = self._props(solid)
        want = eccentric_centroid_x_mm(25.4, 12.7, 12.7)
        assert com[0] == pytest.approx(want, rel=5e-2)
        assert com[0] > 3.0
        assert com[1] == pytest.approx(0.0, abs=0.5)

    def test_the_concentric_centroid_stays_on_the_axis(self):
        solid, _warnings = self._solid(concentric())
        _volume, _faces, com = self._props(solid)
        assert com[0] == pytest.approx(0.0, abs=0.2)
        assert com[1] == pytest.approx(0.0, abs=0.2)

    def test_export_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        path = tmp_path / 'eccentric_reducer.step'
        result = export_step(eccentric(), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('loft' in w.lower() for w in result.warnings)
        assert not any('boolean' in w.lower() for w in result.warnings)

    def test_the_shipped_example_exports(self, tmp_path):
        from kenforma.export.step import export_step
        from kenforma.runner import KenformaRunner

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        result = KenformaRunner().run(str(EXAMPLE))
        assert result.success, result.errors
        path = tmp_path / 'example_eccentric.step'
        exported = export_step(result.part, path)
        assert exported.success, exported.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('loft' in w.lower() for w in exported.warnings)
