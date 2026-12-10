"""
tests/test_revolve_arc_loft_root_fillet_occ.py
==============================================
#4217: tangent root fillets between a lofted airfoil vane and an
arc-profiled revolved hub, through the public API.

* A revolve whose profile is lines plus arcs names one
  ``.lateral_N`` per face-producing segment, and an arc segment is
  predicted as a torus (or a sphere when its centre is on the axis),
  so ``Hub.lateral_1`` binds.
* A two-section closed ``curve_points`` loft predicts its
  ``.lateral`` as a ``loft`` with disc sections, so ``Blade.lateral``
  binds; a circular pattern rotates those discs, so
  ``Blades.instance_1.Blade.lateral`` binds to its own vane, not the
  seed.
* ``Part.fillet_faces(['Hub.lateral_1'], vanes, r)`` then rounds only
  the vane-root edges and gives a valid solid.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for the OCC fillet')


from OCC.Core.BRepAdaptor import BRepAdaptor_Surface              # noqa: E402
from OCC.Core.BRepBndLib import brepbndlib                         # noqa: E402
from OCC.Core.BRepCheck import BRepCheck_Analyzer                  # noqa: E402
from OCC.Core.Bnd import Bnd_Box                                   # noqa: E402
from OCC.Core.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_Torus  # noqa: E402
from OCC.Core.TopAbs import TopAbs_FACE                            # noqa: E402
from OCC.Core.TopExp import TopExp_Explorer                        # noqa: E402
from OCC.Core.TopoDS import topods                                 # noqa: E402

from kenforma.drawing.binding import expected as _expected         # noqa: E402
from kenforma.drawing.binding import assign_matches                # noqa: E402
from kenforma.drawing.binding.occ_attrs import occ_face_attrs      # noqa: E402
from kenforma.export.step import FeatureEvaluator                  # noqa: E402
from kenforma.geometry import revolve_segments                     # noqa: E402
from kenforma.part import Part                                     # noqa: E402
from kenforma.units import UnitSystem, degree, mm                  # noqa: E402


_HUB_RC = 58.25          # mm, hub flank arc radius
_HUB_CZ = -32.0 + _HUB_RC


def _naca_half(xc, t):
    return 5.0 * t * (0.2969 * math.sqrt(max(xc, 0.0)) - 0.1260 * xc
                      - 0.3516 * xc * xc + 0.2843 * xc ** 3
                      - 0.1015 * xc ** 4)


def _airfoil(chord, thick, camber, stagger, y_le, z_le, n=32):
    st = math.radians(stagger)
    cy, cz = math.sin(st), -math.cos(st)
    ny, nz = math.cos(st), math.sin(st)
    pts = []
    for k in range(n):
        th = 2.0 * math.pi * k / n
        s = 1.0 - 0.5 * (1.0 + math.cos(th))
        yt = _naca_half(s, thick)
        if th > math.pi:
            yt = -yt
        cam = 4.0 * camber * s * (1.0 - s)
        pts.append(((y_le + s * chord * cy + (yt + cam) * ny) * mm,
                    (z_le + s * chord * cz + (yt + cam) * nz) * mm))
    return pts


def _hub(part, flip_arc=False, axis=None):
    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        cx = 70.0
        a0 = math.degrees(math.atan2(0.0 - _HUB_CZ, 18.0 - cx)) % 360.0
        p0 = sk.point(10 * mm, 0 * mm, name='P0')
        p1 = sk.point(18 * mm, 0 * mm, name='P1')
        p2 = sk.point(70 * mm, -32 * mm, name='P2')
        p3 = sk.point(70 * mm, -40 * mm, name='P3')
        p4 = sk.point(10 * mm, -40 * mm, name='P4')
        c = sk.point(cx * mm, _HUB_CZ * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.arc(c, _HUB_RC * mm, a0 * degree, (270.0 - a0) * degree,
               name='A')
        sk.line(p2, p3, name='L2')
        sk.line(p3, p4, name='L3')
        sk.line(p4, p0, name='L4')
        return sk
    part.revolve(hub_profile,
                 axis=part.axis.Z if axis is None else axis,
                 angle=360 * degree, name='Hub')
    return hub_profile


def _vane(part):
    hp = part.offset_plane(part.YZ_plane, offset=17 * mm, name='sh')
    tp = part.offset_plane(part.YZ_plane, offset=66 * mm, name='st')
    h = part.sketch(hp, name='vh')(
        lambda sk: (sk.curve_points(_airfoil(20, 3.2, 1.6, 22, 0, -3),
                                    closed=True, name='a'), sk)[1])
    t = part.sketch(tp, name='vt')(
        lambda sk: (sk.curve_points(_airfoil(26, 2.4, 1.1, 62, 18, -24),
                                    closed=True, name='b'), sk)[1])
    return part.loft(h, t, name='Blade')


def _faces(shape):
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        yield topods.Face(ex.Current())
        ex.Next()


def _bspline_angles(shape, z_top):
    """Polar angle (deg) of each B-spline face whose bbox tops out below
    ``z_top`` mm: the root-fillet strips (vane laterals reach higher)."""
    out = []
    for f in _faces(shape):
        if BRepAdaptor_Surface(f).GetType() != GeomAbs_BSplineSurface:
            continue
        bb = Bnd_Box()
        brepbndlib.Add(f, bb)
        x0, y0, z0, x1, y1, z1 = bb.Get()
        if z1 < z_top:
            out.append(math.degrees(math.atan2(0.5 * (y0 + y1),
                                               0.5 * (x0 + x1))))
    return out


def _vane_names(part, prefix):
    return [n.identifier for n in part.named_faces()
            if n.identifier.startswith(prefix)
            and n.identifier.endswith('.lateral')]


# ── naming / prediction ────────────────────────────────────────────

def test_line_arc_revolve_names_lateral_per_segment():
    part = Part(name='h', units=UnitSystem('mm', 'degree'))
    _hub(part)
    names = {n.identifier for n in part.named_faces()}
    # L0 is radial (annulus), A is the torus flank, L2 is the rim
    # cylinder, L3 the floor annulus; L4 lies on no axis (r=10) so it
    # is the bore cylinder. ``.lateral`` is the deprecated alias for
    # the outermost *staying* segment (the rim), same as a polyline.
    assert {'Hub.lateral', 'Hub.lateral_0', 'Hub.lateral_1',
            'Hub.lateral_2', 'Hub.lateral_3', 'Hub.lateral_4'} <= names


def test_line_arc_revolve_segments_public_api():
    part = Part(name='h', units=UnitSystem('mm', 'degree'))
    sk = _hub(part)
    node = next(n for n in part._features if n.name == 'Hub')
    segs = revolve_segments(node, part)
    assert segs is not None, 'line+arc revolve has no segment list'
    idx = [i for i, _r in segs]
    assert idx == [0, 1, 2, 3, 4]
    radii = dict(segs)
    # The arc's farthest point from Z is its P2 end at r=70 mm.
    assert radii[1] == pytest.approx(70.0e-3, abs=1e-6)
    assert sk is not None


def test_lateral_alias_is_the_rim_not_the_torus():
    """``.lateral`` uses the polyline (max, min) key: L2 stays at r=70."""
    part = Part(name='h', units=UnitSystem('mm', 'degree'))
    _hub(part)
    alias = _expected.expected_attrs(part.named_face('Hub.lateral'), part)
    rim = _expected.expected_attrs(part.named_face('Hub.lateral_2'), part)
    flank = _expected.expected_attrs(part.named_face('Hub.lateral_1'), part)
    assert alias['kind'] == rim['kind'] == 'cylinder'
    assert alias['radius'] == pytest.approx(70.0, abs=1e-6)
    assert flank['kind'] == 'torus'


def test_lateral_alias_on_axis_x_is_the_rim_cylinder():
    """Deprecated ``.lateral`` ranks by radius from the real axis (K1).

    About X the rim is ``Hub.lateral_3`` (stays at r=40 mm), not the
    radial disc ``Hub.lateral_2`` that only reaches 40. Dropping the
    min-radius tie-break for line segments would pick ``lateral_2``;
    this hub's arc never ties the rim, so the arc branch's tie-break
    and in-sweep extrema are pinned in
    tests/test_revolve_axis_arc_extent.py instead.
    """
    part = Part(name='h', units=UnitSystem('mm', 'degree'))
    _hub(part, axis='X')
    alias = _expected.expected_attrs(part.named_face('Hub.lateral'), part)
    rim = _expected.expected_attrs(part.named_face('Hub.lateral_3'), part)
    assert alias == rim
    assert alias['kind'] == 'cylinder'
    assert alias['radius'] == pytest.approx(40.0, abs=1e-6)


def test_arc_segment_predicted_as_torus_and_binds():
    part = Part(name='h', units=UnitSystem('mm', 'degree'))
    _hub(part)
    shape = FeatureEvaluator(part).evaluate(use_cache=False)[0]
    tori = [f for f in _faces(shape)
            if BRepAdaptor_Surface(f).GetType() == GeomAbs_Torus]
    assert len(tori) == 1
    node = next(n for n in part._features if n.name == 'Hub')
    attrs = _expected._revolved_segment_surface(
        node, part, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1)
    assert attrs['kind'] == 'torus'
    assert attrs['major_radius'] == pytest.approx(70.0, abs=1e-6)
    assert attrs['minor_radius'] == pytest.approx(_HUB_RC, abs=1e-6)
    assert attrs['center'][2] == pytest.approx(_HUB_CZ, abs=1e-6)
    named = part.named_face('Hub.lateral_1')
    occ = [(f, occ_face_attrs(f)) for f in tori]
    assert named in assign_matches([(named, attrs)], occ)


def test_on_axis_arc_predicted_as_sphere():
    part = Part(name='d', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='dome')
    def dome(sk):
        c = sk.point(0 * mm, 0 * mm, name='C')
        a = sk.point(0 * mm, 0 * mm, name='A0')
        b = sk.point(20 * mm, 0 * mm, name='B')
        top = sk.point(0 * mm, 20 * mm, name='T')
        sk.line(a, b, name='L0')
        sk.arc(c, 20 * mm, 0 * degree, 90 * degree, name='A')
        sk.line(top, a, name='L1')
        return sk
    part.revolve(dome, axis=part.axis.Z, angle=360 * degree, name='D')
    node = next(n for n in part._features if n.name == 'D')
    assert revolve_segments(node, part) is not None
    hit = [_expected._revolved_segment_surface(
        node, part, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), i)
        for i, _r in revolve_segments(node, part)]
    assert any(a['kind'] == 'sphere'
               and a['radius'] == pytest.approx(20.0, abs=1e-6)
               for a in hit)


def test_arc_bulge_max_radius_uses_interior_extreme():
    part = Part(name='b', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='bulge')
    def bulge(sk):
        a = sk.point(10 * mm, -10 * mm, name='A')
        b = sk.point(20 * mm, -10 * mm, name='B')
        c = sk.point(20 * mm, 0 * mm, name='C')
        d = sk.point(20 * mm, 10 * mm, name='D')
        e = sk.point(10 * mm, 10 * mm, name='E')
        sk.line(a, b, name='L0')
        sk.arc(c, 10 * mm, -90 * degree, 180 * degree, name='Arc')
        sk.line(d, e, name='L1')
        sk.line(e, a, name='L2')
        return sk
    part.revolve(bulge, axis=part.axis.Z, angle=360 * degree, name='B')
    node = next(n for n in part._features if n.name == 'B')
    segs = revolve_segments(node, part)
    assert segs is not None
    # The arc's ends sit at r=20 mm; its bulge reaches r=30 mm at
    # angle 0, which is interior to the sweep.
    assert max(r for _i, r in segs) == pytest.approx(30.0e-3, abs=1e-6)


def test_polyline_revolve_naming_unchanged():
    part = Part(name='p', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='m')
    def m(sk):
        sk.polyline([(10 * mm, 0 * mm), (18 * mm, 0 * mm),
                     (18 * mm, -20 * mm), (70 * mm, -32 * mm),
                     (70 * mm, -40 * mm), (10 * mm, -40 * mm)], name='m')
        return sk
    part.revolve(m, axis=part.axis.Z, angle=360 * degree, name='Hub')
    names = sorted(n.identifier for n in part.named_faces()
                   if n.identifier.startswith('Hub.lateral'))
    # The polyline path is the shipped rule: an outer ``.lateral`` alias
    # plus one ``.lateral_N`` per face-producing segment.
    assert names == ['Hub.lateral'] + ['Hub.lateral_%d' % i
                                       for i in range(6)]


@pytest.mark.parametrize('kind', ['translate', 'rotate', 'reflect'])
def test_loft_sections_follow_instance_transform(kind):
    attrs = {'kind': 'loft', 'start': (17.0, 0.0, -3.0),
             'end': (66.0, 18.0, -24.0),
             'start_axis': (1.0, 0.0, 0.0), 'end_axis': (1.0, 0.0, 0.0),
             'sections': ({'center': (17.0, 0.0, -3.0),
                           'axis': (1.0, 0.0, 0.0),
                           'major': 10.0, 'minor': 10.0},
                          {'center': (66.0, 18.0, -24.0),
                           'axis': (1.0, 0.0, 0.0),
                           'major': 13.0, 'minor': 13.0})}
    if kind == 'translate':
        out = _expected._translate_attrs(attrs, (0.0, 5.0, 0.0))
        want_c, want_a = (17.0, 5.0, -3.0), (1.0, 0.0, 0.0)
    elif kind == 'rotate':
        out = _expected._rotate_attrs_around_axis(
            attrs, (0.0, 0.0, 1.0), math.pi / 2.0)
        want_c, want_a = (0.0, 17.0, -3.0), (0.0, 1.0, 0.0)
    else:
        out = _expected._map_region_fields(
            attrs, lambda p: (-p[0], p[1], p[2]))
        want_c, want_a = (-17.0, 0.0, -3.0), (-1.0, 0.0, 0.0)
    sec0 = out['sections'][0]
    assert sec0['center'] == pytest.approx(want_c, abs=1e-9)
    assert sec0['axis'] == pytest.approx(want_a, abs=1e-9)
    assert out['start_axis'] == pytest.approx(want_a, abs=1e-9)
    assert out['sections'][1]['major'] == 13.0


def test_curve_loft_lateral_is_predicted_as_loft_and_binds():
    part = Part(name='i1', units=UnitSystem('mm', 'degree'))
    _hub(part)
    _vane(part)
    attrs = _expected.expected_attrs(part.named_face('Blade.lateral'), part)
    assert attrs['kind'] == 'loft'
    assert len(attrs['sections']) == 2
    shape = FeatureEvaluator(part).evaluate(use_cache=False)[0]
    occ = [(f, occ_face_attrs(f)) for f in _faces(shape)]
    named = part.named_face('Blade.lateral')
    assert named in assign_matches([(named, attrs)], occ)


# ── the #4217 root fillet ──────────────────────────────────────────

@pytest.mark.parametrize('radius_mm,count', [
    (0.3, 1), (0.5, 1), (0.3, 6), (0.5, 6),
])
def test_root_fillet_valid_on_one_and_six_vanes(radius_mm, count):
    part = Part(name='i', units=UnitSystem('mm', 'degree'))
    _hub(part)
    blade = _vane(part)
    if count > 1:
        part.pattern_circular(blade, axis=part.axis.Z, count=count,
                              angle=360 * degree, name='Blades')
    vanes = [n.identifier for n in part.named_faces()
             if n.identifier == 'Blade.lateral'
             or n.identifier.endswith('.Blade.lateral')]
    assert len(vanes) == count
    part.fillet_faces(['Hub.lateral_1'], vanes, radius_mm * mm, name='Root')
    shape = FeatureEvaluator(part).evaluate(use_cache=False)[0]
    assert BRepCheck_Analyzer(shape).IsValid()
    # 0.5 mm strips reach just above z = -4 (the 0.3 mm cut); the
    # vane laterals still top out near z = -2.9.
    strips = _bspline_angles(shape, z_top=-3.1)
    assert len(strips) == 2 * count


def test_root_fillet_single_vane_valid():
    part = Part(name='i1', units=UnitSystem('mm', 'degree'))
    _hub(part)
    _vane(part)
    names = {n.identifier for n in part.named_faces()}
    assert {'Hub.lateral_1', 'Blade.lateral'} <= names
    part.fillet_faces(['Hub.lateral_1'], ['Blade.lateral'], 0.3 * mm,
                      name='Root')
    shape = FeatureEvaluator(part).evaluate(use_cache=False)[0]
    assert BRepCheck_Analyzer(shape).IsValid()
    strips = _bspline_angles(shape, z_top=-4.0)
    assert len(strips) == 2


def test_root_fillet_lands_on_pattern_instance():
    part = Part(name='i2', units=UnitSystem('mm', 'degree'))
    _hub(part)
    bl = _vane(part)
    part.pattern_circular(bl, axis=part.axis.Z, count=2,
                          angle=360 * degree, name='Blades')
    assert 'Hub.lateral_1' in {n.identifier for n in part.named_faces()}
    vanes = _vane_names(part, 'Blades.instance_1')
    assert vanes == ['Blades.instance_1.Blade.lateral']
    part.fillet_faces(['Hub.lateral_1'], vanes, 0.3 * mm, name='Root')
    shape = FeatureEvaluator(part).evaluate(use_cache=False)[0]
    assert BRepCheck_Analyzer(shape).IsValid()
    strips = _bspline_angles(shape, z_top=-4.0)
    assert len(strips) == 2
    # Instance 1 of a 2-up pattern sits 180 deg from the seed vane
    # (seed strips are at ~+23 deg).
    for ang in strips:
        assert abs(((ang - 23.0 + 180.0) % 360.0) - 180.0) > 90.0
