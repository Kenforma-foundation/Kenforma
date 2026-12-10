"""#3909 OCC LOW: the internal/external probe reads the *trimmed* wall.

``_face_stations`` sampled the cylinder's untrimmed UV box at mid-height.
A tap-drill bore with a cross-drilled port junction at that height (a
manifold block: ports along X and Y meet the bore) has no wall at any of
those stations, so every probe missed, ``_cylinder_is_internal`` fell
through to ``False`` and ``Part.thread(method='cut')`` refused the hole
as an Ø4.917 mm *external* cylinder against M6. The stations now skip UV
points that are off the trimmed face and try more of the wall.

Requires pythonocc-core.
"""
from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for thread B-rep')

from kenforma.export._step import thread as thread_mod
from kenforma.export._step.errors import FeatureBuildError
from kenforma.units import mm
from tests.test_thread_feature_occ import (
    _box_with_hole,
    _build_time_internal,
    _evaluate,
    _first_circular_edge,
    _is_valid,
    _probe_args,
    _volume,
)

# The bore runs z 0..20 mm; a 20 mm thread from its bottom edge is
# centred at z 10, which is where the face's own mid-height stations sit.
_JUNCTION_Z_MM = 10.0
_THREAD_LEN_MM = 20.0


def _cross_drilled(*, port_r_mm=1.5):
    """``_box_with_hole`` plus Ø3 through-ports along X and Y at z 10."""
    part = _box_with_hole()
    for plane, name in ((part.YZ_plane, 'XPort'), (part.XZ_plane, 'YPort')):
        mid = part.offset_plane(plane, offset=10 * mm)

        @part.sketch(mid, name=name.lower())
        def port(sk):
            c = sk.point(10 * mm, _JUNCTION_Z_MM * mm)
            sk.circle(c, radius=port_r_mm * mm)
            return sk

        part.cut_extrude(port, depth=30 * mm, symmetric=True, name=name)
    return part


def _bore_edge(part):
    return _first_circular_edge(part, 'Cut.wall')


def test_ports_really_cross_the_bore_at_the_stations():
    """Guard the fixture: the wall face is one trimmed face, and the
    untrimmed mid-height stations plus the fallback all land in ports."""
    part = _cross_drilled()
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    adapt = BRepAdaptor_Surface(args.cyl, True)
    u1, u2 = adapt.FirstUParameter(), adapt.LastUParameter()
    assert math.isclose(u2 - u1, 2 * math.pi, abs_tol=1e-9)
    from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
    from OCC.Core.TopAbs import TopAbs_IN
    from OCC.Core.gp import gp_Pnt2d
    clf = BRepTopAdaptor_FClass2d(args.cyl, 1e-6)

    def on_face(u, v):
        return clf.Perform(gp_Pnt2d(u, v)) == TopAbs_IN

    v = 0.5 * (adapt.FirstVParameter() + adapt.LastVParameter())
    for frac in (0.5, 0.25, 0.75):
        assert not on_face(u1 + frac * (u2 - u1), v), frac
    probe = 0.25
    fallback = thread_mod._add(
        args.center_mm, thread_mod._scale3(args.axis, args.along_mm))
    assert thread_mod._material_is_outside(
        args.solid, fallback, args.radial, args.radius_mm, probe) is None


def test_cross_drilled_tap_bore_classifies_internal():
    part = _cross_drilled()
    assert _build_time_internal(
        part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2) is True


def test_plain_bore_still_classifies_internal_on_the_first_station():
    """Unchanged path: the first station of an untrimmed wall is the old
    (0.5, mid-height) one, and it decides."""
    part = _box_with_hole()
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    first = next(iter(thread_mod._face_stations(args.cyl)))
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    adapt = BRepAdaptor_Surface(args.cyl, True)
    u = 0.5 * (adapt.FirstUParameter() + adapt.LastUParameter())
    v = 0.5 * (adapt.FirstVParameter() + adapt.LastVParameter())
    pnt = adapt.Value(u, v)
    mid, rad, _r = first
    assert math.isclose(mid[2], pnt.Z(), abs_tol=1e-9)
    assert math.isclose(rad[0] * (pnt.X() - mid[0])
                        + rad[1] * (pnt.Y() - mid[1]), args.radius_mm,
                        rel_tol=1e-6)
    assert _build_time_internal(
        part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2) is True


def test_cross_drilled_bore_taps_m6():
    """The user-visible result: tapping the manifold bore builds a cut
    thread instead of refusing a Ø4.917 mm 'external' cylinder."""
    part = _cross_drilled()
    before = _volume(_evaluate(part))
    try:
        part.thread(_bore_edge(part), spec='M6x1',
                    length=_THREAD_LEN_MM * mm, method='cut', name='Tap')
    except FeatureBuildError as exc:
        pytest.fail(f'cross-drilled M6 tap refused: {exc}')
    shape = _evaluate(part)
    assert _is_valid(shape)
    assert _volume(shape) < before - 1.0
