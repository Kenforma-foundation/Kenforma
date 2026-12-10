"""#4253 FU-1 (Kernel N1): the off-mid-height station rows are load-bearing.

#4253 (#3909 OCC LOW) made ``_face_stations`` skip UV points that are
off the *trimmed* tap-drill wall and try extra stations at u = k/16 on
three rows (v 0.5, 0.25, 0.75). Its X/Y-port fixture leaves wall at
u = 2/16 on the mid-height row, so that row always decided and nothing
pinned the v 0.25 / 0.75 rows: "extras at v 0.5 only" passed every test.

``_rosette`` crosses the bore with eight Ø0.8 mm through-ports, one
every 22.5°, at mid-height. Every mid-height station (u = k/16, k 1..15)
then lands in a port, while thin wall strips between the ports keep the
wall one face, so only an off-mid-height row can see the wall. ``_bands`` is the
reverse (rosettes on the off-mid rows), so only the mid-height extras
can: together they kill "extras at v 0.5 only" and "extras at v 0.25 /
0.75 only".

``_one_row`` ports the mid-height row and one off-mid row, so only the
other off-mid row can see the wall: it kills the single-row mutants
"extras at v 0.5 / 0.25 only" and "extras at v 0.5 / 0.75 only", which
the symmetric ``_rosette`` lets through (#4264 Kernel N1 / OCC LOW-2).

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
from tests.test_thread_cross_drilled_occ import _cross_drilled
from tests.test_thread_feature_occ import (
    _box_with_hole,
    _build_time_internal,
    _evaluate,
    _first_circular_edge,
    _is_valid,
    _probe_args,
    _volume,
)

# The bore axis is x = y = 10 mm and runs z 0..20; its face's mid-height
# row is z 10, and u = 0 points along world +X.
_AXIS_MM = (10.0, 10.0)
_JUNCTION_Z_MM = 10.0
_THREAD_LEN_MM = 20.0
_PORTS = 8          # diametral, so 16 openings 22.5° apart
_PORT_R_MM = 0.4    # half-angle asin(0.4 / 2.459) = 9.4° < 11.25°


def _ports(part, z, tag, count=_PORTS, radius_mm=_PORT_R_MM):
    """Cut ``count`` diametral ports through the bore axis at height ``z``."""
    cx, cy = _AXIS_MM
    for k in range(count):
        a = math.pi * k / count
        # Plane normal (cos a, sin a, 0): the port runs along it.
        plane = part.plane_through_points(
            (cx * mm, cy * mm, z * mm),
            ((cx - math.sin(a)) * mm, (cy + math.cos(a)) * mm, z * mm),
            (cx * mm, cy * mm, (z + 1.0) * mm),
            name=f'PortPlane{tag}{k}')

        @part.sketch(plane, name=f'port{tag}{k}')
        def port(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), radius=radius_mm * mm)
            return sk

        part.cut_extrude(port, depth=30 * mm, symmetric=True,
                         name=f'Port{tag}{k}')
    return part


def _rosette():
    """``_box_with_hole`` plus eight diametral Ø0.8 ports at z 10."""
    return _ports(_box_with_hole(), _JUNCTION_Z_MM, 'M')


def _bands():
    """The reverse: rosettes on the v 0.25 / 0.75 rows (z 5 and z 15) and
    the #4253 Ø3 X and Y ports at z 10, which take base station u 0.5 and
    the axis fallback, so only the mid-height extras (u 2/16 ...) can see
    the wall."""
    part = _cross_drilled()
    _ports(part, 5.0, 'L')
    return _ports(part, 15.0, 'H')


def _one_row(z):
    """``_rosette`` plus a second rosette at height ``z`` (5 or 15), so
    only the other off-mid row (z 15 or 5) keeps wall."""
    return _ports(_rosette(), z, 'Z')


def _bore_edge(part):
    return _first_circular_edge(part, 'Cut.wall')


def _uv(args):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
    from OCC.Core.TopAbs import TopAbs_IN
    from OCC.Core.gp import gp_Pnt2d
    adapt = BRepAdaptor_Surface(args.cyl, True)
    clf = BRepTopAdaptor_FClass2d(args.cyl, 1e-6)
    u1, u2 = adapt.FirstUParameter(), adapt.LastUParameter()
    v1, v2 = adapt.FirstVParameter(), adapt.LastVParameter()

    def on_face(uf, vf):
        return clf.Perform(gp_Pnt2d(u1 + uf * (u2 - u1),
                                    v1 + vf * (v2 - v1))) == TopAbs_IN
    return adapt, on_face


def test_every_mid_height_station_is_in_a_port():
    """Guard the fixture: the mid-height row misses everywhere, the axis
    fallback misses, and the v 0.25 / 0.75 rows are on the wall."""
    part = _rosette()
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    adapt, on_face = _uv(args)
    assert math.isclose(
        adapt.LastUParameter() - adapt.FirstUParameter(), 2 * math.pi,
        abs_tol=1e-9)
    mid = adapt.Value(adapt.FirstUParameter(),
                      0.5 * (adapt.FirstVParameter()
                             + adapt.LastVParameter()))
    assert math.isclose(mid.Z(), _JUNCTION_Z_MM, abs_tol=1e-6)
    assert math.isclose(mid.X(), _AXIS_MM[0] + args.radius_mm,
                        abs_tol=1e-6)
    assert [k for k in range(1, 16) if on_face(k / 16, 0.5)] == []
    for v in (0.25, 0.75):
        assert all(on_face(k / 16, v) for k in range(1, 16)), v
    fallback = thread_mod._add(
        args.center_mm, thread_mod._scale3(args.axis, args.along_mm))
    assert thread_mod._material_is_outside(
        args.solid, fallback, args.radial, args.radius_mm, 0.25) is None


def test_first_station_is_off_mid_height():
    part = _rosette()
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    first = next(iter(thread_mod._face_stations(args.cyl)))
    assert not math.isclose(first[0][2], _JUNCTION_Z_MM, abs_tol=1.0)


def test_rosette_tap_bore_classifies_internal():
    part = _rosette()
    assert _build_time_internal(
        part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2) is True


def test_rosette_bore_taps_m6():
    part = _rosette()
    before = _volume(_evaluate(part))
    try:
        part.thread(_bore_edge(part), spec='M6x1',
                    length=_THREAD_LEN_MM * mm, method='cut', name='Tap')
    except FeatureBuildError as exc:
        pytest.fail(f'rosette M6 tap refused: {exc}')
    shape = _evaluate(part)
    assert _is_valid(shape)
    assert _volume(shape) < before - 1.0


def test_bands_only_mid_height_extras_see_the_wall():
    """Guard the reverse fixture: base u 0.5 and the axis fallback miss,
    both off-mid rows miss everywhere, some mid-height extra hits."""
    part = _bands()
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    _adapt, on_face = _uv(args)
    assert not on_face(0.5, 0.5)
    for v in (0.25, 0.75):
        assert [k for k in range(1, 16) if on_face(k / 16, v)] == [], v
    assert any(on_face(k / 16, 0.5) for k in range(1, 16))
    fallback = thread_mod._add(
        args.center_mm, thread_mod._scale3(args.axis, args.along_mm))
    assert thread_mod._material_is_outside(
        args.solid, fallback, args.radial, args.radius_mm, 0.25) is None
    first = next(iter(thread_mod._face_stations(args.cyl)))
    assert math.isclose(first[0][2], _JUNCTION_Z_MM, abs_tol=1e-6)


def test_bands_tap_bore_classifies_internal():
    part = _bands()
    assert _build_time_internal(
        part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2) is True


@pytest.mark.parametrize('ported_z, open_z', [(15.0, 5.0), (5.0, 15.0)])
def test_one_row_only_the_open_off_mid_row_sees_the_wall(ported_z, open_z):
    """Guard: the mid row and the ported off-mid row miss everywhere, the
    open off-mid row is on the wall, and the axis fallback misses."""
    part = _one_row(ported_z)
    args = _probe_args(part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2)
    adapt, on_face = _uv(args)
    rows = {}
    for v in (0.5, 0.25, 0.75):
        p = adapt.Value(adapt.FirstUParameter(),
                        adapt.FirstVParameter()
                        + v * (adapt.LastVParameter()
                               - adapt.FirstVParameter()))
        rows[round(p.Z(), 6)] = [k for k in range(1, 16)
                                 if on_face(k / 16, v)]
    assert sorted(rows) == [5.0, 10.0, 15.0]
    assert rows[10.0] == [] and rows[ported_z] == []
    assert rows[open_z] == list(range(1, 16))
    fallback = thread_mod._add(
        args.center_mm, thread_mod._scale3(args.axis, args.along_mm))
    assert thread_mod._material_is_outside(
        args.solid, fallback, args.radial, args.radius_mm, 0.25) is None


@pytest.mark.parametrize('ported_z', [15.0, 5.0])
def test_one_row_tap_bore_classifies_internal(ported_z):
    part = _one_row(ported_z)
    assert _build_time_internal(
        part, _bore_edge(part), along_mm=_THREAD_LEN_MM / 2) is True
