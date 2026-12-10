"""
tests/test_sweep_spine_bbox.py
==============================
``Part.feature_bbox_si`` must follow a sweep spine.

#1493: the sweep arm ignored ``params['spine']`` and always
returned the straight +Z frustum at the origin
(``(-rmax, -rmax, z0)`` … ``(rmax, rmax, z0 + length)``).
A named length is ignored for the B-rep when a spine is set,
so a 90° elbow or a U-bend framed as a disc at the origin —
the box the showcase assembly's camera / clash walk then
trusted.

The box now walks the same open path STEP and the viewport
already follow (line, line chain, polyline, arc), projected
through the spine sketch plane, and grows by the tube
radius. A straight reducer without ``spine=`` stays the
historical +Z frustum.

Pure Python: no OpenCASCADE, no GLSL.

Run with:
    pytest tests/test_sweep_spine_bbox.py -v
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.pipe import pipe_size
from kenforma.units import UnitSystem, degree, inch, mm


INCH_M = 0.0254
MM = 0.001
REPO_ROOT = Path(__file__).resolve().parent.parent


def _part(name='sweep_bbox_probe', *, unit='mm'):
    length = inch if unit == 'inch' else mm
    return Part(name=name,
                units=UnitSystem(length, degree),
                material=Material.aluminum())


def _line_tube(*, plane='XY', a=(0.0, 0.0), b=(40.0, 0.0), r=5.0):
    """Constant-section pipe along one line. Sketch units are mm."""
    part = _part('line_tube')
    pl = {'XY': part.XY_plane, 'XZ': part.XZ_plane, 'YZ': part.YZ_plane}[plane]

    @part.sketch(pl, name='path')
    def path(sk):
        p0 = sk.point(a[0] * mm, a[1] * mm, name='a')
        p1 = sk.point(b[0] * mm, b[1] * mm, name='b')
        sk.line(p0, p1, name='spine')
        return sk

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=r * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Tube')
    return part


def _polyline_elbow():
    """L-bend: (0,0)→(40,0)→(40,40) mm on XY, 5 mm tube."""
    part = _part('polyline_elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        sk.polyline([(0 * mm, 0 * mm),
                     (40 * mm, 0 * mm),
                     (40 * mm, 40 * mm)], name='spine')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _line_chain_elbow():
    """Same L as ``_polyline_elbow``, two ``sk.line`` segments."""
    part = _part('chain_elbow')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 40 * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _arc_elbow(*, radius_in=1.0, tube_in=0.25):
    """90° pipe on XY. Same geometry as the #667 elbow seed."""
    part = _part('elbow', unit='inch')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=radius_in * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(radius_in * inch, 0 * inch, name='O')
        sk.circle(o, radius=tube_in * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    return part


def _straight_reducer():
    """2 in → 1 in over 4 in, no spine. Historical +Z frustum."""
    part = _part('straight', unit='inch')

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

    part.sweep(large, small, length=4 * inch, name='Stub')
    return part


def _box(part, name):
    return part.feature_bbox_si(part.get_feature(name))


def _origin_frustum(rmax, length=0.0, z0=0.0):
    """The pre-fix sweep box: always +Z at the origin."""
    return ((-rmax, -rmax, z0), (rmax, rmax, z0 + length))


class TestAStraightSweepStaysThePlusZFrustum:

    def test_no_spine_is_still_the_concentric_box(self):
        part = _straight_reducer()
        lo, hi = _box(part, 'Stub')
        assert 'spine' not in part.get_feature('Stub').params
        assert lo == pytest.approx((-INCH_M, -INCH_M, 0.0))
        assert hi == pytest.approx((INCH_M, INCH_M, 4 * INCH_M))


class TestALineSpineIsNotTheOriginFrustum:

    def test_an_xy_line_grows_along_plus_x(self):
        """(0,0)→(40,0) mm on XY is a pipe along +X, r = 5 mm.

        The bug returned a 10×10×0 mm disc at the origin because
        ``length_si`` is omitted when only ``spine=`` is set.
        """
        part = _line_tube()
        node = part.get_feature('Tube')
        assert node.params['spine'] == 'path'
        assert 'length_si' not in node.params
        lo, hi = _box(part, 'Tube')
        r = 5 * MM
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((40 * MM + r, r, r))
        assert (lo, hi) != _origin_frustum(r)
        # Not a +Z extrusion of any named length either.
        assert hi[2] == pytest.approx(r)
        assert hi[0] > 30 * MM

    def test_an_xz_line_maps_sketch_y_to_world_z(self):
        """XZ (0,0)→(0,40) mm is world +Z. Same seed as #1491."""
        part = _line_tube(plane='XZ', a=(0.0, 0.0), b=(0.0, 40.0))
        lo, hi = _box(part, 'Tube')
        r = 5 * MM
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((r, r, 40 * MM + r))
        assert hi[2] > 30 * MM

    def test_a_yz_line_follows_world_y(self):
        part = _line_tube(plane='YZ', a=(0.0, 0.0), b=(40.0, 0.0))
        lo, hi = _box(part, 'Tube')
        r = 5 * MM
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((r, 40 * MM + r, r))
        assert hi[1] > 30 * MM


class TestAPolylineSpineCoversBothLegs:

    def test_the_l_covers_plus_x_and_plus_y(self):
        lo, hi = _box(_polyline_elbow(), 'Bend')
        r = 5 * MM
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((40 * MM + r, 40 * MM + r, r))
        # Origin +Z frustum of r=5 mm, length 0: a disc.
        assert hi[0] > 30 * MM
        assert hi[1] > 30 * MM
        assert hi[2] == pytest.approx(r)

    def test_a_line_chain_matches_the_polyline(self):
        poly = _box(_polyline_elbow(), 'Bend')
        chain = _box(_line_chain_elbow(), 'Bend')
        assert chain[0] == pytest.approx(poly[0])
        assert chain[1] == pytest.approx(poly[1])


class TestAnArcSpineFollowsTheBend:

    def test_a_quarter_elbow_is_not_a_plus_z_disc(self):
        """1 in radius, 0.25 in tube, 90° on XY from +X to +Y."""
        part = _arc_elbow()
        node = part.get_feature('Elbow')
        assert node.params['spine'] == 'path'
        assert 'length_si' not in node.params
        r = 0.25 * INCH_M
        R = 1.0 * INCH_M
        lo, hi = _box(part, 'Elbow')
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((R + r, R + r, r))
        # The pre-fix box: ±r in XY, z = 0.
        assert (lo, hi) != _origin_frustum(r)
        assert hi[0] > 0.02
        assert hi[1] > 0.02
        assert hi[2] < 0.01

    def test_a_180_degree_ubend_grows_in_y(self):
        """Cardinal extrema: a 180° arc from +X through +Y to −X
        must include the +Y bulge, not just the two ends."""
        part = _part('ubend', unit='inch')
        bend_r = 3.0

        @part.sketch(part.XY_plane, name='centerline')
        def centerline(sk):
            c = sk.point(0 * inch, 0 * inch, name='C')
            sk.arc(c, radius=bend_r * inch, start_angle=0 * degree,
                   sweep_angle=180 * degree, name='path')
            return sk

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            o = sk.point(bend_r * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='od')
            return sk

        part.sweep(profile, spine=centerline, name='Loop')
        r = 0.5 * INCH_M
        R = bend_r * INCH_M
        lo, hi = _box(part, 'Loop')
        assert lo[0] == pytest.approx(-(R + r))
        assert hi[0] == pytest.approx(R + r)
        assert lo[1] == pytest.approx(-r)
        assert hi[1] == pytest.approx(R + r)
        assert hi[2] == pytest.approx(r)
        assert hi[1] > 2 * INCH_M


class TestPartBboxSiUnionsTheSpinedSweep:

    def test_bbox_si_matches_the_feature_box(self):
        part = _arc_elbow()
        assert part.bbox_si() == _box(part, 'Elbow')

    def test_a_hollow_bore_does_not_shrink_the_part(self):
        part = _part('hollow')

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * mm, 0 * mm, name='a')
            b = sk.point(40 * mm, 0 * mm, name='b')
            sk.line(a, b, name='spine')
            return sk

        path()

        @part.sketch(part.YZ_plane, name='od')
        def od(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=8 * mm, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='id_start')
        def id_start(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='id_end')
        def id_end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='pipe')
            return sk

        part.sweep(od, spine='path', name='Loop')
        part.cut_sweep(id_start, id_end, length=40 * mm, spine='path',
                       name='Bore')
        bore = part.get_feature('Bore')
        assert part.feature_bbox_si(bore, include_subtractive=False) is None
        lo, hi = part.feature_bbox_si(bore, include_subtractive=True)
        r = 5 * MM
        assert lo == pytest.approx((-r, -r, -r))
        assert hi == pytest.approx((40 * MM + r, r, r))
        # The part box is the outer tube, not the bore.
        plo, phi = part.bbox_si()
        assert plo == pytest.approx((-8 * MM, -8 * MM, -8 * MM))
        assert phi == pytest.approx((40 * MM + 8 * MM, 8 * MM, 8 * MM))


class TestTheShowcaseRectangularLoopFollowsItsCenterline:

    def test_pipe_expansion_loop_is_not_a_disc_at_the_origin(self):
        """``examples/pipe_expansion_loop.kenforma`` is the in-plane
        rectangular NPS 2 Sch 40 expansion loop the assembly
        framing walk reads.

        BEND_R = 1.5 × NPS = 3 in; STUB = 4 in; OUT = 8 in;
        CROSS = 12 in; OD/2 ≈ 1.181 in. Inlet at x = −STUB,
        outlet at x = 4R + CROSS + STUB, loop offset in +Y to
        2R + OUT. The pre-fix box was ±OD/2 at the origin.
        """
        from kenforma.runner import KenformaRunner

        example = REPO_ROOT / 'examples' / 'pipe_expansion_loop.kenforma'
        result = KenformaRunner().run(str(example))
        assert result.errors == [], result.errors
        part = result.part
        loop = part.get_feature('Loop')
        spec = pipe_size(2, 40)
        r = spec.OD / 2 * INCH_M
        R = 1.5 * spec.nominal * INCH_M
        stub = 4.0 * INCH_M
        out = 8.0 * INCH_M
        cross = 12.0 * INCH_M
        x0 = -stub
        x1 = 4.0 * R + cross + stub
        y1 = 2.0 * R + out
        lo, hi = part.feature_bbox_si(loop)
        assert lo[0] == pytest.approx(x0 - r, rel=1e-6)
        assert hi[0] == pytest.approx(x1 + r, rel=1e-6)
        assert lo[1] == pytest.approx(-r, rel=1e-6)
        assert hi[1] == pytest.approx(y1 + r, rel=1e-6)
        assert hi[2] == pytest.approx(r, rel=1e-6)
        assert (lo, hi) != _origin_frustum(r)
        # Camera / clash must not frame a 2-inch disc at the origin.
        assert hi[1] > 2 * INCH_M
        assert hi[0] - lo[0] > 20 * INCH_M
        assert math.hypot(hi[0] - lo[0], hi[1] - lo[1]) > 20 * INCH_M


class TestMixedLineArcEdgesChainIntoOneOpenPath:

    def test_a_stub_plus_elbow_orders_by_endpoint(self):
        from kenforma.export.step import _chain_mixed_open_edges

        inlet = ((0.0, 0.0, 0.0), (20.0, 0.0, 0.0), 'inlet')
        elbow = ((20.0, 0.0, 0.0), (40.0, 20.0, 0.0), 'elbow')
        outbound = ((40.0, 20.0, 0.0), (40.0, 40.0, 0.0), 'outbound')
        ordered = _chain_mixed_open_edges([outbound, elbow, inlet])
        assert [payload for _a, _b, payload in ordered] == [
            'inlet', 'elbow', 'outbound',
        ]

    def test_a_closed_loop_is_refused(self):
        from kenforma.export.step import _chain_mixed_open_edges

        a = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), 'a')
        b = ((10.0, 0.0, 0.0), (10.0, 10.0, 0.0), 'b')
        c = ((10.0, 10.0, 0.0), (0.0, 0.0, 0.0), 'c')
        assert _chain_mixed_open_edges([a, b, c]) is None
